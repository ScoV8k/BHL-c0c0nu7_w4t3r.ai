// Odpowiedź agenta (lokalny LLM) bywa poprzedzona jego rozumowaniem po angielsku, a polska odpowiedź jest na końcu.
// Operator widzi tylko tę polską końcówkę. Pełna treść zostaje w dzienniku audytowym w bazie.

const PL_LETTERS = /[ąćęłńóśźż]/gi
const PL_WORDS = /\b(i|w|we|na|z|ze|do|nie|jest|są|się|że|to|dla|oraz|lub|po|od|przez|bez|zgłoszeni\w*|priorytet\w*|scenariusz\w*|wolontariusz\w*|karetk\w*|jednost\w*|zalecam|proponuję|operator\w*|osob\w*|poszkodowan\w*|wymaga|brak)\b/gi
const EN_WORDS = /\b(the|and|is|are|was|of|to|in|on|for|with|that|this|it|i|we|you|should|need|needs|let|let's|me|my|will|be|can|must|incident|user|tool|tools|call|priority|scenario|volunteers?|answer|okay|ok|so|now|first|then|next|check|thinking|process)\b/gi

const count = (s: string, re: RegExp) => s.match(re)?.length ?? 0

// > 0 po polsku, < 0 po angielsku, 0 nie wiadomo (np. "P2", "---")
function language(p: string) {
  return count(p, PL_LETTERS) * 2 + count(p, PL_WORDS) - count(p, EN_WORDS)
}

/** Polska końcówka odpowiedzi agenta; null, gdy po polsku nie ma nic. */
export function polishReply(reply: string | undefined | null): string | null {
  if (!reply) return null
  let text = reply.replace(/<think>[\s\S]*?<\/think>/gi, "")
  const close = text.toLowerCase().lastIndexOf("</think>") // samo zamknięcie bloku: rozumowanie było przed nim
  if (close >= 0) text = text.slice(close + "</think>".length)
  text = text.trim()
  if (!text) return null

  const blocks = text.split(/\n\s*\n/)
  const parts = blocks.length > 1 ? blocks : text.split("\n")
  const keep: string[] = []
  let polish = 0
  for (let i = parts.length - 1; i >= 0; i--) {
    const p = parts[i].trim()
    if (!p) continue
    const lang = language(p)
    if (lang < 0) break // dalej w górę jest już rozumowanie po angielsku
    if (lang > 0) polish++
    keep.unshift(p)
  }
  while (keep.length && language(keep[0]) === 0) keep.shift() // np. "---" albo "Odpowiedź:" na granicy
  return polish ? keep.join(blocks.length > 1 ? "\n\n" : "\n") : null
}
