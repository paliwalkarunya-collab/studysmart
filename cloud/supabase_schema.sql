-- ============================================================================
-- StudySprint Full Supabase Schema (Cloud Mode + On-Demand AI Solve + Web Push)
-- Run in Supabase SQL Editor on a new project, or use supabase_push_migration.sql
-- to upgrade an existing StudySprint database.
-- ============================================================================

create extension if not exists pgcrypto;

-- 1. Subjects
create table if not exists public.subjects (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  name text not null,
  description text default '',
  color text default '#3B82F6',
  icon text default 'book',
  created_at timestamptz default now(),
  unique (user_id, name)
);

alter table public.subjects enable row level security;
drop policy if exists "subjects_owner_all" on public.subjects;
create policy "subjects_owner_all"
  on public.subjects
  for all
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);

create index if not exists idx_subjects_user_id on public.subjects(user_id);

-- 2. Tasks
create table if not exists public.tasks (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  subject_id uuid references public.subjects(id) on delete set null,
  subject_name text default 'Uncategorized',
  title text not null,
  task_type text default 'Assignment',
  description text default '',
  due_date date,
  estimated_hours numeric(5,2) default 2.0,
  remaining_hours numeric(5,2) default 2.0,
  difficulty integer default 3,
  preparation_level numeric(5,2) default 0,
  personal_priority integer default 3,
  status text default 'pending',
  source text default 'manual',
  is_missing boolean default false,
  classroom_id text,
  classroom_course_id text,
  classroom_work_id text,
  classroom_url text,
  draft_url text,
  solution_doc_url text,
  draft_status text not null default 'idle' check (draft_status in ('idle', 'solving', 'ready', 'failed')),
  notified_created_at timestamptz,
  notified_24h_at timestamptz,
  completed_at timestamptz,
  created_at timestamptz default now(),
  updated_at timestamptz default now(),
  unique (user_id, classroom_id)
);

alter table public.tasks enable row level security;
drop policy if exists "tasks_owner_all" on public.tasks;
create policy "tasks_owner_all"
  on public.tasks
  for all
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);

create index if not exists idx_tasks_user_status on public.tasks(user_id, status);
create index if not exists idx_tasks_user_due on public.tasks(user_id, due_date);

-- 3. User Settings
create table if not exists public.user_settings (
  user_id uuid primary key references auth.users(id) on delete cascade,
  settings jsonb not null default '{}'::jsonb,
  updated_at timestamptz default now()
);

alter table public.user_settings enable row level security;
drop policy if exists "user_settings_owner_all" on public.user_settings;
create policy "user_settings_owner_all"
  on public.user_settings
  for all
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);

-- 4. Classroom Sync Log
create table if not exists public.classroom_sync_log (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  status text not null default 'success',
  source text default 'classroom_api',
  fetched_count integer default 0,
  total_fetched integer default 0,
  added_count integer default 0,
  skipped_count integer default 0,
  summary text default '',
  error_message text default '',
  synced_at timestamptz default now()
);

alter table public.classroom_sync_log enable row level security;
drop policy if exists "classroom_sync_log_owner_all" on public.classroom_sync_log;
create policy "classroom_sync_log_owner_all"
  on public.classroom_sync_log
  for all
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);

create index if not exists idx_sync_log_user_time on public.classroom_sync_log(user_id, synced_at desc);

-- 5. Web Push Subscriptions (Android + Windows PWA)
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
