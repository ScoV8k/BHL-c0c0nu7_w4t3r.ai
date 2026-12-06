import * as React from "react"
import { ArrowUpIcon, ChevronLeftIcon, SignalIcon, WifiIcon } from "lucide-react"

import { cn } from "@/lib/utils"

// Nazwa numeru systemu w telefonie wolontariusza (osobny numer do rejestracji i zadań).
// eslint-disable-next-line react-refresh/only-export-components
export const SMS_CONTACT = "Wolontariusze 112"
// Komendy cyklu zadania (Word): szybkie odpowiedzi po rejestracji.
// eslint-disable-next-line react-refresh/only-export-components
export const TASK_COMMANDS = ["TAK", "NIE", "KONIEC", "PROBLEM", "STOP"]

export type PhoneMessage = { mine: boolean; text: string; at: string } // at: "HH:MM" albo "HH:MM:SS"

const minutes = (at: string) => {
  const [h, m] = at.split(":").map(Number)
  return h * 60 + m
}

// Symulator SMS w ramce telefonu (styl komunikatora z iPhone'a): wiadomości wolontariusza po prawej (niebieskie),
// odpowiedzi systemu po lewej (szare). Pod polem tekstowym szybkie odpowiedzi jak podpowiedzi klawiatury.
export function PhoneSms({
  contact,
  messages,
  onSend,
  quick = [],
  placeholder = "SMS",
  className,
}: {
  contact: string // z kim pisze właściciel telefonu (numer systemu)
  messages: PhoneMessage[]
  onSend: (text: string) => void
  quick?: string[]
  placeholder?: string
  className?: string
}) {
  const [text, setText] = React.useState("")
  const [clock, setClock] = React.useState(() => new Date().toTimeString().slice(0, 5))
  const ref = React.useRef<HTMLDivElement>(null)
  const n = messages.length
  React.useEffect(() => {
    const t = window.setInterval(() => setClock(new Date().toTimeString().slice(0, 5)), 20000)
    return () => window.clearInterval(t)
  }, [])
  React.useEffect(() => {
    ref.current?.scrollTo({ top: ref.current.scrollHeight, behavior: "smooth" })
  }, [n])
  const send = (t: string) => {
    if (!t.trim()) return
    onSend(t.trim())
    setText("")
  }
  const lastMine = messages.findLastIndex((m) => m.mine)

  return (
    <div
      className={cn(
        "mx-auto flex aspect-[413/872] h-full max-h-[700px] min-h-[540px] w-auto min-w-0 shrink-0 flex-col rounded-[50px] bg-neutral-900 p-[10px] shadow-xl ring-1 ring-neutral-700",
        className,
      )}
    >
      {/* Ekran iPhone 14 Pro: 393×852 pt. Wymiary w cqw (1 cqw = 1/100 szerokości ekranu), więc proporcje
          z szablonu zostają przy każdym rozmiarze: pasek stanu 54 pt, Dynamic Island 126×37 pt (11 pt od góry),
          wskaźnik home 134×5 pt (8 pt od dołu). */}
      <div className="@container relative flex min-h-0 flex-1 flex-col overflow-hidden rounded-[40px] bg-white text-neutral-900">
        <div className="relative flex h-[13.7cqw] shrink-0 items-center justify-between px-[8cqw] pt-[1.5cqw] text-[4cqw] font-semibold">
          <span className="w-[18cqw] text-center tabular-nums">{clock}</span>
          <span className="absolute top-[2.8cqw] left-1/2 h-[9.4cqw] w-[32cqw] -translate-x-1/2 rounded-full bg-black" aria-hidden="true" />
          <span className="flex items-center gap-[1.2cqw]" aria-hidden="true">
            <SignalIcon className="size-[4.2cqw]" strokeWidth={2.5} />
            <WifiIcon className="size-[4.2cqw]" strokeWidth={2.5} />
            <span className="flex h-[3.3cqw] w-[6.8cqw] items-center rounded-[1cqw] border border-neutral-900/40 p-[0.4cqw]">
              <span className="h-full w-[75%] rounded-[0.5cqw] bg-neutral-900" />
            </span>
          </span>
        </div>

        {/* nagłówek rozmowy */}
        <div className="relative flex shrink-0 flex-col items-center gap-0.5 border-b border-neutral-200 bg-neutral-50/90 pt-1 pb-2">
          <ChevronLeftIcon className="absolute top-3 left-2 size-6 text-[#0a84ff]" aria-hidden="true" />
          <span className="flex size-10 items-center justify-center rounded-full bg-gradient-to-b from-neutral-400 to-neutral-500 text-sm font-semibold text-white">
            {contact.slice(0, 1)}
          </span>
          <span className="text-[11px] text-neutral-900">{contact} ›</span>
        </div>

        {/* wiadomości */}
        <div ref={ref} className="flex min-h-0 flex-1 flex-col gap-[3px] overflow-y-auto px-3 py-3">
          {messages.map((m, i) => {
            const prev = messages[i - 1]
            const next = messages[i + 1]
            const showTime = !prev || minutes(m.at) - minutes(prev.at) >= 5
            const lastInGroup = !next || next.mine !== m.mine
            return (
              <React.Fragment key={i}>
                {showTime && (
                  <p className="pt-2 pb-1 text-center text-[11px] text-neutral-500">
                    <span className="font-semibold">Dzisiaj</span> {m.at.slice(0, 5)}
                  </p>
                )}
                <div className={cn("flex max-w-[78%] flex-col", m.mine ? "items-end self-end" : "items-start self-start", lastInGroup && "mb-1.5")}>
                  <span
                    className={cn(
                      "rounded-[18px] px-3 py-[7px] text-[15px] leading-[1.3] break-words whitespace-pre-wrap",
                      m.mine ? "bg-[#0a84ff] text-white" : "bg-[#e9e9eb] text-neutral-900",
                      lastInGroup && (m.mine ? "rounded-br-[5px]" : "rounded-bl-[5px]"),
                    )}
                  >
                    {m.text}
                  </span>
                  {i === lastMine && i === n - 1 && <span className="pt-0.5 pr-1 text-[11px] text-neutral-500">Dostarczono</span>}
                </div>
              </React.Fragment>
            )
          })}
        </div>

        {/* szybkie odpowiedzi i pole tekstowe */}
        {quick.length > 0 && (
          <div className="flex shrink-0 gap-1.5 overflow-x-auto px-3 pb-1.5 [scrollbar-width:none]">
            {quick.map((q) => (
              <button
                key={q}
                type="button"
                onClick={() => send(q)}
                className="shrink-0 rounded-full border border-neutral-300 px-3 py-1 text-[13px] text-[#0a84ff] hover:bg-neutral-100"
              >
                {q}
              </button>
            ))}
          </div>
        )}
        <form
          className="flex shrink-0 items-center gap-2 px-3 pt-1 pb-[7cqw]"
          onSubmit={(e) => {
            e.preventDefault()
            send(text)
          }}
        >
          <div className="flex min-w-0 flex-1 items-center rounded-full border border-neutral-300 py-[3px] pr-[3px] pl-3.5">
            <input
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder={placeholder}
              aria-label="Treść SMS-a"
              className="min-w-0 flex-1 bg-transparent text-[15px] outline-none placeholder:text-neutral-400"
            />
            <button
              type="submit"
              disabled={!text.trim()}
              aria-label="Wyślij SMS"
              title="Wyślij SMS"
              className="flex size-7 shrink-0 items-center justify-center rounded-full bg-[#0a84ff] text-white disabled:bg-neutral-300"
            >
              <ArrowUpIcon className="size-4" strokeWidth={3} />
            </button>
          </div>
        </form>
        <span className="absolute bottom-[2cqw] left-1/2 h-[1.3cqw] w-[34cqw] -translate-x-1/2 rounded-full bg-neutral-900" aria-hidden="true" />
      </div>
    </div>
  )
}
