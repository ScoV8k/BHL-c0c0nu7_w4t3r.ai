import * as React from "react"
import L from "leaflet"
import { MapContainer, Marker, ZoomControl, useMap } from "react-leaflet"

import { OfflineBaseLayer } from "@/components/offline-base-layer"
import { useTheme } from "@/components/theme-provider"
import {
  PRIORITY_STYLE,
  UNIT_STATUS_LABEL,
  UNIT_TYPE_LABEL,
  type Incident,
  type Unit,
} from "@/data/incidents"

const WARSAW: [number, number] = [52.2397, 21.0122]
// Zasięg wyciętego pliku mapy (ten sam bbox co w skrypcie map:extract).
const WARSAW_BOUNDS: [[number, number], [number, number]] = [[52.09, 20.85], [52.37, 21.28]]

function pinIcon(incident: Incident, selected: boolean) {
  const s = PRIORITY_STYLE[incident.priority.value]
  return L.divIcon({
    className: "",
    iconSize: [120, 56],
    iconAnchor: [60, 52],
    html: `<div class="incident-pin${selected ? " incident-pin--selected" : ""}" style="--pin:${s.color};--pin-text:${s.text}">
      <span class="incident-pin__label">#${incident.id}</span>
      <span class="incident-pin__dot"></span>
    </div>`,
  })
}

const UNIT_LETTER: Record<Unit["type"], string> = { karetka: "K", straz: "S", policja: "P" }

function unitIcon(unit: Unit) {
  return L.divIcon({
    className: "",
    iconSize: [26, 26],
    iconAnchor: [13, 13],
    html: `<div class="unit-pin unit-pin--${unit.status}">${UNIT_LETTER[unit.type]}</div>`,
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
  units,
  selectedId,
  onSelect,
}: {
  incidents: Incident[]
  units: Unit[]
  selectedId: number | null
  onSelect: (id: number) => void
}) {
  const selected = incidents.find((i) => i.id === selectedId) ?? null
  const { resolvedTheme } = useTheme()

  return (
    <MapContainer center={WARSAW} zoom={12} minZoom={10} maxZoom={17} maxBounds={WARSAW_BOUNDS} zoomControl={false} scrollWheelZoom className="h-full w-full">
      <OfflineBaseLayer flavor={resolvedTheme} />
      <ZoomControl position="bottomright" />
      <FocusSelected incident={selected} />
      {units.map((unit) => (
        <Marker
          key={unit.id}
          position={[unit.lat, unit.lon]}
          icon={unitIcon(unit)}
          title={`${UNIT_TYPE_LABEL[unit.type]} ${unit.id}: ${UNIT_STATUS_LABEL[unit.status]}`}
          keyboard={false}
        />
      ))}
      {incidents.filter((i) => i.located !== false).map((incident) => {
        const isSelected = incident.id === selectedId
        return (
          <Marker
            key={incident.id}
            position={[incident.lat, incident.lon]}
            icon={pinIcon(incident, isSelected)}
            zIndexOffset={isSelected ? 1000 : 0}
            title={`Zgłoszenie #${incident.id}, ${incident.priority.value}: ${incident.short}`}
            eventHandlers={{ click: () => onSelect(incident.id) }}
          />
        )
      })}
    </MapContainer>
  )
}
