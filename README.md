# 🚋 KOMUNIKACYJNI PASJONACI – bot Discord

Bot sprawdza co kilka minut stronę **https://rj.transportgzm.pl/v2/news/** i wysyła na wybrany kanał
embed z każdym nowym (albo zaktualizowanym) komunikatem ZTM.

Co jest w embedzie:
- **tytuł** z linkiem do pełnego komunikatu,
- **„Dotyczy…”**, czyli krótki opis od ZTM,
- **najważniejsze informacje** z treści: początek komunikatu, daty, akapity z UWAGA, zawieszeniami,
  zmianami tras, objazdami i komunikacją zastępczą. Długie listy przystanków są skracane,
- pola **📅 Termin**, **🚋 Tramwaje**, **🚌 Autobusy**, **📎 Załączniki** (np. PDF),
- **grafika** z komunikatu (mapka lub schemat). Przy kilku grafikach Discord pokaże galerię (do 4),
- kolor paska: `#FFDB00`.

Są dwa sposoby uruchomienia:
- **A. GitHub Actions + webhook**: darmowe, bez serwera i bez tokena bota. Polecany.
  GitHub co ~5 minut uruchamia `webhook_run.py`. Nie ma komend `/`, ale konkretny komunikat
  można wysłać ręcznie z zakładki Actions.
- **B. Bot z komendami `/`** (`bot.py`): wymaga komputera lub serwera działającego 24/7.

## A. GitHub Actions + webhook

To repozytorium musi być **publiczne**, bo publiczne repozytoria mają darmowe minuty Actions bez limitu.
Adres webhooka jest schowany w Secrets, więc nikt go nie zobaczy.

1. **Webhook na Discordzie:** Ustawienia kanału → **Integracje** → **Webhooki** → **Nowy webhook**.
   Nazwę możesz zostawić dowolną (bot i tak podpisuje się „KOMUNIKACYJNI PASJONACI”). Kliknij
   **Kopiuj adres URL webhooka**.
2. **Secret na GitHubie:** repozytorium → **Settings** → **Secrets and variables** → **Actions** →
   **New repository secret**. Name: `DISCORD_WEBHOOK_URL`, Secret: wklejony adres. **Add secret**.
3. **Włącz Actions:** zakładka **Actions**. Jeśli GitHub zapyta, kliknij „I understand… enable”.
4. **Pierwsze uruchomienie:** Actions → **Komunikaty ZTM** → **Run workflow**. Bot zapamięta
   obecne komunikaty i nic nie wyśle. Od teraz co ~5 minut wysyła tylko nowe i zaktualizowane.
5. **Wysłanie konkretnego komunikatu:** Actions → **Komunikaty ZTM** → **Run workflow** → wpisz
   numer (np. `3784` z adresu `/v2/news/i/3784/`) → **Run workflow**.

Opcjonalne ustawienia (Settings → Secrets and variables → Actions → zakładka **Variables**):

| Zmienna | Opis |
|---|---|
| `PING_ROLE_ID` | ID roli do oznaczania przy każdym komunikacie |
| `POST_UPDATES` | `false`, jeśli nie chcesz ponownych wiadomości przy aktualizacji komunikatu |
| `AVATAR_URL` | link do obrazka (png/jpg) – avatar, z jakim wiadomości się pojawiają |

Dobrze wiedzieć:
- GitHub potrafi opóźnić uruchomienia o kilka–kilkanaście minut w godzinach szczytu.
- Lista wysłanych komunikatów jest w `state.json`. Workflow sam go aktualizuje commitem.
  Te commity utrzymują też repozytorium „aktywne”, bo GitHub wyłącza harmonogramy po 60 dniach bez zmian.
- Jeśli coś nie działa: Actions → kliknij ostatnie uruchomienie → **sprawdz** → rozwiń kroki i czytaj log.

## Powitania i pożegnania (bot `bot.py`, np. na Wispbyte)

Bot wita nowe osoby wiadomością:

> Witamy @użytkownik na **KOMUNIKACYJNI PASJONACI**! Koniecznie przeczytaj regulamin oraz zweryfikuj się aby uzyskać dostęp do reszty serwera!

z obrazkiem (avatar w żółtej obwódce, „… dołączył(a) do serwera”, „Członek #N”), a przy wyjściu z serwera pisze:

> **nick** właśnie zdezerterował!

Konfiguracja:
1. Developer Portal → twoja aplikacja → **Bot** → **Privileged Gateway Intents** → włącz
   **SERVER MEMBERS INTENT** → **Save Changes**. Bez tego bot się nie uruchomi.
2. Bot potrzebuje na kanale powitań uprawnień: Wyświetlanie kanału, Wysyłanie wiadomości, **Załączanie plików**.
3. W `.env` ustaw `NEWS_ENABLED=false`, jeśli komunikaty ZTM wysyła GitHub (webhook).
4. Na serwerze: `/ustaw-powitania #kanał` (pożegnania pójdą na ten sam kanał, chyba że ustawisz
   `/ustaw-pozegnania #inny-kanał`). Podgląd: `/test-powitania` i `/test-pozegnania`.

Teksty zmienisz w `welcome.py` (`WELCOME_TEXT`, `GOODBYE_TEXT`).

## Uruchamianie GitHuba przez bota (gdy harmonogram GitHub nie działa)

Harmonogram GitHub Actions bywa zawodny. Bot z `bot.py` może co 5 minut sam uruchamiać workflow:
1. GitHub → avatar → **Settings** → **Developer settings** → **Personal access tokens** → **Fine-grained tokens**
   → **Generate new token**.
2. Token name: `komunikacyjni-bot`, Expiration: najdłuższy dostępny, Repository access: **Only select repositories**
   → `komunikacyjni-pasjonaci`, Permissions → Repository permissions → **Actions: Read and write**.
3. **Generate token**, skopiuj i wpisz do `.env` bota: `GITHUB_TOKEN=github_pat_...`, potem restart.
4. W konsoli bota pojawi się „Uruchomienie sprawdzania na GitHubie: OK”.

## Własne embedy i role za reakcje

| Komenda | Co robi |
|---|---|
| `/embed nazwa treść [kolor] [obrazek] [stopka] [kanał]` | wysyła embed; `nazwa` to pogrubiony napis na górze, w `treść` nowa linia to `\n`. Bez opcji otwiera okienko z wielolinijkowym polem treści |
| `/edytuj-embed wiadomosc` | poprawia embed wysłany wcześniej przez bota (pola są wypełnione obecną treścią) |
| `/reakcja-rola wiadomosc emoji rola [znika]` | bot dodaje reakcję pod wiadomością; kto ją kliknie, dostaje rolę, kto odkliknie – traci. Z `znika: Tak` reakcja użytkownika od razu znika (zostaje tylko bota), a kolejne kliknięcie zabiera rolę (wymaga uprawnienia Zarządzanie wiadomościami) |
| `/usun-reakcja-rola wiadomosc emoji` | wyłącza rolę dla danej reakcji |
| `/reakcje` | lista ustawionych ról za reakcje |

`wiadomosc` to link: PPM na wiadomość → **Kopiuj link do wiadomości**. Pod jedną wiadomością może być kilka reakcji z różnymi rolami.

Wymagania dla ról za reakcje:
- bot musi mieć uprawnienia **Zarządzanie rolami**, **Dodawanie reakcji** i **Czytanie historii wiadomości**,
- w Ustawieniach serwera → Role rola bota musi być **wyżej** niż role, które ma nadawać.

Ustawienia ról za reakcje są zapisane w `state.json` na serwerze bota – nie usuwaj tego pliku.

## B. Bot z komendami (slash)

| Komenda | Co robi |
|---|---|
| `/ustaw-kanal #kanał` | ustawia kanał na komunikaty (wymaga uprawnienia „Zarządzanie serwerem”) |
| `/ostatnie [ile]` | pokazuje 1–5 najnowszych komunikatów |
| `/komunikat numer` | pokazuje komunikat o numerze z adresu, np. `3762` z `/v2/news/i/3762/` |
| `/sprawdz` | od razu sprawdza stronę (admin) |

### Utworzenie bota na Discordzie (za darmo)

1. Wejdź na https://discord.com/developers/applications i wybierz **New Application**. Jako nazwę wpisz
   `KOMUNIKACYJNI PASJONACI`. Ta nazwa będzie widoczna jako nazwa bota.
2. Zakładka **Bot**: kliknij **Reset Token** i skopiuj token. Nikomu go nie pokazuj!
   Możesz tu też wgrać avatar bota.
3. Zakładka **OAuth2 → URL Generator**: zaznacz `bot` i `applications.commands`, a w uprawnieniach
   `Send Messages`, `Embed Links`, `View Channels` (opcjonalnie `Mention Everyone`, jeśli bot ma pingować rolę).
4. Otwórz wygenerowany link i dodaj bota na swój serwer.

### Uruchomienie

Potrzebny jest Python 3.10 lub nowszy.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # Windows: copy .env.example .env
```

Uzupełnij `.env`: wpisz `DISCORD_TOKEN`, a w `CHANNEL_ID` ID kanału (kliknij kanał prawym przyciskiem
i wybierz „Kopiuj ID”; wymaga włączonego trybu dewelopera w ustawieniach Discorda). Kanał możesz też
ustawić później komendą `/ustaw-kanal`. Potem uruchom:

```bash
python bot.py
```

Przy **pierwszym uruchomieniu** bot tylko zapamiętuje komunikaty, które są już na stronie, żeby nie
zasypać kanału kilkudziesięcioma wiadomościami. Od tej chwili wysyła tylko nowe i zaktualizowane.
Jeśli chcesz zobaczyć, jak wygląda embed, użyj `/ostatnie` albo `/komunikat 3762`.

Stan (wysłane komunikaty, kanały) jest zapisywany w `state.json`.

## Ustawienia (`.env`)

| Zmienna | Domyślnie | Opis |
|---|---|---|
| `DISCORD_TOKEN` | – | token bota |
| `CHANNEL_ID` | – | domyślny kanał na komunikaty |
| `CHECK_INTERVAL_MINUTES` | `5` | co ile minut sprawdzać stronę |
| `POST_UPDATES` | `true` | czy wysyłać komunikat ponownie, gdy ZTM go zaktualizuje (z dopiskiem 🔄 Aktualizacja) |
| `PING_ROLE_ID` | – | ID roli do oznaczenia przy każdym komunikacie |

## Darmowy hosting 24/7

Bot musi stale działać. Darmowe opcje:
- **własny komputer** lub **Raspberry Pi**: działa, dopóki urządzenie jest włączone,
- **Oracle Cloud Free Tier**: darmowy serwer VPS na stałe (przy rejestracji wymagana karta).
  Na serwerze możesz uruchomić bota jako usługę `systemd` albo w `screen`/`tmux`,
- darmowe plany hostingów (np. dla botów Discorda) często mają limity albo usypiają aplikację.
  Warto sprawdzić aktualne warunki.

## Jak działa wyciąganie „ważnych informacji”

Bez płatnego AI, na regułach (`scraper.py → summarize`):
1. bierze początek komunikatu (zwykle: co, od kiedy i dlaczego),
2. dokłada akapity ze słowami kluczowymi (UWAGA, zawieszenie, objazd, zmieniona/skrócona trasa,
   komunikacja zastępcza, daty, „do odwołania”…),
3. listy przystanków skleja w jedną linię (max 6 pozycji + „+N innych”),
4. mieści się w limicie znaków embeda. Pełna treść jest zawsze pod linkiem w tytule.

Numery linii są brane z linków do rozkładów jazdy w treści komunikatu.

Jeśli ZTM zmieni wygląd strony, poprawki trzeba będzie wprowadzić w `scraper.py`.
