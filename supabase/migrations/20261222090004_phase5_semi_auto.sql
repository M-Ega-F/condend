-- Phase 5: semi auto mode (PRD FR-12, section 9.2).
-- Idempotent: CREATE OR REPLACE functions, guarded seeds.

-- ---------------------------------------------------------------------------
-- The always-on worker also claims manual jobs once every clip is uploaded.
-- `awaiting_manual_assets` stays unclaimable: waiting for uploads is not work.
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
  'Claims the next content/media-prep/manual-assembly job with an empty or expired lease.';

create index if not exists video_jobs_phase5_claim_idx
  on public.video_jobs (priority desc, created_at asc)
  where status in ('manual_assets_ready', 'assembling');

-- ---------------------------------------------------------------------------
-- Dashboard finalize: every scene has an uploaded clip -> ready for assembly.
-- Returns jsonb so the UI can explain why the upload cannot be finalized yet.
-- ---------------------------------------------------------------------------
create or replace function public.finalize_manual_assets(p_job_id uuid)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_status public.job_status;
  v_total integer;
  v_ready integer;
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
  if v_status <> 'awaiting_manual_assets' then
    return jsonb_build_object('ok', false, 'reason', 'wrong_status', 'status', v_status);
  end if;

  select count(*),
         count(*) filter (
           where manual_asset_status in ('uploaded', 'validated')
             and asset_id is not null
         )
    into v_total, v_ready
    from public.video_scenes
   where job_id = p_job_id;

  if v_total = 0 then
    return jsonb_build_object('ok', false, 'reason', 'no_scenes');
  end if;
  if v_ready < v_total then
    return jsonb_build_object(
      'ok', false,
      'reason', 'missing_clips',
      'missing', v_total - v_ready,
      'total', v_total
    );
  end if;

  update public.video_jobs
     set status = 'manual_assets_ready',
         current_stage = 'manual_assets_ready',
         progress = 50,
         last_error = null,
         lease_owner = null,
         lease_expires_at = null,
         updated_at = now()
   where id = p_job_id;

  return jsonb_build_object('ok', true, 'total', v_total);
end;
$$;

comment on function public.finalize_manual_assets(uuid) is
  'Admin finalize: moves an awaiting_manual_assets job to manual_assets_ready when all scenes have clips.';

revoke all on function public.finalize_manual_assets(uuid) from public, anon;
grant execute on function public.finalize_manual_assets(uuid) to authenticated, service_role;

-- ---------------------------------------------------------------------------
-- Phase 5 defaults for the dashboard upload widget and worker validation.
-- ---------------------------------------------------------------------------
insert into public.app_settings (key, value) values
  (
    'manual_clips',
    '{"max_size_mb": 200, "allowed_extensions": ["mp4", "mov", "webm"], "min_width": 1080, "min_height": 1920, "aspect_tolerance": 0.05, "duration_tolerance": 0.15, "deadline_days": 7, "keep_audio_default": false}'::jsonb
  )
on conflict (key) do nothing;
