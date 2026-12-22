-- Phase 2: RSS ingestion, historical import, dedupe flag, daily cap (PRD FR-01..FR-05).
-- Idempotent like Phase 1: guarded enums, IF NOT EXISTS columns/tables/indexes.

-- ---------------------------------------------------------------------------
-- Enums
-- ---------------------------------------------------------------------------
do $$
begin
  create type public.ingestion_trigger as enum ('scheduled', 'manual', 'historical');
exception when duplicate_object then null;
end $$;

do $$
begin
  create type public.ingestion_run_status as enum (
    'queued',
    'running',
    'completed',
    'failed',
    'cancelled'
  );
exception when duplicate_object then null;
end $$;

-- ---------------------------------------------------------------------------
-- WIB calendar-day helper. "Berita hari ini" is the Asia/Jakarta calendar day.
-- ---------------------------------------------------------------------------
create or replace function public.wib_date(ts timestamptz)
returns date
language sql
stable
set search_path = ''
as $$
  select (ts at time zone 'Asia/Jakarta')::date;
$$;

comment on function public.wib_date(timestamptz) is
  'Calendar date in Asia/Jakarta (WIB) for a timestamp.';

-- ---------------------------------------------------------------------------
-- rss_sources: feed metadata, health timestamps, archive discovery bounds
-- ---------------------------------------------------------------------------
alter table public.rss_sources
  add column if not exists feed_title text,
  add column if not exists feed_description text,
  add column if not exists feed_item_count integer
    check (feed_item_count is null or feed_item_count >= 0),
  add column if not exists last_success_at timestamptz,
  add column if not exists archive_checked_at timestamptz,
  add column if not exists archive_oldest_at timestamptz,
  add column if not exists sitemap_url text;

-- ---------------------------------------------------------------------------
-- articles: near-duplicate flag/reference and stored WIB publication date
-- (stored so the daily cap can be counted with a plain index)
-- ---------------------------------------------------------------------------
alter table public.articles
  add column if not exists source_guid text,
  add column if not exists near_duplicate_of uuid
    references public.articles(id) on delete set null,
  add column if not exists wib_published_date date;

create or replace function public.set_article_wib_date()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  new.wib_published_date := public.wib_date(
    coalesce(new.published_at, new.discovered_at, now())
  );
  return new;
end;
$$;

drop trigger if exists set_articles_wib_date on public.articles;
create trigger set_articles_wib_date
  before insert or update of published_at, discovered_at on public.articles
  for each row execute function public.set_article_wib_date();

-- Backfill existing rows without firing the trigger.
update public.articles
   set wib_published_date = public.wib_date(
     coalesce(published_at, discovered_at, now())
   )
 where wib_published_date is null;

create index if not exists articles_wib_date_idx
  on public.articles (wib_published_date);
create index if not exists articles_near_duplicate_idx
  on public.articles (near_duplicate_of) where near_duplicate_of is not null;
create unique index if not exists articles_source_guid_key
  on public.articles (source_id, source_guid) where source_guid is not null;

-- ---------------------------------------------------------------------------
-- ingestion_runs: one row per poll / manual / historical import run.
-- Rows with status 'queued' are the dashboard's manual trigger queue.
-- ---------------------------------------------------------------------------
create table if not exists public.ingestion_runs (
  id uuid primary key default gen_random_uuid(),
  source_id uuid references public.rss_sources(id) on delete set null,
  trigger public.ingestion_trigger not null,
  status public.ingestion_run_status not null default 'queued',
  requested_by uuid references auth.users(id) on delete set null,
  worker_id text,
  lease_expires_at timestamptz,
  range_from date,
  range_to date,
  archive_from date,
  archive_to date,
  items_found integer not null default 0 check (items_found >= 0),
  items_imported integer not null default 0 check (items_imported >= 0),
  items_skipped_video integer not null default 0 check (items_skipped_video >= 0),
  items_skipped_duplicate integer not null default 0
    check (items_skipped_duplicate >= 0),
  items_skipped_cap integer not null default 0 check (items_skipped_cap >= 0),
  items_failed integer not null default 0 check (items_failed >= 0),
  error text,
  started_at timestamptz,
  finished_at timestamptz,
  created_at timestamptz not null default now(),
  constraint ingestion_runs_range_check
    check (range_from is null or range_to is null or range_from <= range_to)
);

comment on table public.ingestion_runs is
  'RSS poll / manual trigger / historical import runs. Queued rows are picked up by the worker.';

create index if not exists ingestion_runs_status_idx
  on public.ingestion_runs (status, created_at) where status in ('queued', 'running');
create index if not exists ingestion_runs_source_idx
  on public.ingestion_runs (source_id, created_at desc);
create index if not exists ingestion_runs_created_at_idx
  on public.ingestion_runs (created_at desc);

-- ---------------------------------------------------------------------------
-- claim_ingestion_run: lease a queued (or abandoned) run. service_role only.
-- ---------------------------------------------------------------------------
create or replace function public.claim_ingestion_run(
  worker_id text,
  lease_seconds integer
)
returns setof public.ingestion_runs
language sql
security definer
set search_path = ''
as $$
  update public.ingestion_runs r
     set status = 'running',
         worker_id = $1,
         started_at = coalesce(r.started_at, now()),
         lease_expires_at = now() + make_interval(secs => $2)
   where r.id = (
     select id
       from public.ingestion_runs
      where status = 'queued'
         or (status = 'running' and lease_expires_at < now())
      order by created_at
      for update skip locked
      limit 1
   )
  returning r.*;
$$;

revoke all on function public.claim_ingestion_run(text, integer) from public;
revoke all on function public.claim_ingestion_run(text, integer) from anon, authenticated;
grant execute on function public.claim_ingestion_run(text, integer) to service_role;

-- ---------------------------------------------------------------------------
-- Seed: CNBC Indonesia as the first source (idempotent by unique feed_url)
-- and Phase 2 settings.
-- ---------------------------------------------------------------------------
insert into public.rss_sources (name, feed_url, website_url, category, language)
values (
  'CNBC Indonesia',
  'https://www.cnbcindonesia.com/rss',
  'https://www.cnbcindonesia.com',
  'berita',
  'id'
)
on conflict (feed_url) do nothing;

insert into public.app_settings (key, value) values
  ('daily_article_cap', '5'::jsonb),
  ('rss_poll_hour_wib', '6'::jsonb)
on conflict (key) do nothing;

-- ---------------------------------------------------------------------------
-- RLS + grants for ingestion_runs
-- ---------------------------------------------------------------------------
alter table public.ingestion_runs enable row level security;

drop policy if exists "admins_manage_ingestion_runs" on public.ingestion_runs;
create policy "admins_manage_ingestion_runs" on public.ingestion_runs
  for all to authenticated using (public.is_admin()) with check (public.is_admin());

revoke all on table public.ingestion_runs from anon;
grant select, insert, update, delete on table public.ingestion_runs to authenticated;
grant all on table public.ingestion_runs to service_role;
