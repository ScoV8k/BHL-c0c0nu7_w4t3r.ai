# Decyzje i użyte zbiory danych
(dopisujemy na bieżąco: co wybraliśmy i dlaczego, skąd dane - wymagane w dokumentacji)

## Etykiety i reguły (branch rules)
- Osie etykiet są w `backend/config/labels.yaml` (jedno źródło prawdy dla basal-omni, API i silnika). Dodane osie:
  kategoria_krytyczna, uwiezieni, zagrozenie_narasta, osoby_wrazliwe, zagrozenie_dodatkowe, utrudniony_dojazd,
  adres_niepewny, potrzebny_sprzet. Powód: scenariusze powodziowe (odcięci przez wodę, piwnica z prądem, niepewny adres).
- Reguły biznesowe (punkty, progi, reguły twarde, blokady wolontariuszy, okna krytyczne, prędkości, jednostki)
  są w `backend/config/rules.yaml`. Silnik: `backend/app/rules.py`, zwykły kod, błędna konfiguracja wywala się przy starcie.
- Okno krytyczne dla `utoniecie` (5 min) to nasza propozycja, do akceptacji zespołu.
- Wartość `potrzebne_rece`: "mało" / "dużo" (z polskimi znakami, jak w dokumentacji i seedzie).
