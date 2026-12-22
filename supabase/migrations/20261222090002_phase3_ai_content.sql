-- Phase 3: AI content engine (PRD FR-06..FR-09).
-- Idempotent: guarded enum value, IF NOT EXISTS columns, ON CONFLICT seeds.

-- A reviewed script/storyboard that the admin approved is ready for the media
-- pipeline (Phase 4). The value is added in its own statement because Postgres
-- forbids using a new enum value in the same transaction that adds it.
alter type public.job_status add value if not exists 'approved';

-- Traceability: every AI result records its model and prompt version (PRD 6.6).
alter table public.video_scripts
  add column if not exists model text,
  add column if not exists prompt_version text,
  add column if not exists review_note text;

alter table public.article_analysis
  add column if not exists rejection_reason text;

alter table public.video_scenes
  add column if not exists asset_requirements text;

-- Index for review pages: newest script per article.
create index if not exists video_scripts_article_created_idx
  on public.video_scripts (article_id, created_at desc);

insert into public.app_settings (key, value) values
  ('eligibility_min_score', '60'::jsonb)
on conflict (key) do nothing;
