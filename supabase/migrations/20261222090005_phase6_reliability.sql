-- Phase 6: reliability, quota, kill switch, dashboard completion (PRD FR-19, FR-20, 9.3, 9.4).
-- Idempotent: guarded columns/indexes, CREATE OR REPLACE functions, ON CONFLICT DO NOTHING seeds.

-- ---------------------------------------------------------------------------
-- Retry scheduling: a retry_scheduled job is only claimable once its backoff
-- window has passed. The runner fills this with exponential backoff.
-- ---------------------------------------------------------------------------
alter table public.video_jobs
  add column if not exists next_attempt_at timestamptz;

comment on column public.video_jobs.next_attempt_at is
  'Earliest time a retry_scheduled job may be claimed again (exponential backoff).';

create index if not exists video_jobs_retry_ready_idx
  on public.video_jobs (next_attempt_at)
  where status = 'retry_scheduled';

-- One active job per article and production mode (FR-19 duplicate prevention).
create unique index if not exists video_jobs_active_article_mode_idx
  on public.video_jobs (article_id, production_mode)
  where status not in ('completed', 'failed', 'cancelled');

-- Usage queries: dashboard aggregation and daily quota checks.
create index if not exists provider_usage_recorded_at_idx
  on public.provider_usage (recorded_at desc);
create index if not exists provider_usage_provider_recorded_idx
  on public.provider_usage (provider, recorded_at desc);

-- ---------------------------------------------------------------------------
-- Claim: same as Phase 5, plus the backoff gate for retry_scheduled jobs.
-- awaiting_manual_assets stays unclaimable: waiting for uploads is not work.
-- ---------------------------------------------------------------------------
create or replace function public.claim_video_job(
  p_worker_id text,
  p_lease_seconds integer default 120,
  p_job_id uuid default null
)
returns setof public.video_jobs
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_job_id uuid;
begin
  if p_worker_id is null or btrim(p_worker_id) = '' then
    raise exception 'p_worker_id must not be blank' using errcode = '22023';
  end if;
  if p_lease_seconds is null or p_lease_seconds < 5 or p_lease_seconds > 3600 then
    raise exception 'p_lease_seconds must be between 5 and 3600' using errcode = '22023';
  end if;

  select c.id
    into v_job_id
  from public.video_jobs c
  where c.status in (
      'queued',
      'retry_scheduled',
      'approved',
      'analyzing',
      'script_generating',
      'storyboard_generating',
      'asset_generating',
      'audio_generating',
      'manual_assets_ready',
      'assembling'
    )
    and (
      c.lease_owner is null
      or c.lease_expires_at is null
      or c.lease_expires_at < now()
    )
    and (
      c.status <> 'retry_scheduled'
      or c.next_attempt_at is null
      or c.next_attempt_at <= now()
    )
    and (p_job_id is null or c.id = p_job_id)
  order by c.priority desc, c.created_at asc
  for update skip locked
  limit 1;

  if v_job_id is null then
    return;
  end if;

  return query
  update public.video_jobs j
     set lease_owner = p_worker_id,
         lease_expires_at = now() + make_interval(secs => p_lease_seconds),
         started_at = coalesce(j.started_at, now()),
         updated_at = now()
   where j.id = v_job_id
  returning j.*;
end;
$$;

comment on function public.claim_video_job(text, integer, uuid) is
  'Claims the next claimable job with an empty/expired lease, honoring next_attempt_at backoff.';

-- ---------------------------------------------------------------------------
-- Dashboard manual retry: failed/cancelled/retry_scheduled -> runnable again.
-- The current stage is kept so the runner resumes from the last saved stage.
-- Render stages go back to the render queue instead of the always-on worker.
-- ---------------------------------------------------------------------------
create or replace function public.retry_video_job(p_job_id uuid)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_status public.job_status;
  v_stage text;
  v_next public.job_status;
begin
  if not public.is_admin() then
    raise exception 'admin only' using errcode = '42501';
  end if;

  select status, current_stage
    into v_status, v_stage
    from public.video_jobs
   where id = p_job_id
   for update;
  if not found then
    return jsonb_build_object('ok', false, 'reason', 'not_found');
  end if;
  if v_status not in ('failed', 'cancelled', 'retry_scheduled') then
    return jsonb_build_object('ok', false, 'reason', 'wrong_status', 'status', v_status);
  end if;

  v_next := case
    when v_stage in ('rendering', 'quality_check') then v_stage::public.job_status
    else 'queued'::public.job_status
  end;

  update public.video_jobs
     set status = v_next,
         retry_count = 0,
         next_attempt_at = null,
         last_error = null,
         lease_owner = null,
         lease_expires_at = null,
         completed_at = null,
         cancelled_at = null,
         updated_at = now()
   where id = p_job_id;

  return jsonb_build_object('ok', true, 'status', v_next, 'stage', v_stage);
end;
$$;

comment on function public.retry_video_job(uuid) is
  'Admin manual retry: clears the failure, resets retries, and resumes from current_stage.';

revoke all on function public.retry_video_job(uuid) from public, anon;
grant execute on function public.retry_video_job(uuid) to authenticated, service_role;

-- ---------------------------------------------------------------------------
-- Dashboard cancel: stop a pending/running job and release its lease.
-- ---------------------------------------------------------------------------
create or replace function public.cancel_video_job(p_job_id uuid)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_status public.job_status;
begin
  if not public.is_admin() then
    raise exception 'admin only' using errcode = '42501';
  end if;

  select status into v_status
    from public.video_jobs
   where id = p_job_id
   for update;
  if not found then
    return jsonb_build_object('ok', false, 'reason', 'not_found');
  end if;
  if v_status in ('completed', 'failed', 'cancelled') then
    return jsonb_build_object('ok', false, 'reason', 'already_finished', 'status', v_status);
  end if;

  update public.video_jobs
     set status = 'cancelled',
         cancelled_at = now(),
         next_attempt_at = null,
         lease_owner = null,
         lease_expires_at = null,
         updated_at = now()
   where id = p_job_id;

  return jsonb_build_object('ok', true, 'previous_status', v_status);
end;
$$;

comment on function public.cancel_video_job(uuid) is
  'Admin cancel: marks a non-terminal job cancelled and releases its lease.';

revoke all on function public.cancel_video_job(uuid) from public, anon;
grant execute on function public.cancel_video_job(uuid) to authenticated, service_role;

-- ---------------------------------------------------------------------------
-- Retry policy defaults (seconds). Operators can tune them in app_settings.
-- ---------------------------------------------------------------------------
insert into public.app_settings (key, value) values
  (
    'retry_policy',
    '{"max_retries": 3, "base_delay_seconds": 60, "max_delay_seconds": 3600}'::jsonb
  )
on conflict (key) do nothing;
