# Dashboard (React + TS, mapa OSM) - utworzyć: npm create vite@latest .

## Uruchomienie

```
npm install
npm run dev        # http://localhost:5173
```

## Mapa offline (Warszawa)

Mapa nie korzysta z internetu. Podkład to jeden plik `public/map/warszawa.pmtiles`
(wektorowy, ten sam plik dla trybu jasnego i ciemnego), rysowany przez `protomaps-leaflet`.
Plik nie jest w repo (jest duży) - trzeba go wygenerować raz, zanim zniknie internet:

1. Pobierz narzędzie `pmtiles` (go-pmtiles) dla swojego systemu:
   https://github.com/protomaps/go-pmtiles/releases i dodaj je do PATH.
2. W folderze `dashboard/` uruchom: `npm run map:extract`
   (wycina Warszawę z publicznego pliku całego świata, dane OpenStreetMap).

Źródło danych: OpenStreetMap (ODbL), paczka Protomaps Basemap - wpisać do docs/DECISIONS.md.
