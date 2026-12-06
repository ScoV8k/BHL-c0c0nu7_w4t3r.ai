"""Symulacje demo uruchamiane przyciskami w dashboardzie (wszystko przez funkcje repo, więc audyt i reguły jak zawsze).

1. Rozmowa 112 z pliku audio (POST /simulation/call):
   losowy plik z data/audio -> Whisper (fragment po fragmencie, każdy segment = POST /ingest/transcript)
   -> potok AI (LLM czyszczący z Ollamy + basal-omni, gdy działają; inaczej plan B: ai/fallback.py, słowa kluczowe)
   -> evaluate_with_rules: geokoder, ETA, silnik reguł, powiadomienie wolontariuszy w scenariuszach 1-3.
   BHL_SIM_AI: inline (domyślnie, jak wyżej) | fallback (od razu słowa kluczowe) | worker (tylko Whisper,
   resztę robi osobny proces `python -m ai.worker`; nie uruchamiaj workera razem z trybem inline).

2. Rozmowa SMS z wolontariuszem (POST /simulation/volunteer): zmockowany przebieg rejestracji (START, zgoda,
   quiz 6 pytań + pytanie otwarte) i jednego zadania (powiadomienie, TAK, dotarcie, KONIEC).
   Odpowiedzi quizu są gotowe (skrypt), bo backend nie prowadzi quizu SMS; START, TAK i KONIEC idą przez prawdziwe
   repo.handle_sms, więc stan przydziału i zamknięcie zgłoszenia liczy backend.

Zadania biegną w wątkach w tle; stan: GET /simulation/jobs/{id}. Logi na stderr.
"""
import os, pathlib, random, sys, threading, time, uuid
from datetime import datetime, timezone

from . import geocode, repo

ROOT = pathlib.Path(__file__).resolve().parents[2]
AUDIO_DIR = ROOT / "data" / "audio"
AUDIO_EXT = {".wav", ".m4a", ".mp3", ".ogg", ".flac", ".aiff", ".webm"}
WHISPER_MODEL = os.environ.get("BHL_WHISPER_MODEL", "small")
SMS_PAUSE_S = float(os.environ.get("BHL_SIM_SMS_PAUSE", "1.5"))

_jobs: dict[str, dict] = {}
_jobs_lock = threading.Lock()
_whisper = None
_whisper_lock = threading.Lock()


def _err(msg):
    print(msg, file=sys.stderr)


# ---------------------------------------------------------------- zadania w tle
def _new_job(kind, **extra):
    job = {"id": uuid.uuid4().hex[:8], "kind": kind, "state": "running", "step": "start", "incident_id": None,
           "volunteer_id": None, "error": None, "engine": None,
           "started_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"), **extra}
    with _jobs_lock:
        _jobs[job["id"]] = job
    return job


def get_job(job_id):
    with _jobs_lock:
        job = _jobs.get(job_id)
        if not job:
            raise repo.NotFound(f"zadanie symulacji {job_id} nie istnieje")
        return dict(job)


def _spawn(job, fn, *args):
    def run():
        try:
            fn(job, *args)
            if job["state"] == "running":
                job["state"] = "done"
        except Exception as e:                               # noqa: BLE001 - błąd trafia do stanu zadania i audytu
            job.update(state="error", error=f"{type(e).__name__}: {e}")
            _err(f"symulacja {job['kind']} {job['id']}: {e!r}")
            repo.log_tool_call("simulator", f"simulation_{job['kind']}_error", {"job": job["id"]}, {"error": job["error"]},
                               "symulacja przerwana")
    threading.Thread(target=run, name=f"sim-{job['kind']}-{job['id']}", daemon=True).start()
    return dict(job)


# ---------------------------------------------------------------- 1. rozmowa 112 z audio
def list_audio():
    if not AUDIO_DIR.exists():
        return []
    return sorted(p.name for p in AUDIO_DIR.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXT)


def start_call(audio=None):
    files = list_audio()
    if not files:
        raise repo.RuleViolation("brak plików audio w data/audio (wygeneruj: python data/scripts/make_demo_audio.py)")
    if audio is not None and audio not in files:                # tylko nazwy z listy: bez ścieżek spoza katalogu
        raise repo.NotFound(f"plik audio {audio!r} nie istnieje w data/audio")
    name = audio or random.choice(files)
    job = _new_job("call", audio=name)
    return _spawn(job, _run_call, AUDIO_DIR / name)


def _model():
    global _whisper
    with _whisper_lock:
        if _whisper is None:
            from faster_whisper import WhisperModel           # ciężki import dopiero przy pierwszej rozmowie
            _whisper = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")
        return _whisper


def _run_call(job, path):
    rel = str(path.relative_to(ROOT)).replace("\\", "/")
    job["step"] = "whisper: ładowanie modelu"
    model = _model()
    job["step"] = "whisper: transkrypcja"
    t0 = time.perf_counter()
    segments, info = model.transcribe(str(path), language="pl", vad_filter=True)
    phone = f"+48600{random.randint(0, 999999):06d}"
    iid, n = None, 0
    for s in segments:                                        # generator: fragment trafia do bazy zaraz po rozpoznaniu
        text = s.text.strip()
        if not text:
            continue
        res = repo.ingest_transcript(text, iid, source="call", reporter_phone=phone, audio_path=rel, actor="whisper")
        iid, n = res["incident_id"], n + 1
        job["incident_id"] = iid
    if iid is None:
        raise repo.RuleViolation(f"Whisper nie rozpoznał mowy w {path.name}")
    repo.log_tool_call("whisper", "transcribe_audio", {"incident_id": iid, "audio": rel},
                       {"chunks": n, "audio_s": round(info.duration, 1), "took_s": round(time.perf_counter() - t0, 1),
                        "model": WHISPER_MODEL})
    mode = os.environ.get("BHL_SIM_AI", "inline")
    if mode == "worker":
        job["step"] = "czeka na ai.worker"
        return
    job["step"] = "AI: streszczenie i etykiety"
    payload, engine = _ai(iid, mode)
    job["engine"] = engine
    job["step"] = "reguły i wolontariusze"
    out = repo.evaluate_with_rules(iid, payload["summary"], payload["fields"], payload["labels"], actor="ai")
    if payload.get("short"):
        repo.update_field(iid, "short", payload["short"], "ai", out["version"], "ai")
    job["step"] = "gotowe"


def _streets():
    data = geocode._load()
    names = {k.rsplit(" ", 1)[0] if k.rsplit(" ", 1)[-1].isdigit() else k for k in data["addresses"]}
    return sorted(names | set(data["ranges"]) | set(data["streets"]))


def _ai(incident_id, mode="inline"):
    """-> (treść dla evaluate, nazwa silnika). LLM i basal, gdy są; brakujące części uzupełnia plan B (słowa kluczowe)."""
    from ai import fallback
    data = repo.get_llm_input(incident_id)
    fb = fallback.evaluate(data["transcript"], _streets())
    if mode == "fallback":
        return fb, "keywords"
    try:
        from ai.backend_io import evaluate_payload
        from ai.pipeline import Pipeline
        classifier = None
        if os.environ.get("BASAL_URL"):                       # basal-serve działa osobno; domyślny port koliduje z API
            from ai.basal import BasalOmni
            classifier = BasalOmni()
        res = Pipeline(classifier=classifier).on_transcript(incident_id, data["transcript"], data["source"],
                                                            seq=max(data["chunks"], 1))
    except Exception as e:                                    # noqa: BLE001 - brak pakietu ollama, brak modelu itp.
        _err(f"potok AI niedostępny ({e!r}), plan B: słowa kluczowe")
        return fb, "keywords"
    if not res.summary:                                       # LLM nie odpowiedział (flaga llm_unavailable)
        _err(f"LLM bez wyniku ({res.flags}), plan B: słowa kluczowe")
        return fb, "keywords"
    p = evaluate_payload(res)
    engine = "llm+basal" if p["labels"] else "llm+keywords"
    p["labels"] = p["labels"] or fb["labels"]
    p["fields"]["address"] = p["fields"]["address"] or fb["fields"]["address"]
    p["short"] = fb["short"]
    return p, engine


# ---------------------------------------------------------------- 2. rozmowa SMS z wolontariuszem (mock)
CONSENT = ("Dzień dobry, tu system wolontariuszy. Czy zgadzasz się na kontakt SMS i zapis danych do koordynacji pomocy? "
           "Odpisz TAK lub NIE.")
OPEN_QUESTION = "Ostatnie pytanie: napisz krótko, co umiesz i w jakiej dzielnicy mieszkasz."
DONE = "Dziękujemy, profil zapisany. Napiszemy, gdy ktoś w pobliżu będzie potrzebował pomocy. Komendy: TAK, NIE, KONIEC, PROBLEM, STOP."
# Te same pytania co dashboard/src/sms/quiz.ts.
QUESTIONS = [
    "1/6 Pierwsza pomoc: A) kurs z certyfikatem w ostatnich 2 latach, B) starszy kurs, C) brak",
    "2/6 Masz samochód i prawo jazdy? A) tak, B) nie",
    "3/6 Kiedy możesz pomagać? A) w dzień, B) wieczorem, C) w weekendy, D) o każdej porze",
    "4/6 Jak daleko możesz dojechać? A) 1 km, B) 3 km, C) 10 km",
    "5/6 Czym możesz się zająć? Można kilka liter. A) sprzątanie i noszenie, B) opieka, C) poszukiwania, D) transport",
    "6/6 Masz ograniczenia zdrowotne? A) nie, B) nie mogę dźwigać, C) inne",
]
DISTRICTS = [("Bielany", 52.2836, 20.9603), ("Mokotów", 52.1934, 21.0337), ("Wola", 52.2363, 20.9667),
             ("Praga-Południe", 52.2392, 21.0828), ("Praga-Północ", 52.2575, 21.0331), ("Żoliborz", 52.2683, 20.9840),
             ("Śródmieście", 52.2297, 21.0122), ("Targówek", 52.2899, 21.0496), ("Ochota", 52.2121, 20.9724),
             ("Wawer", 52.1965, 21.1771), ("Ursynów", 52.1494, 21.0453), ("Białołęka", 52.3187, 20.9706)]
# „Mieszkam ...”: forma miejscownika dzielnicy
LIVES_IN = {"Bielany": "na Bielanach", "Mokotów": "na Mokotowie", "Wola": "na Woli", "Praga-Południe": "na Pradze-Południe",
            "Praga-Północ": "na Pradze-Północ", "Żoliborz": "na Żoliborzu", "Śródmieście": "w Śródmieściu",
            "Targówek": "na Targówku", "Ochota": "na Ochocie", "Wawer": "w Wawrze", "Ursynów": "na Ursynowie",
            "Białołęka": "na Białołęce"}
NAMES = ["Katarzyna M.", "Tomasz L.", "Magdalena P.", "Paweł S.", "Zofia R.", "Michał D.", "Agnieszka B.", "Jakub W."]
SKILL_TO_LETTER = {"cleanup": "A", "carrying": "A", "care": "B", "search": "C", "transport": "D"}


def _km(lat1, lon1, lat2, lon2):
    return repo.distance_km(lat1, lon1, lat2, lon2)


def _pick_incident():
    """Otwarte zgłoszenie, do którego wolno wysłać wolontariusza: najpierw scenariusz 1/3 z wolnym miejscem, potem 2."""
    best = None
    for inc in repo.list_incidents():
        if inc["status"] in repo.TERMINAL_INCIDENT or inc["volunteers_paused"] or inc["lat"] is None:
            continue
        full = repo.get_incident(inc["id"])
        scenario = (full["fields"].get("scenario") or {}).get("value")
        if scenario not in repo.SCENARIOS_WITH_VOLUNTEERS:
            continue
        busy = sum(a["status"] in ("powiadomiony", "zgoda", "w_toku", "zakonczony") for a in full["assignments"])
        rank = (scenario not in repo.VOLUNTEER_ONLY_SCENARIOS, busy >= max(full["volunteers_needed"], 1), -inc["id"])
        if best is None or rank < best[0]:
            best = (rank, full)
    return best[1] if best else None


def _answers(skills):
    """Odpowiedzi quizu dobrane tak, żeby wolontariusz pasował do zadania (wymagane umiejętności)."""
    q5 = "".join(sorted({SKILL_TO_LETTER[s] for s in skills if s in SKILL_TO_LETTER})) or "AB"
    letters = ["A" if "first_aid" in skills else "C", "A" if ("car" in skills or "transport" in skills) else "B",
               "D", "C", " ".join(q5), "A"]
    labels = set()
    if letters[0] == "A":
        labels.add("first_aid")
    if letters[1] == "A":
        labels.add("car")
    for ch in q5:
        labels |= {"A": {"cleanup", "carrying"}, "B": {"care"}, "C": {"search"}, "D": {"transport"}}[ch]
    return letters, sorted(labels)


def start_volunteer(task=True):
    job = _new_job("volunteer", task=task)
    return _spawn(job, _run_volunteer, task)


def _run_volunteer(job, task):
    pause = lambda: time.sleep(SMS_PAUSE_S)                   # noqa: E731
    target = _pick_incident() if task else None
    skills = (target or {}).get("evaluation", {}).get("skills_required") or ["cleanup", "carrying"]
    letters, labels = _answers(skills)
    if target:                                                # mieszka ~1 km od zgłoszenia, rejon = najbliższa dzielnica
        lat, lon = target["lat"] + random.uniform(-0.008, 0.008), target["lon"] + random.uniform(-0.012, 0.012)
        district = min(DISTRICTS, key=lambda d: _km(lat, lon, d[1], d[2]))[0]
    else:
        district, lat, lon = random.choice(DISTRICTS)
    phone = f"+48513{random.randint(0, 999999):06d}"
    while repo.get_volunteer(phone=phone):
        phone = f"+48513{random.randint(0, 999999):06d}"
    name = random.choice(NAMES)
    job["phone"] = phone

    def vin(text):
        repo.log_sms("in", "wolontariusz", phone, text, job["volunteer_id"])

    def vout(text):
        repo.log_sms("out", "wolontariusz", phone, text, job["volunteer_id"])

    # --- rejestracja: START przez prawdziwą obsługę SMS (profil 'oczekuje')
    job["step"] = "rejestracja: START"
    res = repo.handle_sms(phone, "START", "wolontariusz")
    job["volunteer_id"] = vid = res["volunteer_id"]
    pause()
    vout(CONSENT); pause()
    vin("TAK")
    repo.record_consent(vid, "agent")
    pause()
    job["step"] = "rejestracja: quiz"
    for i, (q, a) in enumerate(zip(QUESTIONS, letters)):
        vout(("Dziękujemy. 6 krótkich pytań. " if i == 0 else "") + q); pause()
        vin(a); pause()
    vout(OPEN_QUESTION); pause()
    open_answer = (f"Mieszkam {LIVES_IN[district]}, " + ("mam auto i " if "car" in labels else "") +
                   "trochę wolnego czasu, mogę pomóc przy sąsiadach.")
    vin(open_answer); pause()
    km = {"A": 1, "B": 3, "C": 10}[letters[3]]
    repo.update_volunteer_profile(vid, "agent", name=name, labels=labels, lat=lat, lon=lon, max_distance_km=km,
                                  trust_level=1, profile={
                                      "dostepnosc": "o każdej porze", "ograniczenia": "brak", "rejon": district,
                                      "uwagi": f"„{open_answer}” (profil z rozmowy SMS, symulacja)",
                                      "quiz": dict(zip(["pierwsza_pomoc", "samochod", "dostepnosc", "zasieg",
                                                        "zadania", "ograniczenia"], letters))})
    repo.activate_volunteer(vid, "agent")
    vout(DONE)
    if not target:
        job["step"] = "gotowe (brak otwartego zgłoszenia dla wolontariusza)"
        return
    pause(); pause()
    # --- zadanie: powiadomienie, TAK, dotarcie, KONIEC (prawdziwe reguły w repo.handle_sms)
    iid = target["id"]
    job["incident_id"] = iid
    job["step"] = f"zadanie: powiadomienie (#{iid})"
    repo.notify_volunteers(iid, [vid], "agent")              # SMS z zadaniem zapisuje repo
    pause(); pause()
    job["step"] = "zadanie: TAK"
    repo.handle_sms(phone, "TAK", "wolontariusz")
    pause(); pause()
    a = next(a for a in repo.list_assignments(incident_id=iid, volunteer_id=vid))
    if a["status"] == "zgoda":
        job["step"] = "zadanie: na miejscu"
        repo.start_assignment(a["id"], "system")
        vin("Jestem na miejscu, zaczynam.")
        pause(); pause(); pause()
    job["step"] = "zadanie: KONIEC"
    repo.handle_sms(phone, "KONIEC, wszystko ogarnięte", "wolontariusz")
    job["step"] = "gotowe"
