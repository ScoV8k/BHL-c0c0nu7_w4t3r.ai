# Decyzje i użyte zbiory danych
(dopisujemy na bieżąco: co wybraliśmy i dlaczego, skąd dane - wymagane w dokumentacji)

## Dashboard (rola D), 2026-12-06

### Dane
- Mapa Warszawy offline: OpenStreetMap (licencja ODbL) przez Protomaps Basemap, wycięty plik PMTiles
  `dashboard/public/map/warszawa.pmtiles` (bbox 20.85,52.09,21.28,52.37, zoom do 15).
- Zgłoszenia, jednostki i 12 wolontariuszy w dashboardzie: dane syntetyczne, napisane ręcznie.
- Rozmowy demo (sceny A i B/C) i rejestracja SMS: skrypty napisane ręcznie, symulują wynik Whispera,
  basal-omni i agenta (nie są prawdziwym wynikiem modeli).

### Założenia, których dokumentacja nie rozstrzyga (do potwierdzenia przez zespół)
- Aktywacja wolontariusza: profil „oczekuje” zmienia się na „aktywny” automatycznie po zgodzie
  i ukończonym quizie. Operator wolontariuszy tylko ogląda (profil zakłada i zmienia agent).
- Poziom zaufania: nowy wolontariusz z SMS-a ma zaufanie „niskie”; deklaracje z quizu
  (np. zawód) go nie podnoszą, bo nie da się ich sprawdzić. Wyższe zaufanie po wykonanych zadaniach.
- Rejon wolontariusza: wyciągany przez LLM z odpowiedzi otwartej (quiz nie ma pytania o rejon).
- Czas dojazdu w symulacji: wolna karetka 6 min, wszystkie zajęte 28 min (dokumentacja podaje wzór,
  w demo wystarczają dwie stałe). Na prezentacji mówimy, że to symulacja.
- Silnik reguł w `dashboard/src/sim/rules.ts` to zastępstwo modułu C na potrzeby demo dashboardu.
