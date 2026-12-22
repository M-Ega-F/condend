-- Public API credentials are accessible only to the server. Existing dashboard RLS stays in force.
create table if not exists public.api_user_permissions (
  user_id uuid primary key references auth.users(id) on delete cascade,
  scopes text[] not null default '{}',
  updated_at timestamptz not null default now()
);
create table if not exists public.api_keys (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  name text not null check (char_length(name) between 1 and 100),
  key_hash text not null unique check (key_hash ~ '^[0-9a-f]{64}$'),
  prefix text not null,
  scopes text[] not null,
  created_at timestamptz not null default now(),
  expires_at timestamptz,
  revoked_at timestamptz,
  rate_window timestamptz,
  rate_count integer not null default 0
);
create index if not exists api_keys_user_idx on public.api_keys(user_id);
create table if not exists public.api_audit (
  id bigint generated always as identity primary key,
  key_id uuid references public.api_keys(id) on delete set null,
  user_id uuid references auth.users(id) on delete set null,
  permission text not null,
  method text not null,
  path text not null,
  status integer not null,
  created_at timestamptz not null default now()
);
create table if not exists public.api_requests (
  key_id uuid not null references public.api_keys(id) on delete cascade,
  request_key text not null check (char_length(request_key) between 8 and 128),
  fingerprint text not null,
  response_status integer,
  response_body jsonb,
  created_at timestamptz not null default now(),
  primary key (key_id, request_key)
);
alter table public.api_user_permissions enable row level security;
alter table public.api_keys enable row level security;
alter table public.api_audit enable row level security;
alter table public.api_requests enable row level security;
revoke all on public.api_user_permissions, public.api_keys, public.api_audit, public.api_requests
  from public, anon, authenticated;
grant all on public.api_user_permissions, public.api_keys, public.api_audit, public.api_requests to service_role;
grant usage, select on sequence public.api_audit_id_seq to service_role;

-- Check current account privileges on every request, including after a role change.
create or replace function public.api_current_access(p_user uuid)
returns jsonb language sql stable security definer set search_path = '' as $$
  select jsonb_build_object(
    'admin', exists (
      select 1 from auth.users u
      join public.app_settings s on s.key = 'admin_emails'
      cross join lateral jsonb_array_elements_text(
        case when jsonb_typeof(s.value) = 'array' then s.value else '[]'::jsonb end
      ) e(email)
      where u.id = p_user and u.email_confirmed_at is not null
        and (u.banned_until is null or u.banned_until <= now())
        and lower(u.email) = lower(e.email)
    ),
    'active', exists (select 1 from auth.users u where u.id = p_user
      and u.email_confirmed_at is not null and (u.banned_until is null or u.banned_until <= now())),
    'scopes', coalesce((select to_jsonb(p.scopes) from public.api_user_permissions p
      where p.user_id = p_user), '[]'::jsonb)
  );
$$;

-- Serialize counters per key so concurrent instances share the same limit.
create or replace function public.api_authenticate(p_hash text, p_scope text)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare k public.api_keys%rowtype; access jsonb; t timestamptz := clock_timestamp();
begin
  if p_scope is null or p_scope = '' then return jsonb_build_object('status', 403); end if;
  select * into k from public.api_keys where key_hash = p_hash for update;
  if not found or k.revoked_at is not null or (k.expires_at is not null and k.expires_at <= t) then
    return jsonb_build_object('status', 401);
  end if;
  access := public.api_current_access(k.user_id);
  if not (access->>'active')::boolean then return jsonb_build_object('status', 401); end if;
  if k.rate_window is null or k.rate_window <= t - interval '60 seconds' then
    update public.api_keys set rate_window = t, rate_count = 1 where id = k.id;
  elsif k.rate_count >= 120 then
    return jsonb_build_object('status', 429,
      'retry_after', greatest(1, ceil(extract(epoch from k.rate_window + interval '60 seconds' - t))::int));
  else
    update public.api_keys set rate_count = rate_count + 1 where id = k.id;
  end if;
  if not (p_scope = any(k.scopes)) or
    (not (access->>'admin')::boolean and not ((access->'scopes') ? p_scope)) then
    return jsonb_build_object('status', 403, 'key_id', k.id, 'user_id', k.user_id);
  end if;
  return jsonb_build_object('status', 200, 'key_id', k.id, 'user_id', k.user_id,
    'admin', (access->>'admin')::boolean);
end;
$$;
revoke all on function public.api_current_access(uuid), public.api_authenticate(text, text)
  from public, anon, authenticated;
grant execute on function public.api_current_access(uuid), public.api_authenticate(text, text)
  to service_role;

create table if not exists public.api_uploads (
  id uuid primary key default gen_random_uuid(),
  key_id uuid not null references public.api_keys(id) on delete cascade,
  job_id uuid not null references public.video_jobs(id) on delete cascade,
  scene_id uuid not null references public.video_scenes(id) on delete cascade,
  storage_key text not null unique,
  filename text not null,
  mime text not null,
  size_bytes bigint not null check (size_bytes > 0),
  expires_at timestamptz not null default now() + interval '1 hour',
  processing_at timestamptz,
  completed_at timestamptz
);
alter table public.api_uploads enable row level security;
revoke all on public.api_uploads from public, anon, authenticated;
grant all on public.api_uploads to service_role;

-- Service-only transitions used after the API checks the caller's scope.
create or replace function public.api_job_transition(
  p_job uuid, p_action text, p_user uuid, p_script uuid default null
) returns jsonb language plpgsql security definer set search_path = '' as $$
declare j public.video_jobs%rowtype; s public.video_scripts%rowtype; next_status public.job_status;
begin
  select * into j from public.video_jobs where id = p_job for update;
  if not found then return jsonb_build_object('ok', false, 'reason', 'not_found'); end if;
  if p_action = 'cancel' then
    if j.status in ('completed','failed','cancelled') then
      return jsonb_build_object('ok', false, 'reason', 'wrong_status');
    end if;
    update public.video_jobs set status = 'cancelled', cancelled_at = now(),
      next_attempt_at = null, lease_owner = null, lease_expires_at = null where id = p_job;
  elsif p_action = 'retry' then
    if j.status not in ('failed','cancelled','retry_scheduled') then
      return jsonb_build_object('ok', false, 'reason', 'wrong_status');
    end if;
    next_status := case when j.current_stage in ('rendering','quality_check')
      then j.current_stage::public.job_status else 'queued'::public.job_status end;
    update public.video_jobs set status = next_status, retry_count = 0, next_attempt_at = null,
      last_error = null, lease_owner = null, lease_expires_at = null,
      completed_at = null, cancelled_at = null where id = p_job;
  elsif p_action in ('approve','reject') then
    select * into s from public.video_scripts where job_id = p_job and article_id = j.article_id
      order by version desc, created_at desc limit 1 for update;
    if not found or s.id is distinct from p_script or j.status <> 'awaiting_review' or s.status <> 'draft' then
      return jsonb_build_object('ok', false, 'reason', 'wrong_status');
    end if;
    if p_action = 'approve' then
      update public.video_scripts set status = 'approved', approved_by = p_user,
        approved_at = now() where id = p_script;
      if j.production_mode = 'manual_clips' then
        update public.video_jobs set status = 'awaiting_manual_assets',
          current_stage = 'awaiting_manual_assets', progress = 50,
          manual_deadline_at = case when coalesce((select (value->>'deadline_days')::int
            from public.app_settings where key = 'manual_clips'), 7) > 0 then
            now() + make_interval(days => coalesce((select (value->>'deadline_days')::int
            from public.app_settings where key = 'manual_clips'), 7)) else null end,
          last_error = null, lease_owner = null, lease_expires_at = null where id = p_job;
      else
        update public.video_jobs set status = 'approved', current_stage = 'approved',
          progress = 45, last_error = null, lease_owner = null, lease_expires_at = null where id = p_job;
      end if;
    else
      update public.video_scripts set status = 'rejected' where id = p_script;
      update public.video_jobs set status = 'queued', current_stage = 'script_generating',
        progress = 0, last_error = null, lease_owner = null, lease_expires_at = null where id = p_job;
    end if;
  elsif p_action = 'finalize' then
    if j.status <> 'awaiting_manual_assets' or not exists (
      select 1 from public.video_scenes where job_id = p_job
    ) or exists (select 1 from public.video_scenes where job_id = p_job
      and (asset_id is null or manual_asset_status not in ('uploaded','validated'))) then
      return jsonb_build_object('ok', false, 'reason', 'missing_clips_or_wrong_status');
    end if;
    update public.video_jobs set status = 'manual_assets_ready', current_stage = 'manual_assets_ready',
      progress = 50, last_error = null, lease_owner = null, lease_expires_at = null where id = p_job;
  else
    return jsonb_build_object('ok', false, 'reason', 'invalid_action');
  end if;
  return jsonb_build_object('ok', true);
end;
$$;
revoke all on function public.api_job_transition(uuid, text, uuid, uuid) from public, anon, authenticated;
grant execute on function public.api_job_transition(uuid, text, uuid, uuid) to service_role;

create or replace function public.api_complete_upload(p_upload uuid, p_key uuid)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare u public.api_uploads%rowtype; a uuid; old_key text;
begin
  select * into u from public.api_uploads where id = p_upload and key_id = p_key for update;
  if not found or u.expires_at <= now() then
    return jsonb_build_object('ok', false, 'reason', 'expired');
  end if;
  if u.completed_at is not null then return jsonb_build_object('ok', true); end if;
  perform 1 from public.video_jobs where id = u.job_id and production_mode = 'manual_clips'
    and status = 'awaiting_manual_assets' for update;
  if not found then return jsonb_build_object('ok', false, 'reason', 'wrong_status'); end if;
  perform 1 from public.video_scenes where id = u.scene_id and job_id = u.job_id for update;
  if not found then return jsonb_build_object('ok', false, 'reason', 'not_found'); end if;
  select m.storage_key into old_key from public.media_assets m join public.video_scenes s
    on s.asset_id = m.id where s.id = u.scene_id;
  insert into public.media_assets(job_id, scene_id, type, source, storage_key, mime_type,
    size_bytes, provider, status, metadata)
    values (u.job_id, u.scene_id, 'manual_clip', 'manual_upload',
      replace(u.storage_key, '-upload.', '-verified.'), u.mime,
      u.size_bytes, 'manual', 'ready', jsonb_build_object('original_filename', u.filename,
      'audio_policy', 'discard')) returning id into a;
  update public.video_scenes set asset_id = a, manual_asset_status = 'uploaded',
    manual_asset_error = null where id = u.scene_id;
  if old_key is not null then
    update public.media_assets set status = 'deleted', deleted_at = now() where storage_key = old_key;
  end if;
  update public.api_uploads set completed_at = now() where id = u.id;
  return jsonb_build_object('ok', true, 'previous_key', old_key);
end;
$$;
revoke all on function public.api_complete_upload(uuid, uuid) from public, anon, authenticated;
grant execute on function public.api_complete_upload(uuid, uuid) to service_role;
