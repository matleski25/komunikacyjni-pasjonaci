-- Konkurs screenów – baza w Supabase.
-- Wklej całość w Supabase → SQL Editor → New query → Run. Można uruchamiać ponownie.
-- Autorzy screenów NIE są w tym pliku: dodaje się ich osobnym poleceniem (screeny.sql),
-- którego nie wrzuca się do publicznego repozytorium.

-- ---------------------------------------------------------------- tabele

create table if not exists public.konkurs_screens (
  id      serial primary key,
  file    text not null unique,   -- nazwa pliku w schowku (bucket) "konkurs", np. 01.png
  author  text not null           -- nick (username), nazwa wyświetlana albo ID Discord autora
);

create table if not exists public.konkurs_votes (
  voter_id    uuid primary key references auth.users (id) on delete cascade,  -- 1 osoba = 1 głos
  voter_name  text,
  screen_id   int not null references public.konkurs_screens (id) on delete cascade,
  created_at  timestamptz not null default now()
);

create table if not exists public.konkurs_settings (
  id      int primary key default 1 check (id = 1),
  open    boolean not null default true,       -- czy głosowanie trwa
  admins  text[]  not null default '{}'        -- nicki Discord osób, które widzą wyniki
);
insert into public.konkurs_settings (id) values (1) on conflict do nothing;

-- Termin głosowania: cała polska doba 28 grudnia (czas Warszawy).
-- Zmiana terminu: update public.konkurs_settings set starts_at = '…', ends_at = '…';
alter table public.konkurs_settings add column if not exists starts_at timestamptz;
alter table public.konkurs_settings add column if not exists ends_at   timestamptz;
update public.konkurs_settings set
  starts_at = coalesce(starts_at, timestamptz '2026-12-28 00:00:00 Europe/Warsaw'),
  ends_at   = coalesce(ends_at,   timestamptz '2026-12-29 00:00:00 Europe/Warsaw')
where id = 1;

-- RLS bez żadnych polityk = przeglądarka nie ma bezpośredniego dostępu do tych tabel.
-- Wszystko idzie przez funkcje poniżej, które pilnują zasad.
alter table public.konkurs_screens  enable row level security;
alter table public.konkurs_votes    enable row level security;
alter table public.konkurs_settings enable row level security;

-- ---------------------------------------------------------------- kim jest zalogowana osoba

-- Wszystkie identyfikatory Discord zalogowanej osoby (małymi literami, bez kropek na końcu):
-- username, nazwa wyświetlana (global_name) i ID konta.
create or replace function public.konkurs_my_names()
returns text[] language sql stable security definer set search_path = public as $$
  select array_remove(array[
           rtrim(lower(nullif(u.raw_user_meta_data->>'full_name', '')), '. '),
           rtrim(lower(nullif(split_part(u.raw_user_meta_data->>'name', '#', 1), '')), '. '),
           rtrim(lower(nullif(u.raw_user_meta_data->'custom_claims'->>'global_name', '')), '. '),
           nullif(u.raw_user_meta_data->>'provider_id', '')
         ], null)
  from auth.users u where u.id = auth.uid()
$$;

create or replace function public.konkurs_is_admin()
returns boolean language sql stable security definer set search_path = public as $$
  select coalesce((select array(select rtrim(lower(x), '. ') from unnest(s.admins) x)
                   from public.konkurs_settings s where s.id = 1)
                  && public.konkurs_my_names(), false)
$$;

-- ---------------------------------------------------------------- termin

-- 'przed', 'trwa' albo 'po' (wyłączone ręcznie głosowanie = 'po')
create or replace function public.konkurs_phase()
returns text language sql stable security definer set search_path = public as $$
  select case
    when not s.open                                   then 'po'
    when s.starts_at is not null and now() < s.starts_at then 'przed'
    when s.ends_at   is not null and now() >= s.ends_at  then 'po'
    else 'trwa' end
  from public.konkurs_settings s where s.id = 1
$$;

-- Termin dla strony (także przed zalogowaniem – do odliczania).
create or replace function public.konkurs_window()
returns json language sql stable security definer set search_path = public as $$
  select json_build_object('starts_at', s.starts_at, 'ends_at', s.ends_at,
                           'now', now(), 'phase', public.konkurs_phase())
  from public.konkurs_settings s where s.id = 1
$$;

-- ---------------------------------------------------------------- dla strony

-- Stan: czy głosowanie trwa, czy już głosowałem, czy jestem adminem.
create or replace function public.konkurs_status()
returns json language plpgsql stable security definer set search_path = public as $$
declare v record;
begin
  if auth.uid() is null then raise exception 'Zaloguj się przez Discord'; end if;
  select s.file into v from public.konkurs_votes kv
    join public.konkurs_screens s on s.id = kv.screen_id where kv.voter_id = auth.uid();
  return json_build_object(
    'open',     public.konkurs_phase() = 'trwa',
    'phase',    public.konkurs_phase(),
    'voted',    v.file is not null,
    'my_file',  v.file,
    'is_admin', public.konkurs_is_admin(),
    'name',     (public.konkurs_my_names())[1]
  );
end $$;

-- Screeny do głosowania – BEZ autorów i bez screenów zalogowanej osoby.
create or replace function public.konkurs_pool()
returns table (id int, file text) language plpgsql stable security definer set search_path = public as $$
begin
  if auth.uid() is null then raise exception 'Zaloguj się przez Discord'; end if;
  if public.konkurs_phase() = 'przed' and not public.konkurs_is_admin() then
    raise exception 'Głosowanie jeszcze się nie rozpoczęło';
  end if;
  return query
    select s.id, s.file from public.konkurs_screens s
    where not (rtrim(lower(s.author), '. ') = any (public.konkurs_my_names()))
    order by s.id;
end $$;

-- Oddanie głosu (sprawdza wszystko po stronie serwera).
create or replace function public.konkurs_vote(p_screen int)
returns json language plpgsql security definer set search_path = public as $$
declare a text;
begin
  if auth.uid() is null then raise exception 'Zaloguj się przez Discord'; end if;
  if public.konkurs_phase() = 'przed' then raise exception 'Głosowanie jeszcze się nie rozpoczęło'; end if;
  if public.konkurs_phase() = 'po' then raise exception 'Głosowanie jest zakończone'; end if;
  select author into a from public.konkurs_screens where id = p_screen;
  if a is null then raise exception 'Nie ma takiego screena'; end if;
  if rtrim(lower(a), '. ') = any (public.konkurs_my_names()) then
    raise exception 'Nie możesz głosować na własny screen';
  end if;
  if exists (select 1 from public.konkurs_votes where voter_id = auth.uid()) then
    raise exception 'Już oddałeś(-aś) głos';
  end if;
  insert into public.konkurs_votes (voter_id, voter_name, screen_id)
    values (auth.uid(), (public.konkurs_my_names())[1], p_screen);
  return json_build_object('ok', true);
end $$;

-- Wyniki – tylko dla adminów (z autorami).
create or replace function public.konkurs_results()
returns table (id int, file text, author text, votes bigint)
language plpgsql stable security definer set search_path = public as $$
begin
  if not public.konkurs_is_admin() then raise exception 'Wyniki widzą tylko organizatorzy'; end if;
  return query
    select s.id, s.file, s.author, count(v.voter_id)
    from public.konkurs_screens s left join public.konkurs_votes v on v.screen_id = s.id
    group by s.id order by count(v.voter_id) desc, s.id;
end $$;

-- Rozpoczęcie / zakończenie głosowania – tylko admin.
create or replace function public.konkurs_set_open(p_open boolean)
returns json language plpgsql security definer set search_path = public as $$
begin
  if not public.konkurs_is_admin() then raise exception 'Tylko organizatorzy'; end if;
  update public.konkurs_settings set open = p_open where id = 1;
  return json_build_object('open', p_open);
end $$;

-- Funkcje tylko dla zalogowanych.
revoke all on function public.konkurs_phase(), public.konkurs_window() from public;
grant execute on function public.konkurs_window() to anon, authenticated;
grant execute on function public.konkurs_phase() to authenticated;
revoke all on function public.konkurs_my_names(), public.konkurs_is_admin(), public.konkurs_status(),
  public.konkurs_pool(), public.konkurs_vote(int), public.konkurs_results(),
  public.konkurs_set_open(boolean) from public, anon;
grant execute on function public.konkurs_status(), public.konkurs_pool(), public.konkurs_vote(int),
  public.konkurs_results(), public.konkurs_set_open(boolean) to authenticated;

-- ---------------------------------------------------------------- schowek na screeny

-- Screeny widać dopiero od startu głosowania (organizatorzy – zawsze).
create or replace function public.konkurs_screens_visible()
returns boolean language sql stable security definer set search_path = public as $$
  select public.konkurs_phase() <> 'przed' or public.konkurs_is_admin()
$$;
revoke all on function public.konkurs_screens_visible() from public, anon;
grant execute on function public.konkurs_screens_visible() to authenticated;

-- Prywatny bucket: screeny widzą tylko zalogowani (strona pobiera czasowe linki).
insert into storage.buckets (id, name, public) values ('konkurs', 'konkurs', false)
  on conflict (id) do update set public = false;

drop policy if exists "konkurs: zalogowani oglądają" on storage.objects;
create policy "konkurs: zalogowani oglądają" on storage.objects
  for select to authenticated using (bucket_id = 'konkurs' and public.konkurs_screens_visible());
