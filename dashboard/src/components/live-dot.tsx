// Pulsująca czerwona kropka: rozmowa wciąż trwa, pola mogą się jeszcze zmienić.
export function LiveDot() {
  return (
    <span className="relative flex size-2 shrink-0" role="img" title="Rozmowa trwa" aria-label="rozmowa trwa">
      <span className="absolute inline-flex size-full animate-ping rounded-full bg-red-500 opacity-75" />
      <span className="relative inline-flex size-2 rounded-full bg-red-600" />
    </span>
  )
}
