# Instrukcja implementacji · Symulator negocjacji z analitykiem LLM

Zbuduj lokalną aplikację do modelowania interakcji dwóch stron o różnych interesach. Obie strony prowadzą dialog autonomicznie. Trzeci agent, analityk, obserwuje rozmowę i przewiduje jej dalszy przebieg. Dostarcz działające demo po polsku oraz powtarzalną procedurę eksperymentu z mierzalnymi wynikami. Zacznij od sprawdzenia repozytorium i wykorzystaj jego istniejącą strukturę oraz konwencje.

## 1. Przebieg demonstracji

1. Użytkownik wybiera zapisany scenariusz „Reklamacja pasażera”, modyfikuje warunki początkowe lub tworzy własny scenariusz. Może zapisać zmiany w szablonie albo utworzyć kopię.
2. Użytkownik rozpoczyna nową symulację. System utrwala konfigurację przebiegu. Od tej chwili użytkownik jest obserwatorem. Może sterować tempem oraz zlecać prognozy. Całą treść wypowiedzi i wszystkie decyzje generują agenci.
3. Kliknięcie **Następna tura** generuje dokładnie jeden ruch jednej strony. Strony wypowiadają się naprzemiennie. Scenariusz określa, kto zaczyna.
4. Po ukończonej turze użytkownik może kliknąć **Prognozuj dalszy przebieg**. Analityk ocenia przyszłe ruchy z bieżącego punktu rozmowy. Backend zapisuje prognozę przed kolejnym ruchem. Licznik tur i stan negocjacji pozostają w tym samym punkcie.
5. Użytkownik uruchamia kolejny ruch. Na drzewie wcześniejszej prognozy aplikacja wyróżnia akcję, którą agent rzeczywiście wykonał. Po następnym ruchu może też wyróżnić drugi poziom.
6. **Uruchom automatycznie** powtarza tę samą operację tury. Po każdej turze, po której rozmowa może trwać dalej, zapisuje prognozę przed rozpoczęciem następnej. Można wstrzymać automat między operacjami i kontynuować ręcznie. Przy przełączeniu trybu wykorzystaj już zapisaną prognozę bieżącego punktu.
7. Po zakończeniu użytkownik otwiera historię, wybiera przebieg i turę, czyta ówczesną prognozę oraz widzi rzeczywisty ciąg dalszy. Jeśli dla danej tury użytkownik pominął prognozę, pokaż tę informację. W historii wyświetlaj zapisane wyniki.

## 2. Scenariusze, role i decyzje

Formularz scenariusza obejmuje nazwę, publiczny opis sytuacji i warunki początkowe, publiczne nazwy i role dwóch stron, prywatne cele i informacje każdej strony, stronę rozpoczynającą oraz limit tur. Reguły symulacji mają działać również po zastąpieniu pasażera i linii przez np. dwa zespoły dzielące czas GPU.

Przygotuj przykładową fikcyjną reklamację. Publicznie wiadomo, że lot był opóźniony, a pasażer złożył reklamację. Prywatnie pasażer preferuje przelew i może zaakceptować 300 zł. Linia preferuje voucher i ma upoważnienie do zaoferowania przelewu do 350 zł. To dane demonstracyjne, które użytkownik może edytować. Nie wpisuj przebiegu ani wyniku negocjacji w kod.

| Rola | Co otrzymuje przy wywołaniu modelu |
|---|---|
| Aktualny uczestnik | Publiczne warunki i role, dotychczasowe publiczne ruchy, aktualna oferta oraz własne prywatne cele i informacje. |
| Analityk | Publiczne warunki, role, aktualna oferta, publiczna historia do wskazanej tury włącznie i informacja, kto wykona kolejny ruch. |
| Obserwator | Formularz konfiguracji, dialog, stan przebiegu, prognozy i wyniki. Sterowanie symulacją odbywa się przyciskami. |

Buduj wejścia ról z jawnie wybranych pól. Prognozy analityka trzymaj poza historią dostępną obu stronom. Prywatna informacja staje się publiczna dopiero w zakresie, w jakim agent ujawnił ją w wypowiedzi.

Każdy ruch ma **jedną główną akcję** ze wspólnego katalogu i naturalną publiczną wypowiedź. Użyj stabilnych identyfikatorów, np. `offer`, `counteroffer`, `accept`, `ask`, `inform`, `end_talks`. Dla propozycji i kontrofery zapisz warunki oferty w formie pozwalającej obsłużyć zarówno pieniądze, jak i np. godziny dostępu do klastra. Akceptacja wskazuje identyfikator aktywnej oferty drugiej strony. Kontroferta zastępuje poprzednią ofertę. Pytanie lub udzielenie informacji samo w sobie nie zamyka oferty. Wyświetlaj publiczny tekst i etykietę akcji. Waliduj odpowiedź modelu przed zapisem.

Backend wyznacza wynik z zatwierdzonych działań. Akceptacja aktywnej oferty kończy przebieg **porozumieniem**. Jawne wycofanie się kończy go **zakończeniem bez ugody**. Wyczerpanie limitu tur to osobny wynik **osiągnięto limit**. Jeśli ostatni dozwolony ruch przyniósł porozumienie lub wycofanie, zapisz ten rzeczywisty wynik. Awaria dostawcy nie jest zakończeniem negocjacji.

## 3. Implementacja

- **Backend:** Python, FastAPI, Pydantic, LangChain i LangGraph. W LangGraph wykorzystaj wspólny węzeł uczestnika z profilem aktualnej strony. Graf ma obsłużyć wybór mówcy, wygenerowanie ruchu, walidację, zapis i sprawdzenie zakończenia. Prognoza to osobny węzeł wywoływany dla utrwalonej granicy tury. Zapewnij punkt zatrzymania po jednym ruchu i wspólną implementację przejść dla trybów ręcznego i automatycznego.
- **Model:** domyślnie rzeczywiste API Gemini. Wybierz dostępny model obsługujący wymagany format odpowiedzi i wpisz konkretny identyfikator do przykładowej konfiguracji. Wszystkie role pobierają model z jednej fabryki klientów LangChain. Po zainstalowaniu integracji i ustawieniu odpowiednich kluczy zmiana jednej wartości `LLM_MODEL` w ustawieniach, np. w formacie `dostawca:model`, ma wystarczyć do podmiany modelu. Klucz Gemini jest sekretem backendu. Do testów wstrzykuj deterministycznego klienta zastępczego.
- **SQLite:** zapisz szablony scenariuszy, niezmienne kopie konfiguracji poszczególnych przebiegów, tury, oferty, prognozy i wyniki eksperymentu. Utrwal identyfikator modelu, parametry generacji i wersję promptów. Edycja szablonu wpływa na nowo tworzone przebiegi. Odświeżenie przeglądarki i restart backendu mają pozwalać odtworzyć historię oraz wznowić niedokończony przebieg od ostatniej ukończonej operacji.
- **Frontend:** Vue 3.5, TypeScript i Vue Flow do wizualizacji drzewa. Przygotuj edytor scenariuszy, widok symulacji i historię. W widoku symulacji pokaż dialog, czyja jest kolej, sterowanie, wybraną turę i powiązane drzewo. Backend może przesyłać ukończone tury i prognozy przez SSE. Po ponownym połączeniu frontend odczytuje aktualny stan z API.
- **Spójność:** jeden przebieg może wykonywać tylko jedną operację zmieniającą jego stan naraz. Powiąż żądania z numerem oczekiwanej tury i identyfikatorem operacji. Podwójne kliknięcie, ponowienie żądania lub równoczesna praca automatu nie mogą dopisać drugiego ruchu za tę samą stronę. Ogranicz ponowienia po błędzie dostawcy lub błędnej strukturze odpowiedzi. Po ich wyczerpaniu pokaż, która operacja wymaga ponowienia. Już zapisane ruchy i prognozy zachowaj.

## 4. Kontrakt prognozy

Korzeń oznacza stan po konkretnej turze. Pierwszy poziom opisuje możliwe akcje następnej strony, drugi poziom możliwe odpowiedzi przeciwnika pod warunkiem wykonania akcji rodzica. Użyj tych samych identyfikatorów akcji w prognozie i w rzeczywistych ruchach. Jeden węzeł zawiera przewidywanego mówcę, akcję, krótki opis możliwego rozwoju, prawdopodobieństwo warunkowe oraz krótkie uzasadnienie oparte na publicznych przesłankach.

Dla każdego rozwiniętego węzła rozdziel 100% prawdopodobieństwa między dopuszczalne akcje, po jednej pozycji na kategorię. Waliduj skończone wartości od 0 do 1 i sumę z tolerancją numeryczną. Akcje kończące rozmowę są liśćmi. Horyzont przytnij do pozostałego limitu tur. Jeśli użytkownik kliknie ponownie prognozę tego samego typu dla tej samej tury, zwróć utrwalony wynik.

W interfejsie odróżnij prawdopodobieństwo warunkowe od prawdopodobieństwa całej ścieżki. Jeśli analityk daje kontrofertom 60%, a następnie akceptacji po kontrofercie 50%, prawdopodobieństwo całej ścieżki wynosi 30%. Podświetlenie sprawdza **zgodność kategorii akcji**. Przewidziana kwota lub treść wypowiedzi może różnić się od rzeczywistej. Podpisz procenty jako prognozy analityka dotyczące zachowania symulowanych agentów.

## 5. Eksperyment

Zbadaj, czy publiczna historia rozmowy poprawia przewidywanie kolejnej decyzji. Przygotuj uruchamialny skrypt lub polecenie CLI z parametrami scenariusza, liczby przebiegów i limitu tur. Porównuj dwie prognozy dla **tego samego punktu i tego samego faktycznego następnego ruchu**.

| Wariant | Wejście analityka |
|---|---|
| A · bez historii | Publiczny stan początkowy, role, kolejny mówca i wspólny katalog akcji. |
| B · z historią | Te same dane oraz dotychczasowe publiczne ruchy i wynikający z nich publiczny stan, w tym aktualna oferta. |

Utrzymaj ten sam model, parametry, definicje akcji i schemat odpowiedzi. W wariancie A pomiń także pola pochodne ujawniające historię, np. treść aktualnej oferty i dynamiczną listę dostępnych ruchów. Do porównania sprowadź oba rozkłady pierwszego poziomu do wspólnego katalogu akcji, z zerem dla akcji pominiętych jako niemożliwe. Obie prognozy utrwal przed wygenerowaniem ruchu uczestnika. Wykorzystaj zwykłą prognozę B, jeśli już istnieje. Do obliczenia wskaźników w obu wariantach wystarczy pierwszy poziom drzewa.

Raportuj liczbę przebiegów i kompletnych par prognoz, liczbę przypadków pominiętych z powodu błędu, odsetek trafień najprawdopodobniejszej akcji oraz średnie prawdopodobieństwo przypisane faktycznie wybranej akcji. Rozstrzygaj remisy według stałej, opisanej kolejności. Pokaż wartości dla A i B i różnicę B − A. Przykład kontroli obliczeń: dla faktycznej kontroferty, której A przypisał 0,25, a B 0,60, różnica dla tej obserwacji wynosi +0,35. Zachowaj wyniki per tura z identyfikatorem przebiegu, aby można było przejść od zbiorczej tabeli do konkretnego dialogu.

## 6. Odbiór

- [ ] Z czystej bazy można uruchomić fikcyjną reklamację i własny scenariusz z innymi rolami. Po edycji szablonu stary przebieg pokazuje oryginalną konfigurację.
- [ ] W manualnym demie wykonano sekwencję „ruch → prognoza → ruch”. Prognoza zachowała czas i numer tury, a aplikacja zaznaczyła rzeczywistą akcję na wcześniejszym drzewie.
- [ ] Test z kontrolowanym klientem sprawdza faktyczne wejścia wszystkich ról. Prywatny cel jednej strony trafia wyłącznie do niej. Wcześniejsza prognoza nie trafia do uczestników.
- [ ] Automat obsługuje wszystkie trzy sposoby zakończenia. Testy obejmują podwójne żądanie ruchu oraz awarię prognozy po zapisaniu tury. Ponowienie kończy brakującą operację bez powtórzenia ruchu.
- [ ] Eksperyment daje porównywalną tabelę A/B. Wynik obliczeń sprawdzono na małym przypadku o znanej odpowiedzi.
- [ ] README podaje komendy instalacji, ustawienia klucza i modelu, uruchomienia backendu, frontendu, testów oraz eksperymentu. Podaj krótką ścieżkę demonstracji i miejsce odczytu wyników.
- [ ] Z dostępnym kluczem wykonaj próbę przez Gemini i co najmniej jeden krótki eksperyment. Jeśli środowisko nie udostępnia klucza, zweryfikuj pełny przepływ z klientem testowym, jednoznacznie oznacz źródło wyników i podaj dokładną komendę do próby z Gemini. W końcowym raporcie rozróżnij wykonane sprawdzenia i te wymagające klucza.

Realizuj projekt pionowymi etapami: najpierw jedna zapisana rozmowa uruchamiana ręcznie, potem prognoza z weryfikacją w następnej turze, następnie automat i historia, na końcu seria eksperymentalna. Każdy etap sprawdź przez jego normalny punkt wejścia.
