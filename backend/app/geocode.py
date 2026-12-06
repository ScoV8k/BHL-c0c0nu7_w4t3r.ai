"""Geokoder offline na słowniku adresów demo (backend/config/geocode.yaml): adres -> pozycja.
Bez sieci i bez modelu. Zwraca None, gdy adres nie jest w słowniku (wtedy nie ma ETA ani doboru wolontariuszy
i system mówi to wprost w uzasadnieniu). Współrzędne są przybliżone: to symulacja na dane syntetyczne."""
import functools, pathlib, re, unicodedata
import yaml

CONFIG = pathlib.Path(__file__).resolve().parents[1] / "config" / "geocode.yaml"
_PREFIX = re.compile(r"^(ul\.?|ulica|al\.?|aleje|aleja|pl\.?|plac|os\.?|osiedle)\s+", re.I)


def normalize(text):
    """małe litery, bez polskich znaków, bez 'ul.', bez części po przecinku, pojedyncze spacje."""
    t = (text or "").split(",")[0].strip().lower().replace("ł", "l")
    t = "".join(ch for ch in unicodedata.normalize("NFKD", t) if not unicodedata.combining(ch))
    t = _PREFIX.sub("", t)
    return re.sub(r"\s+", " ", t).strip()


@functools.lru_cache(maxsize=None)
def _load():
    with open(CONFIG, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    out = {sec: {normalize(k): tuple(v) for k, v in (raw.get(sec) or {}).items()} for sec in ("addresses", "streets", "places")}
    out["ranges"] = {normalize(k): tuple(tuple(p) for p in v) for k, v in (raw.get("ranges") or {}).items()}
    return out


APPROXIMATE = ("interpolated", "street", "place")          # precyzje, przy których pozycja jest tylko orientacyjna


def geocode(address):
    """-> {"lat", "lon", "precision": "address" | "interpolated" | "street" | "place", "matched": klucz} albo None.
    interpolated = numer domu między dwoma znanymi numerami tej samej ulicy (sekcja `ranges`)."""
    if not (address or "").strip():
        return None
    data, key = _load(), normalize(address)
    m = re.match(r"^(.*?)\s+(\d+)\s*[a-z]?(?:[/-]\d+)?(?:\s.*)?$", key)        # "dluga 12a", "grochowska 114/116"
    street, number = (m.group(1), m.group(2)) if m else (key, None)
    for precision, section, k in (("address", "addresses", f"{street} {number}" if number else key),
                                  ("interpolated", "ranges", street),
                                  ("street", "streets", street), ("place", "places", key)):
        if precision == "interpolated":
            if number and k in data["ranges"]:
                (n1, la1, lo1), (n2, la2, lo2) = data["ranges"][k]
                if min(n1, n2) <= int(number) <= max(n1, n2):
                    t = (int(number) - n1) / (n2 - n1)
                    return {"lat": round(la1 + t * (la2 - la1), 5), "lon": round(lo1 + t * (lo2 - lo1), 5),
                            "precision": precision, "matched": f"{k} {number}"}
            continue
        if k in data[section]:
            lat, lon = data[section][k]
            return {"lat": lat, "lon": lon, "precision": precision, "matched": k}
    return None
