// Skrypt rejestracji wolontariusza przez SMS (dane symulowane, teksty napisane ręcznie).
// Każdy SMS wolontariusza to POST /sms/inbound {od, tekst, kanał: wolontariusz};
// odpowiedzi systemu to SMS-y wysyłane przez agenta (register_volunteer, record_consent, update_volunteer_profile).
import type { Volunteer } from "@/data/volunteers"

export type RegStep = {
  from: "wolontariusz" | "system"
  text: string
  // Zmiana profilu po tej wiadomości: odpowiedzi zamknięte → reguły, odpowiedź otwarta → LLM.
  patch?: (v: Volunteer) => Partial<Volunteer>
}

const addSkills = (v: Volunteer, s: string[]) => ({ skills: [...new Set([...v.skills, ...s])] })

export const NEW_VOLUNTEER = { name: "Natalia K.", phone: "+48 613 *** 412" }

export const REGISTRATION: RegStep[] = [
  { from: "wolontariusz", text: "START" },
  { from: "system", text: "Dzień dobry, tu system wolontariuszy. Czy zgadzasz się na kontakt SMS i zapis danych do koordynacji pomocy? Odpisz TAK lub NIE." },
  { from: "wolontariusz", text: "TAK", patch: () => ({ consent: true }) },
  { from: "system", text: "Dziękujemy. 6 krótkich pytań. 1/6 Pierwsza pomoc: A) kurs z certyfikatem w ostatnich 2 latach, B) starszy kurs, C) brak" },
  { from: "wolontariusz", text: "A", patch: (v) => addSkills(v, ["pierwsza pomoc"]) },
  { from: "system", text: "2/6 Masz samochód i prawo jazdy? A) tak, B) nie" },
  { from: "wolontariusz", text: "A", patch: (v) => addSkills(v, ["samochód"]) },
  { from: "system", text: "3/6 Kiedy możesz pomagać? A) w dzień, B) wieczorem, C) w weekendy, D) o każdej porze" },
  { from: "wolontariusz", text: "B", patch: () => ({ availability: "wieczorem" }) },
  { from: "system", text: "4/6 Jak daleko możesz dojechać? A) 1 km, B) 3 km, C) 10 km" },
  { from: "wolontariusz", text: "C", patch: () => ({ maxKm: 10 }) },
  { from: "system", text: "5/6 Czym możesz się zająć? Można kilka liter. A) sprzątanie i noszenie, B) opieka, C) poszukiwania, D) transport" },
  { from: "wolontariusz", text: "B D", patch: (v) => addSkills(v, ["opieka", "transport"]) },
  { from: "system", text: "6/6 Masz ograniczenia zdrowotne? A) nie, B) nie mogę dźwigać, C) inne" },
  { from: "wolontariusz", text: "A", patch: () => ({ limits: "brak" }) },
  { from: "system", text: "Ostatnie pytanie: napisz krótko, co umiesz albo czym zajmujesz się zawodowo." },
  {
    from: "wolontariusz",
    text: "Jestem pielęgniarką, mieszkam na Bielanach. W aucie mam składany wózek, mogę zawieźć starszą osobę.",
    // Odpowiedź otwarta: LLM wyciąga uwagi i rejon. Deklaracja zawodu nie podnosi zaufania (nie da się jej sprawdzić).
    patch: () => ({
      notes: "Deklaruje zawód pielęgniarki (niezweryfikowane). Ma w aucie składany wózek, może przewieźć osobę starszą.",
      district: "Bielany",
      lat: 52.2836,
      lon: 20.9603,
      status: "oczekuje",
    }),
  },
  {
    from: "system",
    text: "Dziękujemy, profil zapisany. Napiszemy, gdy ktoś w pobliżu będzie potrzebował pomocy. STOP kończy kontakt.",
    // Aktywacja po zgodzie i ukończonym quizie (założenie: dokumentacja nie mówi, kto aktywuje).
    patch: () => ({ status: "aktywny", registering: false }),
  },
]
