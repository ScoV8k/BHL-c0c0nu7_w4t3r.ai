// Rozmowa 112 nagrywana na żywo: mikrofon -> fragmenty przy pauzach -> serwer Whispera (whisper/live_server.py)
// -> tekst do bazy (/ingest/transcript). Etykiety i streszczenie liczy potok AI (ai/worker.py), reguły backend.
// Dashboard tylko nagrywa i pokazuje to, co przychodzi z bazy.
import * as React from "react"

import { Downsampler, Segmenter } from "@/audio/segmenter"

const WHISPER = "/whisper" // proxy Vite -> localhost:8001
// AudioWorklet z kodu w pamięci: oddaje surowe próbki z mikrofonu do wątku strony.
const TAP = `class Tap extends AudioWorkletProcessor {
  process(inputs) { const c = inputs[0] && inputs[0][0]; if (c) this.port.postMessage(c.slice(0)); return true }
}
registerProcessor("tap", Tap)`

export type MicState = "idle" | "starting" | "recording"
export type WhisperHealth = { ok: boolean; ready: boolean; error?: string }

export function useWhisperHealth(enabled: boolean) {
  const [health, setHealth] = React.useState<WhisperHealth | null>(null)
  React.useEffect(() => {
    if (!enabled) return
    let alive = true
    const check = () =>
      fetch(`${WHISPER}/health`)
        .then((r) => (r.ok ? r.json() : Promise.reject()))
        .then((h) => alive && setHealth({ ok: !!h.ok, ready: !!h.ready, error: h.error ?? undefined }))
        .catch(() => alive && setHealth({ ok: false, ready: false }))
    check()
    const t = window.setInterval(check, 3000)
    return () => {
      alive = false
      window.clearInterval(t)
    }
  }, [enabled])
  return health
}

export function useMicCall({ onIncident, onError }: { onIncident: (id: number) => void; onError: (msg: string) => void }) {
  const [state, setState] = React.useState<MicState>("idle")
  const [level, setLevel] = React.useState(0)
  const [pending, setPending] = React.useState(0)
  const [incidentId, setIncidentId] = React.useState<number | null>(null)
  const idRef = React.useRef<number | null>(null)
  const queue = React.useRef<Promise<void>>(Promise.resolve())
  const stopRef = React.useRef<(() => void) | null>(null)
  const cb = React.useRef({ onIncident, onError })
  React.useEffect(() => {
    cb.current = { onIncident, onError }
  }, [onIncident, onError])

  // Fragmenty idą po kolei: pierwszy zakłada zgłoszenie, następne dopisują się do niego.
  const send = React.useCallback((pcm: Int16Array) => {
    setPending((n) => n + 1)
    queue.current = queue.current
      .then(async () => {
        const q = idRef.current != null ? `?incident_id=${idRef.current}` : ""
        const r = await fetch(`${WHISPER}/chunk${q}`, {
          method: "POST",
          headers: { "Content-Type": "application/octet-stream" },
          body: pcm.buffer as ArrayBuffer,
        })
        if (!r.ok) throw new Error(`Whisper: ${r.status} ${await r.text()}`)
        const out: { incident_id: number | null; text: string } = await r.json()
        if (out.incident_id != null && idRef.current == null) {
          idRef.current = out.incident_id
          setIncidentId(out.incident_id)
          cb.current.onIncident(out.incident_id)
        }
      })
      .catch((e) => cb.current.onError(e instanceof Error ? e.message : String(e)))
      .finally(() => setPending((n) => n - 1))
  }, [])

  const start = React.useCallback(async () => {
    if (stopRef.current) return
    setState("starting")
    idRef.current = null
    setIncidentId(null)
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      })
      const ctx = new AudioContext()
      const url = URL.createObjectURL(new Blob([TAP], { type: "text/javascript" }))
      await ctx.audioWorklet.addModule(url)
      URL.revokeObjectURL(url)
      const src = ctx.createMediaStreamSource(stream)
      const tap = new AudioWorkletNode(ctx, "tap")
      const down = new Downsampler(ctx.sampleRate)
      const seg = new Segmenter(send)
      tap.port.onmessage = (e: MessageEvent<Float32Array>) => seg.push(down.push(e.data))
      src.connect(tap)
      const meter = window.setInterval(() => setLevel(seg.level), 100)
      stopRef.current = () => {
        window.clearInterval(meter)
        seg.flush() // ostatnie zdanie też idzie do Whispera
        tap.port.onmessage = null
        src.disconnect()
        stream.getTracks().forEach((t) => t.stop())
        void ctx.close()
        setLevel(0)
      }
      setState("recording")
    } catch (e) {
      setState("idle")
      cb.current.onError(
        e instanceof DOMException && e.name === "NotAllowedError"
          ? "Brak zgody na mikrofon: zezwól w pasku adresu przeglądarki."
          : `Mikrofon: ${e instanceof Error ? e.message : String(e)}`,
      )
    }
  }, [send])

  const stop = React.useCallback(() => {
    stopRef.current?.()
    stopRef.current = null
    setState("idle")
  }, [])

  React.useEffect(() => () => stopRef.current?.(), [])

  return { state, level, pending, incidentId, start, stop }
}
