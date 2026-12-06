// ZASTĘPSTWO potoku AI dla rozmowy wpisywanej ręcznie (do czasu podłączenia backendu).
// Prawdziwy system: Whisper → LLM czyszczący (streszczenie) → basal-omni (etykiety z pewnością).
// Tu: słowa kluczowe w całej dotychczasowej transkrypcji. Pewność: 0.9 gdy jest trafienie,
// niższa gdy wartość jest domyślna (nic nie padło), żeby było widać "do sprawdzenia".
import type { EventKind, Labels } from "@/data/incidents"
import type { SceneStep } from "@/sim/scenes"

const norm = (s: string) =>
  s.toLocaleLowerCase("pl").replace(/ł/g, "l").normalize("NFD").replace(/\p{Diacritic}/gu, "")

const KINDS: [EventKind, RegExp][] = [
  ["pozar", /pali sie|pozar|dym|ogien|plomien|gaz/],
  ["wypadek", /wypadek|zderz|potracil|potracon|kolizj|dachowal/],
  ["medyczne", /zaslab|nieprzytom|nie oddycha|oddech|serc|zawal|udar|krwaw|krwotok|upadl|upadla|bol w klatce|cukrzy|drgawk|nie reaguje/],
  ["zaginiecie", /zagin|nie wrocil|nie wrocila|zgubil|zgubila/],
  ["skutki_zywiolu", /zalal|zalan|zalewa|powodz|woda w|drzewo|wichur|burz|dach zerwal/],
  ["pomoc_codzienna", /zakupy|leki|samotn|dostarcz|nie ma kto|opiek|prosi o pomoc/],
]
const LIFE = /nie oddycha|nieprzytom|nie reaguje|zawal|krwotok|reanim|topi|uwiezion|pali sie w mieszkaniu|nie zyje/
const LIFE_MAYBE = /slabo oddycha|ledwo oddycha|oddech slaby|bol w klatce|udar/
const URGENT = /szybko|natychmiast|pilne|dziecko|nie oddycha|nie reaguje|nieprzytom|zawal|krwotok|udar/
const UNSAFE = /pali sie|pozar|gaz|prad|agresyw|bron|noz|bije|topi|na jezdni|autostrad/
const MANY_HANDS = /wielu ludzi|duzo rak|cale osiedle|cala ulica|poszukiwan|przeszukac|las/
const VICTIMS_6 = /wielu rannych|kilkanascie|autobus|dziesiec|duzo osob/
const VICTIMS_0 = /nikomu nic|nikt nie ucierpial|nikt nie jest ranny|bez rannych/
const VICTIMS_2 = /dwie osoby|dwoje|troje|dwoch|trzech|kilka osob|kilku/

// Ulice z danych demo (geokodowanie offline: w pełnym systemie lokalny geokoder OSM).
const STREETS: [RegExp, string, number, number][] = [
  [/czerniakowsk/, "Czerniakowska", 52.2045, 21.0455],
  [/grochowsk/, "Grochowska", 52.2468, 21.0826],
  [/marszalkowsk/, "Marszałkowska", 52.2297, 21.0122],
  [/pulawsk/, "Puławska", 52.1934, 21.0237],
  [/targow/, "Targowa", 52.2530, 21.0380],
  [/kondratowicz/, "Kondratowicza", 52.279, 21.055],
  [/nadwislansk/, "Nadwiślańska", 52.226, 21.062],
  [/dziel/, "Dzielna", 52.257, 20.985],
  [/jana pawla|jp2/, "al. Jana Pawła II", 52.2405, 20.9978],
  [/wal miedzeszynsk/, "Wał Miedzeszyński", 52.2365, 21.055],
]

function label<T>(value: T, hit: boolean, low = 0.65) {
  return { value, confidence: hit ? 0.9 : low }
}

export function stepFromTranscript(transcript: string[]): SceneStep {
  const all = transcript.join(" ")
  const t = norm(all)
  const kindHit = KINDS.find(([, re]) => re.test(t))
  const kind: EventKind = kindHit?.[0] ?? "inne"
  const life = LIFE.test(t)
  const lifeMaybe = !life && LIFE_MAYBE.test(t)
  const victims: Labels["poszkodowani"]["value"] = VICTIMS_6.test(t) ? "6+" : VICTIMS_2.test(t) ? "2-5" : VICTIMS_0.test(t) ? "0" : "1"
  const unsafe = UNSAFE.test(t)
  const many = MANY_HANDS.test(t) || kind === "zaginiecie"

  const labels: Labels = {
    rodzaj_zdarzenia: label(kind, !!kindHit, 0.4),
    // niepewne "słabo oddycha" → niska pewność: reguły liczą to zachowawczo jak "tak"
    zagrozenie_zycia: lifeMaybe ? { value: false, confidence: 0.5 } : label(life, life, 0.8),
    czas_krytyczny: label(URGENT.test(t) || life, URGENT.test(t) || life, 0.75),
    poszkodowani: label(victims, victims !== "1", 0.7),
    bezpieczne_dla_wolontariusza: label(!unsafe, unsafe, 0.75),
    potrzebne_rece: label(many ? ("dużo" as const) : ("mało" as const), many, 0.7),
  }

  // Adres: "ul. Czerniakowska 180" / "na Grochowskiej 25".
  let location: SceneStep["location"]
  for (const [re, name, lat, lon] of STREETS) {
    if (!re.test(t)) continue
    const num = t.match(new RegExp(`${re.source}\\w*\\s+(\\d+[a-z]?)`))?.[1]
    location = { address: `${name.startsWith("al.") ? "" : "ul. "}${name}${num ? ` ${num}` : ""}`, lat, lon }
    break
  }

  // Krótki opis: pierwszy fragment bez powitania ("Dzień dobry, mąż upadł…" → "Mąż upadł…").
  const stripped = (transcript[0] ?? "").replace(/^(dzień dobry|dobry wieczór|halo|proszę pani|proszę pana)[,!.\s]*/i, "")
  const first = stripped.charAt(0).toLocaleUpperCase("pl") + stripped.slice(1)
  // Streszczenie: w pełnym systemie LLM czyszczący; tu fragmenty jako zdania.
  const text = transcript.map((f) => (/[.!?…]$/.test(f) ? f : f + ".")).join(" ")
  return {
    chunk: transcript[transcript.length - 1] ?? "",
    summary: text.length > 220 ? text.slice(0, 217) + "…" : text,
    short: first.length > 48 ? first.slice(0, 46).trimEnd() + "…" : first,
    labels,
    location,
  }
}
