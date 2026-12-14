-- ============================================================================
-- StudySprint Migration: On-Demand AI Solve + Web Push Subscriptions
-- Safe to run repeatedly on an existing StudySprint Supabase database.
-- ============================================================================

create extension if not exists pgcrypto;

-- 1. Create public.push_subscriptions table with user-scoped RLS
create table if not exists public.push_subscriptions (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  endpoint text not null unique,
  p256dh text not null,
  auth text not null,
  device_label text,
  created_at timestamptz default now(),
  updated_at timestamptz default now()
);

alter table public.push_subscriptions enable row level security;
drop policy if exists "push_subscriptions_owner_all" on public.push_subscriptions;
create policy "push_subscriptions_owner_all"
  on public.push_subscriptions
  for all
  to authenticated
  using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);

alter table public.push_subscriptions
  drop constraint if exists push_subscriptions_endpoint_allowlist_check;
alter table public.push_subscriptions
  add constraint push_subscriptions_endpoint_allowlist_check
  check (
    endpoint ~* '^https://(fcm\.googleapis\.com|updates\.push\.services\.mozilla\.com|web\.push\.apple\.com|[a-z0-9-]+(\.[a-z0-9-]+)*\.push\.apple\.com|[a-z0-9-]+(\.[a-z0-9-]+)*\.notify\.windows\.com)(:[0-9]+)?(/|$)'
  );

create index if not exists idx_push_subscriptions_user_id on public.push_subscriptions(user_id);

-- 2. Extend public.tasks with on-demand solve & push notification tracking
alter table public.tasks
  add column if not exists task_type text default 'Assignment',
  add column if not exists remaining_hours numeric(5,2) default 2.0,
  add column if not exists difficulty integer default 3,
  add column if not exists preparation_level numeric(5,2) default 0,
  add column if not exists personal_priority integer default 3,
  add column if not exists completed_at timestamptz,
  add column if not exists classroom_course_id text,
  add column if not exists classroom_work_id text,
  add column if not exists draft_url text,
  add column if not exists draft_status text default 'idle',
  add column if not exists notified_created_at timestamptz,
  add column if not exists notified_24h_at timestamptz;

-- Ensure draft_status check constraint and default exist cleanly
update public.tasks
  set draft_url = coalesce(draft_url, solution_doc_url)
  where draft_url is null and solution_doc_url is not null;

update public.tasks
  set draft_status = case
    when coalesce(draft_url, solution_doc_url) is not null and coalesce(draft_url, solution_doc_url) <> '' then 'ready'
    when draft_status in ('idle', 'solving', 'ready', 'failed') then draft_status
    else 'idle'
  end;

alter table public.tasks alter column draft_status set default 'idle';
alter table public.tasks drop constraint if exists tasks_draft_status_check;
alter table public.tasks
  add constraint tasks_draft_status_check
  check (draft_status in ('idle', 'solving', 'ready', 'failed'));

-- 3. Fix corrupted UTF-8 mojibake / empty subject icons
UPDATE public.subjects SET icon = 'book' WHERE icon LIKE '%ðŸ%' OR icon IS NULL;
ALTER TABLE public.subjects ALTER COLUMN icon SET DEFAULT 'book';

-- 4. Ensure classroom_sync_log columns & table grants for authenticated / service_role
ALTER TABLE public.classroom_sync_log
  ADD COLUMN IF NOT EXISTS status text DEFAULT 'success',
  ADD COLUMN IF NOT EXISTS source text DEFAULT 'classroom_api',
  ADD COLUMN IF NOT EXISTS fetched_count integer DEFAULT 0,
  ADD COLUMN IF NOT EXISTS total_fetched integer DEFAULT 0,
  ADD COLUMN IF NOT EXISTS added_count integer DEFAULT 0,
  ADD COLUMN IF NOT EXISTS skipped_count integer DEFAULT 0,
  ADD COLUMN IF NOT EXISTS summary text DEFAULT '',
  ADD COLUMN IF NOT EXISTS error_message text DEFAULT '',
  ADD COLUMN IF NOT EXISTS synced_at timestamptz DEFAULT now();

ALTER TABLE public.classroom_sync_log
  ALTER COLUMN status SET DEFAULT 'success';

ALTER TABLE public.user_settings
  ADD COLUMN IF NOT EXISTS settings jsonb NOT NULL DEFAULT '{}'::jsonb;

ALTER TABLE public.tasks ALTER COLUMN user_id SET NOT NULL;
ALTER TABLE public.subjects ALTER COLUMN user_id SET NOT NULL;
ALTER TABLE public.classroom_sync_log ALTER COLUMN user_id SET NOT NULL;

REVOKE ALL ON ALL TABLES IN SCHEMA public FROM anon, PUBLIC;
REVOKE TRUNCATE, TRIGGER, REFERENCES ON ALL TABLES IN SCHEMA public FROM anon, authenticated, PUBLIC;

GRANT USAGE ON SCHEMA public TO authenticated, service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE
  public.subjects,
  public.tasks,
  public.user_settings,
  public.push_subscriptions,
  public.classroom_sync_log
  TO authenticated, service_role;

DROP POLICY IF EXISTS "Own subjects" ON public.subjects;
DROP POLICY IF EXISTS "subjects_owner_all" ON public.subjects;
CREATE POLICY "subjects_owner_all"
  ON public.subjects
  FOR ALL
  TO authenticated
  USING ((select auth.uid()) = user_id)
  WITH CHECK ((select auth.uid()) = user_id);

DROP POLICY IF EXISTS "Own tasks" ON public.tasks;
DROP POLICY IF EXISTS "tasks_owner_all" ON public.tasks;
CREATE POLICY "tasks_owner_all"
  ON public.tasks
  FOR ALL
  TO authenticated
  USING ((select auth.uid()) = user_id)
  WITH CHECK ((select auth.uid()) = user_id);

DROP POLICY IF EXISTS "Own settings" ON public.user_settings;
DROP POLICY IF EXISTS "user_settings_owner_all" ON public.user_settings;
CREATE POLICY "user_settings_owner_all"
  ON public.user_settings
  FOR ALL
  TO authenticated
  USING ((select auth.uid()) = user_id)
  WITH CHECK ((select auth.uid()) = user_id);

DROP POLICY IF EXISTS "Own sync logs" ON public.classroom_sync_log;
DROP POLICY IF EXISTS "classroom_sync_log_owner_all" ON public.classroom_sync_log;
CREATE POLICY "classroom_sync_log_owner_all"
  ON public.classroom_sync_log
  FOR ALL
  TO authenticated
  USING ((select auth.uid()) = user_id)
  WITH CHECK ((select auth.uid()) = user_id);

NOTIFY pgrst, 'reload schema';
