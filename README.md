# Laboratorium negocjacji

Lokalny symulator po polsku. Dwaj agenci prowadzą negocjacje, a trzeci przewiduje ich następne ruchy na podstawie publicznych informacji. Aplikacja zawiera fikcyjny scenariusz **Reklamacja pasażera** i edytor do tworzenia własnych scenariuszy.

## Uruchomienie w Dockerze

Uruchom Docker Desktop lub Docker Engine z Docker Compose. Jeżeli nie masz jeszcze `.env`, skopiuj `.env.example` do `.env` i wpisz klucz Gemini jako `GOOGLE_API_KEY` lub `GEMINI_API_KEY`.

```powershell
docker compose up --build --wait
```

Otwórz [aplikację](http://127.0.0.1:8080/) lub [dokumentację API](http://127.0.0.1:8080/docs). Nginx udostępnia frontend i przekazuje żądania do backendu pod tym samym adresem. Port możesz zmienić przez `APP_PORT` w `.env`. Klucz trafia wyłącznie do kontenera backendu.

Aby uruchomić całą aplikację z klientem testowym bez klucza, ustaw model przed uruchomieniem Compose.

```powershell
$env:LLM_MODEL = 'demo:deterministic'
docker compose up --build --wait
```

Po próbie testowej usuń nadpisanie poleceniem `Remove-Item Env:LLM_MODEL` i ponownie uruchom `docker compose up --wait`, aby wczytać model z `.env`.

Eksperyment uruchom z zakładki **Eksperymenty**. Możesz też uruchomić tę samą serię komendą w kontenerze backendu.

```powershell
docker compose exec backend python -m backend.experiment --scenario reklamacja-pasazera --runs 1 --turn-limit 4
```

SQLite zapisuje dane w wolumenie `sqlite_data`. `docker compose down` zatrzymuje aplikację i zachowuje dane do następnego uruchomienia. Instalacja lokalna korzysta z osobnej bazy w katalogu `data/`.

## Instalacja lokalna

Potrzebujesz Pythona 3.13, `uv` oraz Node.js 22.12+ z npm. Przykłady poleceń są dla PowerShella. Uruchom je w katalogu projektu.

```powershell
uv sync --locked --python 3.13
npm.cmd --prefix frontend ci
Copy-Item .env.example .env
```

W pliku `.env` wpisz klucz Gemini w `GOOGLE_API_KEY` lub `GEMINI_API_KEY`. Domyślny model to `LLM_MODEL=google_genai:gemini-3.5-flash-lite`. Klucz odczytuje backend. [Dokumentacja modeli i cen Gemini](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.5-flash-lite)

Jeśli używasz innego dostawcy, zainstaluj jego integrację LangChain, ustaw klucz dostawcy w środowisku backendu i zmień `LLM_MODEL` na `dostawca:model`. Wybrany model musi obsługiwać odpowiedzi strukturalne. Identyfikator modelu, parametry i wersja promptów są utrwalane przy tworzeniu przebiegu. Gemini 3.5 Flash-Lite używa temperatury ustawionej przez dostawcę. Opcja `LLM_TEMPERATURE` jest przeznaczona dla modeli z regulowaną temperaturą.

### Backend i frontend

Uruchom backend w pierwszym terminalu.

```powershell
uv run python -m uvicorn backend.api:app --host 127.0.0.1 --port 8000
```

Uruchom frontend w drugim terminalu.

```powershell
npm.cmd --prefix frontend run dev
```

Otwórz [aplikację](http://127.0.0.1:5173/) lub [dokumentację API](http://127.0.0.1:8000/docs). W systemach Unix zamień `npm.cmd` na `npm`, a `Copy-Item` na `cp`.

### Lokalna próba bez klucza

Ustaw zmienną w terminalu, w którym uruchamiasz backend lub eksperyment.

```powershell
$env:LLM_MODEL = 'demo:deterministic'
```

Przebiegi i raporty z tego trybu są oznaczone jako **Klient testowy · deterministyczny**. Rozkłady z tego klienta służą do sprawdzenia działania aplikacji. Aby wrócić do modelu z `.env`, usuń nadpisanie poleceniem `Remove-Item Env:LLM_MODEL` i zrestartuj backend.

## Ścieżka demonstracji

1. W **Scenariuszach** wybierz *Reklamacja pasażera*. Możesz edytować formularz, zapisać zmiany w szablonie albo utworzyć kopię.
2. Kliknij **Rozpocznij symulację**. Do przebiegu trafi stan formularza z tej chwili. Późniejsze edycje szablonu wpływają na nowe przebiegi.
3. Kliknij **Następna tura → Prognozuj dalszy przebieg → Następna tura**. Na drzewie podświetli się przewidziana kategoria faktycznej akcji. Trzeci ruch może też podświetlić odpowiedź drugiego poziomu. Kliknij węzeł, aby zobaczyć uzasadnienie oraz prawdopodobieństwo warunkowe i całej ścieżki.
4. Kliknij **Uruchom automatycznie**. Automat zapisuje prognozę przed kolejnym ruchem i korzysta z istniejącej prognozy. Pauza pozostawia rozpoczętej operacji czas na zakończenie. W razie błędu można ponowić wskazaną operację albo wznowić automat.
5. W **Historii** otwórz przebieg i wybierz turę w dialogu. Zobaczysz utrwaloną prognozę lub informację o jej braku oraz faktyczny ciąg dalszy. Niedokończony przebieg można wznowić po odświeżeniu lub restarcie.

## Eksperyment A/B

W zakładce **Eksperymenty** wybierz scenariusz, podaj liczbę przebiegów i limit tur, a następnie kliknij **Uruchom eksperyment**. Seria działa w tle. Zakładka automatycznie odświeża postęp i częściowe wyniki. Możesz wrócić do niej po odświeżeniu strony.

Poniższe polecenie wykonuje tę samą operację z terminala przy uruchomieniu lokalnym i konfiguracji Gemini.

```powershell
$env:LLM_MODEL = 'google_genai:gemini-3.5-flash-lite'
uv run python -m backend.experiment --scenario reklamacja-pasazera --runs 1 --turn-limit 4
```

Do dłuższej serii zwiększ `--runs`. Możesz zmienić `--scenario` na identyfikator własnego szablonu, dostępny pod `/api/scenarios`. Jeśli pominiesz `--turn-limit`, CLI użyje limitu z szablonu.

- Pierwszy pomiar odbywa się po pierwszej turze, gdy istnieje już publiczna historia. A dostaje publiczną konfigurację i kolejnego mówcę. B dostaje te same dane oraz historię i aktywną ofertę.
- Obie prognozy są zapisywane przed tym samym następnym ruchem. Raport oblicza trafienia najprawdopodobniejszej kategorii i średnie prawdopodobieństwo faktycznej akcji. Dla kategorii niemożliwej w danym rozkładzie przyjmuje zero. Różnice podaje w punktach procentowych.
- Remisy rozstrzyga kolejność `offer → counteroffer → accept → ask → inform → end_talks`. Jeśli wyczerpią się próby operacji, CLI zapisuje pominięty punkt, przerywa ten przebieg i przechodzi do następnego.
- Wyniki zbiorcze są w terminalu i zakładce **Eksperymenty**. W zakładce można przejść z obserwacji per tura do konkretnego dialogu i przełączyć zapisane prognozy A/B. Backend i CLI używają tej samej bazy `data/negotiations.sqlite3`, którą można zmienić przez `DATABASE_PATH`.

## Testy i kompilacja

```powershell
uv run python -m pytest
npm.cmd --prefix frontend run build
```

Testy używają podstawionych klientów. Sprawdzają granice tur, faktyczne wejścia wszystkich ról, ofertę i jej akceptację, trzy wyniki zakończenia, współbieżne żądania, ponowienie po błędzie, historię po restarcie i obliczenia A/B. Test adaptera Gemini sprawdza pakowanie obu schematów odpowiedzi bez połączenia z API Google.

## Organizacja kodu

- `backend/simulation.py` zawiera graf LangGraph tury i oddzielny graf prognozy. Ręczne sterowanie i automat korzystają z tych samych endpointów. Operacja jest powiązana z UUID i numerem ukończonej tury.
- `backend/storage.py` zapisuje SQLite. Blokada plikowa na przebieg działa też między procesami korzystającymi z tej samej lokalnej bazy. Ruch lub prognoza są zapisywane w jednej transakcji razem z identyfikatorem operacji.
- `frontend/` zawiera Vue 3.5, TypeScript i Vue Flow. Automat działa w otwartym widoku symulacji. Stan aplikacja odczytuje z API.
