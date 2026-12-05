// Przykładowe (syntetyczne) dane do UI. Docelowo przyjdą z backendu (GET /incidents).

export type Priority = "P1" | "P2" | "P3" | "P4"
export type HandlingOption = 1 | 2 | 3
export type IncidentStatus =
  | "pending"
  | "approved"
  | "dispatched"
  | "progress"
  | "manual"
  | "closed"

export type Incident = {
  id: number
  time: string
  priority: Priority
  option: HandlingOption
  status: IncidentStatus
  lat: number
  lon: number
  address: string
  short: string
  summary: string // tekst z małego LLM po transkrypcji
  why: string // uzasadnienie priorytetu
  // Prawdopodobieństwa 0–1 z basal-omni dla pytań tak/nie (dysk.md, pytania 1, 2, 3, 6)
  criteria: {
    lifeThreat: number
    unconscious: number
    trapped: number
    vulnerable: number
  }
  facts: {
    hazard: string
    people: string
    need: string
    worsening: string
  }
}

export const PRIORITY_STYLE: Record<
  Priority,
  { color: string; text: string; className: string; label: string }
> = {
  P1: { color: "#C62828", text: "#C62828", className: "bg-[#C62828] text-white", label: "Zagrożenie życia teraz" },
  P2: { color: "#C2410C", text: "#C2410C", className: "bg-[#C2410C] text-white", label: "Zagrożenie w ciągu godzin" },
  P3: { color: "#FACC15", text: "#854D0E", className: "bg-[#FACC15] text-neutral-900", label: "Zagrożenie mienia" },
  P4: { color: "#2E7D32", text: "#2E7D32", className: "bg-[#2E7D32] text-white", label: "Informacja / wsparcie" },
}

export const OPTION_LABEL: Record<HandlingOption, string> = {
  1: "Służby",
  2: "Służby + wolontariusze",
  3: "Wolontariusze",
}

// Robocze nazwy statusów: zespół musi ujednolicić schema.sql i dysk.md.
export const STATUS_LABEL: Record<IncidentStatus, string> = {
  pending: "Do zatwierdzenia",
  approved: "Zatwierdzone",
  dispatched: "Przydzielone",
  progress: "W realizacji",
  manual: "Obsługa ręczna",
  closed: "Zakończone",
}

export type StatusFilter = "all" | "pending" | "active" | "closed"

export function statusGroup(status: IncidentStatus): Exclude<StatusFilter, "all"> {
  if (status === "pending") return "pending"
  if (status === "closed") return "closed"
  return "active"
}

export const CRITERIA_LABEL: Record<keyof Incident["criteria"], string> = {
  lifeThreat: "Bezpośrednie zagrożenie życia",
  unconscious: "Nieprzytomny, nie oddycha, krwawi",
  trapped: "Uwięziony lub odcięty",
  vulnerable: "Osoby szczególnie narażone",
}

export const INCIDENTS: Incident[] = [
  {
    id: 31, time: "14:52", priority: "P1", option: 1, status: "pending",
    lat: 52.2365, lon: 21.055, address: "ul. Wał Miedzeszyński, Praga-Południe",
    short: "Starsza kobieta uwięziona na piętrze, woda na schodach",
    summary: "Kobieta ok. 80 lat sama na pierwszym piętrze. Woda wchodzi na klatkę schodową i szybko rośnie. Nie może zejść, porusza się o kulach.",
    why: "Osoba uwięziona i szczególnie narażona, sytuacja się pogarsza: zagrożenie życia teraz.",
    criteria: { lifeThreat: 0.91, unconscious: 0.12, trapped: 0.88, vulnerable: 0.95 },
    facts: { hazard: "woda", people: "1", need: "ewakuacja", worsening: "tak" },
  },
  {
    id: 30, time: "14:49", priority: "P2", option: 2, status: "pending",
    lat: 52.226, lon: 21.062, address: "ul. Nadwiślańska, Saska Kępa",
    short: "Rodzina z dziećmi odcięta, brak prądu",
    summary: "Rodzina z dwójką dzieci w domu jednorodzinnym. Brak prądu, woda w piwnicy podnosi się. Na razie bezpieczni na parterze.",
    why: "Osoby narażone (dzieci), zagrożenie w ciągu godzin, brak bezpośredniego zagrożenia życia.",
    criteria: { lifeThreat: 0.34, unconscious: 0.05, trapped: 0.62, vulnerable: 0.81 },
    facts: { hazard: "woda", people: "2–4", need: "ewakuacja", worsening: "tak" },
  },
  {
    id: 29, time: "14:47", priority: "P3", option: 3, status: "pending",
    lat: 52.205, lon: 21.048, address: "ul. Czerniakowska, Mokotów",
    short: "Zalewana piwnica, prośba o worki z piaskiem",
    summary: "Woda zaczyna wlewać się do piwnicy budynku. Mieszkańcy proszą o worki z piaskiem do zabezpieczenia bramy.",
    why: "Zagrożenie mienia, brak osób w niebezpieczeństwie.",
    criteria: { lifeThreat: 0.04, unconscious: 0.02, trapped: 0.06, vulnerable: 0.15 },
    facts: { hazard: "mienie", people: "0", need: "zabezp. mienia", worsening: "tak" },
  },
  {
    id: 28, time: "14:45", priority: "P4", option: 3, status: "pending",
    lat: 52.288, lon: 20.94, address: "Bielany",
    short: "Pytanie o najbliższy punkt ewakuacyjny",
    summary: "Zgłaszający pyta, gdzie jest najbliższy punkt ewakuacyjny dla rodziców. Obecnie są bezpieczni.",
    why: "Prośba o informację, brak zagrożenia.",
    criteria: { lifeThreat: 0.02, unconscious: 0.01, trapped: 0.03, vulnerable: 0.4 },
    facts: { hazard: "informacja", people: "nieznana", need: "informacja", worsening: "nie" },
  },
  {
    id: 27, time: "14:41", priority: "P1", option: 1, status: "dispatched",
    lat: 52.243, lon: 21.023, address: "Bulwar nad Wisłą, Śródmieście",
    short: "Mężczyzna w nurcie rzeki przy bulwarze",
    summary: "Świadek widzi mężczyznę w nurcie, trzyma się gałęzi przy bulwarze.",
    why: "Bezpośrednie zagrożenie życia teraz, osoba w wodzie.",
    criteria: { lifeThreat: 0.97, unconscious: 0.3, trapped: 0.9, vulnerable: 0.2 },
    facts: { hazard: "woda", people: "1", need: "ratunek", worsening: "tak" },
  },
  {
    id: 26, time: "14:38", priority: "P3", option: 3, status: "progress",
    lat: 52.279, lon: 21.055, address: "Targówek",
    short: "Senior potrzebuje dostarczenia leków",
    summary: "Senior odcięty od apteki przez zalaną drogę, kończą mu się leki na serce.",
    why: "Osoba narażona, brak bezpośredniego zagrożenia; zaopatrzenie przez wolontariuszy.",
    criteria: { lifeThreat: 0.1, unconscious: 0.03, trapped: 0.45, vulnerable: 0.88 },
    facts: { hazard: "brak zaopatrzenia", people: "1", need: "zaopatrzenie", worsening: "nie" },
  },
  {
    id: 25, time: "14:31", priority: "P3", option: 3, status: "closed",
    lat: 52.257, lon: 20.985, address: "ul. Dzielna, Muranów",
    short: "Zalana klatka schodowa, prośba o pompę",
    summary: "Woda na parterze klatki schodowej po awarii studzienki. Mieszkańcy prosili o pompę. Wolontariusze potwierdzili zakończenie.",
    why: "Zagrożenie mienia, brak osób w niebezpieczeństwie.",
    criteria: { lifeThreat: 0.03, unconscious: 0.01, trapped: 0.05, vulnerable: 0.1 },
    facts: { hazard: "woda", people: "0", need: "zabezp. mienia", worsening: "nie" },
  },
]
