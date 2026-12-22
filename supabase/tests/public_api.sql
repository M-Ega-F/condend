-- Run against an isolated database with the migrations applied. All data rolls back.
begin;
do $$
declare
  u uuid := gen_random_uuid();
  src uuid; art uuid; job uuid; script uuid; scene uuid; keyid uuid; ticket uuid;
  result jsonb;
begin
  if has_table_privilege('authenticated', 'public.api_keys', 'select') or
     has_function_privilege('authenticated', 'public.api_authenticate(text,text)', 'execute') then
    raise exception 'API internals exposed to authenticated';
  end if;
  insert into auth.users(id, email, email_confirmed_at)
    values (u, u::text || '@example.invalid', now());
  insert into public.api_user_permissions(user_id, scopes)
    values (u, array['sources:read','scripts:review','scenes:write','jobs:write']);
  insert into public.api_keys(user_id, name, key_hash, prefix, scopes)
    values (u, 'test', repeat('a',64), 'test', array['sources:read','scripts:review','scenes:write','jobs:write'])
    returning id into keyid;
  result := public.api_authenticate(repeat('a',64), 'sources:read');
  if result->>'status' <> '200' then raise exception 'valid key rejected: %', result; end if;
  result := public.api_authenticate(repeat('a',64), 'settings:write');
  if result->>'status' <> '403' then raise exception 'scope escalation allowed'; end if;
  update public.api_user_permissions set scopes = '{}' where user_id = u;
  result := public.api_authenticate(repeat('a',64), 'sources:read');
  if result->>'status' <> '403' then raise exception 'removed grant still works'; end if;
  update public.api_user_permissions set scopes = array['sources:read','scripts:review','scenes:write','jobs:write']
    where user_id = u;
  update public.api_keys set rate_count = 120 where id = keyid;
  result := public.api_authenticate(repeat('a',64), 'sources:read');
  if result->>'status' <> '429' then raise exception 'rate limit failed'; end if;
  update public.api_keys set revoked_at = now() where id = keyid;
  result := public.api_authenticate(repeat('a',64), 'sources:read');
  if result->>'status' <> '401' then raise exception 'revocation failed'; end if;

  insert into public.rss_sources(name, feed_url) values ('API test', 'https://example.invalid/' || u)
    returning id into src;
  insert into public.articles(source_id,title,canonical_url,normalized_url)
    values (src,'test','https://example.invalid/a/' || u,'https://example.invalid/a/' || u)
    returning id into art;
  insert into public.video_jobs(article_id, production_mode, status)
    values (art, 'manual_clips', 'awaiting_review') returning id into job;
  insert into public.video_scripts(article_id, job_id, hook, full_text)
    values (art, job, 'test', 'test') returning id into script;
  result := public.api_job_transition(job, 'approve', u, gen_random_uuid());
  if result->>'ok' <> 'false' then raise exception 'unrelated script accepted'; end if;
  result := public.api_job_transition(job, 'approve', u, script);
  if result->>'ok' <> 'true' then raise exception 'approval failed: %', result; end if;
  insert into public.video_scenes(job_id, scene_order, duration_seconds)
    values (job, 1, 5) returning id into scene;
  insert into public.api_uploads(key_id, job_id, scene_id, storage_key, filename, mime, size_bytes)
    values (keyid, job, scene, 'jobs/' || job || '/manual/scene-01-test-upload.mp4',
      'test.mp4', 'video/mp4', 100) returning id into ticket;
  result := public.api_complete_upload(ticket, keyid);
  if result->>'ok' <> 'true' then raise exception 'upload completion failed: %', result; end if;
  result := public.api_job_transition(job, 'finalize', u);
  if result->>'ok' <> 'true' then raise exception 'finalize failed: %', result; end if;
end;
$$;
rollback;
