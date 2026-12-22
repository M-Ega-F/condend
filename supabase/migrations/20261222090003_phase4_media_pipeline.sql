-- Phase 4: full auto media pipeline (PRD FR-11..FR-18, section 9.4).
-- Idempotent: IF NOT EXISTS columns/indexes, CREATE OR REPLACE functions,
-- ON CONFLICT DO NOTHING seeds.

-- ---------------------------------------------------------------------------
-- Media pipeline bookkeeping
-- ---------------------------------------------------------------------------
alter table public.video_scenes
  add column if not exists start_seconds numeric(8, 2),
  add column if not exists generation_error text;

alter table public.media_assets
  add column if not exists metadata jsonb not null default '{}'::jsonb;

alter table public.generated_videos
  add column if not exists subtitle_key text;

comment on column public.media_assets.metadata is
  'Provider-specific asset metadata: prompt/seed, TTS word boundaries, subtitle cues, music license.';
comment on column public.generated_videos.subtitle_key is
  'R2 key of the SRT sidecar matching the final burned-in subtitles.';

create index if not exists video_jobs_phase4_claim_idx
  on public.video_jobs (priority desc, created_at asc)
  where status in (
    'queued',
    'retry_scheduled',
    'approved',
    'analyzing',
    'script_generating',
    'storyboard_generating',
    'asset_generating',
    'audio_generating'
  );

create index if not exists video_jobs_render_idx
  on public.video_jobs (priority desc, updated_at asc)
  where status in ('rendering', 'quality_check');

-- ---------------------------------------------------------------------------
-- Claimed by the always-on worker (content + media preparation).
-- Approved jobs enter the media pipeline; expired leases are recoverable.
-- Rendering/quality_check belong exclusively to the one-off render job.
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
      'audio_generating'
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
  'Claims the next content/media-prep job with an empty or expired lease. Approved jobs are included.';

-- ---------------------------------------------------------------------------
-- Claimed by the one-off render job. Honors app_settings.concurrency.render.
-- ---------------------------------------------------------------------------
create or replace function public.claim_render_job(
  p_worker_id text,
  p_lease_seconds integer default 900,
  p_job_id uuid default null
)
returns setof public.video_jobs
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_job_id uuid;
  v_limit integer;
  v_active integer;
begin
  if p_worker_id is null or btrim(p_worker_id) = '' then
    raise exception 'p_worker_id must not be blank' using errcode = '22023';
  end if;
  if p_lease_seconds is null or p_lease_seconds < 5 or p_lease_seconds > 3600 then
    raise exception 'p_lease_seconds must be between 5 and 3600' using errcode = '22023';
  end if;

  select greatest(1, least(10, coalesce((s.value ->> 'render')::integer, 1)))
    into v_limit
  from public.app_settings s
  where s.key = 'concurrency';
  if v_limit is null then
    v_limit := 1;
  end if;

  select count(*)
    into v_active
  from public.video_jobs j
  where j.status in ('rendering', 'quality_check')
    and j.lease_owner is not null
    and j.lease_expires_at > now();
  if v_active >= v_limit then
    return;
  end if;

  select c.id
    into v_job_id
  from public.video_jobs c
  where c.status in ('rendering', 'quality_check')
    and (
      c.lease_owner is null
      or c.lease_expires_at is null
      or c.lease_expires_at < now()
    )
    and (p_job_id is null or c.id = p_job_id)
  order by c.priority desc, c.updated_at asc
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

comment on function public.claim_render_job(text, integer, uuid) is
  'Claims the next rendering/quality_check job for the render job, honoring concurrency.render.';

revoke all on function public.claim_render_job(text, integer, uuid) from public, anon, authenticated;
grant execute on function public.claim_render_job(text, integer, uuid) to service_role;

-- ---------------------------------------------------------------------------
-- Phase 4 defaults. Operators can edit these JSON values later.
-- ---------------------------------------------------------------------------
insert into public.app_settings (key, value) values
  (
    'tts',
    '{"provider": "edge_tts", "fallback": "piper", "voice": "id-ID-GadisNeural", "language": "id", "rate": "+0%", "timeout_seconds": 60}'::jsonb
  ),
  (
    'subtitle',
    '{"font": "Arial", "font_size": 54, "primary_color": "#fdf8ee", "outline_color": "#16130f", "outline": 4, "shadow": 0, "margin_h": 96, "margin_v": 300, "max_chars_per_line": 34, "max_lines": 2, "max_cue_seconds": 4.0, "burn_in": true}'::jsonb
  ),
  (
    'branding',
    '{"name": "Condend", "tagline": "Meja produksi video dari RSS", "show_scene_titles": true, "show_branding": true, "title_duration_seconds": 2.5}'::jsonb
  ),
  (
    'music',
    '{"provider": "pixabay", "tracks": [], "volume_db": -22, "ducking_threshold": 0.03, "ducking_ratio": 8, "ducking_attack_ms": 20, "ducking_release_ms": 350, "fallback": "generated"}'::jsonb
  ),
  (
    'motion',
    '{"fps": 30, "transition_seconds": 0.4, "motion_strength": 1.0}'::jsonb
  ),
  (
    'image_style',
    '{"style": "Editorial news illustration, cinematic realistic lighting, warm muted palette, rich texture, vertical 9:16 composition, clear focal subject", "negative_suffix": "text, letters, typography, caption, watermark, logo, signature, user interface, blurry, deformed, duplicate"}'::jsonb
  )
on conflict (key) do nothing;
