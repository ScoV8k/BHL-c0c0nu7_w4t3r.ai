"""Geokoder offline na słowniku adresów demo (backend/config/geocode.yaml): adres -> pozycja.
Bez sieci i bez modelu. Zwraca None, gdy adres nie jest w słowniku (wtedy nie ma ETA ani doboru wolontariuszy
i system mówi to wprost w uzasadnieniu). Współrzędne są przybliżone: to symulacja na dane syntetyczne."""
import functools, pathlib, re, unicodedata
import yaml

CONFIG = pathlib.Path(__file__).resolve().parents[1] / "config" / "geocode.yaml"
_PREFIX = re.compile(r"^(ul\.?|ulica|al\.?|aleja|pl\.?|plac|os\.?|osiedle)\s+", re.I)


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
    return {sec: {normalize(k): tuple(v) for k, v in (raw.get(sec) or {}).items()} for sec in ("addresses", "streets", "places")}


def geocode(address):
    """-> {"lat", "lon", "precision": "address" | "street" | "place", "matched": klucz} albo None."""
    if not (address or "").strip():
        return None
    data, key = _load(), normalize(address)
    m = re.match(r"^(.*?)\s+(\d+)\s*[a-z]?(?:[/-]\d+)?(?:\s.*)?$", key)        # "dluga 12a", "grochowska 114/116"
    street, number = (m.group(1), m.group(2)) if m else (key, None)
    for precision, section, k in (("address", "addresses", f"{street} {number}" if number else key),
                                  ("street", "streets", street), ("place", "places", key)):
        if k in data[section]:
            lat, lon = data[section][k]
            return {"lat": lat, "lon": lon, "precision": precision, "matched": k}
    return None
