import * as React from "react"
import type L from "leaflet"
import { leafletLayer } from "protomaps-leaflet"
import { useMap } from "react-leaflet"

// Mapa Warszawy jako jeden plik wektorowy, serwowany lokalnie z dashboard/public/map/.
// Nie wymaga internetu ani kluczy API. Plik przygotowuje się wcześniej: patrz dashboard/README.md.
export const MAP_FILE_URL = "/map/warszawa.pmtiles"

const ATTRIBUTION =
  '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> · <a href="https://protomaps.com">Protomaps</a>'

export function OfflineBaseLayer({ flavor }: { flavor: "light" | "dark" }) {
  const map = useMap()

  React.useEffect(() => {
    // Ten sam plik, inny styl: jasny lub ciemny wg motywu.
    // Typy protomaps-leaflet nie deklarują, że wynik to warstwa Leaflet (w praktyce to L.GridLayer).
    const layer = leafletLayer({
      url: MAP_FILE_URL,
      flavor,
      lang: "pl",
      attribution: ATTRIBUTION,
    }) as unknown as L.GridLayer
    layer.addTo(map)
    return () => {
      map.removeLayer(layer)
    }
  }, [map, flavor])

  return null
}
