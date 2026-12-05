c0c0nu7_w4t3r.ai — dokumentacja projektowa (BHL 2026)
Dec 5, 2026 · @Mikolaj
Lokalny system AI, który porządkuje zgłoszenia w kryzysie i koordynuje wolontariuszy. AI proponuje, decyzje zatwierdza człowiek.
Definicja problemu
Podczas sytuacji kryzysowych gwałtownie wzrasta liczba zgłoszeń kierowanych do służb ratunkowych. Ich natłok utrudnia szybką ocenę sytuacji i właściwą priorytetyzację interwencji. Ograniczone zasoby i możliwości operacyjne służb sprawiają, że nie wszystkie zgłoszenia mogą zostać obsłużone na czas, a część osób pozostaje bez niezbędnej pomocy.
Jednocześnie duża liczba obywateli jest gotowa nieść pomoc, ale brakuje skutecznego mechanizmu koordynowania ich działań i kierowania wsparcia tam, gdzie jest najbardziej potrzebne.
Proponowane rozwiązanie
Lokalny system AI wspierający zarządzanie zgłoszeniami i koordynację wolontariuszy podczas sytuacji kryzysowych.
System składa się z modułu analizy zgłoszeń, modułu zarządzania incydentami oraz modułu koordynacji wolontariuszy.
Funkcjonalności główne
Funkcjonalność
Opis
Jaki problem rozwiązuje?
Speech-to-text
Automatyczna transkrypcja rozmów na tekst.
Ogranicza konieczność ręcznego przepisywania informacji przez operatora i przyspiesza rejestrowanie zgłoszeń.
Ekstrakcja informacji ze zgłoszenia
Automatyczne rozpoznawanie rodzaju zagrożenia, lokalizacji, liczby poszkodowanych, skali zdarzenia i innych istotnych informacji.
Przyspiesza strukturyzowanie zgłoszeń i ułatwia ich dalszą analizę.
Łączenie podobnych zdarzeń (Incident Deduplication)
Wykrywanie zgłoszeń opisujących to samo zdarzenie, nawet jeśli pochodzą od różnych osób i zawierają nieco inne informacje.
Zapobiega wielokrotnemu rejestrowaniu tego samego incydentu i poprawia obraz sytuacji.
Dynamiczna priorytetyzacja zgłoszeń
Ocena pilności zdarzeń na podstawie zagrożenia życia, liczby poszkodowanych, rodzaju zagrożenia i dostępnych informacji.
Pomaga operatorom identyfikować zdarzenia wymagające najszybszej reakcji.
Zarządzanie incydentami
Tworzenie i aktualizowanie centralnego rekordu zdarzenia zawierającego powiązane zgłoszenia, lokalizację, priorytet i status.
Zapewnia wspólny obraz sytuacji i zapobiega rozproszeniu informacji.
Przydzielanie wolontariuszy
Dopasowywanie ochotników do zadań na podstawie kompetencji, dostępności, lokalizacji i wymagań bezpieczeństwa.
Pozwala efektywniej wykorzystywać dostępne zasoby ludzkie.
Ręczne zarządzanie statusem zgłoszenia
Operator może zmieniać status incydentu, np. Nowe, W analizie, Przydzielone, W trakcie realizacji, Zakończone.
Zapewnia kontrolę nad przebiegiem obsługi zdarzenia.
Potwierdzanie realizacji zadań
Wolontariusz potwierdza rozpoczęcie i zakończenie zadania lub zgłasza problem wymagający eskalacji.
Pozwala monitorować rzeczywisty postęp działań i reagować na sytuacje, w których pomoc nie została zrealizowana.

Liczba przydzieonych wolontariuszy będzie równa temu jaka jest decyzja przydzielenia LLMa..
Funkcjonalności dodatkowe
Funkcjonalność
Opis
Jaki problem rozwiązuje?
Interaktywna mapa zdarzeń
Wizualizacja wszystkich incydentów, ich lokalizacji, priorytetów i statusów. Możliwość ręcznej edycji danych przez operatora.
Ułatwia orientację przestrzenną i identyfikowanie obszarów szczególnie dotkniętych kryzysem.
Wykrywanie niespójności w zgłoszeniach
Identyfikowanie sprzecznych informacji, np. różnych lokalizacji tego samego zdarzenia, niemożliwych danych lub rozbieżności w opisach.
Pozwala szybciej wychwycić błędy i niepewne informacje.
AI Operator Assistant
Agent sugeruje operatorowi dodatkowe pytania, które warto zadać zgłaszającemu, aby uzupełnić brakujące informacje.
Ogranicza ryzyko pominięcia istotnych danych podczas rozmowy.
Generowanie instrukcji postępowania
Na podstawie rodzaju zdarzenia system może przygotować krótką instrukcję dla zgłaszającego lub wolontariusza, korzystając z lokalnej bazy zatwierdzonych procedur.
Umożliwia przekazywanie uporządkowanych informacji osobom znajdującym się w pobliżu zdarzenia.
Automatyczne powiadomienia
Informowanie wolontariuszy o dostępnych zadaniach w ich okolicy, a operatorów o zmianach statusów i eskalacji.
Przyspiesza komunikację i koordynację działań.



















Notatki: agent podpowiada o co dopytać się dzwoniącego; mapa zdarzeń z możliwością edycji.
Workflow aplikacji
Sytuacja kryzysowa generuje dużo zgłoszeń do służb na 112.
Przyjęcie zgłoszenia (Operator 112).
Whisper
LLM Data Clean
skrócenie tekstu
oczyszczenie z szumu/śmieci
podsumowanie lokalizacja
Basal-omni (etykiety, z LLM skracającego do dashboardu dla operatora oraz do IM Agent)
Incident Management Agent:
Łączenie podobnych zgłoszeń
Zarządzanie zasobami - odpytanie bazy o użytkowników blisko zadanej lokalizacji dopasowanie ich na podstawie ich opisów losowo wybranie X*4 (gdzie X to liczba potrzebnych) i wybranie najlepszych X ochotników)
Zaproponowanie rozwiązania do GUI - przesłanie do GUI i aktualizacja
Zarządzanie statusem zgłoszeń
Obsługa zdarzenia (W agencie):
Opcja 1: Obsługa zdarzenia przez służby przy wysokim priorytecie.
Opcja 2: Obsługa zdarzenia przez służby ze wsparciem wolontariuszy o prawidłowym profilu.
Opcja 3: Obsługa zdarzenia przez wolontariuszy przy niskim priorytecie i prawidłowym profilu.
Monitoring i aktualizacja dashboardu i bazy
Workflow wolontariusza
Wysyła SMS/dzwoni na dedykowany numer.
Wypełnia krótką ankietę: profil i lokalizacja.
W przypadku zdarzenia w pobliżu dostaje informację SMS z wytycznymi.
Potwierdza uczestnictwo.
Potwierdza zakończenie lub zgłasza eskalację.
Zakres MVP (demo)
Na demo działa jeden pełny przebieg: rozmowa → incydent z priorytetem → zatwierdzenie przez koordynatora → SMS do wolontariuszy → potwierdzenie zakończenia. Scenariusz: powódź, około 30 zgłoszeń w 20 minut (w tym duplikaty i sprzeczne lokalizacje), 12 wolontariuszy.
Must: speech-to-text, ekstrakcja, deduplikacja, priorytet z uzasadnieniem, statusy, przydział wolontariuszy, symulator SMS, potwierdzenia.
Should: mapa, AI Operator Assistant, timeout i zastępstwo.
Tylko slajd: integracja z CPR, prawdziwa bramka SMS, weryfikacja tożsamości wolontariuszy.
Kto decyduje: AI czy człowiek
Podniesienie priorytetu może być automatyczne. Każde obniżenie ryzyka i każde wysłanie ludzi wymaga człowieka.
Akcja
AI / system
Człowiek
Transkrypcja, ekstrakcja pól
wykonuje
operator poprawia
Scalenie zgłoszeń
proponuje; scala sam przy wysokiej pewności
koordynator zatwierdza przy niskiej pewności lub P1
Podniesienie priorytetu
wykonuje
—
Obniżenie priorytetu, wybór opcji 1/2/3
proponuje z uzasadnieniem
koordynator zatwierdza
Wysłanie wolontariuszy
Sprawy zawierające wolontariuszy
-
Zamknięcie incydentu
Sprawy tylko wolontariusz
Sprawy zawierające służby


Kluczowe reguły
Progi to wartości startowe do kalibracji na danych testowych.
Priorytet
Kiedy
Domyślna opcja
P1
Bezpośrednie zagrożenie życia teraz
1: tylko służby
P2
Zagrożenie życia lub zdrowia w ciągu godzin, osoby szczególnie narażone
2: służby + wolontariusze
P3
Zagrożenie mienia lub warunków bytowych
3: wolontariusze
P4
Prośba o informację lub wsparcie
3: wolontariusze


Kryteria (pytania do modelu)
#
Pytanie
Typ odpowiedzi
1
Czy jest bezpośrednie zagrożenie życia teraz?
tak / nie + p
2
Czy ktoś jest nieprzytomny, nie oddycha albo mocno krwawi?
tak / nie + p
3
Czy ktoś jest uwięziony lub odcięty w niebezpiecznym miejscu (woda, budynek, winda)?
tak / nie + p
4
Rodzaj zagrożenia
enum: woda, ogień/dym, gaz, prąd, zawalenie, medyczne, brak zaopatrzenia, mienie, informacja
5
Liczba osób poszkodowanych lub zagrożonych
enum: 0, 1, 2–4, 5+, nieznana
6
Czy są osoby szczególnie narażone (dziecko, senior, niepełnosprawność, ciąża, choroba wymagająca leków)?
tak / nie + p
7
Czy sytuacja się pogarsza (np. woda rośnie)?
tak / nie / nieznane
8
Kiedy może dojść do szkody?
enum: teraz, w ciągu godzin, brak bezpośredniego zagrożenia
9
Czego potrzeba?
enum: ratunek, pomoc medyczna, ewakuacja, zaopatrzenie, zabezpieczenie mienia, informacja
10
Czy zgłaszający jest na miejscu?
tak / nie






Brak danych nigdy nie obniża priorytetu. Trafia do sugerowanych pytań.
Deduplikacja: do 300 m, do 60 minut, zgodny typ zagrożenia; scalenie można cofnąć.
Nadprzydział: zaproszenia = potrzebna liczba osób × 1,5, wysyłane falami od najbliższych.
Zakazane dla wolontariuszy: wejście do nurtu lub wody powyżej kolan, uszkodzone budynki, gaszenie, sieci energetyczne i gaz, transport rannych. Listę trzeba skonsultować z ratownikiem.
Komendy SMS: START, TAK, NIE, JESTEM, KONIEC, POMOC, STOP. Odpowiedź z niezarejestrowanego numeru niczego nie zmienia.
Stany zadania wolontariusza

stany przydziału · 7 stanów, komendy SMS
Brak odpowiedzi w ciągu 10 minut uruchamia kolejną falę zaproszeń i propozycję zastępstwa.
Ryzyka
AI Act: system oceniający i klasyfikujący zgłoszenia alarmowe należy do kategorii wysokiego ryzyka (załącznik III, pkt 5(d), źródło). Odpowiedź: nadzór człowieka, uzasadnienia, audit log.
RODO: lokalizacja, dane o zdrowiu i numery telefonów. Odpowiedź: przetwarzanie lokalne, minimum pól, zgoda w ankiecie.
Bezpieczeństwo wolontariuszy: lista zadań zakazanych, komenda POMOC, instrukcje tylko z zatwierdzonych procedur.
Awaria AI: formularz ręczny; reguły priorytetu i deduplikacji działają bez modelu.
