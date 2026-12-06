// Reguły obsługi SMS-a wolontariusza (Word: tabela „SMS od wolontariusza”).
// Czysta funkcja: dostaje SMS i stan, zwraca zmiany. W pełnym systemie robi to backend + agent
// (POST /sms/inbound → handle_sms_reply); dashboard wyśle wtedy SMS tam zamiast tutaj.
import type { Assignment, AssignmentStatus, Incident } from "@/data/incidents"
import type { Volunteer } from "@/data/volunteers"
import { CONSENT, DONE, findDistrict, OPEN_QUESTION, QUESTIONS } from "@/sms/quiz"

export type SmsResult = {
  create?: boolean // START z nieznanego numeru: szkic profilu (register_volunteer)
  volunteer?: Partial<Volunteer>
  replies: string[]
  incidents?: { id: number; patch: Partial<Incident> }[]
}

const ACTIVE: AssignmentStatus[] = ["powiadomiony", "zgoda", "w_toku"]
// Word: brak odpowiedzi w 3 min → kolejny kandydat.
export const RESPONSE_TIMEOUT_MS = 3 * 60_000
const HELP = "Komendy: TAK (przyjmuję zadanie), NIE (odmawiam), KONIEC (zadanie wykonane), PROBLEM (sytuacja gorsza niż opisana), STOP (rezygnacja z kontaktu)."
const isFinished = (i: Incident) => i.status === "zakonczone" || i.status === "anulowane"

function activeTask(name: string, incidents: Incident[]) {
  for (const i of incidents) {
    if (isFinished(i)) continue
    const a = i.volunteers.find((x) => x.volunteer === name && ACTIVE.includes(x.status))
    if (a) return { incident: i, assignment: a }
  }
  return null
}

const setStatus = (i: Incident, name: string, status: AssignmentStatus): Assignment[] =>
  i.volunteers.map((a) => (a.volunteer === name ? { ...a, status } : a))

export function handleSms(raw: string, v: Volunteer | null, incidents: Incident[]): SmsResult {
  const text = raw.trim()
  const cmd = text.toUpperCase()

  // Nieznany numer: tylko START coś zmienia.
  if (!v) {
    if (cmd === "START") return { create: true, replies: [CONSENT] }
    return { replies: ["Ten numer nie jest zarejestrowany. Wyślij START, aby zostać wolontariuszem."] }
  }

  const task = activeTask(v.name, incidents)

  if (cmd === "STOP") {
    return {
      volunteer: { status: "nieaktywny", regStep: null },
      replies: ["Rezygnacja przyjęta, nie będziemy się kontaktować. Wyślij START, aby wrócić."],
      incidents: task ? [{ id: task.incident.id, patch: { volunteers: setStatus(task.incident, v.name, "przerwany") } }] : [],
    }
  }

  // Rejestracja w toku.
  if (v.regStep != null) {
    if (v.regStep === 0) {
      if (cmd === "TAK") return { volunteer: { consent: true, regStep: 1 }, replies: ["Dziękujemy. 6 krótkich pytań. " + QUESTIONS[0].text] }
      if (cmd === "NIE") return { volunteer: { status: "nieaktywny", regStep: null }, replies: ["Rozumiemy, nie zapisujemy Twoich danych."] }
      return { replies: [CONSENT] }
    }
    if (v.regStep <= QUESTIONS.length) {
      const q = QUESTIONS[v.regStep - 1]
      // Tylko same litery (np. "B", "B D", "b,d"). Słowa typu "WIECZOREM" czy "TAK" nie mogą
      // zamienić się w odpowiedź przez przypadkowe litery A–D w środku.
      const compact = cmd.replace(/[\s,;.]+/g, "")
      const letters = /^[A-D]+$/.test(compact) ? [...new Set(compact.split(""))] : []
      const valid = letters.length > 0 && letters.every((l) => q.options[l]) && (q.multi || letters.length === 1)
      if (!valid) return { replies: [`Odpowiedz ${q.multi ? "literą lub kilkoma literami" : "jedną literą"}. ${q.text}`] }
      let patch: Partial<Volunteer> = {}
      for (const l of letters) patch = { ...patch, ...q.options[l]({ ...v, ...patch }) }
      const next = v.regStep + 1
      return {
        volunteer: { ...patch, regStep: next },
        replies: [next <= QUESTIONS.length ? QUESTIONS[next - 1].text : OPEN_QUESTION],
      }
    }
    // Pytanie otwarte: w pełnym systemie LLM wyciąga uwagi; tu zapis dosłowny + dopasowanie dzielnicy.
    const place = findDistrict(text)
    return {
      // Aktywacja po zgodzie i ukończonym quizie (założenie z docs/DECISIONS.md).
      volunteer: { notes: `„${text}” (do analizy przez LLM)`, ...(place ?? {}), status: "aktywny", regStep: null },
      replies: [place ? DONE : DONE + " Nie rozpoznaliśmy dzielnicy, koordynator uzupełni rejon."],
    }
  }

  if (cmd === "START") {
    if (v.status === "nieaktywny") {
      // Powrót tylko z kompletnym profilem i zgodą. Kto odmówił zgody albo przerwał quiz (STOP),
      // zaczyna rejestrację od nowa, inaczej byłby aktywny bez zgody i bez profilu.
      const complete = v.consent && v.availability != null && v.maxKm != null && v.limits != null
      if (complete) return { volunteer: { status: "aktywny" }, replies: ["Witamy z powrotem, profil znów jest aktywny."] }
      return {
        volunteer: { status: "szkic", consent: false, regStep: 0, skills: [], availability: null, maxKm: null, limits: null },
        replies: [CONSENT],
      }
    }
    return { replies: ["Jesteś już zarejestrowany. " + HELP] }
  }

  // Cykl zadania.
  if (["TAK", "NIE", "KONIEC", "PROBLEM"].includes(cmd) && !task) {
    return { replies: ["Nie masz teraz zadania. Napiszemy, gdy ktoś w pobliżu będzie potrzebował pomocy."] }
  }
  if (task) {
    const { incident: i, assignment: a } = task
    if (cmd === "TAK" && a.status === "powiadomiony") {
      return {
        replies: [`Dziękujemy! Zadanie #${i.id}: ${i.short}. Adres: ${i.address}. Po zakończeniu wyślij KONIEC, a gdy sytuacja jest gorsza niż opisana: PROBLEM.`],
        incidents: [{
          id: i.id,
          patch: {
            volunteers: setStatus(i, v.name, "zgoda"),
            status: i.status === "nowe" || i.status === "ocenione" ? "przydzielone" : i.status,
          },
        }],
      }
    }
    if (cmd === "NIE" && a.status === "powiadomiony") {
      return {
        replies: ["Dziękujemy za odpowiedź, szukamy kogoś innego."],
        incidents: [{ id: i.id, patch: { volunteers: setStatus(i, v.name, "odmowa") } }],
      }
    }
    if (cmd === "KONIEC" && (a.status === "zgoda" || a.status === "w_toku")) {
      const volunteers = setStatus(i, v.name, "zakonczony")
      // Zgłoszenie tylko dla wolontariuszy zamyka się, gdy nikt już nie działa (Word: KONIEC).
      const onlyVolunteers = i.scenario.value === 1 || i.scenario.value === 3
      const closes = onlyVolunteers && !volunteers.some((x) => ACTIVE.includes(x.status))
      return {
        volunteer: { tasksDone: v.tasksDone + 1 },
        replies: [closes ? `Dziękujemy! Zadanie i zgłoszenie #${i.id} zamknięte.` : `Dziękujemy! Twoje zadanie przy #${i.id} zamknięte.`],
        incidents: [{ id: i.id, patch: { volunteers, ...(closes && { status: "zakonczone" as const }) } }],
      }
    }
    if (cmd === "PROBLEM") {
      return {
        replies: ["Przekazaliśmy zgłoszenie operatorowi. Nie podejmuj ryzyka, w zagrożeniu dzwoń 112."],
        incidents: [{
          id: i.id,
          patch: {
            volunteers: setStatus(i, v.name, "przerwany"),
            problem: `${v.name}: sytuacja gorsza niż opisana`,
            volunteersPaused: true,
          },
        }],
      }
    }
    if (cmd === "TAK") return { replies: [`Zadanie #${i.id} jest już przyjęte. Po zakończeniu wyślij KONIEC.`] }
  }
  return { replies: [HELP] }
}

// Dobór wolontariusza (Word): filtr twardy (aktywny, ma umiejętność, w zasięgu, bez innego zadania,
// ograniczenia zdrowotne),
// potem ranking (tu: odległość, przy remisie wyższe zaufanie). Bez modelu.
const TRUST_RANK = { wysoki: 0, sredni: 1, niski: 2 }
export function distanceKm(aLat: number, aLon: number, bLat: number, bLon: number) {
  const r = (d: number) => (d * Math.PI) / 180
  const dLat = r(bLat - aLat)
  const dLon = r(bLon - aLon)
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(r(aLat)) * Math.cos(r(bLat)) * Math.sin(dLon / 2) ** 2
  return 6371 * 2 * Math.asin(Math.sqrt(h))
}

export function findVolunteer(i: Incident, volunteers: Volunteer[], incidents: Incident[]) {
  return volunteers
    .filter((v) => v.status === "aktywny" && v.lat != null && v.lon != null)
    .filter((v) => i.skillsRequired.length === 0 || i.skillsRequired.some((s) => v.skills.includes(s)))
    .filter((v) => !activeTask(v.name, incidents))
    // kto już dostał propozycję przy tym zgłoszeniu (odmówił, nie odpisał), nie dostaje jej drugi raz
    .filter((v) => !i.volunteers.some((a) => a.volunteer === v.name))
    // Bezpieczeństwo: ograniczenie z quizu wyklucza zadania z noszeniem.
    .filter((v) => !(v.limits === "nie może dźwigać" && i.skillsRequired.includes("noszenie")))
    .map((v) => ({ v, km: distanceKm(i.lat, i.lon, v.lat!, v.lon!) }))
    .filter(({ v, km }) => km <= (v.maxKm ?? 0))
    .sort((a, b) => a.km - b.km || TRUST_RANK[a.v.trust] - TRUST_RANK[b.v.trust])[0] ?? null
}
