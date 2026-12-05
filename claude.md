# Projekt: lokalny system AI wspierający operatorów 112 (hackathon BHL 2026)

## Cel
Offline, lokalny system, który wspiera operatora 112 w kryzysie i odciąża go,
przekazując mało ważne zgłoszenia wolontariuszom. Wymagania zadania: lokalny model,
tool calling, lokalne dane lub RAG, agent ACP przez stdio uruchamiany w JetBrains Air
(`~/.jetbrains/acp.json`), dokumentacja ze wskazaniem użytych zbiorów danych.
Termin: niedziela 6.12.2026, praca do 12:00, prezentacja do 11:45.

## Workflow w skrócie
1. Rozmowa 112 jest transkrybowana na żywo (Whisper, fragmentami).
2. Agent (jeden, lokalny LLM) dostaje zdarzenia: fragmenty transkrypcji, SMS obywatela,
   polecenia dyżurnego z Air. Sam wybiera narzędzia w pętli (z limitem kroków).
3. Narzędzia: podsumowanie i wyciąganie pól, klasyfikacja modelem basal-omni
   (etykiety z prawdopodobieństwami), geokodowanie adresu, stan zasobów,
   zapisy zgłoszeń, przydział, wysyłka i zamknięcie.
4. Silnik reguł i przydziału to zwykły kod: maszyny stanów, progi, solver, liczniki jednostek.
5. Zgłoszenia o niskim priorytecie i wysokiej pewności trafiają do wolontariuszy przez SMS.
   Wolontariusz zamyka je SMS-em. Pozostałe zatwierdza człowiek.
6. Wolontariusze rejestrują się SMS-em na osobny numer, agent ich profiluje.
   Ich kanał nigdy nie tworzy zgłoszeń.
7. Dyżurny pracuje przez dashboard (React/TS, mapa OSM) i przez agenta w Air (ACP).

## Zasady, których nie łamać
- Agent decyduje i orkiestruje, kod wykonuje i pilnuje reguł. Żadnego surowego SQL od modelu,
  tylko wąskie, walidowane narzędzia.
- Jedna ścieżka zapisu (API) dla dashboardu i agenta.
- Akcje groźne (wysyłka jednostek, zamknięcie) wymagają zgody człowieka
  (`session/request_permission`). Każde wywołanie narzędzia trafia do dziennika audytowego.
- Wolontariusze nie mają dostępu do narzędzi dyspozytorskich.
- Liczniki jednostek liczy baza, nie model.
- ACP: tylko JSON-RPC na stdout, logi na stderr.

## Stack
Python (backend, agent, potok AI), React + TypeScript (dashboard), SQLite,
lokalne modele przez Ollamę. SMS symulowane. Dane syntetyczne, jedno miasto z OSM.
Budżet pamięci: 16–32 GB, więc małe modele (omni-4b lub 12b, LLM 4–8B, Whisper small lub medium).

## Jak pracować
- To brief, nie specyfikacja. Szczegóły będą się zmieniać, więc proponuj prostsze rozwiązania,
  gdy są lepsze, i zgłaszaj rozbieżności zamiast ślepo realizować.
- Najpierw jeden działający przebieg od początku do końca (transkrypcja, agent, zgłoszenie,
  dashboard), potem rozbudowa.
- Wcześnie przetestuj modele (czas, pamięć, jakość wyboru narzędzi). Jeśli basal-omni
  nie działa, użyj tego samego LLM z wymuszonym JSON-em.
- Małe, niezależne moduły z jasnymi interfejsami, żeby czterech ludzi mogło pracować równolegle.
- Pytaj, gdy decyzja jest nieodwracalna lub dotyka zakresu. W pozostałych sprawach wybierz
  rozsądną opcję i zapisz, co wybrałeś.