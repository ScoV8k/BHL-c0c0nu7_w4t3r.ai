"""Dane testowe (syntetyczne): scenariusz powodzi, ~30 zgłoszeń, 12 wolontariuszy.
Użycie:  python backend/seed.py [--reset] [--seed 42]
--reset usuwa data/app.db i tworzy od nowa. Zapis bezpośrednio do SQLite jest OK
tylko tutaj (narzędzie deweloperskie); aplikacja zapisuje przez API."""
import argparse, json, random, sys, pathlib
from datetime import datetime, timedelta, timezone

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from backend.app import db

CENTER = (52.2297, 21.0122)  # Warszawa (centrum)
STREETS = ["Wał Miedzeszyński", "Wybrzeże Kościuszkowskie", "Targowa", "Marszałkowska", "Okopowa",
           "Grochowska", "Puławska", "Solec", "Nowy Świat", "Radzymińska"]
HAZARDS = ["water"] * 6 + ["medical", "supplies", "property", "electric", "info"]
TEXTS = {
    "water": ["Woda wchodzi do piwnicy, rośnie z minuty na minutę.",
              "Woda zalała parter, na piętrze starsza pani nie może wyjść.",
              "Ulica zalana, auto utknęło, kierowca na dachu."],
    "medical": ["Mężczyzna po zalaniu skarży się na ból w klatce piersiowej."],
    "supplies": ["Od dwóch dni bez wody pitnej, mamy małe dziecko."],
    "property": ["Zalewa garaż, potrzebujemy worków z piaskiem."],
    "electric": ["Iskrzy skrzynka w zalanej piwnicy."],
    "info": ["Czy ewakuacja obejmuje naszą ulicę?"],
}
SKILLS = ["first_aid", "boat", "car", "sandbags", "medical", "translator"]


def jitter(m, rng):  # ~m metrów od środka
    d = m / 111_000
    return CENTER[0] + rng.uniform(-d, d), CENTER[1] + rng.uniform(-d, d) * 1.6


def run(seed=42, reset=False):
    """Wypełnia bazę danymi testowymi (używane też przez testy)."""
    rng = random.Random(seed)
    if reset and db.DB_PATH.exists():
        db.DB_PATH.unlink()
        db.init()
    now = datetime.now(timezone.utc)
    iso = lambda t: t.strftime("%Y-%m-%d %H:%M:%S")

    with db.conn() as c:
        # jednostki
        for kind, n in [("ambulance", 4), ("fire", 5), ("rescue_water", 2), ("police", 3)]:
            for i in range(1, n + 1):
                lat, lon = jitter(4000, rng)
                c.execute("INSERT OR IGNORE INTO units(callsign,type,lat,lon) VALUES(?,?,?,?)",
                          (f"{kind[:3].upper()}-{i}", kind, lat, lon))
        # wolontariusze (12)
        for i in range(12):
            lat, lon = jitter(3000, rng)
            sk = rng.sample(SKILLS, rng.randint(1, 3))
            c.execute("""INSERT OR IGNORE INTO volunteers(phone,name,profile,skills,has_car,lat,lon,consent,status)
                         VALUES(?,?,?,?,?,?,?,1,'active')""",
                      (f"+48500000{i:03d}", f"Wolontariusz {i+1}", f"Umiem: {', '.join(sk)}.",
                       json.dumps(sk), int("car" in sk), lat, lon))
        # zgłoszenia: 8 prawdziwych zdarzeń, razem ~30 zgłoszeń (duplikaty w 300 m / 60 min)
        n_reports = 0
        for k in range(8):
            hazard = HAZARDS[k]
            lat, lon = jitter(3500, rng)
            street = f"{rng.choice(STREETS)} {rng.randint(1, 80)}"
            t0 = now - timedelta(minutes=rng.randint(20, 40))
            prio = {"water": rng.choice([1, 2, 2, 3]), "medical": 1, "electric": 2,
                    "supplies": 3, "property": 3, "info": 4}[hazard]
            opt = {1: 1, 2: 2, 3: 3, 4: 3}[prio]
            cur = c.execute("""INSERT INTO incidents(title,summary,address,lat,lon,hazard,priority,priority_reason,
                               confidence,handling_option,volunteers_needed,status,created_at)
                               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                            (f"{hazard} @ {street}", rng.choice(TEXTS[hazard]), street, lat, lon, hazard, prio,
                             "Dane testowe", round(rng.uniform(.6, .95), 2), opt,
                             0 if opt == 1 else rng.randint(1, 3), "new", iso(t0)))
            inc = cur.lastrowid
            for j in range(rng.choice([2, 3, 4, 5])):
                if n_reports >= 30:
                    break
                la, lo = lat + rng.uniform(-.0015, .0015), lon + rng.uniform(-.002, .002)
                if j == 3:  # sprzeczna lokalizacja
                    la, lo = jitter(3500, rng)
                src = rng.choice(["call", "call", "sms"])
                call_id = None
                if src == "call":
                    call_id = c.execute("INSERT INTO calls(started_at,caller_phone) VALUES(?,?)",
                                        (iso(t0 + timedelta(minutes=j * 4)), f"+4860000{n_reports:04d}")).lastrowid
                    c.execute("INSERT INTO transcript_chunks(call_id,seq,text) VALUES(?,?,?)",
                              (call_id, 1, rng.choice(TEXTS[hazard])))
                rid = c.execute("""INSERT INTO reports(source,call_id,reporter_phone,raw_text,summary,address,lat,lon,
                                   geo_confidence,hazard,incident_id,merge_confidence,merged_by,created_at)
                                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                                (src, call_id, f"+4860000{n_reports:04d}", rng.choice(TEXTS[hazard]),
                                 rng.choice(TEXTS[hazard]), street, la, lo, .4 if j == 3 else round(rng.uniform(.7, 1), 2),
                                 hazard, inc, round(rng.uniform(.5, .98), 2), "system",
                                 iso(t0 + timedelta(minutes=j * 4)))).lastrowid
                c.execute("""INSERT INTO classifications(report_id,model,q1_life_threat_now,q4_hazard,q5_victims,
                             q8_harm_when,q9_need) VALUES(?,?,?,?,?,?,?)""",
                          (rid, "seed", 0.9 if prio == 1 else 0.1, hazard, rng.choice(["1", "2-4", "unknown"]),
                           "now" if prio == 1 else "hours", "rescue" if prio <= 2 else "supplies"))
                n_reports += 1
            # przydziały dla incydentów z wolontariuszami, w różnych stanach
            if opt != 1:
                vols = c.execute("SELECT id FROM volunteers ORDER BY RANDOM() LIMIT ?",
                                 (max(1, int(c.execute('SELECT volunteers_needed FROM incidents WHERE id=?', (inc,)).fetchone()[0] * 1.5)),)).fetchall()
                states = ["sent", "confirmed", "in_progress", "done", "unconfirmed", "escalated", "replaced"]
                for v in vols:
                    c.execute("INSERT OR IGNORE INTO assignments(incident_id,volunteer_id,state,expires_at) VALUES(?,?,?,?)",
                              (inc, v[0], rng.choice(states), iso(now + timedelta(minutes=10))))
        c.execute("""INSERT INTO approvals(action,incident_id,reason,requested_by)
                     SELECT 'send_volunteers', id, 'Dane testowe', 'agent' FROM incidents WHERE handling_option=2 LIMIT 1""")
        c.execute("INSERT INTO procedures(hazard,audience,title,body,source,approved) VALUES"
                  "('water','volunteer','Zalana piwnica','Nie wchodź do wody powyżej kolan. Odłącz prąd tylko jeśli skrzynka jest sucha.','seed',1)")
    print(f"Seed OK: {n_reports} zgłoszeń, 8 incydentów, 12 wolontariuszy ->", db.DB_PATH)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    run(a.seed, a.reset)


if __name__ == "__main__":
    main()
