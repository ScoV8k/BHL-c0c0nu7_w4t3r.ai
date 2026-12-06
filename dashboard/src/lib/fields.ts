import type { Field } from "@/data/incidents"

const now = () => new Date().toTimeString().slice(0, 5)

// Zmiana przez operatora: źródło "operator" (AI już tego pola nie nadpisze).
export const byOperator = <T,>(value: T): Field<T> => ({ value, source: "operator", at: now(), author: "Operator" })
