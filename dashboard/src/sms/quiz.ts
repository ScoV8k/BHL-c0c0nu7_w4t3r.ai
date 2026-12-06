// Treść rozmowy rejestracyjnej (Word: START → zgoda → quiz 5–6 pytań zamkniętych + 1–2 otwarte).
// Z odpowiedzi zamkniętych profil wynika REGUŁAMI (bez modelu).
import type { Volunteer } from "@/data/volunteers"

type Patch = (v: Volunteer) => Partial<Volunteer>
const addSkills = (s: string[]): Patch => (v) => ({ skills: [...new Set([...v.skills, ...s])] })

export type Question = { text: string; multi?: boolean; options: Record<string, Patch> }

export const CONSENT =
  "Dzień dobry, tu system wolontariuszy. Czy zgadzasz się na kontakt SMS i zapis danych do koordynacji pomocy? Odpisz TAK lub NIE."

export const QUESTIONS: Question[] = [
  {
    text: "1/6 Pierwsza pomoc: A) kurs z certyfikatem w ostatnich 2 latach, B) starszy kurs, C) brak",
    options: { A: addSkills(["pierwsza pomoc"]), B: addSkills(["pierwsza pomoc"]), C: () => ({}) },
  },
  { text: "2/6 Masz samochód i prawo jazdy? A) tak, B) nie", options: { A: addSkills(["samochód"]), B: () => ({}) } },
  {
    text: "3/6 Kiedy możesz pomagać? A) w dzień, B) wieczorem, C) w weekendy, D) o każdej porze",
    options: {
      A: () => ({ availability: "w dzień" }),
      B: () => ({ availability: "wieczorem" }),
      C: () => ({ availability: "w weekendy" }),
      D: () => ({ availability: "o każdej porze" }),
    },
  },
  {
    text: "4/6 Jak daleko możesz dojechać? A) 1 km, B) 3 km, C) 10 km",
    options: { A: () => ({ maxKm: 1 }), B: () => ({ maxKm: 3 }), C: () => ({ maxKm: 10 }) },
  },
  {
    text: "5/6 Czym możesz się zająć? Można kilka liter. A) sprzątanie i noszenie, B) opieka, C) poszukiwania, D) transport",
    multi: true,
    options: {
      A: addSkills(["sprzątanie", "noszenie"]),
      B: addSkills(["opieka"]),
      C: addSkills(["poszukiwania"]),
      D: addSkills(["transport"]),
    },
  },
  {
    text: "6/6 Masz ograniczenia zdrowotne? A) nie, B) nie mogę dźwigać, C) inne",
    options: { A: () => ({ limits: "brak" }), B: () => ({ limits: "nie może dźwigać" }), C: () => ({ limits: "inne (do wyjaśnienia)" }) },
  },
]

export const OPEN_QUESTION = "Ostatnie pytanie: napisz krótko, co umiesz i w jakiej dzielnicy mieszkasz."
export const DONE =
  "Dziękujemy, profil zapisany. Napiszemy, gdy ktoś w pobliżu będzie potrzebował pomocy. Komendy: TAK, NIE, KONIEC, PROBLEM, STOP."

// Rejon z odpowiedzi otwartej: w pełnym systemie wyciąga go LLM; tu proste dopasowanie nazw dzielnic.
const DISTRICTS: [RegExp, string, number, number][] = [
  [/bielan/, "Bielany", 52.2836, 20.9603],
  [/mokotow/, "Mokotów", 52.1934, 21.0337],
  [/\bwol[iaę]\b/, "Wola", 52.2363, 20.9667],
  [/ursynow/, "Ursynów", 52.1494, 21.0453],
  [/prag[aie].*poln|prag[aie]-pol|grochow|saska/, "Praga-Południe", 52.2392, 21.0828],
  [/prag[aie]/, "Praga-Północ", 52.2575, 21.0331],
  [/zoliborz/, "Żoliborz", 52.2683, 20.9840],
  [/srodmie/, "Śródmieście", 52.2297, 21.0122],
  [/targow/, "Targówek", 52.2899, 21.0496],
  [/bemow/, "Bemowo", 52.2541, 20.9124],
  [/ochot/, "Ochota", 52.2121, 20.9724],
  [/wloch/, "Włochy", 52.1946, 20.9300],
  [/wilanow/, "Wilanów", 52.1650, 21.0905],
  [/wawer|wawrze/, "Wawer", 52.1965, 21.1771],
  [/bialolek/, "Białołęka", 52.3187, 20.9706],
  [/ursus/, "Ursus", 52.1953, 20.8838],
]
const norm = (s: string) =>
  s.toLocaleLowerCase("pl").replace(/ł/g, "l").normalize("NFD").replace(/\p{Diacritic}/gu, "")

export function findDistrict(text: string) {
  const t = norm(text)
  const hit = DISTRICTS.find(([re]) => re.test(t))
  return hit ? { district: hit[1], lat: hit[2], lon: hit[3] } : null
}
