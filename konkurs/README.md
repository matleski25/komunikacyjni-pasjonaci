# Konkurs screenów – strona do głosowania

Darmowa strona: **GitHub Pages** (sama strona) + **Supabase** (logowanie Discord, głosy, screeny).

Jak działa:
- wejście i głosowanie tylko po zalogowaniu przez Discord,
- strona pokazuje po dwa screeny i **każdy mierzy się z każdym** (przy 7 screenach: 21 par,
  autor: 15, bo nie widzi swojego); dwa z największą liczbą wygranych trafiają do **finału**,
- przed oddaniem głosu w finale pyta „Czy jesteś pewien? Tak / Nie”,
- autorzy są **ukryci** – nicki autorów są tylko w bazie Supabase, nigdy w przeglądarce,
- autor nie widzi swojego screena i nie może na niego zagłosować (sprawdza to serwer),
- każdy ma **jeden głos**,
- wyniki (z autorami) widzą tylko organizatorzy – po zalogowaniu dopisz `#wyniki` do adresu strony;
  stamtąd można też zakończyć głosowanie.

---

## 1. Supabase (baza + logowanie)

1. Załóż darmowe konto na https://supabase.com → **New project** (region np. Frankfurt).
2. **SQL Editor → New query** → wklej całą zawartość `supabase.sql` → **Run**.
3. **Project Settings → API** → skopiuj **Project URL** i klucz **anon public**
   i wpisz je do `konkurs/config.js` (to nie są hasła, mogą być publiczne).

## 2. Logowanie przez Discord

1. https://discord.com/developers/applications → Twoja aplikacja (może być ta od bota) → **OAuth2**.
2. Skopiuj **Client ID** i kliknij **Reset Secret**, żeby dostać **Client Secret**.
3. W **Redirects** dodaj adres z Supabase:
   `https://TWOJ-PROJEKT.supabase.co/auth/v1/callback`
4. W Supabase: **Authentication → Sign In / Providers → Discord** → włącz, wklej Client ID i Client Secret → **Save**.
5. W Supabase: **Authentication → URL Configuration**:
   - **Site URL:** `https://matleski25.github.io/komunikacyjni-pasjonaci/`
   - **Redirect URLs:** dodaj `https://matleski25.github.io/komunikacyjni-pasjonaci/**`

## 3. Screeny i autorzy

1. Supabase → **Storage** → bucket **konkurs** (tworzy go `supabase.sql`) → wgraj screeny
   jako `01.png`, `02.png`, … (dowolne rozszerzenie, byle zgadzało się z listą niżej).
2. **SQL Editor** → wklej listę autorów (plik `screeny.sql` – **nie wrzucaj go do repo**):

```sql
insert into public.konkurs_screens (file, author) values
  ('01.png', 'nick_autora_1'),
  ('02.png', 'nick_autora_2');
```

   `author` to **nazwa użytkownika Discord** (ta mała, np. `jan_kowalski`), nazwa
   wyświetlana albo ID konta – działa każde z nich, wielkość liter nie ma znaczenia.
   Najpewniejsza jest nazwa użytkownika albo ID (nazwę wyświetlaną można zmienić).

3. Organizatorzy, którzy widzą wyniki:

```sql
update public.konkurs_settings set admins = '{twoj_nick_discord}';
```

## 4. GitHub Pages

Repo → **Settings → Pages → Build and deployment → Source: GitHub Actions**.
Potem **Actions → Strona konkursu → Run workflow** (później strona aktualizuje się sama
po każdej zmianie w folderze `konkurs/`).

Adres strony: **https://matleski25.github.io/komunikacyjni-pasjonaci/**

## Przydatne polecenia SQL

```sql
-- zakończ / wznów głosowanie (albo przycisk w „Wyniki”)
update public.konkurs_settings set open = false;
-- kto na co głosował
select voter_name, s.file, s.author, created_at from public.konkurs_votes v
  join public.konkurs_screens s on s.id = v.screen_id order by created_at;
-- wyzeruj głosy (np. po testach)
delete from public.konkurs_votes;
```

## Podium (ogłoszenie zwycięzców)

Po zakończeniu głosowania zaloguj się i wejdź na `…/komunikacyjni-pasjonaci/#wyniki`:
- **Podgląd podium** – zobaczysz, jak wygląda (tylko Ty),
- **Odsłoń podium wszystkim** – od tej chwili każdy wchodzący na stronę (także bez logowania)
  widzi 3 zwycięskie screeny z nickami autorów i procentem głosów (bez liczby głosów).

To samo w SQL: `update public.konkurs_settings set podium = true;` (ukrycie: `false`).

