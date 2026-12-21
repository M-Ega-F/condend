-- Phase 1 row level security (PRD section 3, 5, 6.7).
-- Authenticated admins (allowlisted in app_settings.admin_emails) manage all
-- operational tables. Audit tables are read-only for admins. Anonymous users
-- have no table privileges at all. service_role bypasses RLS by design and is
-- the only role allowed to execute queue functions.

alter table public.rss_sources enable row level security;
alter table public.articles enable row level security;
alter table public.article_analysis enable row level security;
alter table public.video_scripts enable row level security;
alter table public.video_jobs enable row level security;
alter table public.video_scenes enable row level security;
alter table public.media_assets enable row level security;
alter table public.generated_videos enable row level security;
alter table public.workflow_logs enable row level security;
alter table public.provider_usage enable row level security;
alter table public.app_settings enable row level security;

-- Admin-managed tables --------------------------------------------------------
drop policy if exists "admins_manage_rss_sources" on public.rss_sources;
create policy "admins_manage_rss_sources" on public.rss_sources
  for all to authenticated using (public.is_admin()) with check (public.is_admin());

drop policy if exists "admins_manage_articles" on public.articles;
create policy "admins_manage_articles" on public.articles
  for all to authenticated using (public.is_admin()) with check (public.is_admin());

drop policy if exists "admins_manage_article_analysis" on public.article_analysis;
create policy "admins_manage_article_analysis" on public.article_analysis
  for all to authenticated using (public.is_admin()) with check (public.is_admin());

drop policy if exists "admins_manage_video_scripts" on public.video_scripts;
create policy "admins_manage_video_scripts" on public.video_scripts
  for all to authenticated using (public.is_admin()) with check (public.is_admin());

drop policy if exists "admins_manage_video_jobs" on public.video_jobs;
create policy "admins_manage_video_jobs" on public.video_jobs
  for all to authenticated using (public.is_admin()) with check (public.is_admin());

drop policy if exists "admins_manage_video_scenes" on public.video_scenes;
create policy "admins_manage_video_scenes" on public.video_scenes
  for all to authenticated using (public.is_admin()) with check (public.is_admin());

drop policy if exists "admins_manage_media_assets" on public.media_assets;
create policy "admins_manage_media_assets" on public.media_assets
  for all to authenticated using (public.is_admin()) with check (public.is_admin());

drop policy if exists "admins_manage_generated_videos" on public.generated_videos;
create policy "admins_manage_generated_videos" on public.generated_videos
  for all to authenticated using (public.is_admin()) with check (public.is_admin());

drop policy if exists "admins_manage_app_settings" on public.app_settings;
create policy "admins_manage_app_settings" on public.app_settings
  for all to authenticated using (public.is_admin()) with check (public.is_admin());

-- Read-only audit tables for admins -----------------------------------------
drop policy if exists "admins_read_workflow_logs" on public.workflow_logs;
create policy "admins_read_workflow_logs" on public.workflow_logs
  for select to authenticated using (public.is_admin());

drop policy if exists "admins_read_provider_usage" on public.provider_usage;
create policy "admins_read_provider_usage" on public.provider_usage
  for select to authenticated using (public.is_admin());

-- Table privileges ------------------------------------------------------------
-- Supabase default privileges grant everything in public to anon/authenticated;
-- revoke anon access explicitly and keep authenticated behind the policies above.
revoke all on table
  public.rss_sources,
  public.articles,
  public.article_analysis,
  public.video_scripts,
  public.video_jobs,
  public.video_scenes,
  public.media_assets,
  public.generated_videos,
  public.workflow_logs,
  public.provider_usage,
  public.app_settings
from anon;

grant select, insert, update, delete on table
  public.rss_sources,
  public.articles,
  public.article_analysis,
  public.video_scripts,
  public.video_jobs,
  public.video_scenes,
  public.media_assets,
  public.generated_videos,
  public.app_settings
to authenticated;

grant select on table public.workflow_logs, public.provider_usage to authenticated;

grant all on table
  public.rss_sources,
  public.articles,
  public.article_analysis,
  public.video_scripts,
  public.video_jobs,
  public.video_scenes,
  public.media_assets,
  public.generated_videos,
  public.workflow_logs,
  public.provider_usage,
  public.app_settings
to service_role;
