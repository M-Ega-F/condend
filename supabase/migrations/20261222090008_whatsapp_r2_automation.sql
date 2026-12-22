-- Queue WhatsApp notifications independently of the process changing a job.
create table if not exists public.whatsapp_outbox (
  id uuid primary key default gen_random_uuid(),
  job_id uuid not null references public.video_jobs(id) on delete cascade,
  script_id uuid references public.video_scripts(id) on delete cascade,
  script_updated_at timestamptz,
  event text not null check (event in ('awaiting_review', 'completed', 'failed')),
  recipient text not null check (recipient ~ '^[1-9][0-9]{7,14}$'),
  event_key text not null unique,
  attempts integer not null default 0,
  next_attempt_at timestamptz not null default now(),
  lease_until timestamptz,
  sent_at timestamptz,
  failed_at timestamptz,
  cancelled_at timestamptz,
  last_error text,
  created_at timestamptz not null default now()
);
create index if not exists whatsapp_outbox_pending_idx
  on public.whatsapp_outbox(next_attempt_at) where sent_at is null;
create table if not exists public.whatsapp_receipts (
  idempotency_key text primary key,
  received_at timestamptz not null default now()
);
-- Persist deletion intent so a failed metadata update can be reconciled later.
create table if not exists public.r2_expiry_pending (
  storage_key text primary key,
  etag text not null,
  queued_at timestamptz not null default now()
);
alter table public.whatsapp_outbox enable row level security;
alter table public.whatsapp_receipts enable row level security;
alter table public.r2_expiry_pending enable row level security;
revoke all on public.whatsapp_outbox, public.whatsapp_receipts, public.r2_expiry_pending
  from anon, authenticated;
grant all on public.whatsapp_outbox, public.whatsapp_receipts, public.r2_expiry_pending
  to service_role;

insert into public.app_settings(key, value) values
  ('whatsapp', '{"enabled":false,"numbers":[]}'::jsonb),
  ('r2_auto_delete', 'false'::jsonb)
on conflict (key) do nothing;

create or replace function public.queue_whatsapp_job_event()
returns trigger language plpgsql security definer set search_path = '' as $$
declare
  cfg jsonb;
  v_recipient text;
  v_script_id uuid;
  v_script_updated timestamptz;
begin
  if new.status is not distinct from old.status
     or new.status::text not in ('awaiting_review', 'completed', 'failed') then
    return new;
  end if;
  select value into cfg from public.app_settings where key = 'whatsapp';
  if coalesce(cfg->>'enabled', 'false') <> 'true'
     or jsonb_typeof(cfg->'numbers') <> 'array' then
    return new;
  end if;
  if new.status::text = 'awaiting_review' then
    select s.id, s.updated_at into v_script_id, v_script_updated
      from public.video_scripts s where s.article_id = new.article_id
      order by s.version desc, s.created_at desc limit 1;
    if v_script_id is null then return new; end if;
  end if;
  for v_recipient in select distinct jsonb_array_elements_text(cfg->'numbers') loop
    if v_recipient ~ '^[1-9][0-9]{7,14}$' then
      insert into public.whatsapp_outbox
        (job_id, script_id, script_updated_at, event, recipient, event_key)
      values (new.id, v_script_id, v_script_updated, new.status::text, v_recipient,
        new.id::text || ':' || new.status::text || ':' ||
        coalesce(v_script_id::text, '') || ':' || v_recipient)
      on conflict (event_key) do nothing;
    end if;
  end loop;
  return new;
end;
$$;
revoke all on function public.queue_whatsapp_job_event() from public;
drop trigger if exists queue_whatsapp_job_event on public.video_jobs;
create trigger queue_whatsapp_job_event after update of status on public.video_jobs
  for each row execute function public.queue_whatsapp_job_event();
