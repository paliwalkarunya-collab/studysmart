/**
 * StudySprint — Vanguard High-End Web Experience Architecture
 * Seamless REST integration with Python Analytics & Scheduler Modules.
 */

class StudySprintApp {
  constructor() {
    this.state = {
      date: new Date().toISOString().split('T')[0],
      settings: {},
      subjects: [],
      tasks: [],
      metrics: {},
      subject_analytics: [],
      deadline_breakdown: {},
      insights: [],
      study_plan: {},
      chat_history: [],
      chat_loading: false,
      chat_model: 'qwen/qwen3.8-27b',
      currentTab: 'dashboard',
      taskFilterView: 'pending',
      searchQuery: '',
      filterSubject: 'ALL',
      filterType: 'ALL',
      sortBy: 'priority_desc'
    };

    this.chartInstances = {};
    this.init();
  }

  async init() {
    await this.fetchData();
    this.setupDateDisplay();
    this.bindEvents();
    this.recalcSimulator();
    await this.fetchChatHistory();
    if (this.state.settings && this.state.settings.chat_model) {
      this.state.chat_model = this.state.settings.chat_model;
      const modelSelect = document.getElementById('chat-model-select');
      if (modelSelect) modelSelect.value = this.state.chat_model;
    }
  }

  setupDateDisplay() {
    const el = document.getElementById('header-date-display');
    if (el) {
      const now = new Date();
      const options = { weekday: 'long', month: 'short', day: 'numeric', year: 'numeric' };
      el.textContent = `Live Session — ${now.toLocaleDateString('en-US', options)}`;
    }
  }

  bindEvents() {
    // Form sliders real-time label update
    const diffSlider = document.getElementById('form-task-difficulty');
    const prepSlider = document.getElementById('form-task-prep');
    const prioSlider = document.getElementById('form-task-priority');

    if (diffSlider) {
      diffSlider.addEventListener('input', () => this.updateTaskFormSliders());
    }
    if (prepSlider) {
      prepSlider.addEventListener('input', () => this.updateTaskFormSliders());
    }
    if (prioSlider) {
      prioSlider.addEventListener('input', () => this.updateTaskFormSliders());
    }

    // Dismiss floating assistant and modals on Escape
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        this.closeFloatingChat();
        this.closeTaskModal();
        this.closeSubjectModal();
        this.closeScoreExplainModal();
      }
    });

    // Re-render responsive canvas charts on window resize
    window.addEventListener('resize', () => {
      if (this.state.currentTab === 'analytics') {
        this.renderAnalyticsCharts();
      }
    });
  }

  // =========================================================================
  // API DATA LAYER
  // =========================================================================
  async fetchData() {
    try {
      const res = await fetch('/api/bootstrap');
      if (!res.ok) throw new Error('Failed to fetch application bootstrap data.');
      const data = await res.json();
      
      this.state.settings = data.settings || {};
      this.state.subjects = data.subjects || [];
      this.state.tasks = data.tasks || [];
      this.state.metrics = data.metrics || {};
      this.state.subject_analytics = data.subject_analytics || [];
      this.state.deadline_breakdown = data.deadline_breakdown || {};
      this.state.insights = data.insights || [];
      this.state.study_plan = data.study_plan || {};

      this.renderAll();
    } catch (err) {
      console.error(err);
      this.showToast('Error syncing with backend server', 'error');
    }
  }

  // =========================================================================
  // TAB NAVIGATION
  // =========================================================================
  switchTab(tabName) {
    this.state.currentTab = tabName;
    
    // Update nav tab pills
    document.querySelectorAll('.nav-tab').forEach(tab => {
      const isTarget = tab.dataset.tab === tabName;
      tab.classList.toggle('active', isTarget);
      tab.setAttribute('aria-selected', isTarget);
    });

    // Update view panels
    document.querySelectorAll('.view-tab').forEach(view => {
      view.classList.toggle('active', view.id === `tab-${tabName}`);
    });

    // Lazy load canvas charts when analytics tab opens
    if (tabName === 'analytics') {
      setTimeout(() => this.renderAnalyticsCharts(), 100);
    }

    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  // =========================================================================
  // RENDER MASTER
  // =========================================================================
  renderAll() {
    this.renderDashboard();
    this.renderStudyPlan();
    this.renderTasks();
    this.renderSubjects();
    this.renderAnalyticsInsights();
    this.renderAnalyticsCharts();
    this.renderSettingsValues();
  }

  // =========================================================================
  // DASHBOARD RENDERING
  // =========================================================================
  renderDashboard() {
    const { metrics, settings, study_plan, tasks } = this.state;
    const dailyCap = parseFloat(settings.daily_study_hours || 4.0);
    const horizon = parseInt(settings.planning_horizon_days || 7);

    // Header stats
    const statCap = document.getElementById('stat-daily-cap');
    const statHor = document.getElementById('stat-horizon');
    if (statCap) statCap.textContent = `${dailyCap.toFixed(1)}h / day`;
    if (statHor) statHor.textContent = `${horizon} Days`;

    // KPIs
    document.getElementById('kpi-pending').textContent = metrics.pending_tasks || 0;
    document.getElementById('kpi-completed').textContent = metrics.completed_tasks || 0;
    document.getElementById('kpi-overdue').textContent = metrics.overdue_pending_tasks || 0;
    document.getElementById('kpi-hours').textContent = `${(metrics.remaining_study_hours || 0).toFixed(1)}h`;

    // Nav pending counter badge
    const navCount = document.getElementById('nav-pending-count');
    if (navCount) navCount.textContent = metrics.pending_tasks || 0;

    // Today's Capacity Ring Gauge
    let todayHours = 0.0;
    if (study_plan.daily_plan && study_plan.daily_plan.length > 0) {
      todayHours = study_plan.daily_plan[0].allocated_hours || 0.0;
    }

    const todayPlannedEl = document.getElementById('today-planned-hours');
    const todayMaxEl = document.getElementById('today-max-hours');
    const ringEl = document.getElementById('capacity-ring');
    const utilBadge = document.getElementById('capacity-util-badge');
    const capCaption = document.getElementById('capacity-caption-text');

    if (todayPlannedEl) todayPlannedEl.textContent = todayHours.toFixed(1);
    if (todayMaxEl) todayMaxEl.textContent = `/ ${dailyCap.toFixed(1)}h`;

    if (ringEl) {
      const radius = 48;
      const circumference = 2 * Math.PI * radius; // ~301.59
      const ratio = Math.min(todayHours / (dailyCap || 1), 1.0);
      const offset = circumference - (ratio * circumference);
      ringEl.style.strokeDashoffset = offset;

      if (todayHours >= dailyCap) {
        ringEl.style.stroke = 'var(--accent-amber)';
        if (utilBadge) {
          utilBadge.textContent = 'At Capacity';
          utilBadge.style.color = 'var(--accent-amber)';
          utilBadge.style.borderColor = 'rgba(245, 158, 11, 0.4)';
          utilBadge.style.background = 'rgba(245, 158, 11, 0.15)';
        }
      } else {
        ringEl.style.stroke = 'var(--accent-blue)';
        if (utilBadge) {
          utilBadge.textContent = 'Safe Load';
          utilBadge.style.color = 'var(--accent-emerald)';
          utilBadge.style.borderColor = 'rgba(16, 185, 129, 0.4)';
          utilBadge.style.background = 'rgba(16, 185, 129, 0.15)';
        }
      }
    }

    if (capCaption) {
      capCaption.textContent = todayHours > 0
        ? `${todayHours.toFixed(1)} hours scheduled for high-priority academic tasks today.`
        : `No sessions scheduled for today. You are fully caught up!`;
    }

    // Today's Study Sessions List
    const todaySessionsContainer = document.getElementById('today-sessions-container');
    if (todaySessionsContainer) {
      todaySessionsContainer.innerHTML = '';
      const day0 = study_plan.daily_plan && study_plan.daily_plan.length > 0 ? study_plan.daily_plan[0] : null;

      if (!day0 || !day0.sessions || day0.sessions.length === 0) {
        todaySessionsContainer.innerHTML = `
          <div class="empty-day-state">
            <span>No study sessions allocated for today. Enjoy your day! 🌿</span>
          </div>`;
      } else {
        day0.sessions.forEach(sess => {
          const row = document.createElement('div');
          row.className = 'session-row';
          const subColor = sess.subject_color || '#3B82F6';

          row.innerHTML = `
            <div class="session-left">
              <div class="session-sub-chip" style="background: ${subColor};"></div>
              <div class="session-info">
                <span class="session-title">${this.escapeHtml(sess.task_title)}</span>
                <div class="session-meta">
                  <span>${this.escapeHtml(sess.subject_name)}</span>
                  <span>•</span>
                  <span>Priority: ${Math.round(sess.priority_score || 0)}</span>
                  ${sess.is_split ? `<span class="split-tag">Split: Part ${sess.split_part || 1}</span>` : ''}
                </div>
              </div>
            </div>
            <div class="session-right">
              <span class="session-duration-badge">${(sess.allocated_hours || 0).toFixed(1)} hrs</span>
              <button class="btn-complete-quick" title="Mark Task Complete" onclick="app.completeTask('${sess.task_id}')">
                <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="20 6 9 17 4 12"/></svg>
              </button>
            </div>`;
          todaySessionsContainer.appendChild(row);
        });
      }
    }

    // Urgent Spotlight List (Overdue & Due Today / Tomorrow)
    const urgentContainer = document.getElementById('urgent-tasks-container');
    const urgentBadgeCount = document.getElementById('urgent-badge-count');
    if (urgentContainer) {
      urgentContainer.innerHTML = '';
      const pendingTasks = tasks.filter(t => t.status === 'pending');
      const urgentTasks = pendingTasks.filter(t => {
        const u = parseFloat(t.urgency_score || 0);
        return u >= 80; // Overdue, Due Today, Due Tomorrow, or Due in 2 days
      }).slice(0, 4);

      if (urgentBadgeCount) {
        urgentBadgeCount.textContent = `${urgentTasks.length} critical`;
      }

      if (urgentTasks.length === 0) {
        urgentContainer.innerHTML = `
          <div class="empty-day-state">
            <span>No urgent tasks due in the next 48 hours. 👍</span>
          </div>`;
      } else {
        urgentTasks.forEach(t => {
          const card = document.createElement('div');
          card.className = 'urgent-card';
          card.innerHTML = `
            <div>
              <h4 class="urgent-title">${this.escapeHtml(t.title)}</h4>
              <div class="urgent-sub">
                <span>Due: ${t.deadline}</span>
                <span>•</span>
                <span>${t.subject_name}</span>
              </div>
            </div>
            <div style="display: flex; align-items: center; gap: 8px;">
              <span class="score-pill-mini">${Math.round(t.priority_score || 0)}</span>
              <button class="btn-complete-quick" title="Mark Complete" onclick="app.completeTask('${t.task_id}')">
                <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="20 6 9 17 4 12"/></svg>
              </button>
            </div>`;
          urgentContainer.appendChild(card);
        });
      }
    }
  }

  // =========================================================================
  // STUDY PLAN SCHEDULER RENDERING
  // =========================================================================
  renderStudyPlan() {
    const { study_plan, settings } = this.state;
    const dailyCap = parseFloat(settings.daily_study_hours || 4.0);
    const daysGrid = document.getElementById('schedule-days-container');
    const summaryBadge = document.getElementById('scheduler-summary-badge');
    const infeasibleBanner = document.getElementById('infeasible-alert-banner');
    const infeasibleDesc = document.getElementById('infeasible-desc-text');

    if (summaryBadge) {
      summaryBadge.textContent = `${(study_plan.total_allocated_hours || 0).toFixed(1)}h Planned Across ${study_plan.planning_horizon_days || 7} Days`;
    }

    // Infeasible task alerts
    if (study_plan.infeasible_tasks && study_plan.infeasible_tasks.length > 0) {
      if (infeasibleBanner) infeasibleBanner.classList.remove('hidden');
      if (infeasibleDesc) {
        const titles = study_plan.infeasible_tasks.map(t => `"${t.title}" (${t.remaining_hours}h required)`).join(', ');
        infeasibleDesc.textContent = `Warning: The following tasks cannot be accommodated prior to their deadline within your ${dailyCap}h/day capacity limit: ${titles}. Consider extending daily hours in Settings.`;
      }
    } else {
      if (infeasibleBanner) infeasibleBanner.classList.add('hidden');
    }

    if (!daysGrid) return;
    daysGrid.innerHTML = '';

    const dailyPlan = study_plan.daily_plan || [];
    if (dailyPlan.length === 0) {
      daysGrid.innerHTML = `<div class="empty-day-state">No days available in plan horizon.</div>`;
      return;
    }

    dailyPlan.forEach((day, idx) => {
      const shell = document.createElement('div');
      shell.className = 'bezel-shell day-card-shell';
      
      const alloc = day.allocated_hours || 0.0;
      const pct = Math.min((alloc / (dailyCap || 1)) * 100, 100);
      const isFull = alloc >= dailyCap - 0.01;

      let sessionsHtml = '';
      if (!day.sessions || day.sessions.length === 0) {
        sessionsHtml = `<div class="empty-day-state">Free day. No study sessions allocated.</div>`;
      } else {
        day.sessions.forEach(sess => {
          sessionsHtml += `
            <div class="day-session-item">
              <div style="display: flex; align-items: center; gap: 10px;">
                <div class="session-sub-chip" style="background: ${sess.subject_color || '#3B82F6'}; height: 28px;"></div>
                <div>
                  <div style="font-size: 13.5px; font-weight: 600; color: #FFF;">${this.escapeHtml(sess.task_title)}</div>
                  <div style="font-size: 11px; color: var(--text-muted);">${this.escapeHtml(sess.subject_name)} ${sess.is_split ? `• Split Part ${sess.split_part}` : ''}</div>
                </div>
              </div>
              <span class="session-duration-badge" style="font-size: 11.5px; padding: 3px 8px;">${sess.allocated_hours.toFixed(1)}h</span>
            </div>`;
        });
      }

      shell.innerHTML = `
        <div class="bezel-core day-card-core">
          <div class="day-header-row">
            <div>
              <div class="card-eyebrow">${idx === 0 ? "Today's Schedule" : `Day +${idx}`}</div>
              <h3 class="day-date-title">${day.date} (${day.day_name})</h3>
            </div>
            <span class="day-cap-pill ${isFull ? 'full' : ''}">${alloc.toFixed(1)} / ${dailyCap.toFixed(1)}h</span>
          </div>

          <div class="day-progress-bar-wrap">
            <div class="day-progress-fill" style="width: ${pct}%;"></div>
          </div>

          <div class="day-sessions-stack">
            ${sessionsHtml}
          </div>
        </div>`;

      daysGrid.appendChild(shell);
    });
  }

  // =========================================================================
  // TASKS RENDERING & FILTERING
  // =========================================================================
  setTaskFilterView(view) {
    this.state.taskFilterView = view;
    document.getElementById('btn-view-pending').classList.toggle('active', view === 'pending');
    document.getElementById('btn-view-completed').classList.toggle('active', view === 'completed');
    this.renderTasks();
  }

  onTaskSearchChange() {
    const val = document.getElementById('task-search-input').value;
    this.state.searchQuery = val.trim().toLowerCase();
    this.renderTasks();
  }

  renderTasks() {
    const { tasks, subjects, taskFilterView, searchQuery } = this.state;
    const filterSub = document.getElementById('filter-subject-select').value;
    const filterType = document.getElementById('filter-type-select').value;
    const sortBy = document.getElementById('sort-task-select').value;

    // Update subjects dropdown in filter island
    this.updateSubjectDropdowns();

    // Counts for tabs
    const pendingCount = tasks.filter(t => t.status === 'pending').length;
    const completedCount = tasks.filter(t => t.status === 'completed').length;
    document.getElementById('tab-badge-pending').textContent = pendingCount;
    document.getElementById('tab-badge-completed').textContent = completedCount;

    // Filter tasks
    let filtered = tasks.filter(t => {
      const matchStatus = t.status === taskFilterView;
      const matchSub = (filterSub === 'ALL' || t.subject_id === filterSub);
      const matchType = (filterType === 'ALL' || t.task_type === filterType);
      const matchSearch = (!searchQuery || 
        t.title.toLowerCase().includes(searchQuery) || 
        t.subject_name.toLowerCase().includes(searchQuery) ||
        (t.description && t.description.toLowerCase().includes(searchQuery)));
      return matchStatus && matchSub && matchType && matchSearch;
    });

    // Sorting
    filtered.sort((a, b) => {
      if (sortBy === 'priority_desc') {
        return (parseFloat(b.priority_score) || 0) - (parseFloat(a.priority_score) || 0);
      } else if (sortBy === 'deadline_asc') {
        return (a.deadline || '').localeCompare(b.deadline || '');
      } else if (sortBy === 'duration_desc') {
        return (parseFloat(b.estimated_hours) || 0) - (parseFloat(a.estimated_hours) || 0);
      } else if (sortBy === 'duration_asc') {
        return (parseFloat(a.estimated_hours) || 0) - (parseFloat(b.estimated_hours) || 0);
      }
      return 0;
    });

    const container = document.getElementById('tasks-list-container');
    if (!container) return;
    container.innerHTML = '';

    if (filtered.length === 0) {
      container.innerHTML = `
        <div class="empty-day-state" style="grid-column: 1 / -1; padding: 60px 0;">
          <span>No tasks found matching current filters.</span>
        </div>`;
      return;
    }

    filtered.forEach(task => {
      const shell = document.createElement('div');
      shell.className = 'bezel-shell task-card-shell';

      const prio = Math.round(parseFloat(task.priority_score) || 0);
      let tierClass = 'tier-low';
      if (prio >= 70) tierClass = 'tier-high';
      else if (prio >= 40) tierClass = 'tier-med';

      const isCompleted = task.status === 'completed';

      shell.innerHTML = `
        <div class="bezel-core task-card-core">
          <div class="task-top-meta">
            <span class="subject-badge-pill">
              <span class="subject-dot" style="background: ${task.subject_color || '#3B82F6'};"></span>
              ${this.escapeHtml(task.subject_name)}
            </span>
            <span class="priority-score-pill ${tierClass}">
              <span>Score:</span>
              <strong>${prio}</strong>
            </span>
          </div>

          <div class="task-main-info">
            <h3 class="task-title" style="${isCompleted ? 'text-decoration: line-through; opacity: 0.75;' : ''}">${this.escapeHtml(task.title)}</h3>
            <p class="task-desc">${this.escapeHtml(task.description || 'No additional topics specified.')}</p>
          </div>

          <div class="task-specs-row">
            <div class="spec-item">
              <span class="spec-label">Deadline</span>
              <span class="spec-val">${task.deadline}</span>
            </div>
            <div class="spec-item">
              <span class="spec-label">Type</span>
              <span class="spec-val">${task.task_type}</span>
            </div>
            <div class="spec-item">
              <span class="spec-label">Workload</span>
              <span class="spec-val">${parseFloat(task.remaining_hours || 0).toFixed(1)} / ${parseFloat(task.estimated_hours || 0).toFixed(1)}h</span>
            </div>
            <div class="spec-item">
              <span class="spec-label">Difficulty</span>
              <span class="spec-val">Lvl ${task.difficulty}/5</span>
            </div>
          </div>

          <div class="task-bottom-actions">
            <button class="btn-explain-trigger" onclick="app.openScoreExplainModal('${task.task_id}')">
              <span>Why this score?</span>
              <span>↗</span>
            </button>

            <div class="task-btn-cluster">
              ${isCompleted ? `
                <button class="btn-reopen-pill" onclick="app.reopenTask('${task.task_id}')">
                  <span>Reopen</span>
                </button>
              ` : `
                <button class="btn-complete-pill" onclick="app.completeTask('${task.task_id}')">
                  <span>Complete</span>
                  <span>✓</span>
                </button>
              `}
              <button class="btn-delete-icon" title="Delete Task" onclick="app.deleteTask('${task.task_id}')">
                <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2"><polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>
              </button>
            </div>
          </div>
        </div>`;

      container.appendChild(shell);
    });
  }

  updateSubjectDropdowns() {
    const filterSelect = document.getElementById('filter-subject-select');
    const modalSelect = document.getElementById('form-task-subject');

    const curFilterVal = filterSelect ? filterSelect.value : 'ALL';
    const subjects = this.state.subjects || [];

    if (filterSelect) {
      filterSelect.innerHTML = '<option value="ALL">All Subjects</option>';
      subjects.forEach(s => {
        const opt = document.createElement('option');
        opt.value = s.subject_id;
        opt.textContent = s.name;
        filterSelect.appendChild(opt);
      });
      filterSelect.value = curFilterVal;
    }

    if (modalSelect) {
      modalSelect.innerHTML = '';
      subjects.forEach(s => {
        const opt = document.createElement('option');
        opt.value = s.subject_id;
        opt.textContent = s.name;
        modalSelect.appendChild(opt);
      });
    }
  }

  // =========================================================================
  // SUBJECTS RENDERING
  // =========================================================================
  renderSubjects() {
    const container = document.getElementById('subjects-grid-container');
    const { subjects, tasks, subject_analytics } = this.state;
    if (!container) return;
    container.innerHTML = '';

    if (subjects.length === 0) {
      container.innerHTML = `<div class="empty-day-state" style="grid-column: 1 / -1;">No subjects added yet.</div>`;
      return;
    }

    subjects.forEach(sub => {
      const shell = document.createElement('div');
      shell.className = 'bezel-shell';

      // Find analytics for this subject
      const analytics = subject_analytics.find(a => a.subject_id === sub.subject_id) || {};
      const subTasks = tasks.filter(t => t.subject_id === sub.subject_id);
      const totalCount = subTasks.length;
      const completedCount = subTasks.filter(t => t.status === 'completed').length;
      const pct = totalCount > 0 ? Math.round((completedCount / totalCount) * 100) : 0;
      const remHours = (analytics.remaining_hours || 0).toFixed(1);

      shell.innerHTML = `
        <div class="bezel-core subject-card-core">
          <div>
            <div class="sub-header-line">
              <div class="sub-icon-avatar" style="border: 1px solid ${sub.color || '#3B82F6'}40;">
                <span>${sub.icon || '📚'}</span>
              </div>
              <button class="btn-delete-icon" title="Delete Subject" onclick="app.deleteSubject('${sub.subject_id}')">
                <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
              </button>
            </div>
            <h3 class="sub-title">${this.escapeHtml(sub.name)}</h3>
            <p class="sub-desc">${this.escapeHtml(sub.description || 'No syllabus description provided.')}</p>
          </div>

          <div class="sub-stats-grid">
            <div class="spec-item">
              <span class="spec-label">Tasks</span>
              <span class="spec-val">${totalCount} (${completedCount} done)</span>
            </div>
            <div class="spec-item">
              <span class="spec-label">Progress</span>
              <span class="spec-val">${pct}%</span>
            </div>
            <div class="spec-item">
              <span class="spec-label">Remaining</span>
              <span class="spec-val">${remHours}h</span>
            </div>
          </div>

          <div class="day-progress-bar-wrap" style="margin-bottom: 0;">
            <div class="day-progress-fill" style="width: ${pct}%; background: ${sub.color || '#3B82F6'};"></div>
          </div>
        </div>`;

      container.appendChild(shell);
    });
  }

  // =========================================================================
  // ANALYTICS & CANVAS VISUALIZATIONS
  // =========================================================================
  renderAnalyticsInsights() {
    const container = document.getElementById('insights-container');
    const { insights } = this.state;
    if (!container) return;
    container.innerHTML = '';

    if (!insights || insights.length === 0) {
      container.innerHTML = `<div class="empty-day-state">Add tasks to unlock automated insights.</div>`;
      return;
    }

    const icons = ['⚡', '📊', '🎯', '🔥', '📌'];
    insights.forEach((ins, idx) => {
      const card = document.createElement('div');
      card.className = 'insight-card';
      card.innerHTML = `
        <span class="insight-icon">${icons[idx % icons.length]}</span>
        <p class="insight-text">${this.escapeHtml(ins)}</p>`;
      container.appendChild(card);
    });
  }

  drawRoundRect(ctx, x, y, w, h, radii) {
    if (typeof ctx.roundRect === 'function') {
      try {
        ctx.roundRect(x, y, w, h, radii);
        return;
      } catch (e) {}
    }
    const r = typeof radii === 'number' ? radii : (Array.isArray(radii) ? radii[0] || 0 : 0);
    if (!r) {
      ctx.rect(x, y, w, h);
      return;
    }
    const right = x + w;
    const bottom = y + h;
    ctx.moveTo(x + r, y);
    ctx.arcTo(right, y, right, bottom, r);
    ctx.arcTo(right, bottom, x, bottom, r);
    ctx.arcTo(x, bottom, x, y, r);
    ctx.arcTo(x, y, right, y, r);
    ctx.closePath();
  }

  syncCanvas(canvas) {
    if (!canvas) return { ctx: null, w: 0, h: 0 };
    const rect = canvas.getBoundingClientRect();
    const parent = canvas.parentElement;
    const w = rect.width > 0 ? rect.width : (parent ? parent.clientWidth : 400);
    const h = rect.height > 0 ? rect.height : (parent ? parent.clientHeight : 260);
    const finalW = Math.max(Math.round(w), 300);
    const finalH = Math.max(Math.round(h), 220);
    if (canvas.width !== finalW || canvas.height !== finalH) {
      canvas.width = finalW;
      canvas.height = finalH;
    }
    const ctx = canvas.getContext('2d');
    ctx.clearRect(0, 0, finalW, finalH);
    return { ctx, w: finalW, h: finalH };
  }

  renderAnalyticsCharts() {
    try { this.drawStatusDonut(); } catch (e) { console.error('Donut chart error:', e); }
    try { this.drawDeadlineProximity(); } catch (e) { console.error('Deadline proximity error:', e); }
    try { this.drawSubjectWorkload(); } catch (e) { console.error('Subject workload error:', e); }
    try { this.drawPriorityTiers(); } catch (e) { console.error('Priority tiers error:', e); }
    try { this.drawPreparationGaps(); } catch (e) { console.error('Prep gaps error:', e); }
    try { this.drawCompletionHistory(); } catch (e) { console.error('Completion history error:', e); }
  }

  // 1. Completion Donut
  drawStatusDonut() {
    const canvas = document.getElementById('chart-status-donut');
    const { ctx, w, h } = this.syncCanvas(canvas);
    if (!ctx) return;

    const { metrics } = this.state;
    const completed = metrics.completed_tasks || 0;
    const pending = metrics.pending_tasks || 0;
    const total = completed + pending;

    const cx = w * 0.42;
    const cy = h * 0.5;
    const radius = Math.min(w * 0.22, h * 0.35, 76);
    const lineWidth = Math.max(Math.round(radius * 0.3), 16);

    if (total === 0) {
      ctx.beginPath();
      ctx.arc(cx, cy, radius, 0, 2 * Math.PI);
      ctx.strokeStyle = 'rgba(255, 255, 255, 0.08)';
      ctx.lineWidth = lineWidth;
      ctx.stroke();

      ctx.fillStyle = '#64748B';
      ctx.font = '13px "Space Grotesk", monospace';
      ctx.textAlign = 'center';
      ctx.fillText('No Tasks', cx, cy + 5);
      return;
    }

    const compRatio = completed / total;
    const compAngle = compRatio * 2 * Math.PI;

    // Draw Pending Arc Track
    ctx.beginPath();
    ctx.arc(cx, cy, radius, -Math.PI / 2 + compAngle, -Math.PI / 2 + 2 * Math.PI);
    ctx.strokeStyle = '#3B82F6';
    ctx.lineWidth = lineWidth;
    ctx.lineCap = 'round';
    ctx.stroke();

    // Draw Completed Arc
    if (completed > 0) {
      ctx.beginPath();
      ctx.arc(cx, cy, radius, -Math.PI / 2, -Math.PI / 2 + compAngle);
      ctx.strokeStyle = '#10B981';
      ctx.lineWidth = lineWidth;
      ctx.lineCap = 'round';
      ctx.stroke();
    }

    // Inner Percentage Text
    const pct = Math.round(compRatio * 100);
    ctx.fillStyle = '#FFFFFF';
    ctx.font = '700 24px "Space Grotesk", monospace';
    ctx.textAlign = 'center';
    ctx.fillText(`${pct}%`, cx, cy + 4);

    ctx.fillStyle = '#94A3B8';
    ctx.font = '600 10.5px "Space Grotesk", monospace';
    ctx.fillText('COMPLETED', cx, cy + 20);

    // Legend
    const legendX = Math.round(w * 0.72);
    ctx.textAlign = 'left';
    ctx.font = '12.5px "Plus Jakarta Sans", sans-serif';

    ctx.fillStyle = '#10B981';
    ctx.beginPath();
    ctx.arc(legendX + 6, h * 0.42 + 6, 6, 0, 2 * Math.PI);
    ctx.fill();
    ctx.fillStyle = '#FFF';
    ctx.fillText(`Done: ${completed}`, legendX + 18, h * 0.42 + 10);

    ctx.fillStyle = '#3B82F6';
    ctx.beginPath();
    ctx.arc(legendX + 6, h * 0.58 + 6, 6, 0, 2 * Math.PI);
    ctx.fill();
    ctx.fillStyle = '#FFF';
    ctx.fillText(`Pending: ${pending}`, legendX + 18, h * 0.58 + 10);
  }

  // 2. Deadline Proximity Breakdown
  drawDeadlineProximity() {
    const canvas = document.getElementById('chart-deadline-dist');
    const { ctx, w, h } = this.syncCanvas(canvas);
    if (!ctx) return;

    const breakdown = this.state.deadline_breakdown || {};
    const labels = ['Overdue', 'Due Today', 'Due Tomorrow', 'Due 2–7d', 'Later (>7d)'];
    const keys = ['Overdue', 'Due Today', 'Due Tomorrow', 'Due in 2-7 Days', 'Later (> 7 Days)'];
    const colors = ['#F43F5E', '#FB7185', '#F59E0B', '#3B82F6', '#8B5CF6'];
    const values = keys.map(k => breakdown[k] || 0);
    const maxVal = Math.max(...values, 4);

    const barWidth = Math.min(Math.round((w - 70) / (labels.length * 1.5)), 48);
    const gap = (w - (barWidth * labels.length)) / (labels.length + 1);
    const chartBottom = h - 42;
    const chartHeight = chartBottom - 32;

    labels.forEach((label, i) => {
      const val = values[i];
      const barH = (val / maxVal) * chartHeight;
      const x = gap + i * (barWidth + gap);
      const y = chartBottom - barH;

      ctx.fillStyle = colors[i];
      ctx.beginPath();
      this.drawRoundRect(ctx, x, y, barWidth, Math.max(barH, 4), [6, 6, 0, 0]);
      ctx.fill();

      // Number on top
      ctx.fillStyle = '#FFF';
      ctx.font = '700 12px "Space Grotesk", monospace';
      ctx.textAlign = 'center';
      ctx.fillText(val.toString(), x + barWidth / 2, y - 6);

      // Label below
      ctx.fillStyle = '#94A3B8';
      ctx.font = '10px "Space Grotesk", monospace';
      ctx.fillText(label, x + barWidth / 2, chartBottom + 18);
    });
  }

  // 3. Subject Workload Stacked Horizontal Bars
  drawSubjectWorkload() {
    const canvas = document.getElementById('chart-subject-workload');
    const { ctx, w, h } = this.syncCanvas(canvas);
    if (!ctx) return;

    const { subject_analytics } = this.state;
    if (!subject_analytics || subject_analytics.length === 0) {
      ctx.fillStyle = '#64748B';
      ctx.font = '13px "Space Grotesk", monospace';
      ctx.textAlign = 'center';
      ctx.fillText('No subject workload data available.', w / 2, h / 2);
      return;
    }

    const items = subject_analytics.slice(0, 5);
    const barH = Math.min(Math.round((h - 50) / items.length) - 10, 24);
    const startY = 24;
    const gap = 12;
    const maxTasks = Math.max(...items.map(s => s.total_tasks || 0), 4);
    const labelW = Math.min(Math.round(w * 0.35), 140);
    const trackX = labelW + 14;
    const maxBarW = w - trackX - 35;

    items.forEach((sub, i) => {
      const y = startY + i * (barH + gap);
      const total = sub.total_tasks || 0;
      const comp = sub.completed_tasks || 0;
      const pend = sub.pending_tasks || 0;

      // Subject Label (safely handles subject_name or name)
      const rawName = sub.subject_name || sub.name || 'Subject';
      const name = rawName.length > 15 ? rawName.substring(0, 14) + '…' : rawName;

      ctx.fillStyle = '#E2E8F0';
      ctx.font = '12px "Plus Jakarta Sans", sans-serif';
      ctx.textAlign = 'left';
      ctx.fillText(name, 10, y + barH * 0.72);

      const totalW = (total / maxTasks) * maxBarW;
      const compW = total > 0 ? (comp / total) * totalW : 0;
      const pendW = totalW - compW;

      // Track background
      ctx.fillStyle = 'rgba(255, 255, 255, 0.05)';
      ctx.beginPath();
      this.drawRoundRect(ctx, trackX, y, maxBarW, barH, 6);
      ctx.fill();

      // Completed section (Emerald)
      if (compW > 0) {
        ctx.fillStyle = '#10B981';
        ctx.beginPath();
        this.drawRoundRect(ctx, trackX, y, compW, barH, pendW === 0 ? 6 : [6, 0, 0, 6]);
        ctx.fill();
      }

      // Pending section (Blue)
      if (pendW > 0) {
        ctx.fillStyle = '#3B82F6';
        ctx.beginPath();
        this.drawRoundRect(ctx, trackX + compW, y, pendW, barH, compW === 0 ? 6 : [0, 6, 6, 0]);
        ctx.fill();
      }

      // Value label
      ctx.fillStyle = '#FFF';
      ctx.font = '700 11px "Space Grotesk", monospace';
      ctx.textAlign = 'right';
      ctx.fillText(`${total}`, w - 10, y + barH * 0.72);
    });
  }

  // 4. Priority Tiers Breakdown
  drawPriorityTiers() {
    const canvas = document.getElementById('chart-priority-tiers');
    const { ctx, w, h } = this.syncCanvas(canvas);
    if (!ctx) return;

    const { tasks } = this.state;
    let high = 0, med = 0, low = 0;
    (tasks || []).forEach(t => {
      const p = parseFloat(t.priority_score || 0);
      if (p >= 70) high++;
      else if (p >= 40) med++;
      else low++;
    });

    const tiers = [
      { label: 'High (≥70)', count: high, color: '#F43F5E' },
      { label: 'Medium (40–69)', count: med, color: '#F59E0B' },
      { label: 'Low (<40)', count: low, color: '#10B981' }
    ];

    const maxCount = Math.max(high, med, low, 4);
    const barWidth = Math.min(Math.round((w - 80) / 4), 68);
    const gap = (w - (barWidth * 3)) / 4;
    const chartBottom = h - 42;
    const chartHeight = chartBottom - 32;

    tiers.forEach((t, i) => {
      const barH = (t.count / maxCount) * chartHeight;
      const x = gap + i * (barWidth + gap);
      const y = chartBottom - barH;

      ctx.fillStyle = t.color;
      ctx.beginPath();
      this.drawRoundRect(ctx, x, y, barWidth, Math.max(barH, 4), [8, 8, 0, 0]);
      ctx.fill();

      // Count above
      ctx.fillStyle = '#FFF';
      ctx.font = '700 13px "Space Grotesk", monospace';
      ctx.textAlign = 'center';
      ctx.fillText(t.count.toString(), x + barWidth / 2, y - 6);

      // Label below
      ctx.fillStyle = '#94A3B8';
      ctx.font = '11px "Space Grotesk", monospace';
      ctx.fillText(t.label, x + barWidth / 2, chartBottom + 18);
    });
  }

  // 5. Preparation Gaps by Subject
  drawPreparationGaps() {
    const canvas = document.getElementById('chart-prep-gaps');
    const { ctx, w, h } = this.syncCanvas(canvas);
    if (!ctx) return;

    const { subject_analytics } = this.state;
    if (!subject_analytics || subject_analytics.length === 0) {
      ctx.fillStyle = '#64748B';
      ctx.font = '13px "Space Grotesk", monospace';
      ctx.textAlign = 'center';
      ctx.fillText('No subject preparation gap data.', w / 2, h / 2);
      return;
    }

    const items = subject_analytics.slice(0, 5);
    const barH = Math.min(Math.round((h - 50) / items.length) - 10, 22);
    const startY = 24;
    const gap = 12;
    const labelW = Math.min(Math.round(w * 0.35), 140);
    const trackX = labelW + 14;
    const maxBarW = w - trackX - 44;

    items.forEach((sub, i) => {
      const y = startY + i * (barH + gap);
      const gapVal = Math.round(sub.avg_prep_gap || 0);

      // Subject Label (safely handles subject_name or name)
      const rawName = sub.subject_name || sub.name || 'Subject';
      const name = rawName.length > 15 ? rawName.substring(0, 14) + '…' : rawName;

      ctx.fillStyle = '#E2E8F0';
      ctx.font = '12px "Plus Jakarta Sans", sans-serif';
      ctx.textAlign = 'left';
      ctx.fillText(name, 10, y + barH * 0.72);

      const fillW = (gapVal / 100) * maxBarW;

      ctx.fillStyle = 'rgba(255, 255, 255, 0.05)';
      ctx.beginPath();
      this.drawRoundRect(ctx, trackX, y, maxBarW, barH, 6);
      ctx.fill();

      // Gap fill (Amber/Rose gradient look)
      ctx.fillStyle = gapVal > 50 ? '#F43F5E' : '#F59E0B';
      ctx.beginPath();
      this.drawRoundRect(ctx, trackX, y, Math.max(fillW, 6), barH, 6);
      ctx.fill();

      ctx.fillStyle = '#FFF';
      ctx.font = '700 11px "Space Grotesk", monospace';
      ctx.textAlign = 'right';
      ctx.fillText(`${gapVal}%`, w - 10, y + barH * 0.72);
    });
  }

  // 6. Cumulative Completion History Progress Curve
  drawCompletionHistory() {
    const canvas = document.getElementById('chart-completion-history');
    const { ctx, w, h } = this.syncCanvas(canvas);
    if (!ctx) return;

    const { tasks } = this.state;
    const completedTasks = (tasks || []).filter(t => t.status === 'completed' && t.completed_at);

    if (completedTasks.length < 2) {
      ctx.fillStyle = '#64748B';
      ctx.font = '13px "Space Grotesk", monospace';
      ctx.textAlign = 'center';
      ctx.fillText('Requires at least 2 historical completions to chart velocity curve.', w / 2, h / 2);
      return;
    }

    // Sort by completed_at
    completedTasks.sort((a, b) => a.completed_at.localeCompare(b.completed_at));

    const dates = completedTasks.map(t => t.completed_at.split('T')[0]);
    const uniqueDates = [...new Set(dates)];

    const points = [];
    let cum = 0;
    uniqueDates.forEach((d) => {
      const count = completedTasks.filter(t => t.completed_at.startsWith(d)).length;
      cum += count;
      points.push({ date: d, cum });
    });

    const padLeft = 44;
    const padRight = 30;
    const padBottom = 38;
    const padTop = 30;
    const plotW = w - padLeft - padRight;
    const plotH = h - padBottom - padTop;
    const maxVal = Math.max(cum, 4);

    // Draw grid lines
    ctx.strokeStyle = 'rgba(255, 255, 255, 0.06)';
    ctx.lineWidth = 1;
    for (let i = 0; i <= 3; i++) {
      const y = padTop + (plotH / 3) * i;
      ctx.beginPath();
      ctx.moveTo(padLeft, y);
      ctx.lineTo(w - padRight, y);
      ctx.stroke();

      const gridVal = Math.round(maxVal - (maxVal / 3) * i);
      ctx.fillStyle = '#64748B';
      ctx.font = '10px "Space Grotesk", monospace';
      ctx.textAlign = 'right';
      ctx.fillText(gridVal.toString(), padLeft - 8, y + 3);
    }

    // Gradient fill under the curve
    const gradient = ctx.createLinearGradient(0, padTop, 0, padTop + plotH);
    gradient.addColorStop(0, 'rgba(16, 185, 129, 0.28)');
    gradient.addColorStop(1, 'rgba(16, 185, 129, 0.0)');

    ctx.fillStyle = gradient;
    ctx.beginPath();
    ctx.moveTo(padLeft, padTop + plotH);
    points.forEach((p, idx) => {
      const x = padLeft + (idx / Math.max(points.length - 1, 1)) * plotW;
      const y = padTop + plotH - (p.cum / maxVal) * plotH;
      ctx.lineTo(x, y);
    });
    ctx.lineTo(padLeft + plotW, padTop + plotH);
    ctx.closePath();
    ctx.fill();

    // Plot stroke line
    ctx.strokeStyle = '#10B981';
    ctx.lineWidth = 3;
    ctx.beginPath();

    points.forEach((p, idx) => {
      const x = padLeft + (idx / Math.max(points.length - 1, 1)) * plotW;
      const y = padTop + plotH - (p.cum / maxVal) * plotH;
      if (idx === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();

    // Draw Milestone Dots
    points.forEach((p, idx) => {
      const x = padLeft + (idx / Math.max(points.length - 1, 1)) * plotW;
      const y = padTop + plotH - (p.cum / maxVal) * plotH;

      ctx.fillStyle = '#10B981';
      ctx.beginPath();
      ctx.arc(x, y, 5, 0, 2 * Math.PI);
      ctx.fill();

      ctx.fillStyle = '#FFFFFF';
      ctx.beginPath();
      ctx.arc(x, y, 2.5, 0, 2 * Math.PI);
      ctx.fill();

      // Label
      ctx.fillStyle = '#FFF';
      ctx.font = '700 10.5px "Space Grotesk", monospace';
      ctx.textAlign = 'center';
      ctx.fillText(p.cum.toString(), x, y - 9);

      // Date label below
      const shortDate = p.date.substring(5); // MM-DD
      ctx.fillStyle = '#94A3B8';
      ctx.font = '10px "Space Grotesk", monospace';
      ctx.fillText(shortDate, x, padTop + plotH + 16);
    });
  }

  // =========================================================================
  // SIMULATOR (OPTION A MATHEMATICAL SCORING)
  // =========================================================================
  recalcSimulator() {
    const uSlider = document.getElementById('sim-slider-u');
    const dSlider = document.getElementById('sim-slider-d');
    const prepSlider = document.getElementById('sim-slider-prep');
    const pSlider = document.getElementById('sim-slider-p');

    if (!uSlider || !dSlider || !prepSlider || !pSlider) return;

    const u = parseFloat(uSlider.value);
    const dRaw = parseInt(dSlider.value);
    const prep = parseFloat(prepSlider.value);
    const pRaw = parseInt(pSlider.value);

    // Normalizations
    const dNorm = (dRaw / 5.0) * 100.0;
    const g = 100.0 - prep;
    const pNorm = (pRaw / 5.0) * 100.0;

    // Formula: 0.30 * U + 0.20 * D + 0.20 * G + 0.30 * P
    const partU = 0.30 * u;
    const partD = 0.20 * dNorm;
    const partG = 0.20 * g;
    const partP = 0.30 * pNorm;
    const totalScore = partU + partD + partG + partP;

    // Update display values
    document.getElementById('sim-val-u').textContent = u.toFixed(1);
    document.getElementById('sim-val-d').textContent = `${dNorm.toFixed(1)} (Level ${dRaw})`;
    document.getElementById('sim-val-g').textContent = `${g.toFixed(1)} (Prep: ${prep}%)`;
    document.getElementById('sim-val-p').textContent = `${pNorm.toFixed(1)} (Level ${pRaw})`;

    document.getElementById('sim-part-u').textContent = partU.toFixed(1);
    document.getElementById('sim-part-d').textContent = partD.toFixed(1);
    document.getElementById('sim-part-g').textContent = partG.toFixed(1);
    document.getElementById('sim-part-p').textContent = partP.toFixed(1);

    const scoreDisplay = document.getElementById('sim-result-score');
    const tierPill = document.getElementById('sim-result-tier');
    if (scoreDisplay) scoreDisplay.textContent = totalScore.toFixed(1);

    if (tierPill) {
      if (totalScore >= 70) {
        tierPill.textContent = 'High Priority';
        tierPill.style.background = 'rgba(244, 63, 94, 0.2)';
        tierPill.style.borderColor = 'rgba(244, 63, 94, 0.4)';
        tierPill.style.color = '#FDA4AF';
      } else if (totalScore >= 40) {
        tierPill.textContent = 'Medium Priority';
        tierPill.style.background = 'rgba(245, 158, 11, 0.2)';
        tierPill.style.borderColor = 'rgba(245, 158, 11, 0.4)';
        tierPill.style.color = '#FCD34D';
      } else {
        tierPill.textContent = 'Low Priority';
        tierPill.style.background = 'rgba(16, 185, 129, 0.2)';
        tierPill.style.borderColor = 'rgba(16, 185, 129, 0.4)';
        tierPill.style.color = '#A7F3D0';
      }
    }
  }

  // =========================================================================
  // ACTIONS: TASKS (CREATE, COMPLETE, REOPEN, DELETE)
  // =========================================================================
  openNewTaskModal() {
    document.getElementById('task-form').reset();
    document.getElementById('form-task-id').value = '';
    document.getElementById('modal-task-title').textContent = 'Add New Study Task';
    document.getElementById('form-task-submit-label').textContent = 'Create Task';

    // Set default deadline to 3 days from now
    const d = new Date();
    d.setDate(d.getDate() + 3);
    document.getElementById('form-task-deadline').value = d.toISOString().split('T')[0];

    this.updateTaskFormSliders();
    this.updateSubjectDropdowns();
    document.getElementById('modal-task').classList.remove('hidden');
  }

  closeTaskModal() {
    document.getElementById('modal-task').classList.add('hidden');
  }

  updateTaskFormSliders() {
    const diff = document.getElementById('form-task-difficulty').value;
    const prep = document.getElementById('form-task-prep').value;
    const prio = document.getElementById('form-task-priority').value;

    const diffLabels = ['', '1 - Very Easy', '2 - Easy', '3 - Moderate', '4 - Difficult', '5 - Very Difficult'];
    const prioLabels = ['', '1 - Low', '2 - Minor', '3 - Normal', '4 - Important', '5 - Critical'];

    document.getElementById('form-diff-val').textContent = diffLabels[diff] || diff;
    document.getElementById('form-prep-val').textContent = `${prep}%`;
    document.getElementById('form-priority-val').textContent = prioLabels[prio] || prio;
  }

  async submitTaskForm() {
    const taskId = document.getElementById('form-task-id').value;
    const title = document.getElementById('form-task-title').value;
    const subjectId = document.getElementById('form-task-subject').value;
    const taskType = document.getElementById('form-task-type').value;
    const deadline = document.getElementById('form-task-deadline').value;
    const estimatedHours = parseFloat(document.getElementById('form-task-hours').value);
    const difficulty = parseInt(document.getElementById('form-task-difficulty').value);
    const prepLevel = parseFloat(document.getElementById('form-task-prep').value);
    const prio = parseInt(document.getElementById('form-task-priority').value);
    const desc = document.getElementById('form-task-desc').value;

    const payload = {
      title,
      subject_id: subjectId,
      task_type: taskType,
      deadline,
      estimated_hours: estimatedHours,
      difficulty,
      preparation_level: prepLevel,
      personal_priority: prio,
      description: desc
    };

    try {
      const url = taskId ? `/api/tasks/${taskId}` : '/api/tasks';
      const method = taskId ? 'PUT' : 'POST';

      const res = await fetch(url, {
        method,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      const data = await res.json();
      if (!data.success) throw new Error(data.error || 'Failed to save task');

      this.showToast(data.message || 'Task saved successfully!');
      this.closeTaskModal();
      await this.fetchData();
    } catch (err) {
      this.showToast(err.message, 'error');
    }
  }

  async completeTask(taskId) {
    try {
      const res = await fetch(`/api/tasks/${taskId}/complete`, { method: 'POST' });
      const data = await res.json();
      if (!data.success) throw new Error(data.error || 'Error marking task complete');
      this.showToast(data.message || 'Task marked complete!');
      await this.fetchData();
    } catch (err) {
      this.showToast(err.message, 'error');
    }
  }

  async reopenTask(taskId) {
    try {
      const res = await fetch(`/api/tasks/${taskId}/reopen`, { method: 'POST' });
      const data = await res.json();
      if (!data.success) throw new Error(data.error || 'Error reopening task');
      this.showToast(data.message || 'Task reopened!');
      await this.fetchData();
    } catch (err) {
      this.showToast(err.message, 'error');
    }
  }

  async deleteTask(taskId) {
    if (!confirm('Are you sure you want to permanently delete this task?')) return;
    try {
      const res = await fetch(`/api/tasks/${taskId}`, { method: 'DELETE' });
      const data = await res.json();
      if (!data.success) throw new Error(data.error || 'Error deleting task');
      this.showToast('Task deleted successfully.');
      await this.fetchData();
    } catch (err) {
      this.showToast(err.message, 'error');
    }
  }

  // =========================================================================
  // ACTIONS: SUBJECTS (CREATE, DELETE)
  // =========================================================================
  openNewSubjectModal() {
    document.getElementById('subject-form').reset();
    document.getElementById('form-sub-id').value = '';
    document.getElementById('modal-subject-title').textContent = 'Add Course Subject';
    document.getElementById('form-sub-color').value = '#3B82F6';
    document.getElementById('form-sub-icon').value = '📚';
    document.getElementById('modal-subject').classList.remove('hidden');
  }

  closeSubjectModal() {
    document.getElementById('modal-subject').classList.add('hidden');
  }

  async submitSubjectForm() {
    const subId = document.getElementById('form-sub-id').value;
    const name = document.getElementById('form-sub-name').value;
    const color = document.getElementById('form-sub-color').value;
    const icon = document.getElementById('form-sub-icon').value;
    const desc = document.getElementById('form-sub-desc').value;

    const payload = { name, color, icon, description: desc };
    try {
      const url = subId ? `/api/subjects/${subId}` : '/api/subjects';
      const method = subId ? 'PUT' : 'POST';
      const res = await fetch(url, {
        method,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      const data = await res.json();
      if (!data.success) throw new Error(data.error || 'Error saving subject');

      this.showToast(data.message || 'Subject saved successfully!');
      this.closeSubjectModal();
      await this.fetchData();
    } catch (err) {
      this.showToast(err.message, 'error');
    }
  }

  async deleteSubject(subjectId) {
    if (!confirm('Are you sure you want to delete this course subject?')) return;
    try {
      const res = await fetch(`/api/subjects/${subjectId}?force=false`, { method: 'DELETE' });
      const data = await res.json();
      if (!data.success) {
        if (confirm(`${data.error}\nDo you want to delete this subject and all its associated tasks?`)) {
          const resForce = await fetch(`/api/subjects/${subjectId}?force=true`, { method: 'DELETE' });
          const dataForce = await resForce.json();
          if (!dataForce.success) throw new Error(dataForce.error);
          this.showToast('Subject and associated tasks deleted.');
          await this.fetchData();
        }
        return;
      }
      this.showToast('Subject deleted successfully.');
      await this.fetchData();
    } catch (err) {
      this.showToast(err.message, 'error');
    }
  }

  // =========================================================================
  // WHY THIS SCORE? MODAL BREAKDOWN
  // =========================================================================
  openScoreExplainModal(taskId) {
    const task = this.state.tasks.find(t => t.task_id === taskId);
    if (!task) return;

    document.getElementById('explain-task-title').textContent = task.title;
    const scoreVal = Math.round(parseFloat(task.priority_score) || 0);
    document.getElementById('explain-score-val').textContent = scoreVal.toString();

    const u = parseFloat(task.urgency_score) || 0;
    const d = (parseInt(task.difficulty) / 5.0) * 100.0;
    const g = parseFloat(task.preparation_gap) || (100.0 - parseFloat(task.preparation_level || 50));
    const p = (parseInt(task.personal_priority) / 5.0) * 100.0;

    document.getElementById('explain-u-val').textContent = u.toFixed(0);
    document.getElementById('explain-d-val').textContent = d.toFixed(0);
    document.getElementById('explain-g-val').textContent = g.toFixed(0);
    document.getElementById('explain-p-val').textContent = p.toFixed(0);

    const tierBadge = document.getElementById('explain-tier-badge');
    if (scoreVal >= 70) {
      tierBadge.textContent = 'High Priority';
      tierBadge.style.background = 'rgba(244, 63, 94, 0.2)';
      tierBadge.style.color = '#FDA4AF';
    } else if (scoreVal >= 40) {
      tierBadge.textContent = 'Medium Priority';
      tierBadge.style.background = 'rgba(245, 158, 11, 0.2)';
      tierBadge.style.color = '#FCD34D';
    } else {
      tierBadge.textContent = 'Low Priority';
      tierBadge.style.background = 'rgba(16, 185, 129, 0.2)';
      tierBadge.style.color = '#A7F3D0';
    }

    // Dynamic rationale synthesis
    let narrative = `Task is ranked with score ${scoreVal}/100. `;
    if (u >= 80) narrative += `Driven by severe deadline urgency (${task.deadline}). `;
    else narrative += `Scheduled comfortably ahead of deadline (${task.deadline}). `;

    if (g >= 60) narrative += `Carries a significant preparation gap (${g.toFixed(0)}%), requiring focused study. `;
    if (d >= 80) narrative += `Evaluated with high cognitive difficulty (Level ${task.difficulty}/5). `;
    narrative += `Combined via formula: 0.30(${u.toFixed(0)}) + 0.20(${d.toFixed(0)}) + 0.20(${g.toFixed(0)}) + 0.30(${p.toFixed(0)}) = ${scoreVal}.`;

    document.getElementById('explain-narrative-text').textContent = narrative;
    document.getElementById('modal-score-explain').classList.remove('hidden');
  }

  closeScoreExplainModal() {
    document.getElementById('modal-score-explain').classList.add('hidden');
  }

  // =========================================================================
  // SETTINGS & SEEDING ACTIONS
  // =========================================================================
  renderSettingsValues() {
    const s = this.state.settings || {};
    const dailyHours = s.daily_study_hours || 4.0;
    const horizon = s.planning_horizon_days || 7;
    const semester = s.semester || '';

    const elH = document.getElementById('setting-daily-hours');
    const elHor = document.getElementById('setting-horizon');
    const elSem = document.getElementById('setting-semester');

    if (elH) elH.value = dailyHours;
    if (elHor) elHor.value = horizon;
    if (elSem) elSem.value = semester;

    const prevH = document.getElementById('setting-hours-preview');
    const prevHor = document.getElementById('setting-horizon-preview');
    if (prevH) prevH.textContent = `${parseFloat(dailyHours).toFixed(1)} hrs`;
    if (prevHor) prevHor.textContent = `${horizon} days`;
  }

  async saveSettings() {
    const dailyHours = parseFloat(document.getElementById('setting-daily-hours').value);
    const horizon = parseInt(document.getElementById('setting-horizon').value);
    const semester = document.getElementById('setting-semester').value;

    const payload = {
      ...(this.state.settings || {}),
      daily_study_hours: dailyHours,
      planning_horizon_days: horizon,
      semester: semester,
      groq_api_key: this.state.groq_api_key || (this.state.settings && this.state.settings.groq_api_key) || '',
      chat_model: this.state.chat_model || (this.state.settings && this.state.settings.chat_model) || 'llama-3.3-70b-versatile'
    };

    try {
      const res = await fetch('/api/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      const data = await res.json();
      if (!data.success) throw new Error(data.error);

      this.showToast('Settings saved successfully!');
      await this.fetchData();
    } catch (err) {
      this.showToast(err.message, 'error');
    }
  }

  async seedSampleData() {
    if (!confirm('Populate 5 course subjects and 16 diverse academic tasks?')) return;
    try {
      const res = await fetch('/api/seed', { method: 'POST' });
      const data = await res.json();
      if (!data.success) throw new Error(data.error);
      this.showToast('Demo dataset loaded!');
      await this.fetchData();
    } catch (err) {
      this.showToast(err.message, 'error');
    }
  }

  async resetWorkspace() {
    if (!confirm('Clear all subjects and tasks? This cannot be undone.')) return;
    try {
      const res = await fetch('/api/reset', { method: 'POST' });
      const data = await res.json();
      if (!data.success) throw new Error(data.error);
      this.showToast('Workspace reset to empty state.');
      await this.fetchData();
    } catch (err) {
      this.showToast(err.message, 'error');
    }
  }

  // =========================================================================
  // UTILITIES & NOTIFICATIONS
  // =========================================================================
  showToast(message, type = 'success') {
    const container = document.getElementById('toast-container');
    if (!container) return;

    const toast = document.createElement('div');
    toast.className = 'toast-item';
    const icon = type === 'success' ? '✓' : '⚠️';
    toast.innerHTML = `<span style="color: ${type === 'success' ? 'var(--accent-emerald)' : 'var(--accent-rose)'};">${icon}</span> <span>${this.escapeHtml(message)}</span>`;
    container.appendChild(toast);

    setTimeout(() => {
      toast.style.opacity = '0';
      toast.style.transform = 'translateY(10px)';
      toast.style.transition = 'all 0.3s var(--ease-fluid)';
      setTimeout(() => toast.remove(), 300);
    }, 3200);
  }

  // =========================================================================
  // STUDYSPRINT AI — PERSONAL STUDY ASSISTANT CHATBOT
  // =========================================================================
  setChatModel(model) {
    this.state.chat_model = model;
    const label = document.getElementById('full-chat-model-label');
    if (label) {
      label.textContent = model.replace('-versatile', '').replace('-instant', '');
    }
    fetch('/api/settings', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ chat_model: model })
    }).catch(() => {});
  }

  async fetchChatHistory() {
    try {
      const res = await fetch('/api/chat/history');
      if (res.ok) {
        const data = await res.json();
        this.state.chat_history = data.history || [];
        this.renderChatMessages();
      }
    } catch (err) {
      console.warn('Could not load chat history:', err);
    }
  }

  renderChatMessages() {
    const fullStream = document.getElementById('full-chat-stream');
    const floatStream = document.getElementById('floating-chat-stream');
    const history = this.state.chat_history || [];

    const welcomeHtml = `
      <div class="chat-welcome-box">
        <div class="chat-welcome-header">
          <div class="chat-welcome-avatar">
            <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M12 2L14.4 7.6L20 10L14.4 12.4L12 18L9.6 12.4L4 10L9.6 7.6L12 2Z"/><path d="M19 17L19.8 19L22 19.8L19.8 20.6L19 22.8L18.2 20.6L16 19.8L18.2 19L19 17Z"/></svg>
          </div>
          <div>
            <h3 class="chat-welcome-title">Hi! I'm your StudySprint AI.</h3>
            <p class="chat-welcome-subtitle">I can help you plan your study sessions, understand your workload, and decide what to focus on next.</p>
          </div>
        </div>

        <div class="chat-welcome-chips-label">Suggested Inquiries</div>
        <div class="chat-welcome-chips-grid">
          <button class="welcome-chip-btn" onclick="app.sendPresetPrompt('What should I study today?')">
            <span>📅</span>
            <span>What should I study today?</span>
          </button>
          <button class="welcome-chip-btn" onclick="app.sendPresetPrompt('Which deadlines are coming up?')">
            <span>⏳</span>
            <span>Which deadlines are coming up?</span>
          </button>
          <button class="welcome-chip-btn" onclick="app.sendPresetPrompt('Which subject needs the most attention?')">
            <span>🎯</span>
            <span>Which subject needs the most attention?</span>
          </button>
          <button class="welcome-chip-btn" onclick="app.sendPresetPrompt('Help me plan my next 2 hours.')">
            <span>⏱️</span>
            <span>Help me plan my next 2 hours.</span>
          </button>
          <button class="welcome-chip-btn" onclick="app.sendPresetPrompt('Explain my study progress.')">
            <span>📊</span>
            <span>Explain my study progress.</span>
          </button>
          <button class="welcome-chip-btn" onclick="app.sendPresetPrompt('I feel overwhelmed by my pending tasks. What should I do first?')">
            <span>💡</span>
            <span>I feel overwhelmed by my pending tasks. What should I do first?</span>
          </button>
        </div>
      </div>`;

    [fullStream, floatStream].forEach(stream => {
      if (!stream) return;
      stream.innerHTML = '';
      if (history.length === 0) {
        stream.innerHTML = welcomeHtml;
        return;
      }

      history.forEach(msg => {
        const row = document.createElement('div');
        const isUser = msg.role === 'user';
        row.className = `chat-msg-row ${isUser ? 'user' : 'bot'}`;

        const avatar = isUser
          ? `👤`
          : `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M12 2L14.4 7.6L20 10L14.4 12.4L12 18L9.6 12.4L4 10L9.6 7.6L12 2Z"/><path d="M19 17L19.8 19L22 19.8L19.8 20.6L19 22.8L18.2 20.6L16 19.8L18.2 19L19 17Z"/></svg>`;

        const formattedContent = isUser ? this.escapeHtml(msg.content) : this.formatMarkdownLite(msg.content);
        const timeStr = msg.timestamp ? new Date(msg.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '';

        row.innerHTML = `
          <div class="chat-avatar-icon">${avatar}</div>
          <div class="chat-bubble">
            <div>${formattedContent}</div>
            ${timeStr ? `<span class="chat-time-tag">${timeStr}</span>` : ''}
          </div>`;
        stream.appendChild(row);
      });

      stream.scrollTop = stream.scrollHeight;
    });
  }

  async sendChatMessage(source = 'full') {
    if (this.state.chat_loading) return;

    const fullInput = document.getElementById('full-chat-input');
    const floatInput = document.getElementById('floating-chat-input');
    const inputEl = source === 'floating' ? floatInput : fullInput;
    if (!inputEl) return;

    const text = inputEl.value.trim();
    if (!text) return;

    inputEl.value = '';

    // Add user message optimistically
    const tempMsg = {
      role: 'user',
      content: text,
      timestamp: new Date().toISOString()
    };
    this.state.chat_history.push(tempMsg);
    this.renderChatMessages();

    // Show typing bubble
    this.showTypingIndicator(true);
    this.state.chat_loading = true;

    try {
      const res = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          message: text,
          model: this.state.chat_model
        })
      });

      const data = await res.json();
      this.showTypingIndicator(false);
      this.state.chat_loading = false;

      if (!data.success) {
        throw new Error(data.error || 'StudySprint AI service is currently unavailable.');
      }

      this.state.chat_history = data.history || [];
      this.renderChatMessages();
    } catch (err) {
      this.showTypingIndicator(false);
      this.state.chat_loading = false;

      // Add friendly assistant error card to chat
      this.state.chat_history.push({
        role: 'assistant',
        content: `⚠️ **StudySprint AI Unavailable:** ${err.message}\n\nPlease verify network connectivity and try your study question again shortly.`,
        timestamp: new Date().toISOString()
      });
      this.renderChatMessages();
    }
  }

  showTypingIndicator(show) {
    [document.getElementById('full-chat-stream'), document.getElementById('floating-chat-stream')].forEach(stream => {
      if (!stream) return;
      const existing = stream.querySelector('.typing-indicator-row');
      if (existing) existing.remove();

      if (show) {
        const row = document.createElement('div');
        row.className = 'chat-msg-row bot typing-indicator-row';
        row.innerHTML = `
          <div class="chat-avatar-icon">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M12 2L14.4 7.6L20 10L14.4 12.4L12 18L9.6 12.4L4 10L9.6 7.6L12 2Z"/><path d="M19 17L19.8 19L22 19.8L19.8 20.6L19 22.8L18.2 20.6L16 19.8L18.2 19L19 17Z"/></svg>
          </div>
          <div class="chat-bubble typing-bubble">
            <span class="typing-dot"></span>
            <span class="typing-dot"></span>
            <span class="typing-dot"></span>
          </div>`;
        stream.appendChild(row);
        stream.scrollTop = stream.scrollHeight;
      }
    });
  }

  sendPresetPrompt(promptText) {
    // If floating chat is hidden and we clicked a full prompt, or vice-versa
    const fullInput = document.getElementById('full-chat-input');
    const floatDrawer = document.getElementById('floating-chat-drawer');
    const isFloatingOpen = floatDrawer && !floatDrawer.classList.contains('hidden');

    if (isFloatingOpen) {
      const floatInput = document.getElementById('floating-chat-input');
      if (floatInput) {
        floatInput.value = promptText;
        this.sendChatMessage('floating');
        return;
      }
    }

    if (fullInput) {
      fullInput.value = promptText;
      this.sendChatMessage('full');
    }
  }

  async clearChatHistory() {
    if (!confirm('Clear all conversation memory? This cannot be undone.')) return;
    try {
      const res = await fetch('/api/chat/history', { method: 'DELETE' });
      const data = await res.json();
      if (!data.success) throw new Error(data.error);

      this.state.chat_history = [];
      this.renderChatMessages();
      this.showToast('Conversation memory cleared.');
    } catch (err) {
      this.showToast(err.message, 'error');
    }
  }

  toggleFloatingChat() {
    const drawer = document.getElementById('floating-chat-drawer');
    if (!drawer) return;
    const isHidden = drawer.classList.contains('hidden') || drawer.style.display === 'none';
    if (isHidden) {
      drawer.classList.remove('hidden');
      drawer.style.display = 'block';
      setTimeout(() => {
        const inp = document.getElementById('floating-chat-input');
        if (inp) inp.focus();
        const stream = document.getElementById('floating-chat-stream');
        if (stream) stream.scrollTop = stream.scrollHeight;
      }, 50);
    } else {
      drawer.classList.add('hidden');
      drawer.style.display = 'none';
    }
  }

  closeFloatingChat() {
    const drawer = document.getElementById('floating-chat-drawer');
    if (drawer) {
      drawer.classList.add('hidden');
      drawer.style.display = 'none';
    }
  }

  toggleDrawerSize() {
    const drawer = document.getElementById('floating-chat-drawer');
    if (!drawer) return;
    const isExpanded = drawer.classList.toggle('drawer-expanded');
    const btn = document.getElementById('drawer-size-toggle-btn');
    if (btn) {
      btn.title = isExpanded ? 'Collapse Workspace' : 'Expand Workspace';
      btn.innerHTML = isExpanded
        ? `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2"><polyline points="4 14 10 14 10 20"/><polyline points="20 10 14 10 14 4"/><line x1="14" y1="10" x2="21" y2="3"/><line x1="3" y1="21" x2="10" y2="14"/></svg>`
        : `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2"><polyline points="15 3 21 3 21 9"/><polyline points="9 21 3 21 3 15"/><line x1="21" y1="3" x2="14" y2="10"/><line x1="3" y1="21" x2="10" y2="14"/></svg>`;
    }
  }

  escapeHtml(str) {
    if (!str) return '';
    return str.replace(/[&<>"']/g, m => ({
      '&': '&amp;',
      '<': '&lt;',
      '>': '&gt;',
      '"': '&quot;',
      "'": '&#39;'
    }[m]));
  }

  formatMarkdownLite(md) {
    if (!md) return '';

    // Step 1: Escape raw markdown first to guarantee XSS safety
    let text = this.escapeHtml(md);

    // Step 2: Parse :::task-card ... ::: blocks into safe, styled HTML cards
    text = text.replace(/:::task-card([\s\S]*?):::/g, (match, cardContent) => {
      const lines = cardContent.trim().split('\n');
      let title = '';
      let subject = '';
      let deadline = '';
      let hoursAndScore = '';
      let action = '';

      lines.forEach(l => {
        const line = l.trim();
        if (line.startsWith('Title:')) title = line.replace('Title:', '').trim();
        else if (line.startsWith('Subject:')) subject = line.replace('Subject:', '').trim();
        else if (line.startsWith('Deadline:') || line.startsWith('Due:')) deadline = line.replace(/^(Deadline:|Due:)/, '').trim();
        else if (line.startsWith('Remaining:') || line.startsWith('Hours:')) hoursAndScore = line.replace(/^(Remaining:|Hours:)/, '').trim();
        else if (line.startsWith('Action:') || line.startsWith('Reason:')) action = line.replace(/^(Action:|Reason:)/, '').trim();
      });

      return `<div class="chat-task-card"><div class="chat-task-card-header"><span class="chat-task-card-title">${title || 'Study Task'}</span>${subject ? `<span class="chat-task-badge subject">${subject}</span>` : ''}</div><div class="chat-task-badges-row">${deadline ? `<span class="chat-task-badge">📅 ${deadline}</span>` : ''}${hoursAndScore ? `<span class="chat-task-badge score">⚡ ${hoursAndScore}</span>` : ''}</div>${action ? `<div class="chat-task-card-action">${action}</div>` : ''}</div>`;
    });

    // Step 2.5: Clean LaTeX block and inline math formulas ($$ ... $$ and $ ... $)
    text = text.replace(/\$\$([\s\S]*?)\$\$/g, (match, formula) => {
      let clean = formula
        .replace(/\\text\{([^}]+)\}/g, '$1')
        .replace(/\\times/g, '×')
        .replace(/\\cdot/g, '·')
        .replace(/\\rightarrow/g, '→')
        .replace(/\\le/g, '≤')
        .replace(/\\ge/g, '≥')
        .replace(/\\approx/g, '≈')
        .trim();
      return `<div style="background: rgba(15, 23, 42, 0.75); border: 1px solid rgba(255,255,255,0.1); border-radius: 8px; padding: 10px 14px; margin: 8px 0; font-family: 'Space Grotesk', monospace; font-size: 13.5px; color: #E2E8F0; text-align: center; overflow-x: auto;">${clean}</div>`;
    });

    text = text.replace(/\$([^\$\n]+)\$/g, (match, formula) => {
      let clean = formula
        .replace(/\\text\{([^}]+)\}/g, '$1')
        .replace(/\\times/g, '×')
        .replace(/\\cdot/g, '·')
        .trim();
      return `<code style="background: rgba(79, 70, 229, 0.12); border: 1px solid rgba(79, 70, 229, 0.3); color: #A5B4FC; padding: 1px 6px; border-radius: 4px; font-family: 'Space Grotesk', monospace; font-size: 12.5px;">${clean}</code>`;
    });

    // Step 3: Blockquotes (> text)
    text = text.replace(/^&gt;\s+(.*)$/gm, '<div style="border-left: 3px solid #6366F1; padding-left: 10px; margin: 6px 0; color: #CBD5E1;">$1</div>');

    // Step 4: Bold text
    text = text.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');

    // Step 5: Inline code
    text = text.replace(/`([^`]+)`/g, '<code style="background: rgba(255,255,255,0.08); padding: 2px 6px; border-radius: 4px; font-family: monospace;">$1</code>');

    // Step 6: Headings
    text = text.replace(/^###\s+(.*)$/gm, '<div style="font-weight:700; color:#A5B4FC; margin-top:10px; margin-bottom:4px;">$1</div>');
    text = text.replace(/^##\s+(.*)$/gm, '<div style="font-weight:700; font-size:14px; color:#818CF8; margin-top:12px; margin-bottom:4px;">$1</div>');

    // Step 7: Bullet points
    text = text.replace(/^[\*\-]\s+(.*)$/gm, '<div style="padding-left:10px; margin:3px 0;">• $1</div>');

    // Step 8: Line breaks
    text = text.replace(/\n\n/g, '<div style="height:6px;"></div>');
    text = text.replace(/\n/g, '<br>');

    // Clean up duplicate breaks after div tags
    text = text.replace(/<\/div><br>/g, '</div>');
    text = text.replace(/<br><div/g, '<div');

    return text;
  }
}

// Global bootstrap instance
const app = new StudySprintApp();
window.app = app;
