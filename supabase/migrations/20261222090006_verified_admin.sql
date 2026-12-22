-- Check the current Auth record as well as the token. Existing projects must
-- verify the ownership of allowlisted accounts and disable public signup.
create or replace function public.is_admin()
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1
    from auth.users u
    join public.app_settings s on s.key = 'admin_emails'
    cross join lateral jsonb_array_elements_text(
      case when jsonb_typeof(s.value) = 'array' then s.value else '[]'::jsonb end
    ) as admin_email(email)
    where u.id = auth.uid()
      and u.email_confirmed_at is not null
      and lower(u.email) = lower(nullif(auth.jwt() ->> 'email', ''))
      and lower(u.email) = lower(admin_email.email)
  );
$$;

revoke all on function public.is_admin() from public, anon;
grant execute on function public.is_admin() to authenticated, service_role;

-- Reserve retries durably so a failed GitHub dispatch can be recovered.
alter table public.video_jobs
  add column if not exists next_render_dispatch_at timestamptz,
  add column if not exists render_dispatch_retries integer not null default 0;
