"""Demo workflow uruchamiany przyciskami w dashboardzie (wszystko przez funkcje repo, więc audyt i reguły jak zawsze).

1. Rozmowa 112 z pliku audio (POST /simulation/call) i analiza zgłoszenia (POST /incidents/{id}/analyze):
   najpierw sprawdzenie, czy Ollama ma model CLEANER_MODEL (inaczej 503 z komunikatem, nic się nie zaczyna);
   losowy plik z data/audio -> Whisper (każdy segment = fragment rozmowy) -> potok AI: LLM czyszczący (streszczenie,
   adres, poszkodowani) + etykiety z basal-omni (gdy ustawiony BASAL_URL) albo z tego samego LLM z wymuszonym JSON-em
   (pewność 0.5, "do sprawdzenia") -> evaluate_with_rules: geokoder, ETA, reguły, wolontariusze w scenariuszach 1-3.
   BHL_SIM_AI: inline (domyślnie: tylko modele; brak modelu = błąd z komunikatem)
             | fallback (modele, a gdy ich nie ma: plan B ai/fallback.py na słowach kluczowych, aktor "keywords")
             | worker (tylko Whisper, ocenę robi `python -m ai.worker`; nie łączyć z inline).

2. Rozmowa SMS z wolontariuszem (POST /simulation/volunteer): przykładowa rejestracja (START, zgoda, quiz 6 pytań
   + pytanie otwarte) jednej z gotowych person, a potem zadanie, ALE tylko gdy nowy wolontariusz przechodzi normalny
   filtr doboru (repo.find_volunteers: zasięg, umiejętności, wolny). Quiz to skrypt (backend nie prowadzi quizu SMS);
   START, TAK i KONIEC idą przez prawdziwe repo.handle_sms.

Zadania biegną w wątkach w tle; stan: GET /simulation/jobs/{id}. Logi na stderr.
"""
import os, pathlib, random, sys, threading, time, uuid
from datetime import datetime, timezone

from ai.health import ModelUnavailable, require_model

from . import agent_hook, geocode, repo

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
            job.update(state="error", error=str(e) if isinstance(e, ModelUnavailable) else f"{type(e).__name__}: {e}")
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


def _mode():
    mode = os.environ.get("BHL_SIM_AI", "inline")
    if mode not in ("inline", "fallback", "worker"):
        raise repo.RuleViolation(f"BHL_SIM_AI={mode!r}: inline | fallback | worker")
    return mode


def _preflight(mode):
    """Bez modeli w Ollamie nie zaczynamy (ModelUnavailable -> HTTP 503 z komunikatem, co uruchomić).
    inline: tu działa LLM czyszczący; worker: ten sam model w ai.worker (ta sama Ollama). Do tego model agenta,
    który po ocenie robi odprawę dla operatora (agent_hook). fallback (plan B) nie sprawdza niczego."""
    if mode == "fallback":
        return
    require_model()
    if agent_hook.enabled():
        agent_hook.require_agent_model()


def start_call(audio=None):
    files = list_audio()
    if not files:
        raise repo.RuleViolation("brak plików audio w data/audio (wygeneruj: python data/scripts/make_demo_audio.py)")
    if audio is not None and audio not in files:                # tylko nazwy z listy: bez ścieżek spoza katalogu
        raise repo.NotFound(f"plik audio {audio!r} nie istnieje w data/audio")
    mode = _mode()
    _preflight(mode)
    name = audio or random.choice(files)
    job = _new_job("call", audio=name)
    return _spawn(job, _run_call, AUDIO_DIR / name, mode)


def start_analyze(incident_id):
    """Rozmowa wpisana ręcznie w dashboardzie: po jej zakończeniu ten sam potok AI co dla nagrania."""
    inc = repo.get_incident(incident_id)                          # NotFound -> 404
    if not inc["transcript"]:
        raise repo.RuleViolation("zgłoszenie nie ma jeszcze treści rozmowy")
    mode = _mode()
    _preflight(mode)
    job = _new_job("analyze", incident_id=incident_id)
    if mode == "worker":                                          # ocenę (i odprawę agenta) zrobi ai.worker przez API
        job.update(state="done", step="czeka na ai.worker")
        return dict(job)
    return _spawn(job, _analyze, incident_id, mode)


def _model():
    global _whisper
    with _whisper_lock:
        if _whisper is None:
            from faster_whisper import WhisperModel           # ciężki import dopiero przy pierwszej rozmowie
            _whisper = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")
        return _whisper


def _run_call(job, path, mode="inline"):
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
    if mode == "worker":
        job["step"] = "czeka na ai.worker"
        return
    _analyze(job, iid, mode)


def _analyze(job, iid, mode="inline"):
    """Potok AI na całej rozmowie i zapis przez evaluate_with_rules. Aktor = źródło etykiet (widać w audycie i panelu):
    ai:basal (LLM + basal-omni), ai:llm (LLM + etykiety z LLM), keywords (plan B, tylko w trybie fallback)."""
    job["step"] = "AI: streszczenie i etykiety"
    try:
        payload, engine = _ai(iid)
    except ModelUnavailable as e:
        repo.log_tool_call("ai", "analyze_incident", {"incident_id": iid}, {"error": str(e)}, "model niedostępny")
        if mode != "fallback":
            raise
        _err(f"{e} -> plan B: słowa kluczowe (BHL_SIM_AI=fallback)")
        payload, engine = _keywords(iid), "keywords"
    job["engine"] = engine
    job["step"] = "reguły i wolontariusze"
    out = repo.evaluate_with_rules(iid, payload["summary"], payload["fields"], payload["labels"], actor=engine)
    if payload.get("short"):
        repo.update_field(iid, "short", payload["short"], "ai", out["version"], engine)
    if agent_hook.enabled():
        job["step"] = "agent: odprawa dla operatora (w tle)"
        agent_hook.brief(iid)                                     # w tle: wynik w dzienniku i w panelu zgłoszenia
    job["step"] = "gotowe, agent przygotowuje odprawę" if agent_hook.enabled() else "gotowe"


def _streets():
    data = geocode._load()
    names = {k.rsplit(" ", 1)[0] if k.rsplit(" ", 1)[-1].isdigit() else k for k in data["addresses"]}
    return sorted(names | set(data["ranges"]) | set(data["streets"]))


def _keywords(iid):
    from ai import fallback
    return fallback.evaluate(repo.get_llm_input(iid)["transcript"], _streets())


def _ai(incident_id):
    """-> (treść dla evaluate, aktor). Tylko modele; każdy brak to ModelUnavailable z komunikatem."""
    from ai import config
    from ai.backend_io import evaluate_payload
    from ai.basal import BasalOmni, OllamaLabels
    from ai.fallback import short_title
    from ai.pipeline import Pipeline
    require_model()                                             # model mógł zniknąć od startu zadania
    data = repo.get_llm_input(incident_id)
    basal_url = os.environ.get("BASAL_URL")                     # basal-serve osobno; domyślny port koliduje z API
    classifier, engine = (BasalOmni(), "ai:basal") if basal_url else (OllamaLabels(), "ai:llm")
    try:
        res = Pipeline(classifier=classifier).on_transcript(incident_id, data["transcript"], data["source"],
                                                            seq=max(data["chunks"], 1))
    except ImportError as e:                                    # np. brak pakietu ollama
        raise ModelUnavailable(f"Brak biblioteki do LLM: {e}. Uruchom: pip install -r requirements.txt") from e
    if not res.summary:
        raise ModelUnavailable(f"LLM {config.CLEANER_MODEL} nie zwrócił wyniku (flagi: {', '.join(res.flags)})")
    p = evaluate_payload(res)
    if not p["labels"]:
        who = f"basal-omni ({basal_url})" if basal_url else f"LLM {config.CLEANER_MODEL} (etykiety)"
        raise ModelUnavailable(f"{who} nie zwrócił etykiet (flagi: {', '.join(res.flags)})")
    p["short"] = short_title(data["transcript"])               # krótki tytuł listy: pierwsze treściwe zdanie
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


# Gotowe persony (odpowiedzi quizu + odpowiedź otwarta). Odpowiedzi NIE są dobierane pod zadanie.
PERSONAS = [
    (["A", "A", "D", "C", "A D", "A"], "mam kurs pierwszej pomocy i auto, mogę nosić i wozić"),
    (["C", "B", "A", "B", "B", "A"], "opiekowałam się babcią, mogę posiedzieć ze starszą osobą"),
    (["B", "A", "C", "C", "C", "A"], "chodzę po górach, mogę pomóc w poszukiwaniach"),
    (["C", "A", "B", "C", "A", "A"], "mam auto, mogę pomóc przy sprzątaniu po zalaniu"),
]
AVAILABILITY = {"A": "w dzień", "B": "wieczorem", "C": "w weekendy", "D": "o każdej porze"}
LIMITS = {"A": "brak", "B": "nie może dźwigać", "C": "inne (do wyjaśnienia)"}
QUIZ_KEYS = ["pierwsza_pomoc", "samochod", "dostepnosc", "zasieg", "zadania", "ograniczenia"]


def _labels_from(letters):
    """Umiejętności z odpowiedzi quizu, regułami (jak dashboard/src/sms/quiz.ts)."""
    labels = set()
    if letters[0] in ("A", "B"):
        labels.add("first_aid")
    if letters[1] == "A":
        labels.add("car")
    for ch in letters[4].replace(" ", ""):
        labels |= {"A": {"cleanup", "carrying"}, "B": {"care"}, "C": {"search"}, "D": {"transport"}}[ch]
    return sorted(labels)


def _answers(skills):
    """Odpowiedzi quizu opisujące GOTOWY profil (seed.py: wolontariusze z danych demo mają już umiejętności)."""
    q5 = "".join(sorted({SKILL_TO_LETTER[s] for s in skills if s in SKILL_TO_LETTER})) or "AB"
    letters = ["A" if "first_aid" in skills else "C", "A" if ("car" in skills or "transport" in skills) else "B",
               "D", "C", " ".join(q5), "A"]
    return letters, _labels_from(letters)


def _matching_incident(vid):
    """Otwarte zgłoszenie, dla którego nowy wolontariusz przechodzi normalny filtr doboru (find_volunteers: zasięg,
    umiejętności, wolny, nie był już proszony). Najpierw takie, którym brakuje ludzi, potem najbliższe."""
    best = None
    for inc in repo.list_incidents():
        if inc["status"] in repo.TERMINAL_INCIDENT or inc["volunteers_paused"] or inc["lat"] is None:
            continue
        if (inc["fields"].get("scenario") or {}).get("value") not in repo.SCENARIOS_WITH_VOLUNTEERS:
            continue
        skills = inc["evaluation"].get("skills_required", [])
        hit = next((v for v in repo.find_volunteers(inc["lat"], inc["lon"], skills, limit=1000, exclude_incident=inc["id"])
                    if v["id"] == vid), None)
        if not hit:
            continue
        busy = sum(a["status"] in ("powiadomiony", "zgoda", "w_toku", "zakonczony")
                   for a in repo.list_assignments(incident_id=inc["id"]))
        rank = (busy >= max(inc["volunteers_needed"], 1), hit["distance_km"])
        if best is None or rank < best[0]:
            best = (rank, inc)
    return best[1] if best else None


def start_volunteer(task=True):
    job = _new_job("volunteer", task=task)
    return _spawn(job, _run_volunteer, task)


def _run_volunteer(job, task):
    pause = lambda: time.sleep(SMS_PAUSE_S)                   # noqa: E731
    letters, about = random.choice(PERSONAS)
    labels = _labels_from(letters)
    district, lat, lon = random.choice(DISTRICTS)               # pozycja = środek dzielnicy z odpowiedzi otwartej
    phone = f"+48513{random.randint(0, 999999):06d}"
    while repo.get_volunteer(phone=phone):
        phone = f"+48513{random.randint(0, 999999):06d}"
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
    open_answer = f"Mieszkam {LIVES_IN[district]}, {about}."
    vin(open_answer); pause()
    repo.update_volunteer_profile(vid, "agent", name=random.choice(NAMES), labels=labels, lat=lat, lon=lon,
                                  max_distance_km={"A": 1, "B": 3, "C": 10}[letters[3]], trust_level=1, profile={
                                      "dostepnosc": AVAILABILITY[letters[2]], "ograniczenia": LIMITS[letters[5]],
                                      "rejon": district, "uwagi": f"„{open_answer}” (profil z rozmowy SMS, symulacja)",
                                      "quiz": dict(zip(QUIZ_KEYS, letters))})
    repo.activate_volunteer(vid, "agent")
    vout(DONE)
    if not task:
        job["step"] = "gotowe (sama rejestracja)"
        return
    target = _matching_incident(vid)
    if not target:
        job["step"] = (f"gotowe: brak zgłoszenia w zasięgu ({district}) z pasującymi umiejętnościami, "
                       "wolontariusz czeka na zadanie")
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
    a = repo.list_assignments(incident_id=iid, volunteer_id=vid)[0]
    if a["status"] == "zgoda":
        job["step"] = "zadanie: na miejscu"
        repo.start_assignment(a["id"], "system")
        vin("Jestem na miejscu, zaczynam.")
        pause(); pause(); pause()
    job["step"] = "zadanie: KONIEC"
    repo.handle_sms(phone, "KONIEC, wszystko ogarnięte", "wolontariusz")
    job["step"] = "gotowe"
