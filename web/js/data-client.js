/**
 * StudySprint Unified Data Adapter (Cloud Supabase Mode + Local Python Mode).
 */
(function () {
  const DEFAULT_SETTINGS = {
    daily_study_hours: 4.0,
    preferred_days: ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'],
    planning_horizon_days: 7,
    default_task_duration: 2.0,
    semester: 'Semester 4 - B.Tech CSE',
    exam_period: 'End-Term Exams 2026',
    onboarding_completed: true,
    chat_model: 'gemini-3.5-flash-lite',
    classroom_auto_sync: true,
    classroom_sync_interval_min: 15,
    classroom_auto_complete: true,
    classroom_ai_estimate: true,
    classroom_last_sync: '',
    classroom_last_error: '',
    classroom_subject_map: {}
  };

  const LOCAL_CHAT_KEY = 'studysprint_cloud_chat_history';

  function parseIsoDate(raw) {
    if (!raw) return null;
    const str = String(raw).slice(0, 10);
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(str);
    if (!m) return null;
    const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
    return Number.isNaN(d.getTime()) ? null : d;
  }

  function formatIsoDate(dt) {
    const y = dt.getFullYear();
    const m = String(dt.getMonth() + 1).padStart(2, '0');
    const d = String(dt.getDate()).padStart(2, '0');
    return `${y}-${m}-${d}`;
  }

  function calculateTaskPriority(task, refDate) {
    const isCompleted = String(task.status || 'pending').toLowerCase() === 'completed';
    const dObj = parseIsoDate(task.deadline || task.due_date);
    let urgency = 50.0;
    if (isCompleted) {
      urgency = 0.0;
    } else if (dObj) {
      const days = Math.round((dObj.getTime() - refDate.getTime()) / 86400000);
      if (days <= 0) urgency = 100.0;
      else if (days === 1) urgency = 90.0;
      else if (days === 2) urgency = 80.0;
      else if (days === 3) urgency = 70.0;
      else if (days === 4) urgency = 60.0;
      else if (days === 5) urgency = 50.0;
      else if (days === 6) urgency = 40.0;
      else if (days === 7) urgency = 30.0;
      else if (days <= 14) urgency = 20.0;
      else urgency = 10.0;
    }

    const diff = Math.max(1, Math.min(5, Number(task.difficulty || 3)));
    const prep = Math.max(0, Math.min(100, Number(task.preparation_level ?? 0)));
    const prio = Math.max(1, Math.min(5, Number(task.personal_priority || 3)));
    const diffScore = (diff / 5) * 100;
    const prepGap = 100 - prep;
    const prioScore = (prio / 5) * 100;
    const score = Math.round((0.30 * urgency + 0.20 * diffScore + 0.20 * prepGap + 0.30 * prioScore) * 100) / 100;
    return {
      urgency_score: urgency,
      preparation_gap: Math.round(prepGap * 100) / 100,
      priority_score: score
    };
  }

  function generateLocalStudyPlan(tasks, dailyHours, horizonDays, preferredDays) {
    const now = new Date();
    const refDate = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const capPerDay = Math.max(0.5, Number(dailyHours || 4.0));
    const horizon = Math.max(1, Math.min(60, parseInt(horizonDays || 7, 10)));
    const dayNames = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
    const allowedDays = Array.isArray(preferredDays) && preferredDays.length > 0 ? new Set(preferredDays) : null;

    const days = [];
    for (let i = 0; i < horizon; i++) {
      const d = new Date(refDate.getTime() + i * 86400000);
      const dayName = dayNames[d.getDay()];
      const active = !allowedDays || allowedDays.has(dayName);
      const cap = active ? capPerDay : 0.0;
      days.push({
        date: formatIsoDate(d),
        display_date: d.toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' }),
        day_name: dayName,
        day_index: i,
        capacity: cap,
        allocated_hours: 0.0,
        remaining_capacity: cap,
        sessions: []
      });
    }

    const pending = tasks
      .filter(t => String(t.status || 'pending').toLowerCase() === 'pending' && Number(t.remaining_hours ?? t.estimated_hours ?? 0) > 0)
      .sort((a, b) => (b.priority_score - a.priority_score) || String(a.deadline || '').localeCompare(String(b.deadline || '')));

    const infeasible_tasks = [];
    const overdue_tasks = [];

    pending.forEach(t => {
      let rem = Number(t.remaining_hours ?? t.estimated_hours ?? 2.0);
      const dObj = parseIsoDate(t.deadline) || new Date(refDate.getTime() + 365 * 86400000);
      const isOverdue = dObj < refDate;
      if (isOverdue) {
        overdue_tasks.push({
          task: t,
          days_overdue: Math.round((refDate.getTime() - dObj.getTime()) / 86400000),
          remaining_hours: rem
        });
      }

      let parts = 0;
      for (let i = 0; i < days.length && rem > 0.01; i++) {
        const curDate = new Date(refDate.getTime() + i * 86400000);
        if (!isOverdue && curDate > dObj) break;
        const slot = days[i];
        if (slot.remaining_capacity <= 0.01) continue;
        const alloc = Math.round(Math.min(rem, slot.remaining_capacity) * 100) / 100;
        if (alloc <= 0) continue;
        parts += 1;
        slot.sessions.push({
          task_id: t.task_id,
          task_title: t.title,
          subject_id: t.subject_id,
          subject_name: t.subject_name,
          subject_color: t.subject_color || '#3B82F6',
          task_type: t.task_type || 'Assignment',
          deadline: t.deadline || '',
          priority_score: t.priority_score || 0,
          allocated_hours: alloc,
          is_split: parts > 1 || alloc < rem,
          split_part: parts,
          source: t.source || 'manual',
          external_url: t.external_url || '',
          reason: isOverdue ? 'Overdue rescue session' : 'Highest weighted priority before deadline'
        });
        slot.allocated_hours = Math.round((slot.allocated_hours + alloc) * 100) / 100;
        slot.remaining_capacity = Math.round(Math.max(0, slot.remaining_capacity - alloc) * 100) / 100;
        rem = Math.round(Math.max(0, rem - alloc) * 100) / 100;
      }

      if (rem > 0.05) {
        infeasible_tasks.push({
          task_id: t.task_id,
          title: t.title,
          subject_name: t.subject_name,
          deadline: t.deadline || '',
          unscheduled_hours: rem
        });
      }
    });

    return {
      daily_plan: days,
      infeasible_tasks,
      overdue_tasks,
      today_sessions: days[0] ? days[0].sessions : [],
      total_allocated_hours: Math.round(days.reduce((s, d) => s + d.allocated_hours, 0) * 100) / 100,
      total_capacity_hours: Math.round(days.reduce((s, d) => s + d.capacity, 0) * 100) / 100
    };
  }

  function escapeIcsText(str) {
    return String(str || '')
      .replace(/\\/g, '\\\\')
      .replace(/\r?\n/g, '\\n')
      .replace(/;/g, '\\;')
      .replace(/,/g, '\\,');
  }

  function buildIcsPayload(plan) {
    const stamp = new Date().toISOString().replace(/[-:]/g, '').replace(/\.\d+Z$/, 'Z');
    const lines = [
      'BEGIN:VCALENDAR',
      'VERSION:2.0',
      'PRODID:-//StudySprint//Academic Scheduler//EN',
      'CALSCALE:GREGORIAN',
      'METHOD:PUBLISH',
      'X-WR-CALNAME:StudySprint Study Plan'
    ];
    const pad = n => String(n).padStart(2, '0');
    const fmtLocal = dt => `${dt.getFullYear()}${pad(dt.getMonth() + 1)}${pad(dt.getDate())}T${pad(dt.getHours())}${pad(dt.getMinutes())}00`;

    (plan.daily_plan || []).forEach(day => {
      const d = parseIsoDate(day.date);
      if (!d) return;
      let cursor = new Date(d.getFullYear(), d.getMonth(), d.getDate(), 9, 0, 0);
      (day.sessions || []).forEach((sess, idx) => {
        const mins = Math.max(15, Math.round(Number(sess.allocated_hours || 1) * 60));
        const end = new Date(cursor.getTime() + mins * 60000);
        lines.push(
          'BEGIN:VEVENT',
          `UID:${sess.task_id}-${day.date}-${idx}@studysprint.app`,
          `DTSTAMP:${stamp}`,
          `DTSTART:${fmtLocal(cursor)}`,
          `DTEND:${fmtLocal(end)}`,
          `SUMMARY:${escapeIcsText(`[${sess.subject_name || 'Study'}] ${sess.task_title || 'Session'}`)}`,
          `DESCRIPTION:${escapeIcsText(`Type: ${sess.task_type || 'Assignment'} | Allocated: ${sess.allocated_hours}h`)}`,
          'STATUS:CONFIRMED',
          'END:VEVENT'
        );
        cursor = end;
      });
    });

    lines.push('END:VCALENDAR');
    return lines.join('\r\n') + '\r\n';
  }

  class StudySprintDataClient {
    constructor(config) {
      this.config = config || window.STUDYSPRINT_CONFIG || {};
      this.supabase = null;
      this.session = null;
      this.user = null;
      this._cloudCache = { settings: { ...DEFAULT_SETTINGS }, subjects: [], tasks: [], classroom: {} };
    }

    isCloudMode() {
      return Boolean(
        String(this.config.SUPABASE_URL || '').trim() &&
        String(this.config.SUPABASE_PUBLISHABLE_KEY || '').trim()
      );
    }

    async init() {
      if (!this.isCloudMode()) return { mode: 'local', session: null };
      if (!this.supabase) {
        let createClientFn = window.__SUPABASE_CREATE_CLIENT__;
        if (!createClientFn) {
          const mod = await import('https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2.120.0/+esm');
          createClientFn = mod.createClient;
        }
        this.supabase = createClientFn(this.config.SUPABASE_URL, this.config.SUPABASE_PUBLISHABLE_KEY);
      }
      const { data } = await this.supabase.auth.getSession();
      this.session = data ? data.session : null;
      this.user = this.session ? this.session.user : null;
      return { mode: 'cloud', session: this.session };
    }

    async signIn(email, password) {
      await this.init();
      const { data, error } = await this.supabase.auth.signInWithPassword({ email, password });
      if (error) throw error;
      this.session = data.session;
      this.user = data.user;
      return data;
    }

    async signUp(email, password) {
      await this.init();
      const { data, error } = await this.supabase.auth.signUp({ email, password });
      if (error) throw error;
      if (data.session) {
        this.session = data.session;
        this.user = data.user;
      }
      return data;
    }

    async signOut() {
      if (!this.isCloudMode() || !this.supabase) return;
      await this.supabase.auth.signOut();
      this.session = null;
      this.user = null;
    }

    _requireUser() {
      if (!this.user) {
        const err = new Error('Please sign in to access your StudySprint Cloud workspace.');
        err.code = 'AUTH_REQUIRED';
        throw err;
      }
      return this.user;
    }

    _mapSubjectRow(row) {
      const id = String(row.id || row.subject_id || '');
      return {
        subject_id: id,
        name: row.name || '',
        description: row.description || '',
        color: row.color || '#3B82F6',
        icon: row.icon || 'book',
        created_at: row.created_at || ''
      };
    }

    _mapTaskRow(row, subColorMap, refDate) {
      const id = String(row.id || row.task_id || '');
      const subId = String(row.subject_id || '');
      const deadline = row.due_date || row.deadline || '';
      const est = Number(row.estimated_hours ?? 2.0);
      const rem = Number(row.remaining_hours ?? (row.status === 'completed' ? 0 : est));
      const resolvedDraftUrl = row.draft_url || row.solution_doc_url || '';
      const resolvedDraftStatus = row.draft_status || (resolvedDraftUrl ? 'ready' : 'idle');
      const base = {
        task_id: id,
        subject_id: subId,
        subject_name: row.subject_name || 'Uncategorized',
        subject_color: subColorMap[subId] || '#3B82F6',
        title: row.title || 'Untitled Task',
        task_type: row.task_type || 'Assignment',
        description: row.description || '',
        deadline: deadline ? String(deadline).slice(0, 10) : '',
        personal_priority: Number(row.personal_priority ?? (row.is_missing ? 4 : 3)),
        difficulty: Number(row.difficulty ?? 3),
        preparation_level: Number(row.preparation_level ?? 0),
        estimated_hours: est,
        remaining_hours: rem,
        status: row.status || 'pending',
        created_at: row.created_at || '',
        completed_at: row.completed_at || '',
        source: row.source || (row.classroom_id ? 'classroom' : 'manual'),
        external_id: row.classroom_id || row.external_id || '',
        external_url: row.classroom_url || row.external_url || '',
        classroom_course_id: row.classroom_course_id || '',
        classroom_work_id: row.classroom_work_id || '',
        draft_url: resolvedDraftUrl,
        solution_doc_url: resolvedDraftUrl,
        draft_status: resolvedDraftStatus
      };
      return { ...base, ...calculateTaskPriority(base, refDate) };
    }

    async getBootstrap() {
      if (!this.isCloudMode()) {
        const res = await fetch('/api/bootstrap');
        if (!res.ok) throw new Error('Failed to fetch application bootstrap data.');
        return res.json();
      }

      await this.init();
      if (!this.user) {
        return {
          success: true,
          auth_required: true,
          date: formatIsoDate(new Date()),
          settings: { ...DEFAULT_SETTINGS },
          subjects: [],
          tasks: [],
          metrics: { total_tasks: 0, pending_tasks: 0, completed_tasks: 0, overdue_pending_tasks: 0, remaining_study_hours: 0 },
          subject_analytics: [],
          deadline_breakdown: {},
          insights: [],
          study_plan: generateLocalStudyPlan([], 4.0, 7),
          classroom: { connected: false, connecting: false, syncing: false, needs_login: false, last_sync: '', last_error: '', revision: 0, playwright_ready: true, cloud_mode: true }
        };
      }

      const uid = this.user.id;
      const [subRes, taskRes, setRes, logRes] = await Promise.all([
        this.supabase.from('subjects').select('*').eq('user_id', uid).order('created_at', { ascending: true }),
        this.supabase.from('tasks').select('*').eq('user_id', uid).order('created_at', { ascending: false }),
        this.supabase.from('user_settings').select('*').eq('user_id', uid).maybeSingle(),
        this.supabase.from('classroom_sync_log').select('*').eq('user_id', uid).order('synced_at', { ascending: false }).limit(1)
      ]);

      if (subRes.error) throw subRes.error;
      if (taskRes.error) throw taskRes.error;

      const subjects = (subRes.data || []).map(r => this._mapSubjectRow(r));
      const subColorMap = Object.fromEntries(subjects.map(s => [s.subject_id, s.color]));
      const now = new Date();
      const refDate = new Date(now.getFullYear(), now.getMonth(), now.getDate());
      const tasks = (taskRes.data || []).map(r => this._mapTaskRow(r, subColorMap, refDate));
      const settings = { ...DEFAULT_SETTINGS, ...(setRes.data && setRes.data.settings ? setRes.data.settings : (setRes.data || {})) };

      const latestLog = logRes.data && logRes.data[0] ? logRes.data[0] : null;
      const classroom = {
        connected: Boolean(latestLog),
        connecting: false,
        syncing: false,
        needs_login: false,
        last_sync: latestLog ? (latestLog.synced_at || '') : '',
        last_summary: latestLog ? {
          added: latestLog.added_count || 0,
          skipped: latestLog.skipped_count || 0,
          fetched: latestLog.fetched_count || 0,
          source: latestLog.source || 'apps_script',
          synced_at: latestLog.synced_at || ''
        } : null,
        last_error: '',
        revision: latestLog ? 1 : 0,
        playwright_ready: true,
        cloud_mode: true
      };

      const pending = tasks.filter(t => t.status === 'pending');
      const completed = tasks.filter(t => t.status === 'completed');
      const todayIso = formatIsoDate(refDate);
      const metrics = {
        total_tasks: tasks.length,
        pending_tasks: pending.length,
        completed_tasks: completed.length,
        completion_rate: tasks.length ? Math.round((completed.length / tasks.length) * 1000) / 10 : 0,
        overdue_pending_tasks: pending.filter(t => t.deadline && t.deadline < todayIso).length,
        remaining_study_hours: Math.round(pending.reduce((s, t) => s + Number(t.remaining_hours || 0), 0) * 10) / 10
      };

      const subject_analytics = subjects.map(s => {
        const subTasks = tasks.filter(t => t.subject_id === s.subject_id);
        const subPending = subTasks.filter(t => t.status === 'pending');
        const avgGap = subPending.length ? subPending.reduce((acc, t) => acc + Number(t.preparation_gap || 0), 0) / subPending.length : 0;
        return {
          subject_id: s.subject_id,
          subject_name: s.name,
          total_tasks: subTasks.length,
          completed_tasks: subTasks.filter(t => t.status === 'completed').length,
          remaining_hours: Math.round(subPending.reduce((acc, t) => acc + Number(t.remaining_hours || 0), 0) * 10) / 10,
          avg_prep_gap: Math.round(avgGap * 10) / 10
        };
      });

      const study_plan = generateLocalStudyPlan(tasks, settings.daily_study_hours, settings.planning_horizon_days, settings.preferred_days);
      this._cloudCache = { settings, subjects, tasks, classroom };

      return {
        success: true,
        auth_required: false,
        date: todayIso,
        settings,
        subjects,
        tasks,
        metrics,
        subject_analytics,
        deadline_breakdown: {},
        insights: [],
        study_plan,
        classroom
      };
    }

    async saveTask(taskId, payload) {
      if (!this.isCloudMode()) {
        const url = taskId ? `/api/tasks/${taskId}` : '/api/tasks';
        const res = await fetch(url, { method: taskId ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
        return res.json();
      }
      const user = this._requireUser();
      const sub = (this._cloudCache.subjects || []).find(s => s.subject_id === payload.subject_id);
      const row = {
        user_id: user.id,
        subject_id: payload.subject_id || null,
        subject_name: sub ? sub.name : (payload.subject_name || 'General'),
        title: payload.title,
        task_type: payload.task_type || 'Assignment',
        description: payload.description || '',
        due_date: payload.deadline || null,
        estimated_hours: Number(payload.estimated_hours || 2.0),
        remaining_hours: taskId ? undefined : Number(payload.estimated_hours || 2.0),
        difficulty: Number(payload.difficulty || 3),
        preparation_level: Number(payload.preparation_level ?? 0),
        personal_priority: Number(payload.personal_priority || 3)
      };
      if (taskId) {
        const { error } = await this.supabase.from('tasks').update(row).eq('id', taskId).eq('user_id', user.id);
        if (error) throw error;
        return { success: true, message: 'Task updated!' };
      }
      row.status = 'pending';
      row.source = 'manual';
      const { error } = await this.supabase.from('tasks').insert([row]);
      if (error) throw error;
      return { success: true, message: 'Task created!' };
    }

    async completeTask(taskId) {
      if (!this.isCloudMode()) {
        const res = await fetch(`/api/tasks/${taskId}/complete`, { method: 'POST' });
        return res.json();
      }
      const user = this._requireUser();
      const { error } = await this.supabase.from('tasks').update({
        status: 'completed',
        completed_at: new Date().toISOString(),
        remaining_hours: 0
      }).eq('id', taskId).eq('user_id', user.id);
      if (error) throw error;
      return { success: true, message: 'Task marked complete!' };
    }

    async reopenTask(taskId) {
      if (!this.isCloudMode()) {
        const res = await fetch(`/api/tasks/${taskId}/reopen`, { method: 'POST' });
        return res.json();
      }
      const user = this._requireUser();
      const existing = (this._cloudCache.tasks || []).find(t => t.task_id === taskId);
      const { error } = await this.supabase.from('tasks').update({
        status: 'pending',
        completed_at: null,
        remaining_hours: existing ? Math.max(0.5, Number(existing.estimated_hours || 2.0)) : 2.0
      }).eq('id', taskId).eq('user_id', user.id);
      if (error) throw error;
      return { success: true, message: 'Task reopened!' };
    }

    async deleteTask(taskId) {
      if (!this.isCloudMode()) {
        const res = await fetch(`/api/tasks/${taskId}`, { method: 'DELETE' });
        return res.json();
      }
      const user = this._requireUser();
      const { error } = await this.supabase.from('tasks').delete().eq('id', taskId).eq('user_id', user.id);
      if (error) throw error;
      return { success: true, message: 'Task deleted successfully.' };
    }

    async logFocusSession(taskId, minutes) {
      if (!this.isCloudMode()) {
        const res = await fetch(`/api/tasks/${encodeURIComponent(taskId)}/log-session`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ minutes })
        });
        const data = await res.json();
        if (!res.ok || !data.success) throw new Error(data.error || 'Failed to log focus session.');
        return data;
      }
      const user = this._requireUser();
      const task = (this._cloudCache.tasks || []).find(t => t.task_id === taskId);
      if (!task) throw new Error('Task not found.');
      const hrs = minutes / 60;
      const newRem = Math.round(Math.max(0, Number(task.remaining_hours || 0) - hrs) * 100) / 100;
      const est = Math.max(0.5, Number(task.estimated_hours || 2.0));
      const bump = Math.min(100, Math.round(((hrs / est) * 100) + Number(task.preparation_level || 0)));
      const { error } = await this.supabase.from('tasks').update({
        remaining_hours: newRem,
        preparation_level: bump
      }).eq('id', taskId).eq('user_id', user.id);
      if (error) throw error;
      return { success: true, task: { ...task, remaining_hours: newRem, preparation_level: bump } };
    }

    async saveSubject(subId, payload) {
      if (!this.isCloudMode()) {
        const url = subId ? `/api/subjects/${subId}` : '/api/subjects';
        const res = await fetch(url, { method: subId ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
        return res.json();
      }
      const user = this._requireUser();
      const row = { user_id: user.id, name: payload.name, description: payload.description || '', color: payload.color || '#3B82F6', icon: payload.icon || 'book' };
      const q = subId
        ? this.supabase.from('subjects').update(row).eq('id', subId).eq('user_id', user.id)
        : this.supabase.from('subjects').insert([row]);
      const { error } = await q;
      if (error) throw error;
      return { success: true, message: 'Subject saved!' };
    }

    async deleteSubject(subjectId, force = false) {
      if (!this.isCloudMode()) {
        const res = await fetch(`/api/subjects/${subjectId}?force=${force ? 'true' : 'false'}`, { method: 'DELETE' });
        return res.json();
      }
      const user = this._requireUser();
      const hasTasks = (this._cloudCache.tasks || []).some(t => t.subject_id === subjectId);
      if (hasTasks && !force) {
        return { success: false, error: 'Subject still has tasks assigned.' };
      }
      if (force) {
        await this.supabase.from('tasks').delete().eq('subject_id', subjectId).eq('user_id', user.id);
      }
      const { error } = await this.supabase.from('subjects').delete().eq('id', subjectId).eq('user_id', user.id);
      if (error) throw error;
      return { success: true, message: 'Subject deleted.' };
    }

    async saveSettings(payload) {
      if (!this.isCloudMode()) {
        const res = await fetch('/api/settings', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
        return res.json();
      }
      const user = this._requireUser();
      const merged = { ...(this._cloudCache.settings || DEFAULT_SETTINGS), ...payload };
      const { error } = await this.supabase.from('user_settings').upsert({ user_id: user.id, settings: merged }, { onConflict: 'user_id' });
      if (error) throw error;
      this._cloudCache.settings = merged;
      return { success: true, settings: merged };
    }

    async seedSampleData() {
      if (!this.isCloudMode()) {
        const res = await fetch('/api/seed', { method: 'POST' });
        return res.json();
      }
      return { success: false, error: 'Demo seeding is only available in Local Mode.' };
    }

    async resetWorkspace() {
      if (!this.isCloudMode()) {
        const res = await fetch('/api/reset', { method: 'POST' });
        return res.json();
      }
      const user = this._requireUser();
      const { error: taskErr } = await this.supabase.from('tasks').delete().eq('user_id', user.id);
      if (taskErr) throw taskErr;
      const { error: subErr } = await this.supabase.from('subjects').delete().eq('user_id', user.id);
      if (subErr) throw subErr;
      this._cloudCache.tasks = [];
      this._cloudCache.subjects = [];
      return { success: true, message: 'Cloud workspace cleared.' };
    }

    async previewSchedule(dailyHours, horizonDays) {
      if (!this.isCloudMode()) {
        const res = await fetch(`/api/schedule/preview?daily_hours=${encodeURIComponent(dailyHours)}&horizon_days=${encodeURIComponent(horizonDays)}`);
        if (!res.ok) throw new Error('Failed to load schedule preview.');
        return res.json();
      }
      const plan = generateLocalStudyPlan(
        this._cloudCache.tasks || [],
        dailyHours,
        horizonDays,
        (this._cloudCache.settings && this._cloudCache.settings.preferred_days) || DEFAULT_SETTINGS.preferred_days
      );
      return { success: true, daily_hours: dailyHours, horizon_days: horizonDays, study_plan: plan };
    }

    async exportScheduleIcs(studyPlan) {
      if (!this.isCloudMode()) {
        const link = document.createElement('a');
        link.href = '/api/schedule/export.ics';
        link.download = 'studysprint-plan.ics';
        document.body.appendChild(link);
        link.click();
        link.remove();
        return;
      }
      const icsText = buildIcsPayload(studyPlan || {});
      const blob = new Blob([icsText], { type: 'text/calendar;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = 'studysprint-plan.ics';
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    }

    async getClassroomStatus() {
      if (!this.isCloudMode()) {
        const res = await fetch('/api/classroom/status');
        if (!res.ok) return null;
        return res.json();
      }
      if (!this.user) {
        return { success: true, connected: false, connecting: false, syncing: false, needs_login: false, last_sync: '', last_error: '', revision: 0, playwright_ready: true, cloud_mode: true };
      }
      const { data, error } = await this.supabase.from('classroom_sync_log').select('*').eq('user_id', this.user.id).order('synced_at', { ascending: false }).limit(1);
      const row = (!error && data && data[0]) ? data[0] : null;
      return {
        success: true,
        connected: Boolean(row),
        connecting: false,
        syncing: false,
        needs_login: false,
        last_sync: row ? (row.synced_at || '') : '',
        last_summary: row ? { added: row.added_count || 0, skipped: row.skipped_count || 0, synced_at: row.synced_at || '' } : null,
        last_error: '',
        revision: row ? 1 : 0,
        playwright_ready: true,
        cloud_mode: true
      };
    }

    async getChatHistory() {
      if (!this.isCloudMode()) {
        const res = await fetch('/api/chat/history');
        if (!res.ok) return { success: false, history: [] };
        return res.json();
      }
      try {
        const raw = localStorage.getItem(LOCAL_CHAT_KEY);
        return { success: true, history: raw ? JSON.parse(raw) : [] };
      } catch (_) {
        return { success: true, history: [] };
      }
    }

    async sendChatMessage(message, model, history) {
      if (!this.isCloudMode()) {
        const res = await fetch('/api/chat', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ message, model })
        });
        return res.json();
      }
      const user = this._requireUser();
      const token = this.session && this.session.access_token ? this.session.access_token : '';
      const aiUrl = this.config.AI_PROXY_PATH || '/api/ai';
      const contextTasks = (this._cloudCache.tasks || []).filter(t => t.status === 'pending').slice(0, 12).map(t => ({
        title: t.title, subject: t.subject_name, deadline: t.deadline, remaining_hours: t.remaining_hours, priority_score: t.priority_score
      }));
      const res = await fetch(aiUrl, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`
        },
        body: JSON.stringify({ mode: 'chat', message, model, history: (history || []).slice(-10), context: { user_id: user.id, tasks: contextTasks } })
      });
      const data = await res.json();
      if (!res.ok || !data.success) throw new Error(data.error || 'AI service unavailable.');
      const nextHistory = [...(history || []), { role: 'user', content: message, timestamp: new Date().toISOString() }, { role: 'assistant', content: data.reply, timestamp: new Date().toISOString() }];
      try { localStorage.setItem(LOCAL_CHAT_KEY, JSON.stringify(nextHistory)); } catch (_) {}
      return { success: true, history: nextHistory };
    }

    async clearChatHistory() {
      if (!this.isCloudMode()) {
        const res = await fetch('/api/chat/history', { method: 'DELETE' });
        return res.json();
      }
      try { localStorage.removeItem(LOCAL_CHAT_KEY); } catch (_) {}
      return { success: true };
    }

    async _getAccessToken() {
      if (this.session && this.session.access_token) return this.session.access_token;
      if (this.supabase) {
        const { data } = await this.supabase.auth.getSession();
        if (data && data.session) {
          this.session = data.session;
          this.user = data.session.user;
          return data.session.access_token || '';
        }
      }
      return '';
    }

    async solveTaskWithAI(taskId) {
      if (!this.isCloudMode()) {
        throw new Error('On-demand AI Docs solver is available in Cloud Mode.');
      }
      this._requireUser();
      const token = await this._getAccessToken();
      const solveUrl = this.config.SOLVE_PROXY_PATH || '/api/solve';
      const res = await fetch(solveUrl, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`
        },
        body: JSON.stringify({ task_id: taskId })
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.ok || !data.draft_url) {
        throw new Error(data.error || `Solve request failed (HTTP ${res.status}).`);
      }
      if (Array.isArray(this._cloudCache.tasks)) {
        const t = this._cloudCache.tasks.find(item => item.task_id === taskId);
        if (t) {
          t.draft_url = data.draft_url;
          t.solution_doc_url = data.draft_url;
          t.draft_status = 'ready';
          if (data.estimated_hours !== undefined && data.estimated_hours !== null) {
            t.estimated_hours = Number(data.estimated_hours);
          }
        }
      }
      return data;
    }

    async syncCloudClassroom() {
      if (!this.isCloudMode()) return { ok: false, fallback: true };
      this._requireUser();
      const token = await this._getAccessToken();
      const res = await fetch('/api/sync', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`
        },
        body: JSON.stringify({ action: 'sync' })
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok && !data.fallback) {
        throw new Error(data.error || `Cloud sync failed (HTTP ${res.status}).`);
      }
      return data;
    }

    getVapidPublicKey() {
      return String(this.config.VAPID_PUBLIC_KEY || '').trim();
    }

    _urlBase64ToUint8Array(base64String) {
      const padding = '='.repeat((4 - (base64String.length % 4)) % 4);
      const base64 = (base64String + padding).replace(/-/g, '+').replace(/_/g, '/');
      const rawData = atob(base64);
      const output = new Uint8Array(rawData.length);
      for (let i = 0; i < rawData.length; i++) {
        output[i] = rawData.charCodeAt(i);
      }
      return output;
    }

    async getPushSubscriptionState() {
      const supported = Boolean(
        typeof window !== 'undefined' &&
        'Notification' in window &&
        'serviceWorker' in navigator &&
        'PushManager' in window
      );
      const vapidPublicKey = this.getVapidPublicKey();
      if (!supported) {
        return { supported: false, permission: 'unsupported', subscribed: false, endpoint: '', vapidConfigured: Boolean(vapidPublicKey) };
      }
      let sub = null;
      try {
        const reg = await navigator.serviceWorker.getRegistration();
        if (reg && reg.pushManager) {
          sub = await reg.pushManager.getSubscription();
        }
      } catch (_) {}
      return {
        supported: true,
        permission: Notification.permission,
        subscribed: Boolean(sub),
        endpoint: sub ? sub.endpoint : '',
        vapidConfigured: Boolean(vapidPublicKey)
      };
    }

    async enableWebPush(deviceLabel = '') {
      if (!this.isCloudMode()) {
        throw new Error('Web Push alerts are available in Cloud Mode.');
      }
      const user = this._requireUser();
      const vapidKey = this.getVapidPublicKey();
      if (!vapidKey) {
        throw new Error('Set VAPID_PUBLIC_KEY in web/js/config.js before enabling Push Alerts.');
      }
      if (!('Notification' in window) || !('serviceWorker' in navigator) || !('PushManager' in window)) {
        throw new Error('This browser does not support Web Push notifications.');
      }

      const perm = Notification.permission === 'granted' ? 'granted' : await Notification.requestPermission();
      if (perm !== 'granted') {
        throw new Error('Notification permission was denied.');
      }

      const reg = await navigator.serviceWorker.ready;
      let sub = await reg.pushManager.getSubscription();
      if (!sub) {
        sub = await reg.pushManager.subscribe({
          userVisibleOnly: true,
          applicationServerKey: this._urlBase64ToUint8Array(vapidKey)
        });
      }

      const jsonSub = sub.toJSON();
      const p256dh = jsonSub && jsonSub.keys ? jsonSub.keys.p256dh : '';
      const auth = jsonSub && jsonSub.keys ? jsonSub.keys.auth : '';
      if (!jsonSub || !jsonSub.endpoint || !p256dh || !auth) {
        throw new Error('Browser returned an incomplete push subscription.');
      }

      const detectedDevice = deviceLabel || (
        /Android/i.test(navigator.userAgent)
          ? 'Android PWA'
          : (/Windows/i.test(navigator.userAgent) ? 'Windows Browser' : 'Web Browser')
      );

      const { error } = await this.supabase.from('push_subscriptions').upsert({
        user_id: user.id,
        endpoint: jsonSub.endpoint,
        p256dh,
        auth,
        device_label: detectedDevice,
        updated_at: new Date().toISOString()
      }, { onConflict: 'endpoint' });

      if (error) throw error;
      return { success: true, endpoint: jsonSub.endpoint };
    }

    async disableWebPush() {
      if (!this.isCloudMode()) return { success: true };
      const user = this._requireUser();
      const reg = await navigator.serviceWorker.getRegistration();
      const sub = reg && reg.pushManager ? await reg.pushManager.getSubscription() : null;
      if (sub) {
        await this.supabase
          .from('push_subscriptions')
          .delete()
          .eq('endpoint', sub.endpoint)
          .eq('user_id', user.id);
        await sub.unsubscribe().catch(() => {});
      }
      return { success: true };
    }

    async sendTestPush() {
      if (!this.isCloudMode()) {
        throw new Error('Push test is available in Cloud Mode.');
      }
      this._requireUser();
      const token = await this._getAccessToken();
      const pushUrl = this.config.PUSH_PROXY_PATH || '/api/push';
      const res = await fetch(pushUrl, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`
        },
        body: JSON.stringify({
          action: 'test',
          title: 'StudySprint Alerts Active',
          body: 'Push notifications are working on this device.',
          url: '/?tab=settings'
        })
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.ok) {
        throw new Error(data.error || `Failed to send test push (HTTP ${res.status}).`);
      }
      return data;
    }
  }

  window.StudySprintDataClient = StudySprintDataClient;
  window.dataClient = new StudySprintDataClient(window.STUDYSPRINT_CONFIG);
})();
