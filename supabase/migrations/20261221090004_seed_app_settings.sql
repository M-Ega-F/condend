-- Phase 1 default application settings.
-- ON CONFLICT DO NOTHING keeps later operator edits (and the admin allowlist) intact.
-- admin_emails starts empty: no one can read dashboard data until the bootstrap
-- operator adds their email (see README, "Bootstrap admin").

insert into public.app_settings (key, value) values
  ('admin_emails', '[]'::jsonb),
  ('language', '"id"'::jsonb),
  ('tone', '"informatif"'::jsonb),
  ('default_production_mode', '"auto"'::jsonb),
  ('approval_required', 'true'::jsonb),
  ('retention_days', '3'::jsonb),
  ('daily_video_cap', '10'::jsonb),
  ('kill_switch', 'false'::jsonb),
  (
    'concurrency',
    '{"analysis": 3, "tts": 1, "render": 1}'::jsonb
  ),
  (
    'quota_limits',
    '{"gemini": {"daily_request_limit": 200}, "workers_ai": {"daily_image_limit": 60}, "tts": {"daily_character_limit": 60000}, "r2": {"max_storage_gb": 10}}'::jsonb
  ),
  (
    'ai',
    '{"text_provider": "gemini", "text_model": "gemini-2.5-flash", "prompt_version": "v1", "image_provider": "workers_ai", "image_model": "flux-1-schnell", "image_fallback": "pollinations", "tts_provider": "edge_tts", "tts_fallback": "piper"}'::jsonb
  ),
  (
    'video',
    '{"width": 1080, "height": 1920, "fps": 30, "duration_min_seconds": 45, "duration_max_seconds": 90, "target_bitrate_kbps_min": 3500, "target_bitrate_kbps_max": 4500, "max_file_size_mb": 50, "video_codec": "libx264", "audio_codec": "aac", "audio_bitrate_kbps": 128, "audio_sample_rate_hz": 48000, "scenes_min": 3, "scenes_max": 6, "manual_clip_max_mb": 200}'::jsonb
  )
on conflict (key) do nothing;
