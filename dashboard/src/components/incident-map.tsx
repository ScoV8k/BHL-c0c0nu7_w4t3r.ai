import * as React from "react"
import L from "leaflet"
import { MapContainer, Marker, TileLayer, ZoomControl, useMap } from "react-leaflet"

import { useTheme } from "@/components/theme-provider"
import { PRIORITY_STYLE, type Incident } from "@/data/incidents"

const WARSAW: [number, number] = [52.2397, 21.0122]

// UWAGA: kafelki z internetu tylko na czas developmentu.
// Docelowo (blackout) oba URL-e wskażą lokalnie serwowane zestawy kafelków Warszawy (jasny i ciemny).
const TILES = {
  light: {
    url: "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  },
  dark: {
    url: "https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png",
    attribution:
      '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> &copy; <a href="https://carto.com/attributions">CARTO</a>',
  },
}

function pinIcon(incident: Incident, selected: boolean) {
  const s = PRIORITY_STYLE[incident.priority]
  return L.divIcon({
    className: "",
    iconSize: [120, 56],
    iconAnchor: [60, 52],
    html: `<div class="incident-pin${selected ? " incident-pin--selected" : ""}" style="--pin:${s.color};--pin-text:${s.text}">
      <span class="incident-pin__label">#${incident.id} <small>${incident.priority}</small></span>
      <span class="incident-pin__dot"></span>
    </div>`,
  })
}

// Przesuwa mapę do wybranego zgłoszenia (np. po kliknięciu karty na liście).
function FocusSelected({ incident }: { incident: Incident | null }) {
  const map = useMap()
  React.useEffect(() => {
    if (!incident) return
    map.flyTo([incident.lat, incident.lon], Math.max(map.getZoom(), 13), { duration: 0.6 })
  }, [incident?.id]) // eslint-disable-line react-hooks/exhaustive-deps
  return null
}

export function IncidentMap({
  incidents,
  selectedId,
  onSelect,
}: {
  incidents: Incident[]
  selectedId: number | null
  onSelect: (id: number) => void
}) {
  const selected = incidents.find((i) => i.id === selectedId) ?? null
  const { resolvedTheme } = useTheme()
  const tiles = TILES[resolvedTheme]

  return (
    <MapContainer center={WARSAW} zoom={12} zoomControl={false} scrollWheelZoom className="h-full w-full">
      {/* key wymusza podmianę warstwy przy zmianie motywu */}
      <TileLayer key={resolvedTheme} url={tiles.url} attribution={tiles.attribution} />
      <ZoomControl position="bottomright" />
      <FocusSelected incident={selected} />
      {incidents.map((incident) => {
        const isSelected = incident.id === selectedId
        return (
          <Marker
            key={incident.id}
            position={[incident.lat, incident.lon]}
            icon={pinIcon(incident, isSelected)}
            zIndexOffset={isSelected ? 1000 : 0}
            title={`Zgłoszenie #${incident.id}, ${incident.priority}: ${incident.short}`}
            eventHandlers={{ click: () => onSelect(incident.id) }}
          />
        )
      })}
    </MapContainer>
  )
}
