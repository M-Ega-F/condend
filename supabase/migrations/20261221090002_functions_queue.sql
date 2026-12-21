-- Phase 1 functions: admin allowlist helper and the Postgres lease queue (PRD section 6.3, 9.4, FR-19).
-- Every function pins search_path and is SECURITY DEFINER so callers cannot
-- shadow referenced objects.

create or replace function public.is_admin()
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1
    from public.app_settings s
    cross join lateral jsonb_array_elements_text(
      case when jsonb_typeof(s.value) = 'array' then s.value else '[]'::jsonb end
    ) as admin_email(email)
    where s.key = 'admin_emails'
      and lower(admin_email.email) = lower(nullif(auth.jwt() ->> 'email', ''))
  );
$$;

comment on function public.is_admin() is
  'True when the JWT email is listed in app_settings.admin_emails. Used by RLS policies.';

revoke all on function public.is_admin() from public, anon;
grant execute on function public.is_admin() to authenticated, service_role;

-- Atomically claim one claimable job for a worker.
-- Claimable: queued or retry_scheduled and lease absent or expired.
-- Order: priority DESC, created_at ASC. FOR UPDATE SKIP LOCKED lets concurrent
-- workers claim different jobs without blocking each other.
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
  where c.status in ('queued', 'retry_scheduled')
    and (
      c.lease_owner is null
      or c.lease_expires_at is null
      or c.lease_expires_at < now()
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
  'Claims the next queued/retry_scheduled job with an expired or empty lease and returns it.';

-- Extend the lease while the owning worker is still processing.
create or replace function public.renew_video_job_lease(
  p_job_id uuid,
  p_worker_id text,
  p_lease_seconds integer default 120
)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_updated integer;
begin
  if p_worker_id is null or btrim(p_worker_id) = '' then
    raise exception 'p_worker_id must not be blank' using errcode = '22023';
  end if;
  if p_lease_seconds is null or p_lease_seconds < 5 or p_lease_seconds > 3600 then
    raise exception 'p_lease_seconds must be between 5 and 3600' using errcode = '22023';
  end if;

  update public.video_jobs
     set lease_expires_at = now() + make_interval(secs => p_lease_seconds),
         updated_at = now()
   where id = p_job_id
     and lease_owner = p_worker_id
     and status not in ('completed', 'failed', 'cancelled');
  get diagnostics v_updated = row_count;
  return v_updated = 1;
end;
$$;

comment on function public.renew_video_job_lease(uuid, text, integer) is
  'Extends the lease of a job still owned by p_worker_id. Returns false if ownership was lost.';

-- Only the worker (service_role) calls queue functions. Dashboard users never claim jobs.
revoke all on function public.claim_video_job(text, integer, uuid) from public, anon, authenticated;
grant execute on function public.claim_video_job(text, integer, uuid) to service_role;

revoke all on function public.renew_video_job_lease(uuid, text, integer) from public, anon, authenticated;
grant execute on function public.renew_video_job_lease(uuid, text, integer) to service_role;
