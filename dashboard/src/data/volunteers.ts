// Wolontariusze: osobny kanał SMS, nigdy nie tworzą zgłoszeń.
// Profil z rejestracji SMS: START, zgoda, quiz (zamknięte → reguły, otwarte → LLM).
// Wartości jak w bazie (backend/schema.sql). "oczekuje" = rejestracja w toku lub czeka na aktywację.
export type VolunteerStatus = "oczekuje" | "aktywny" | "nieaktywny"
// Kwalifikacji nie da się sprawdzić SMS-em, więc system zapisuje poziom zaufania.
export type TrustLevel = 1 | 2 | 3 // trust_level w bazie: 1 niski, 2 średni, 3 wysoki
export type Sms = { from: "wolontariusz" | "system"; text: string; at: string }

export type Volunteer = {
  id: number
  name: string
  phone: string // częściowo ukryty
  status: VolunteerStatus
  consent: boolean // zgoda na kontakt i dane (record_consent)
  skills: string[]
  availability: string | null
  maxKm: number | null
  limits: string | null
  district: string | null
  notes: string | null // uwagi LLM z odpowiedzi otwartej
  trustLevel: TrustLevel
  tasksDone: number
  lat: number | null
  lon: number | null
  sms: Sms[]
  // Rejestracja SMS w toku: 0 = czeka na zgodę, 1..6 = pytanie quizu, 7 = pytanie otwarte. null = zakończona.
  regStep: number | null
}

export const VOLUNTEER_STATUS_LABEL: Record<VolunteerStatus, string> = {
  oczekuje: "Oczekuje",
  aktywny: "Aktywny",
  nieaktywny: "Nieaktywny",
}
export const VOLUNTEER_STATUS_CLASS: Record<VolunteerStatus, string> = {
  aktywny: "bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-300",
  oczekuje: "bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-300",
  nieaktywny: "bg-muted text-muted-foreground line-through",
}
export const TRUST_LABEL: Record<TrustLevel, string> = { 1: "Niski", 2: "Średni", 3: "Wysoki" }

// Umiejętności: klucze jak w bazie (umiejetnosci_wg_rodzaju), w interfejsie po polsku.
export const SKILL_LABEL: Record<string, string> = {
  pierwsza_pomoc: "pierwsza pomoc",
  samochod: "samochód",
  poszukiwania: "poszukiwania",
  sprzatanie: "sprzątanie",
  opieka: "opieka",
  noszenie: "noszenie",
  transport: "transport",
}
export const skillText = (s: string) => SKILL_LABEL[s] ?? s
export const skillsText = (list: string[]) => list.map(skillText).join(", ")

type Seed = [string, string, string[], string, number, string, string, TrustLevel, number, number, number]
// imię, telefon, umiejętności, dostępność, zasięg km, ograniczenia, rejon, zaufanie, wykonane zadania, lat, lon
const SEED: Seed[] = [
  ["Anna K.", "+48 601 *** 214", ["pierwsza_pomoc"], "o każdej porze", 3, "brak", "Praga-Południe", 3, 9, 52.2382, 21.0618],
  ["Piotr W.", "+48 602 *** 377", ["pierwsza_pomoc", "samochod"], "wieczorem", 10, "brak", "Praga-Południe", 2, 4, 52.2314, 21.0702],
  ["Marek Z.", "+48 603 *** 905", ["sprzatanie", "noszenie"], "w weekendy", 3, "brak", "Mokotów", 2, 3, 52.1983, 21.0412],
  ["Ola P.", "+48 604 *** 118", ["sprzatanie"], "w dzień", 1, "nie może dźwigać", "Mokotów", 1, 0, 52.2071, 21.0335],
  ["Kuba L.", "+48 605 *** 642", ["noszenie"], "o każdej porze", 3, "brak", "Mokotów", 2, 2, 52.2112, 21.0501],
  ["Ewa M.", "+48 606 *** 553", ["poszukiwania"], "w dzień", 10, "brak", "Bielany", 3, 7, 52.2887, 20.9532],
  ["Tomek R.", "+48 607 *** 781", ["poszukiwania", "samochod"], "o każdej porze", 10, "brak", "Bielany", 3, 11, 52.2795, 20.9411],
  ["Kasia B.", "+48 608 *** 026", ["poszukiwania"], "wieczorem", 3, "brak", "Żoliborz", 2, 2, 52.2684, 20.9832],
  ["Adam N.", "+48 609 *** 334", ["poszukiwania"], "w weekendy", 10, "brak", "Bielany", 1, 1, 52.2921, 20.9715],
  ["Zosia D.", "+48 610 *** 489", ["poszukiwania"], "w dzień", 3, "astma", "Bemowo", 1, 0, 52.2541, 20.9124],
  ["Jan S.", "+48 611 *** 667", ["transport", "samochod"], "o każdej porze", 10, "brak", "Targówek", 2, 5, 52.2905, 21.0498],
  ["Marta G.", "+48 612 *** 250", ["sprzatanie"], "w dzień", 3, "brak", "Mokotów", 2, 6, 52.1954, 21.0237],
  // drugi kandydat do sceny A (po odmowie Marty G.)
  ["Bartek S.", "+48 612 *** 091", ["sprzatanie", "noszenie"], "o każdej porze", 10, "brak", "Mokotów", 2, 2, 52.2251, 21.0302],
]

export const VOLUNTEERS: Volunteer[] = SEED.map(
  ([name, phone, skills, availability, maxKm, limits, district, trustLevel, tasksDone, lat, lon], i) => ({
    id: i + 1,
    name,
    phone,
    status: "aktywny",
    consent: true,
    skills,
    availability,
    maxKm,
    limits,
    district,
    notes: null,
    trustLevel,
    tasksDone,
    lat,
    lon,
    sms: [], // historia rejestracji sprzed demo nie jest w danych przykładowych
    regStep: null,
  }),
)
