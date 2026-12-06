import * as React from "react"

// true przez chwilę po zmianie wartości: podświetla to, co właśnie zmieniło AI (rozmowa na żywo).
// value ma być prosta (string/liczba), żeby porównanie działało.
export function useFlash(value: string | number) {
  const [flash, setFlash] = React.useState(false)
  const prev = React.useRef(value)
  React.useEffect(() => {
    if (prev.current === value) return
    prev.current = value
    setFlash(true)
    const t = window.setTimeout(() => setFlash(false), 1600)
    return () => window.clearTimeout(t)
  }, [value])
  return flash
}
