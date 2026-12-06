// Przykładowe (syntetyczne) dane do UI, w kształcie zgodnym z dokumentacją architektury
// (docs: "Architektura systemu: lokalny AI do koordynacji zgłoszeń kryzysowych").
// Docelowo przyjdą z backendu: GET /incidents, GET /resources, zdarzenia przez WebSocket /ws.

export type Priority = "P1" | "P2" | "P3" | "P4"
export type Scenario = 1 | 2 | 3 | 4
export type IncidentStatus =
  | "nowe"
  | "ocenione"
  | "przydzielone"
  | "w_toku"
  | "zakonczone"
  | "anulowane"

export type EventKind =
  | "medical"
  | "accident"
  | "fire"
  | "missing_person"
  | "aftermath_of_natural_disaster"
  | "daily_help"
  | "other"

// Każde pole edytowalne: wartość + kto ją ustawił. AI nie nadpisuje pól ze źródłem "operator".
export type FieldSource = "ai" | "operator"
export type Field<T> = { value: T; source: FieldSource; at: string; author: string }

// operator: wartość poprawiona przez operatora (pewność 1, reguły liczą się od nowa).
type Label<T> = { value: T; confidence: number; operator?: boolean; at?: string }
export type Labels = {
  event_type: Label<EventKind>
  life_danger: Label<boolean>
  critical_time: Label<boolean>
  injured_people: Label<"0" | "1" | "2-5" | "6+"> // jak victims w bazie; "0" = brak poszkodowanych
  safe_for_volunteers: Label<boolean>
  hands_demand: Label<"low" | "high">
}

// Luka w pomocy = ETA służb − okno krytyczne (gdy okno istnieje).
export type HelpGap = { unit: string; etaMin: number; windowMin: number | null }

export type AssignmentStatus =
  | "proponowany"
  | "powiadomiony"
  | "zgoda"
  | "odmowa"
  | "brak_odpowiedzi"
  | "w_toku"
  | "zakonczony"
  | "przerwany"

export type Assignment = {
  volunteer: string
  skills: string[]
  distanceKm: number
  status: AssignmentStatus
  notifiedAt?: number // kiedy wysłano SMS z propozycją (limit czasu na odpowiedź)
  assignmentId?: number // id w bazie (dane z API)
  volunteerId?: number
}

export type Incident = {
  id: number
  time: string
  lat: number
  lon: number
  address: string
  short: string
  summary: string // streszczenie z LLM czyszczącego
  transcript: string[] // fragmenty z Whispera
  status: IncidentStatus
  priority: Field<Priority>
  kind: Field<EventKind>
  scenario: Field<Scenario>
  labels: Labels
  reasons: string[] // z silnika reguł
  gap: HelpGap | null
  skillsRequired: string[]
  volunteers: Assignment[]
  volunteersPaused: boolean
  unitsApproved: boolean
  cancelReason?: string
  // Rozmowa na żywo (symulator lub /ws): fragmenty dochodzą, pola zmieniają się w trakcie.
  callActive?: boolean
  manual?: boolean // rozmowa wpisywana ręcznie w symulatorze (operator pisze, co mówi dzwoniący)
  transcriptAt?: string[] // godzina każdego fragmentu (transcript_chunks.czas)
  located?: boolean // false = adres jeszcze nieustalony (bez pinezki na mapie)
  problem?: string // SMS PROBLEM od wolontariusza: zgłoszenie wraca do kolejki operatora
  noCandidates?: boolean // nikt wolny w zasięgu: decyzja operatora
  version?: number // wersja z bazy: PATCH z nieaktualną wersją backend odrzuca (409)
  hasSummary?: boolean // streszczenie od LLM już jest (może przyjść przed kategoriami, np. gdy basal nie odpowiada)
  awaitingAi?: boolean // zgłoszenie bez wyniku potoku AI (brak etykiet): priorytet i scenariusz to jeszcze nie ocena
  extraLabels?: ExtraLabel[] // osie spoza 6 podstawowych (backend/config/labels.yaml), tylko do odczytu
}

export type ExtraLabel = { key: string; value: string | boolean; confidence: number; operator?: boolean }

export type UnitType = "karetka" | "straz" | "policja"
export type UnitStatus = "wolna" | "wyslana" | "na_miejscu" | "powrot" | "niedostepna"
export type Unit = {
  id: string
  type: UnitType
  status: UnitStatus
  lat: number
  lon: number
  incidentId?: number
  dbId?: number // id w bazie (id to znak wywoławczy, np. KAR-1)
}

// ---------- Etykiety do wyświetlania ----------

// className: zwykły element (np. znacznik). activeClassName: wybrany przycisk w ToggleGroup,
// z prefiksem data-[state=on], bo inaczej wygrywa wbudowane szare tło włączonego przycisku shadcn.
export const PRIORITY_STYLE: Record<
  Priority,
  { color: string; text: string; className: string; activeClassName: string; label: string }
> = {
  P1: {
    color: "#C62828", text: "#C62828", label: "Zagrożenie życia",
    className: "bg-[#C62828] text-white",
    activeClassName: "data-[state=on]:bg-[#C62828] data-[state=on]:text-white data-[state=on]:hover:bg-[#C62828]/90",
  },
  P2: {
    color: "#C2410C", text: "#C2410C", label: "Pilne",
    className: "bg-[#C2410C] text-white",
    activeClassName: "data-[state=on]:bg-[#C2410C] data-[state=on]:text-white data-[state=on]:hover:bg-[#C2410C]/90",
  },
  P3: {
    color: "#FACC15", text: "#854D0E", label: "Normalne",
    className: "bg-[#FACC15] text-neutral-900",
    activeClassName: "data-[state=on]:bg-[#FACC15] data-[state=on]:text-neutral-900 data-[state=on]:hover:bg-[#FACC15]/90",
  },
  P4: {
    color: "#2E7D32", text: "#2E7D32", label: "Niskie",
    className: "bg-[#2E7D32] text-white",
    activeClassName: "data-[state=on]:bg-[#2E7D32] data-[state=on]:text-white data-[state=on]:hover:bg-[#2E7D32]/90",
  },
}

export const SCENARIO_LABEL: Record<Scenario, string> = {
  1: "Tylko wolontariusze",
  2: "Most do przyjazdu służb",
  3: "Wielu wolontariuszy",
  4: "Tylko służby",
}
// Krótka wersja do wąskiej kolumny tabeli (pełna nazwa w liście rozwijanej i w szczegółach).
export const SCENARIO_SHORT: Record<Scenario, string> = {
  1: "Wolontariusze",
  2: "Most do służb",
  3: "Wielu wolont.",
  4: "Służby",
}

export const STATUS_LABEL: Record<IncidentStatus, string> = {
  nowe: "Nowe",
  ocenione: "Ocenione",
  przydzielone: "Przydzielone",
  w_toku: "W toku",
  zakonczone: "Zakończone",
  anulowane: "Anulowane",
}

export const KIND_LABEL: Record<EventKind, string> = {
  medical: "Medyczne",
  accident: "Wypadek",
  fire: "Pożar",
  missing_person: "Zaginięcie",
  aftermath_of_natural_disaster: "Skutki żywiołu",
  daily_help: "Pomoc codzienna",
  other: "Inne",
}

export const LABEL_AXIS: Record<keyof Labels, string> = {
  event_type: "Rodzaj zdarzenia",
  life_danger: "Zagrożenie życia",
  critical_time: "Czas krytyczny",
  injured_people: "Poszkodowani",
  safe_for_volunteers: "Bezpieczne dla wolontariusza",
  hands_demand: "Potrzebne ręce",
}

export const ASSIGNMENT_LABEL: Record<AssignmentStatus, string> = {
  proponowany: "Proponowany",
  powiadomiony: "Powiadomiony",
  zgoda: "Zgoda",
  odmowa: "Odmowa",
  brak_odpowiedzi: "Brak odpowiedzi",
  w_toku: "W toku",
  zakonczony: "Zakończony",
  przerwany: "Przerwany",
}

export const UNIT_TYPE_LABEL: Record<UnitType, string> = {
  karetka: "Karetka",
  straz: "Straż",
  policja: "Policja",
}

export const UNIT_STATUS_LABEL: Record<UnitStatus, string> = {
  wolna: "Wolna",
  wyslana: "W drodze",
  na_miejscu: "Na miejscu",
  powrot: "Powrót",
  niedostepna: "Niedostępna",
}

// Dodatkowe osie z backend/config/labels.yaml (rozszerzenie do scenariuszy powodziowych).
export const EXTRA_AXIS: Record<string, string> = {
  critical_condition: "Stan krytyczny",
  trapped: "Uwięzieni / odcięci",
  escalating: "Zagrożenie narasta",
  vulnerable_people: "Osoba wrażliwa",
  extra_hazard: "Dodatkowe zagrożenie",
  access_blocked: "Utrudniony dojazd",
  address_uncertain: "Adres niepewny",
  equipment_needed: "Potrzebny sprzęt",
}
export const EXTRA_VALUE: Record<string, string> = {
  none: "brak",
  cardiac_arrest: "zatrzymanie krążenia",
  heart_attack_or_collapse: "zawał lub zasłabnięcie",
  injury_without_bleeding: "uraz bez krwotoku",
  drowning: "tonięcie",
  child: "dziecko",
  senior: "senior",
  disability_or_illness: "niepełnosprawność lub choroba",
  electricity: "prąd",
  gas: "gaz",
  chemicals: "chemikalia",
  structural: "uszkodzony budynek",
  pump: "pompa",
  boat: "łódź",
  car: "samochód",
  stretcher: "nosze",
}

// Pewność poniżej progu: pole dostaje znacznik "do sprawdzenia".
export const CONFIDENCE_REVIEW_THRESHOLD = 0.6

// Scenariusze, w których działają wolontariusze / służby.
export const usesVolunteers = (s: Scenario) => s !== 4
export const usesServices = (s: Scenario) => s === 2 || s === 4

// ---------- Dane przykładowe ----------

const ai = <T,>(value: T, at: string): Field<T> => ({ value, source: "ai", at, author: "AI" })
// Godziny danych przykładowych liczone wstecz od otwarcia aplikacji ("X minut temu"),
// żeby nowe rozmowy z symulatora były zawsze najnowsze w tabeli.
function ago(min: number) {
  const d = new Date(Date.now() - min * 60_000)
  return d.toTimeString().slice(0, 5)
}

export const INCIDENTS: Incident[] = [
  {
    id: 31, time: ago(3), lat: 52.2365, lon: 21.055, address: "ul. Wał Miedzeszyński 120, Praga-Południe",
    short: "Mężczyzna zasłabł, nie reaguje",
    summary: "Mężczyzna ok. 60 lat zasłabł na klatce schodowej, nie reaguje na głos. Żona jest przy nim, oddech słaby.",
    transcript: [
      "Halo, mój mąż upadł na schodach i nie odpowiada.",
      "Oddycha, ale bardzo słabo. Ma około sześćdziesięciu lat.",
      "Wał Miedzeszyński 120, klatka B, drugie piętro.",
    ],
    status: "ocenione",
    priority: ai("P1", ago(3)),
    kind: ai("medical", ago(3)),
    scenario: ai(2, ago(3)),
    labels: {
      event_type: { value: "medical", confidence: 0.91 },
      life_danger: { value: true, confidence: 0.87 },
      critical_time: { value: true, confidence: 0.8 },
      injured_people: { value: "1", confidence: 0.95 },
      safe_for_volunteers: { value: true, confidence: 0.93 },
      hands_demand: { value: "low", confidence: 0.88 },
    },
    reasons: ["zagrożenie życia", "czas krytyczny", "ETA służb 28 min > okno 10 min"],
    gap: { unit: "Karetka", etaMin: 28, windowMin: 10 },
    skillsRequired: ["first_aid"],
    volunteers: [
      { volunteer: "Anna K.", skills: ["first_aid"], distanceKm: 0.6, status: "zgoda" },
      { volunteer: "Piotr W.", skills: ["first_aid", "car"], distanceKm: 1.1, status: "odmowa" },
    ],
    volunteersPaused: false,
    unitsApproved: false,
  },
  {
    id: 30, time: ago(6), lat: 52.226, lon: 21.062, address: "ul. Nadwiślańska 14, Saska Kępa",
    short: "Osoba nieprzytomna, karetka blisko",
    summary: "Kobieta ok. 70 lat straciła przytomność w sklepie. Świadkowie układają ją w pozycji bezpiecznej.",
    transcript: ["Pani upadła przy kasie i nie reaguje.", "Sklep na Nadwiślańskiej 14."],
    status: "nowe",
    priority: ai("P1", ago(6)),
    kind: ai("medical", ago(6)),
    scenario: ai(4, ago(6)),
    labels: {
      event_type: { value: "medical", confidence: 0.89 },
      life_danger: { value: true, confidence: 0.82 },
      critical_time: { value: true, confidence: 0.78 },
      injured_people: { value: "1", confidence: 0.97 },
      safe_for_volunteers: { value: true, confidence: 0.9 },
      hands_demand: { value: "low", confidence: 0.9 },
    },
    reasons: ["zagrożenie życia", "czas krytyczny", "ETA służb 6 min ≤ okno 10 min"],
    gap: { unit: "Karetka", etaMin: 6, windowMin: 10 },
    skillsRequired: ["first_aid"],
    volunteers: [],
    volunteersPaused: false,
    unitsApproved: false,
  },
  {
    id: 29, time: ago(8), lat: 52.205, lon: 21.048, address: "ul. Czerniakowska 210, Mokotów",
    short: "Zalana piwnica, prośba o pomoc w sprzątaniu",
    summary: "Po powodzi zalana piwnica w bloku. Mieszkańcy proszą o pomoc w wynoszeniu rzeczy i sprzątaniu. Nikt nie jest zagrożony.",
    transcript: ["Mamy zalaną piwnicę, woda już opada.", "Potrzebujemy rąk do wynoszenia rzeczy."],
    status: "przydzielone",
    priority: ai("P3", ago(8)),
    kind: ai("aftermath_of_natural_disaster", ago(8)),
    scenario: ai(1, ago(8)),
    labels: {
      event_type: { value: "aftermath_of_natural_disaster", confidence: 0.94 },
      life_danger: { value: false, confidence: 0.96 },
      critical_time: { value: false, confidence: 0.92 },
      injured_people: { value: "1", confidence: 0.55 },
      safe_for_volunteers: { value: true, confidence: 0.9 },
      hands_demand: { value: "low", confidence: 0.71 },
    },
    reasons: ["brak zagrożenia życia", "skutki żywiołu, bezpieczne dla wolontariusza"],
    gap: null,
    skillsRequired: ["cleanup", "carrying"],
    volunteers: [
      { volunteer: "Marek Z.", skills: ["cleanup", "carrying"], distanceKm: 0.9, status: "zgoda" },
      { volunteer: "Ola P.", skills: ["cleanup"], distanceKm: 1.4, status: "brak_odpowiedzi" },
      { volunteer: "Kuba L.", skills: ["carrying"], distanceKm: 1.8, status: "zgoda" },
    ],
    volunteersPaused: false,
    unitsApproved: false,
  },
  {
    id: 28, time: ago(10), lat: 52.288, lon: 20.94, address: "Las Bielański, Bielany",
    short: "Zaginiony 8-latek w okolicy lasu",
    summary: "Ośmioletni chłopiec nie wrócił z placu zabaw przy lesie. Rodzice szukają od godziny. Potrzebna grupa poszukiwawcza.",
    transcript: ["Syn wyszedł na plac zabaw przy lesie i nie wrócił.", "Ma osiem lat, czerwona kurtka."],
    status: "w_toku",
    priority: ai("P2", ago(10)),
    kind: ai("missing_person", ago(10)),
    scenario: ai(3, ago(10)),
    labels: {
      event_type: { value: "missing_person", confidence: 0.96 },
      life_danger: { value: false, confidence: 0.58 },
      critical_time: { value: true, confidence: 0.74 },
      injured_people: { value: "1", confidence: 0.98 },
      safe_for_volunteers: { value: true, confidence: 0.85 },
      hands_demand: { value: "high", confidence: 0.92 },
    },
    reasons: ["czas krytyczny", "potrzebne ręce: dużo", "zagrożenie życia do sprawdzenia → priorytet zachowawczy"],
    gap: null,
    skillsRequired: ["search"],
    volunteers: [
      { volunteer: "Ewa M.", skills: ["search"], distanceKm: 0.8, status: "w_toku" },
      { volunteer: "Tomek R.", skills: ["search", "car"], distanceKm: 1.2, status: "w_toku" },
      { volunteer: "Kasia B.", skills: ["search"], distanceKm: 2.0, status: "zgoda" },
      { volunteer: "Adam N.", skills: ["search"], distanceKm: 2.3, status: "powiadomiony" },
      { volunteer: "Zosia D.", skills: ["search"], distanceKm: 2.9, status: "odmowa" },
    ],
    volunteersPaused: false,
    unitsApproved: false,
  },
  {
    id: 27, time: ago(14), lat: 52.243, lon: 21.023, address: "Bulwar Flotylli Wiślanej, Śródmieście",
    short: "Mężczyzna w nurcie rzeki",
    summary: "Świadek widzi mężczyznę w nurcie Wisły, trzyma się gałęzi przy bulwarze. Niebezpieczne dla osób postronnych.",
    transcript: ["Ktoś jest w wodzie przy bulwarze!", "Trzyma się gałęzi, nurt jest silny."],
    status: "przydzielone",
    priority: ai("P1", ago(14)),
    kind: ai("aftermath_of_natural_disaster", ago(14)),
    scenario: ai(4, ago(14)),
    labels: {
      event_type: { value: "aftermath_of_natural_disaster", confidence: 0.83 },
      life_danger: { value: true, confidence: 0.97 },
      critical_time: { value: true, confidence: 0.95 },
      injured_people: { value: "1", confidence: 0.93 },
      safe_for_volunteers: { value: false, confidence: 0.98 },
      hands_demand: { value: "low", confidence: 0.8 },
    },
    reasons: ["zagrożenie życia", "niebezpieczne dla wolontariusza → tylko służby"],
    gap: { unit: "Straż (ratownictwo wodne)", etaMin: 7, windowMin: null },
    skillsRequired: [],
    volunteers: [],
    volunteersPaused: false,
    unitsApproved: true,
  },
  {
    id: 26, time: ago(17), lat: 52.279, lon: 21.055, address: "ul. Kondratowicza 20, Targówek",
    short: "Senior potrzebuje dostarczenia leków",
    summary: "Senior odcięty od apteki przez zalaną drogę, kończą mu się leki na serce. Prosi o dowiezienie.",
    transcript: ["Nie mogę dojść do apteki, droga zalana.", "Kończą mi się leki na serce."],
    status: "w_toku",
    priority: ai("P3", ago(17)),
    kind: ai("daily_help", ago(17)),
    scenario: ai(1, ago(17)),
    labels: {
      event_type: { value: "daily_help", confidence: 0.9 },
      life_danger: { value: false, confidence: 0.81 },
      critical_time: { value: false, confidence: 0.66 },
      injured_people: { value: "1", confidence: 0.97 },
      safe_for_volunteers: { value: true, confidence: 0.94 },
      hands_demand: { value: "low", confidence: 0.93 },
    },
    reasons: ["pomoc codzienna", "bezpieczne dla wolontariusza"],
    gap: null,
    skillsRequired: ["transport", "care"],
    volunteers: [{ volunteer: "Jan S.", skills: ["transport", "car"], distanceKm: 1.6, status: "w_toku" }],
    volunteersPaused: false,
    unitsApproved: false,
  },
  {
    id: 25, time: ago(24), lat: 52.257, lon: 20.985, address: "ul. Dzielna 7, Muranów",
    short: "Zalana klatka schodowa, prośba o pompę",
    summary: "Woda na parterze klatki schodowej po awarii studzienki. Wolontariusze potwierdzili zakończenie SMS-em KONIEC.",
    transcript: ["Na klatce stoi woda po kostki.", "Potrzebna pompa albo pomoc w wybieraniu wody."],
    status: "zakonczone",
    priority: ai("P4", ago(24)),
    kind: ai("aftermath_of_natural_disaster", ago(24)),
    scenario: ai(1, ago(24)),
    labels: {
      event_type: { value: "aftermath_of_natural_disaster", confidence: 0.88 },
      life_danger: { value: false, confidence: 0.97 },
      critical_time: { value: false, confidence: 0.95 },
      injured_people: { value: "1", confidence: 0.6 },
      safe_for_volunteers: { value: true, confidence: 0.91 },
      hands_demand: { value: "low", confidence: 0.84 },
    },
    reasons: ["brak zagrożenia życia", "skutki żywiołu, bezpieczne dla wolontariusza"],
    gap: null,
    skillsRequired: ["cleanup"],
    volunteers: [{ volunteer: "Marta G.", skills: ["cleanup"], distanceKm: 0.7, status: "zakonczony" }],
    volunteersPaused: false,
    unitsApproved: false,
  },
]

export const UNITS: Unit[] = [
  { id: "K-01", type: "karetka", status: "na_miejscu", lat: 52.2332, lon: 20.998, incidentId: undefined },
  { id: "K-02", type: "karetka", status: "wyslana", lat: 52.2183, lon: 21.031 },
  { id: "K-03", type: "karetka", status: "wolna", lat: 52.2245, lon: 21.071 },
  { id: "K-04", type: "karetka", status: "powrot", lat: 52.268, lon: 21.012 },
  { id: "S-01", type: "straz", status: "wyslana", lat: 52.2475, lon: 21.031, incidentId: 27 },
  { id: "S-02", type: "straz", status: "wolna", lat: 52.209, lon: 20.985 },
  { id: "P-01", type: "policja", status: "na_miejscu", lat: 52.2865, lon: 20.948, incidentId: 28 },
  { id: "P-02", type: "policja", status: "wolna", lat: 52.255, lon: 21.045 },
]
