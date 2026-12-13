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
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);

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

GRANT USAGE ON SCHEMA public TO authenticated, service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.push_subscriptions, public.classroom_sync_log TO authenticated, service_role;

NOTIFY pgrst, 'reload schema';
