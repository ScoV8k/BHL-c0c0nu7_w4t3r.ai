// Skrypty rozmów demo (sceny z dokumentacji). Każdy krok ma kształt jak w kontraktach API:
// fragment transkrypcji (POST /ingest/transcript), a po nim wynik potoku AI (etykiety, streszczenie).
// Teksty i etykiety napisane ręcznie: to symulacja Whispera i basal-omni, nie ich prawdziwy wynik.
import type { Labels } from "@/data/incidents"

export type SceneStep = {
  chunk: string
  // Wynik potoku AI po tym fragmencie (A → C).
  summary: string
  short?: string
  labels: Labels
  location?: { address: string; lat: number; lon: number } // geokodowanie, gdy padnie adres
}

export type Scene = {
  id: "powodz" | "zaslabniecie"
  label: string
  hint: string
  steps: SceneStep[]
}

const L = (
  kind: Labels["event_type"]["value"], kc: number,
  zagrozenie: boolean, zc: number,
  czas: boolean, cc: number,
  poszk: Labels["injured_people"]["value"], pc: number,
  bezp: boolean, bc: number,
  rece: Labels["hands_demand"]["value"], rc: number,
): Labels => ({
  event_type: { value: kind, confidence: kc },
  life_danger: { value: zagrozenie, confidence: zc },
  critical_time: { value: czas, confidence: cc },
  injured_people: { value: poszk, confidence: pc },
  safe_for_volunteers: { value: bezp, confidence: bc },
  hands_demand: { value: rece, confidence: rc },
})

export const SCENES: Scene[] = [
  {
    id: "powodz",
    label: "Zalana piwnica",
    hint: "Scena A: brak zagrożenia życia, trafia do wolontariuszy",
    steps: [
      {
        chunk: "Dzień dobry, dzwonię, bo po wczorajszej ulewie zalało mi piwnicę.",
        summary: "Zalana piwnica po ulewie.",
        short: "Zalana piwnica po ulewie",
        labels: L("aftermath_of_natural_disaster", 0.64, false, 0.66, false, 0.62, "1", 0.5, true, 0.55, "low", 0.52),
      },
      {
        chunk: "Nikomu nic się nie stało. Woda jest do kostek, prąd w piwnicy wyłączyłam.",
        summary: "Zalana piwnica po ulewie, woda do kostek, prąd odłączony. Nikt nie jest ranny.",
        labels: L("aftermath_of_natural_disaster", 0.82, false, 0.92, false, 0.9, "1", 0.7, true, 0.86, "low", 0.6),
      },
      {
        chunk: "Mieszkam sama, mam siedemdziesiąt osiem lat i nie dam rady wynieść rzeczy.",
        summary: "Starsza kobieta (78 l.) mieszka sama, piwnica zalana do kostek, prąd odłączony. Potrzebuje pomocy przy wynoszeniu rzeczy.",
        short: "Zalana piwnica, seniorka prosi o pomoc",
        labels: L("aftermath_of_natural_disaster", 0.9, false, 0.95, false, 0.93, "1", 0.9, true, 0.9, "low", 0.84),
      },
      {
        chunk: "Adres to Czerniakowska 180, Mokotów, wejście od podwórza.",
        summary: "Starsza kobieta (78 l.) mieszka sama, piwnica zalana do kostek, prąd odłączony. Potrzebuje pomocy przy wynoszeniu rzeczy. Wejście od podwórza.",
        labels: L("aftermath_of_natural_disaster", 0.92, false, 0.95, false, 0.94, "1", 0.92, true, 0.93, "low", 0.86),
        location: { address: "ul. Czerniakowska 180, Mokotów", lat: 52.2045, lon: 21.0455 },
      },
    ],
  },
  {
    id: "zaslabniecie",
    label: "Zasłabnięcie",
    hint: "Sceny B i C: wynik zależy od obciążenia floty",
    steps: [
      {
        chunk: "Halo, proszę szybko, mój mąż upadł w przedpokoju!",
        summary: "Mężczyzna upadł w mieszkaniu.",
        short: "Mężczyzna upadł w mieszkaniu",
        labels: L("medical", 0.72, false, 0.68, true, 0.62, "1", 0.8, true, 0.7, "low", 0.6),
      },
      {
        chunk: "Nie odpowiada mi, ale chyba oddycha, bardzo słabo.",
        summary: "Mężczyzna upadł w mieszkaniu, nie reaguje na głos, oddech słaby.",
        short: "Mężczyzna zasłabł, nie reaguje",
        labels: L("medical", 0.86, true, 0.88, true, 0.85, "1", 0.92, true, 0.86, "low", 0.8),
      },
      {
        chunk: "Ma sześćdziesiąt trzy lata, bierze leki na serce.",
        summary: "Mężczyzna (63 l., choroba serca) upadł w mieszkaniu, nie reaguje na głos, oddech słaby.",
        labels: L("medical", 0.93, true, 0.92, true, 0.9, "1", 0.95, true, 0.9, "low", 0.86),
      },
      {
        chunk: "Grochowska 250, mieszkanie 12, trzecie piętro, domofon działa.",
        summary: "Mężczyzna (63 l., choroba serca) upadł w mieszkaniu, nie reaguje na głos, oddech słaby. Żona na miejscu, domofon działa.",
        labels: L("medical", 0.94, true, 0.93, true, 0.91, "1", 0.96, true, 0.92, "low", 0.88),
        location: { address: "ul. Grochowska 250, Praga-Południe", lat: 52.2468, lon: 21.0826 },
      },
    ],
  },
]
