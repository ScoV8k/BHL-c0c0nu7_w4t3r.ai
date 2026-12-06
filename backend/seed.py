"""Dane testowe (syntetyczne): Warszawa, powódź. 12 zgłoszeń (trzy sceny demo + inne), 14 jednostek,
12 wolontariuszy, przydziały w różnych stanach. Tworzone przez te same funkcje repo co API,
więc dane przechodzą wszystkie reguły.

Użycie:  python backend/seed.py [--reset] [--seed 42]
--reset usuwa data/app.db i tworzy od nowa (też po zmianie schematu)."""
import argparse, json, random, sys, pathlib
from datetime import datetime, timedelta, timezone

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from backend.app import db, repo

CENTER = (52.2297, 21.0122)  # Warszawa (centrum)
PHONE_V = "+4850000{:04d}"   # wolontariusze (fikcyjne numery)
PHONE_C = "+4860000{:04d}"   # obywatele (fikcyjne numery)

# (short, adres, rodzaj, fragmenty rozmowy, streszczenie, poszkodowani, etykiety, wynik silnika)
# etykiety: zagrożenie_życia, czas_krytyczny, poszkodowani, bezpieczne, ręce, pewność
INCIDENTS = [
    dict(short="Odcięci przez wodę, matka z dzieckiem", address="Solec 18", kind="skutki_zywiolu",
         chunks=["Woda wchodzi do mieszkania i nie możemy wyjść z klatki.", "Ulica Solec osiemnaście, parter.",
                 "Jestem z synem, ma osiem lat, woda jest już do kolan i przybywa."],
         summary="Kobieta z 8-letnim synem odcięci przez rosnącą wodę, Solec 18, parter.", victims="2-5",
         lab=(True, True, "2–5", False, "mało", 0.88),
         res=dict(priority="P1", scenario=4, units_needed=1, volunteers_needed=0, skills_required=[],
                  reasons=["zagrozenie_zycia", "czas_krytyczny", "poszkodowani_2_5"]), dispatch=True),
    dict(short="Zalana piwnica, senior", address="Wał Miedzeszyński 45", kind="skutki_zywiolu",
         chunks=["Mam zalaną piwnicę, a w niej piec i skrzynkę z prądem.", "Wał Miedzeszyński czterdzieści pięć.",
                 "Mieszkam sam, mam siedemdziesiąt dwa lata."],
         summary="Senior sam w domu, woda w piwnicy do połowy schodów, brak zagrożenia życia teraz.", victims="1",
         lab=(False, False, "1", True, "mało", 0.82),
         res=dict(priority="P3", scenario=1, units_needed=0, volunteers_needed=1, skills_required=["sprzatanie"],
                  reasons=["zagrozenie_zycia: nie", "skutki_zywiolu"]), vol="tak_koniec"),
    dict(short="Zalana piwnica, sąsiadka (duplikat)", address="Wał Miedzeszyński 47", kind="skutki_zywiolu",
         chunks=["Dzwonię w sprawie sąsiada, woda z wału zalewa podwórka.", "Wał Miedzeszyński czterdzieści siedem."],
         summary="Sąsiadka zgłasza to samo zdarzenie co Wał Miedzeszyński 45.", victims="1",
         lab=(False, False, "1", True, "mało", 0.7),
         res=dict(priority="P3", scenario=1, units_needed=0, volunteers_needed=1, skills_required=["sprzatanie"],
                  reasons=["duplikat"]), cancel="Duplikat zgłoszenia Wał Miedzeszyński 45"),
    dict(short="Brak wody pitnej, niemowlę", address="Targowa 27", kind="pomoc_codzienna",
         chunks=["Od wczoraj nie mamy wody w kranie, jest awaria po zalaniu.", "Mamy niemowlę i dwie starsze osoby.",
                 "Ulica Targowa dwadzieścia siedem."],
         summary="Rodzina bez wody pitnej, niemowlę i dwie starsze osoby, bez zagrożenia życia.", victims="2-5",
         lab=(False, False, "2–5", True, "mało", 0.9),
         res=dict(priority="P3", scenario=1, units_needed=0, volunteers_needed=1, skills_required=["transport"],
                  reasons=["pomoc_codzienna"]), vol="tak"),
    dict(short="Samochód w wodzie, adres niepewny", address="Grochowska 114", kind="wypadek",
         chunks=["Auto stoi w wodzie na ulicy, silnik zgasł.", "Na Grochowskiej, to znaczy na Puławskiej, nie, na Grochowskiej sto czternaście.",
                 "Mąż siedzi w środku, woda sięga do drzwi."],
         summary="Kierowca w samochodzie zalanym do drzwi; adres niepewny (Grochowska 114 róg Kordeckiego).", victims="1",
         lab=(True, True, "1", False, "mało", 0.55),
         res=dict(priority="P2", scenario=4, units_needed=1, volunteers_needed=0, skills_required=[],
                  reasons=["czas_krytyczny", "etykieta do sprawdzenia: zagrozenie_zycia 0.55"])),
    dict(short="Zasłabnięcie: nie reaguje (scena C)", address="Długa 12", kind="medyczne",
         chunks=["Mężczyzna zasłabł na ulicy i nie reaguje.", "Ulica Długa dwanaście."],
         summary="Mężczyzna ok. 60 lat zasłabł na ul. Długiej 12, nie reaguje.", victims="1",
         lab=(True, True, "1", True, "mało", 0.87),
         res=dict(priority="P1", scenario=2, units_needed=1, volunteers_needed=1, skills_required=["pierwsza_pomoc"],
                  gap=dict(unit="karetka", eta_min=28, window_min=10),
                  reasons=["zagrozenie_zycia", "czas_krytyczny", "ETA służb 28 min > okno 10 min"]), vol="tak"),
    dict(short="Pytanie o ewakuację, senior", address="Nowy Świat 12", kind="pomoc_codzienna",
         chunks=["Słyszałam w radiu, że mają ewakuować ludzi z naszej okolicy.", "Nowy Świat dwanaście, czwarte piętro.",
                 "Mam kłopot z chodzeniem po schodach."],
         summary="Starsza kobieta pyta o ewakuację, jest sucho, bez zagrożenia.", victims="0",
         lab=(False, False, "0", True, "mało", 0.93),
         res=dict(priority="P4", scenario=1, units_needed=0, volunteers_needed=1, skills_required=["opieka"],
                  reasons=["pomoc_codzienna"]), vol="czeka"),
    dict(short="Sklep zalewany, worki z piaskiem", address="Radzymińska 210", kind="skutki_zywiolu",
         chunks=["Prowadzę mały sklep na Radzymińskiej dwieście dziesięć.", "Woda wlewa się do garażu i na zaplecze.",
                 "Potrzebuję worków z piaskiem i kilku osób do układania."],
         summary="Zalewany sklep i garaż, brak poszkodowanych, potrzebne ręce do worków z piaskiem.", victims="0",
         lab=(False, False, "0", True, "dużo", 0.84),
         res=dict(priority="P3", scenario=3, units_needed=0, volunteers_needed=4, skills_required=["noszenie"],
                  reasons=["skutki_zywiolu", "potrzebne_rece: dużo"]), vol="wielu"),
    dict(short="Zasłabnięcie, wolne karetki (scena B)", address="Długa 12", kind="medyczne",
         chunks=["Mężczyzna zasłabł, nie reaguje."], summary="Zasłabnięcie, ETA karetki 8 min < okno 10 min.", victims="1",
         lab=(True, True, "1", True, "mało", 0.9),
         res=dict(priority="P1", scenario=4, units_needed=1, volunteers_needed=0, skills_required=["pierwsza_pomoc"],
                  gap=dict(unit="karetka", eta_min=8, window_min=10),
                  reasons=["zagrozenie_zycia", "czas_krytyczny", "ETA służb 8 min <= okno 10 min"])),
    dict(short="Zaginiony chłopiec, poszukiwania", address="Park Skaryszewski", kind="zaginiecie",
         chunks=["Zaginął mój syn, dziesięć lat, poszedł do parku Skaryszewskiego i nie wrócił."],
         summary="Zaginięcie 10-letniego chłopca w rejonie parku Skaryszewskiego.", victims="1",
         lab=(False, True, "1", True, "dużo", 0.8),
         res=dict(priority="P2", scenario=3, units_needed=1, volunteers_needed=5, skills_required=["poszukiwania"],
                  reasons=["zaginiecie", "potrzebne_rece: dużo"]), vol="wielu"),
    dict(short="Wypadek na zalanej jezdni", address="Puławska 100", kind="wypadek",
         chunks=["Zderzenie dwóch aut na zalanej Puławskiej.", "Jedna osoba ranna, krwawi z głowy."],
         summary="Zderzenie dwóch aut, jedna osoba ranna z krwawieniem.", victims="1",
         lab=(True, True, "1", False, "mało", 0.86),
         res=dict(priority="P1", scenario=4, units_needed=2, volunteers_needed=0, skills_required=[],
                  reasons=["zagrozenie_zycia", "wypadek"])),
    dict(short="(nowe, bez oceny) zgłoszenie SMS", address=None, kind=None, source="sms",
         chunks=["Pomocy, w piwnicy woda po pas, Okopowa"], summary=None, victims=None, lab=None, res=None),
]


def jitter(rng, m):
    d = m / 111_000
    return CENTER[0] + rng.uniform(-d, d), CENTER[1] + rng.uniform(-d, d) * 1.6


def run(seed=42, reset=False):
    """Wypełnia bazę danymi testowymi (używane też przez testy)."""
    rng = random.Random(seed)
    if reset:
        for suffix in ("", "-wal", "-shm"):             # tryb WAL zostawia pliki pomocnicze
            f = db.DB_PATH.with_name(db.DB_PATH.name + suffix)
            if f.exists():
                f.unlink()
    db.init()
    now = datetime.now(timezone.utc)
    with db.conn() as c:
        # jednostki: 5 karetek, 5 straży, 4 policji; jedna karetka niedostępna
        n = 0
        for typ, count in (("karetka", 5), ("straz", 5), ("policja", 4)):
            for i in range(1, count + 1):
                lat, lon = jitter(rng, 4000)
                st = "niedostepna" if (typ, i) == ("karetka", 5) else "wolna"
                c.execute("INSERT INTO units(callsign,type,status,lat,lon) VALUES(?,?,?,?,?)",
                          (f"{typ[:3].upper()}-{i}", typ, st, lat, lon)); n += 1
        # wolontariusze: 12, aktywni, ze zgodą
        skill_sets = [["pierwsza_pomoc", "samochod"], ["sprzatanie", "noszenie"], ["poszukiwania"], ["opieka", "transport"],
                      ["sprzatanie", "noszenie", "samochod"], ["pierwsza_pomoc"], ["poszukiwania", "samochod"],
                      ["noszenie"], ["transport", "samochod"], ["sprzatanie"], ["opieka"], ["pierwsza_pomoc", "noszenie"]]
        for i, sk in enumerate(skill_sets):
            vid = repo.register_volunteer(PHONE_V.format(i + 1), actor="seed", c=c)
            lat, lon = jitter(rng, 2500)
            repo.update_volunteer_profile(vid, "seed", c=c, name=f"Wolontariusz {i + 1}", labels=sk, lat=lat, lon=lon,
                                          max_distance_km=8, trust_level=1 + i % 3,
                                          profile={"dostepnosc": "caly dzien", "uwagi": "dane testowe"})
            repo.record_consent(vid, "seed", c=c)
            repo.activate_volunteer(vid, "seed", c=c)
        # zgłoszenia
        ids = []
        for k, t in enumerate(INCIDENTS):
            lat, lon = jitter(rng, 3000)
            created = (now - timedelta(minutes=60 - 4 * k)).strftime("%Y-%m-%d %H:%M:%S")
            iid = repo.create_incident(t.get("source", "call"), PHONE_C.format(k + 1), created_at=created, actor="seed", c=c,
                                       short=t["short"], address=t["address"], lat=lat, lon=lon)
            for chunk in t["chunks"]:
                repo.add_chunk(iid, chunk, actor="seed", c=c)
            ids.append(iid)
            if t["res"] is None:
                continue
            z, ck, pos, bez, rece, conf = t["lab"]
            labels = {"rodzaj_zdarzenia": dict(value=t["kind"], confidence=conf),
                      "zagrozenie_zycia": dict(value=z, confidence=conf), "czas_krytyczny": dict(value=ck, confidence=conf),
                      "poszkodowani": dict(value=pos, confidence=conf),
                      "bezpieczne_dla_wolontariusza": dict(value=bez, confidence=conf),
                      "potrzebne_rece": dict(value=rece, confidence=conf)}
            repo.evaluate_incident(iid, t["summary"], {"victims": t["victims"]}, labels, t["res"], actor="seed", c=c)
            if t.get("cancel"):
                repo.cancel_incident(iid, t["cancel"], "seed", c=c)
        # jednostki i wolontariusze w różnych stanach
        for iid, t in zip(ids, INCIDENTS):
            if t.get("dispatch"):
                free = repo.list_units(type="karetka", status="wolna", c=c)[0]["id"]
                repo.dispatch_units(iid, [free], "seed", "seed", c=c)
            mode = t.get("vol")
            if not mode:
                continue
            repo.fill_incident(iid, "seed", c=c)
            asg = repo.list_assignments(incident_id=iid, c=c)
            phones = {v["id"]: v["phone"] for v in repo.list_volunteers(c=c)}
            if mode in ("tak", "tak_koniec", "wielu"):
                for a in asg[:3]:
                    repo.handle_sms(phones[a["volunteer_id"]], "TAK", "wolontariusz", c=c)
            if mode == "wielu" and len(asg) > 3:
                repo.handle_sms(phones[asg[3]["volunteer_id"]], "NIE", "wolontariusz", c=c)
            if mode == "tak_koniec" and asg:
                aid = asg[0]["id"]
                repo.start_assignment(aid, "seed", c=c)
                repo.handle_sms(phones[asg[0]["volunteer_id"]], "KONIEC", "wolontariusz", c=c)
    print(f"Seed OK: {len(INCIDENTS)} zgłoszeń, {n} jednostek, 12 wolontariuszy ->", db.DB_PATH)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    run(a.seed, a.reset)


if __name__ == "__main__":
    main()
