-- Use one image per spoken sentence for newly generated auto storyboards.
update public.app_settings
set value = jsonb_set(
  jsonb_set(
    jsonb_set(value, '{image_provider}',
      to_jsonb(case when value->>'image_provider' = 'none' then 'none'::text
                    else 'workers_ai'::text end), true),
    '{image_fallback}', '"ai_horde"'::jsonb, true),
  '{prompt_version}',
  case when coalesce(value->>'prompt_version', 'v1') = 'v1'
       then '"v2"'::jsonb else value->'prompt_version' end, true)
where key = 'ai';

update public.app_settings
set value = jsonb_set(value, '{scenes_max}', '12'::jsonb, true)
where key = 'video' and coalesce((value->>'scenes_max')::integer, 6) < 12;
