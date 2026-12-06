// Cięcie mowy z mikrofonu na fragmenty dla Whispera: fragment kończy się na pauzie w mowie (albo po MAX_MS),
// więc Whisper dostaje całe zdania, a nie słowa ucięte w połowie. Czysta logika, bez Web Audio.
export const RATE = 16000
const FRAME = 320 // 20 ms przy 16 kHz
const PAUSE_MS = 700 // tyle ciszy po mowie kończy fragment
const MIN_SPEECH_MS = 300 // krótsze "mowy" (stuknięcie, kaszel) pomijamy
const MAX_MS = 10000 // dłuższa wypowiedź bez pauzy i tak idzie do Whispera
const PREROLL_MS = 300 // trochę ciszy przed mową, żeby nie uciąć pierwszej sylaby

export class Segmenter {
  private frames: Float32Array[] = []
  private pending = new Float32Array(0)
  private speechMs = 0
  private silenceMs = 0
  private floor = 0.005
  level = 0 // 0..1, do wskaźnika głośności

  private onSegment: (pcm: Int16Array) => void

  constructor(onSegment: (pcm: Int16Array) => void) {
    this.onSegment = onSegment
  }

  // Próbki 16 kHz (po przepróbkowaniu), dowolnej długości.
  push(samples: Float32Array) {
    const all = new Float32Array(this.pending.length + samples.length)
    all.set(this.pending)
    all.set(samples, this.pending.length)
    let i = 0
    for (; i + FRAME <= all.length; i += FRAME) this.frame(all.slice(i, i + FRAME))
    this.pending = all.slice(i)
  }

  // Koniec rozmowy: wyślij resztę, jeśli była w niej mowa.
  flush() {
    if (this.speechMs >= MIN_SPEECH_MS) this.emit()
    this.reset()
  }

  private frame(f: Float32Array) {
    let sum = 0
    for (const s of f) sum += s * s
    const rms = Math.sqrt(sum / f.length)
    this.level = Math.min(1, rms * 12)
    const threshold = Math.max(0.012, this.floor * 3)
    const speech = rms > threshold
    if (!speech) this.floor = this.floor * 0.98 + rms * 0.02 // poziom szumu tła śledzi tylko ciszę
    this.frames.push(f)
    const ms = 20
    if (speech) {
      this.speechMs += ms
      this.silenceMs = 0
    } else {
      this.silenceMs += ms
    }
    const durMs = this.frames.length * ms
    if (this.speechMs === 0) {
      // Sama cisza: trzymamy tylko krótki zapas przed mową.
      const keep = PREROLL_MS / ms
      if (this.frames.length > keep) this.frames.splice(0, this.frames.length - keep)
      return
    }
    if ((this.silenceMs >= PAUSE_MS && this.speechMs >= MIN_SPEECH_MS) || durMs >= MAX_MS) {
      if (this.speechMs >= MIN_SPEECH_MS) this.emit()
      this.reset()
    } else if (this.silenceMs >= PAUSE_MS) {
      this.reset() // krótki trzask i cisza: nie wysyłamy
    }
  }

  private emit() {
    const n = this.frames.length * FRAME
    const out = new Int16Array(n)
    let o = 0
    for (const f of this.frames)
      for (const s of f) out[o++] = Math.max(-32768, Math.min(32767, Math.round(s * 32767)))
    this.onSegment(out)
  }

  private reset() {
    this.frames = []
    this.speechMs = 0
    this.silenceMs = 0
  }
}

// Przepróbkowanie z częstotliwości karty dźwiękowej (zwykle 48 kHz) do 16 kHz: średnia z okna.
// Ze stanem między porcjami (Web Audio daje po 128 próbek), żeby nie gubić ułamków próbek na granicach.
export class Downsampler {
  private ratio: number
  private carry: number[] = []

  constructor(fromRate: number) {
    this.ratio = fromRate / RATE
  }

  push(input: Float32Array): Float32Array {
    if (this.ratio === 1) return input
    const buf = this.carry.length ? Float32Array.from([...this.carry, ...input]) : input
    const n = Math.floor(buf.length / this.ratio)
    const out = new Float32Array(n)
    for (let i = 0; i < n; i++) {
      const start = Math.floor(i * this.ratio)
      const end = Math.floor((i + 1) * this.ratio)
      let sum = 0
      for (let j = start; j < end; j++) sum += buf[j]
      out[i] = sum / Math.max(1, end - start)
    }
    this.carry = Array.from(buf.subarray(Math.floor(n * this.ratio)))
    return out
  }
}
