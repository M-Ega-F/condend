-- Phase 1 foundation schema for RSS-to-Video Automation (PRD v2.0 section 7).
-- DDL is written to be idempotent: re-applying to a database that already has
-- these objects is a no-op (enums guarded, tables/indexes IF NOT EXISTS).

-- ---------------------------------------------------------------------------
-- Enums
-- ---------------------------------------------------------------------------
do $$
begin
  create type public.production_mode as enum ('auto', 'manual_clips');
exception when duplicate_object then null;
end $$;

do $$
begin
  create type public.job_status as enum (
    'queued',
    'analyzing',
    'script_generating',
    'storyboard_generating',
    'awaiting_review',
    'awaiting_manual_assets',
    'manual_assets_ready',
    'assembling',
    'asset_generating',
    'audio_generating',
    'rendering',
    'quality_check',
    'completed',
    'failed',
    'retry_scheduled',
    'cancelled'
  );
exception when duplicate_object then null;
end $$;

do $$
begin
  create type public.article_status as enum (
    'discovered',
    'extracting',
    'extracted',
    'analyzing',
    'eligible',
    'rejected',
    'queued',
    'duplicate',
    'extraction_failed',
    'analysis_failed'
  );
exception when duplicate_object then null;
end $$;

do $$
begin
  create type public.extraction_status as enum ('pending', 'extracting', 'extracted', 'failed');
exception when duplicate_object then null;
end $$;

do $$
begin
  create type public.eligibility_status as enum ('pending', 'eligible', 'rejected');
exception when duplicate_object then null;
end $$;

do $$
begin
  create type public.script_status as enum ('draft', 'approved', 'rejected');
exception when duplicate_object then null;
end $$;

do $$
begin
  create type public.visual_type as enum ('ai_image', 'motion_graphic', 'manual_clip');
exception when duplicate_object then null;
end $$;

do $$
begin
  create type public.generation_status as enum ('pending', 'generating', 'completed', 'failed');
exception when duplicate_object then null;
end $$;

do $$
begin
  create type public.manual_asset_status as enum ('pending', 'uploaded', 'validated', 'rejected');
exception when duplicate_object then null;
end $$;

do $$
begin
  create type public.media_asset_type as enum (
    'ai_image',
    'motion_graphic',
    'manual_clip',
    'voiceover',
    'subtitle',
    'music',
    'thumbnail'
  );
exception when duplicate_object then null;
end $$;

do $$
begin
  create type public.media_asset_source as enum (
    'ai_generated',
    'manual_upload',
    'stock_music',
    'template'
  );
exception when duplicate_object then null;
end $$;

do $$
begin
  create type public.media_asset_status as enum ('pending', 'ready', 'failed', 'deleted');
exception when duplicate_object then null;
end $$;

do $$
begin
  create type public.qc_status as enum ('pending', 'passed', 'failed');
exception when duplicate_object then null;
end $$;

do $$
begin
  create type public.log_level as enum ('debug', 'info', 'warning', 'error');
exception when duplicate_object then null;
end $$;

do $$
begin
  create type public.source_health as enum ('unknown', 'healthy', 'degraded', 'error');
exception when duplicate_object then null;
end $$;

-- ---------------------------------------------------------------------------
-- Shared trigger function
-- ---------------------------------------------------------------------------
create or replace function public.set_updated_at()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

-- ---------------------------------------------------------------------------
-- 1. rss_sources
-- ---------------------------------------------------------------------------
create table if not exists public.rss_sources (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  feed_url text not null unique,
  website_url text,
  category text,
  language text not null default 'id',
  polling_interval_minutes integer not null default 60
    check (polling_interval_minutes between 5 and 10080),
  enabled boolean not null default true,
  health_status public.source_health not null default 'unknown',
  last_synced_at timestamptz,
  last_error text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

comment on table public.rss_sources is 'RSS feeds monitored by the rss-poll job.';

drop trigger if exists set_rss_sources_updated_at on public.rss_sources;
create trigger set_rss_sources_updated_at
  before update on public.rss_sources
  for each row execute function public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 2. articles
-- ---------------------------------------------------------------------------
create table if not exists public.articles (
  id uuid primary key default gen_random_uuid(),
  source_id uuid not null references public.rss_sources(id) on delete cascade,
  title text not null,
  author text,
  published_at timestamptz,
  canonical_url text not null unique,
  normalized_url text not null unique,
  content_hash text,
  description text,
  full_content text,
  featured_image_url text,
  website_name text,
  category text,
  language text not null default 'id',
  status public.article_status not null default 'discovered',
  extraction_status public.extraction_status not null default 'pending',
  extraction_method text,
  extraction_error text,
  discovered_at timestamptz not null default now(),
  extracted_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

comment on table public.articles is 'Articles discovered from RSS feeds, deduplicated by URL and content hash.';

create index if not exists articles_source_id_idx on public.articles (source_id);
create index if not exists articles_status_idx on public.articles (status);
create index if not exists articles_published_at_idx on public.articles (published_at desc);
create index if not exists articles_discovered_at_idx on public.articles (discovered_at desc);
create index if not exists articles_content_hash_idx
  on public.articles (content_hash) where content_hash is not null;

drop trigger if exists set_articles_updated_at on public.articles;
create trigger set_articles_updated_at
  before update on public.articles
  for each row execute function public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 3. article_analysis
-- ---------------------------------------------------------------------------
create table if not exists public.article_analysis (
  id uuid primary key default gen_random_uuid(),
  article_id uuid not null unique references public.articles(id) on delete cascade,
  model text not null,
  prompt_version text not null,
  topic text,
  summary text,
  main_facts jsonb not null default '[]'::jsonb,
  entities jsonb not null default '[]'::jsonb,
  dates_numbers jsonb not null default '[]'::jsonb,
  story_angle text,
  quality_score numeric(5, 2) check (quality_score is null or quality_score between 0 and 100),
  eligibility_score numeric(5, 2)
    check (eligibility_score is null or eligibility_score between 0 and 100),
  eligibility_status public.eligibility_status not null default 'pending',
  estimated_duration_seconds integer
    check (estimated_duration_seconds is null or estimated_duration_seconds > 0),
  duplicate_story_of uuid references public.articles(id) on delete set null,
  raw_response jsonb,
  created_at timestamptz not null default now()
);

comment on table public.article_analysis is 'Structured Gemini output and eligibility scoring per article.';

create index if not exists article_analysis_eligibility_idx
  on public.article_analysis (eligibility_status);
create index if not exists article_analysis_duplicate_idx
  on public.article_analysis (duplicate_story_of) where duplicate_story_of is not null;

-- ---------------------------------------------------------------------------
-- 4. video_jobs (script_id foreign key is added after video_scripts exists)
-- ---------------------------------------------------------------------------
create table if not exists public.video_jobs (
  id uuid primary key default gen_random_uuid(),
  article_id uuid not null references public.articles(id) on delete cascade,
  script_id uuid,
  production_mode public.production_mode not null default 'auto',
  status public.job_status not null default 'queued',
  current_stage text not null default 'queued',
  progress smallint not null default 0 check (progress between 0 and 100),
  priority integer not null default 0,
  retry_count integer not null default 0 check (retry_count >= 0),
  max_retries integer not null default 3 check (max_retries >= 0),
  last_error text,
  lease_owner text,
  lease_expires_at timestamptz,
  manual_deadline_at timestamptz,
  estimated_usage jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  started_at timestamptz,
  completed_at timestamptz,
  cancelled_at timestamptz
);

comment on table public.video_jobs is 'Persistent production jobs claimed by workers through leases.';

create index if not exists video_jobs_claim_idx
  on public.video_jobs (priority desc, created_at asc)
  where status in ('queued', 'retry_scheduled');
create index if not exists video_jobs_article_id_idx on public.video_jobs (article_id);
create index if not exists video_jobs_status_idx on public.video_jobs (status);
create index if not exists video_jobs_lease_expires_at_idx
  on public.video_jobs (lease_expires_at) where lease_expires_at is not null;

drop trigger if exists set_video_jobs_updated_at on public.video_jobs;
create trigger set_video_jobs_updated_at
  before update on public.video_jobs
  for each row execute function public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 5. video_scripts
-- ---------------------------------------------------------------------------
create table if not exists public.video_scripts (
  id uuid primary key default gen_random_uuid(),
  article_id uuid not null references public.articles(id) on delete cascade,
  job_id uuid references public.video_jobs(id) on delete cascade,
  language text not null default 'id',
  tone text not null default 'informatif',
  version integer not null default 1 check (version >= 1),
  hook text not null,
  context text,
  main_story text,
  supporting_facts jsonb not null default '[]'::jsonb,
  closing text,
  full_text text not null,
  word_count integer check (word_count is null or word_count >= 0),
  estimated_duration_seconds integer
    check (estimated_duration_seconds is null or estimated_duration_seconds > 0),
  status public.script_status not null default 'draft',
  approved_by uuid references auth.users(id) on delete set null,
  approved_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

comment on table public.video_scripts is 'Versioned scripts; regeneration adds a version and never overwrites history.';

create index if not exists video_scripts_article_id_idx on public.video_scripts (article_id);
create index if not exists video_scripts_job_id_idx on public.video_scripts (job_id);
create unique index if not exists video_scripts_job_version_key
  on public.video_scripts (job_id, version) where job_id is not null;

drop trigger if exists set_video_scripts_updated_at on public.video_scripts;
create trigger set_video_scripts_updated_at
  before update on public.video_scripts
  for each row execute function public.set_updated_at();

do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conname = 'video_jobs_script_id_fkey'
      and conrelid = 'public.video_jobs'::regclass
  ) then
    alter table public.video_jobs
      add constraint video_jobs_script_id_fkey
      foreign key (script_id) references public.video_scripts(id) on delete set null;
  end if;
end $$;

create index if not exists video_jobs_script_id_idx
  on public.video_jobs (script_id) where script_id is not null;

-- ---------------------------------------------------------------------------
-- 6. video_scenes (asset_id foreign key is added after media_assets exists)
-- ---------------------------------------------------------------------------
create table if not exists public.video_scenes (
  id uuid primary key default gen_random_uuid(),
  job_id uuid not null references public.video_jobs(id) on delete cascade,
  scene_order integer not null check (scene_order >= 1),
  duration_seconds numeric(6, 2) not null check (duration_seconds > 0),
  narration text,
  subtitle_text text,
  visual_type public.visual_type not null default 'ai_image',
  visual_prompt text,
  negative_prompt text,
  motion_preset text,
  transition text,
  prompt_pack jsonb,
  asset_id uuid,
  generation_status public.generation_status not null default 'pending',
  manual_asset_status public.manual_asset_status not null default 'pending',
  manual_asset_error text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (job_id, scene_order)
);

comment on table public.video_scenes is 'Storyboard scenes with visual prompts, prompt packs, and per-scene asset state.';

create index if not exists video_scenes_job_id_idx on public.video_scenes (job_id);
create index if not exists video_scenes_generation_status_idx on public.video_scenes (generation_status);
create index if not exists video_scenes_manual_status_idx
  on public.video_scenes (manual_asset_status);

drop trigger if exists set_video_scenes_updated_at on public.video_scenes;
create trigger set_video_scenes_updated_at
  before update on public.video_scenes
  for each row execute function public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 7. media_assets
-- ---------------------------------------------------------------------------
create table if not exists public.media_assets (
  id uuid primary key default gen_random_uuid(),
  job_id uuid not null references public.video_jobs(id) on delete cascade,
  scene_id uuid references public.video_scenes(id) on delete cascade,
  type public.media_asset_type not null,
  source public.media_asset_source not null,
  storage_key text not null unique,
  mime_type text,
  size_bytes bigint check (size_bytes is null or size_bytes >= 0),
  width integer check (width is null or width > 0),
  height integer check (height is null or height > 0),
  duration_seconds numeric(8, 2) check (duration_seconds is null or duration_seconds > 0),
  checksum text,
  license_info jsonb not null default '{}'::jsonb,
  provider text,
  status public.media_asset_status not null default 'pending',
  created_at timestamptz not null default now(),
  deleted_at timestamptz
);

comment on table public.media_assets is 'Objects stored in Cloudflare R2: AI images, manual clips, audio, subtitles, music, thumbnails.';

create index if not exists media_assets_job_id_idx on public.media_assets (job_id);
create index if not exists media_assets_scene_id_idx
  on public.media_assets (scene_id) where scene_id is not null;
create index if not exists media_assets_type_idx on public.media_assets (type);
create index if not exists media_assets_status_idx on public.media_assets (status);

do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conname = 'video_scenes_asset_id_fkey'
      and conrelid = 'public.video_scenes'::regclass
  ) then
    alter table public.video_scenes
      add constraint video_scenes_asset_id_fkey
      foreign key (asset_id) references public.media_assets(id) on delete set null;
  end if;
end $$;

create index if not exists video_scenes_asset_id_idx
  on public.video_scenes (asset_id) where asset_id is not null;

-- ---------------------------------------------------------------------------
-- 8. generated_videos
-- ---------------------------------------------------------------------------
create table if not exists public.generated_videos (
  id uuid primary key default gen_random_uuid(),
  job_id uuid not null unique references public.video_jobs(id) on delete cascade,
  article_id uuid not null references public.articles(id) on delete cascade,
  storage_key text,
  thumbnail_key text,
  duration_seconds numeric(6, 2) check (duration_seconds is null or duration_seconds > 0),
  width integer check (width is null or width > 0),
  height integer check (height is null or height > 0),
  fps integer check (fps is null or fps > 0),
  file_size_bytes bigint check (file_size_bytes is null or file_size_bytes >= 0),
  qc_status public.qc_status not null default 'pending',
  qc_details jsonb not null default '{}'::jsonb,
  published_at timestamptz,
  publish_target text,
  deleted_at timestamptz,
  created_at timestamptz not null default now()
);

comment on table public.generated_videos is 'Final videos and QC results. R2 objects are deleted by retention, metadata stays here.';

create index if not exists generated_videos_article_id_idx on public.generated_videos (article_id);
create index if not exists generated_videos_qc_status_idx on public.generated_videos (qc_status);
create index if not exists generated_videos_available_idx
  on public.generated_videos (created_at desc) where deleted_at is null;

-- ---------------------------------------------------------------------------
-- 9. workflow_logs
-- ---------------------------------------------------------------------------
create table if not exists public.workflow_logs (
  id uuid primary key default gen_random_uuid(),
  job_id uuid references public.video_jobs(id) on delete set null,
  article_id uuid references public.articles(id) on delete set null,
  stage text not null,
  level public.log_level not null default 'info',
  message text not null,
  details jsonb not null default '{}'::jsonb,
  provider text,
  duration_ms integer check (duration_ms is null or duration_ms >= 0),
  created_at timestamptz not null default now()
);

comment on table public.workflow_logs is 'Append-only transition and stage log. Rows survive job/article deletion.';

create index if not exists workflow_logs_job_idx
  on public.workflow_logs (job_id, created_at desc);
create index if not exists workflow_logs_article_idx
  on public.workflow_logs (article_id, created_at desc);
create index if not exists workflow_logs_created_at_idx on public.workflow_logs (created_at desc);
create index if not exists workflow_logs_stage_idx on public.workflow_logs (stage);
create index if not exists workflow_logs_provider_idx
  on public.workflow_logs (provider) where provider is not null;

-- ---------------------------------------------------------------------------
-- 10. provider_usage
-- ---------------------------------------------------------------------------
create table if not exists public.provider_usage (
  id uuid primary key default gen_random_uuid(),
  provider text not null,
  usage_type text not null,
  units numeric(16, 4) not null default 0 check (units >= 0),
  unit_label text not null,
  estimated_cost_usd numeric(12, 6) not null default 0 check (estimated_cost_usd >= 0),
  job_id uuid references public.video_jobs(id) on delete set null,
  metadata jsonb not null default '{}'::jsonb,
  recorded_at timestamptz not null default now()
);

comment on table public.provider_usage is 'Quota and cost tracking per external provider and operation.';

create index if not exists provider_usage_provider_idx
  on public.provider_usage (provider, recorded_at desc);
create index if not exists provider_usage_job_id_idx
  on public.provider_usage (job_id) where job_id is not null;

-- ---------------------------------------------------------------------------
-- 11. app_settings
-- ---------------------------------------------------------------------------
create table if not exists public.app_settings (
  key text primary key,
  value jsonb not null,
  updated_at timestamptz not null default now()
);

comment on table public.app_settings is 'Runtime configuration as JSON values. admin_emails is the dashboard allowlist.';

drop trigger if exists set_app_settings_updated_at on public.app_settings;
create trigger set_app_settings_updated_at
  before update on public.app_settings
  for each row execute function public.set_updated_at();
