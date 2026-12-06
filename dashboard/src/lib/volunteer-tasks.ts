import type { AssignmentStatus, Incident } from "@/data/incidents"

export type VolunteerTask = { incidentId: number; status: AssignmentStatus }
const ACTIVE: AssignmentStatus[] = ["powiadomiony", "zgoda", "w_toku"]

// Obecne zadanie liczone z przydziałów w zgłoszeniach (jedno źródło prawdy: tabela assignments).
export function tasksByVolunteer(incidents: Incident[]): Map<string, VolunteerTask> {
  const map = new Map<string, VolunteerTask>()
  for (const i of incidents) {
    if (i.status === "zakonczone" || i.status === "anulowane") continue
    for (const a of i.volunteers) {
      if (ACTIVE.includes(a.status) && !map.has(a.volunteer)) map.set(a.volunteer, { incidentId: i.id, status: a.status })
    }
  }
  return map
}
