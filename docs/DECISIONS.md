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
- Przegląd reguł na nagraniach R1-R8: usunięto `gorsza` z `kategoria_krytyczna` (niepewna kategoria wymuszała P1),
  `uwiezieni=tak` blokuje wolontariuszy, +1 pkt za `skutki_zywiolu`, dziecko odcięte przez narastające zagrożenie = P1,
  6+ poszkodowanych w żywiole = straż (nie 2 karetki), brak jednostki domyślnej dla P4.
- Otwarte: `zagrozenie_dodatkowe=prad` blokuje wolontariuszy (R2 wychodzi jako tylko służby). Skrypt nagrań numeruje "opcje"
  inaczej niż dokumentacja (tam 1 = tylko służby, w dokumentacji 1 = tylko wolontariusze) - ujednolicić.

- Nazewnictwo (rules): osie, wartości, rodzaje i umiejętności po angielsku, jak w `basal/classify.py`; tak/nie to `true`/`false`.
  Nowe osie: `critical_condition` (`none`, `cardiac_arrest`, `heart_attack_or_collapse`, `injury_without_bleeding`, `drowning`),
  `trapped`, `escalating`, `vulnerable_people` (`none`, `child`, `senior`, `disability_or_illness`), `extra_hazard`
  (`none`, `electricity`, `gas`, `chemicals`, `structural`), `access_blocked`, `address_uncertain`, `equipment_needed`
  (`none`, `pump`, `boat`, `car`, `stretcher`). Klucze strukturalne YAML silnika (`punkty`, `progi`, `jesli`...) zostały po polsku.
