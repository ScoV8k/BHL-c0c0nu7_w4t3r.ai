# Dashboard (React + TS, mapa OSM) - utworzyć: npm create vite@latest .

## Uruchomienie

```
npm install
npm run dev        # http://localhost:5173
```

## Mapa offline (Warszawa)

Mapa nie korzysta z internetu. Podkład to jeden plik `public/map/warszawa.pmtiles`
(wektorowy, ten sam plik dla trybu jasnego i ciemnego), rysowany przez `protomaps-leaflet`.
Plik jest w repo (ok. 61 MB), więc po `git pull` mapa działa od razu.
Aby wygenerować go od nowa (np. nowsze dane lub inny obszar):

1. Pobierz narzędzie `pmtiles` (go-pmtiles) dla swojego systemu (Windows na Intel/AMD: `Windows_x86_64`, nie `arm64`):
   https://github.com/protomaps/go-pmtiles/releases i wypakuj `pmtiles.exe` do `dashboard/`.
2. W folderze `dashboard/` uruchom: `./pmtiles.exe extract https://build.protomaps.com/20261205.pmtiles public/map/warszawa.pmtiles --bbox=20.85,52.09,21.28,52.37 --maxzoom=15` (ok. 60 MB, ~1 min)
   (wycina Warszawę z publicznego pliku całego świata, dane OpenStreetMap).

Źródło danych: OpenStreetMap (ODbL), paczka Protomaps Basemap - wpisać do docs/DECISIONS.md.
