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
      taskLayoutMode: 'folders',
      activeFolderSubjectId: null,
      folderCompletedCollapsed: true,
      folderCollapsedGroups: {
        overdue: false,
        upcoming: false,
        completed: true
      },
      taskFilterView: 'pending',
      searchQuery: '',
      filterSubject: 'ALL',
      filterType: 'ALL',
      sortBy: 'priority_desc',
      classroom: {},
      lastClassroomRevision: null,
      lastToastedClassroomSyncAt: null,
      classroomBannerDismissed: false,
      settingsDirty: false,
      classroomSubjectMapDraft: [],
      solvingTaskIds: new Set(),
      detailTaskId: null,
      whatIfHours: null,
      whatIfPlan: null,
      whatIfDebounceTimer: null,
      focusTimer: {
        visible: false,
        taskId: null,
        taskTitle: '',
        subjectName: '',
        remainingHours: 0,
        presetMinutes: 25,
        totalSeconds: 1500,
        remainingSeconds: 1500,
        isRunning: false,
        targetEndMs: null,
        intervalId: null,
        isLoggingSession: false
      }
    };

    this.client = window.dataClient;
    this.chartInstances = {};
    this.classroomPollTimer = null;
    this.fastPollTimer = null;
    this.init();
  }

  async init() {
    this.initTheme();
    if (this.client && typeof this.client.init === 'function') {
      try {
        await this.client.init();
      } catch (err) {
        console.warn('Cloud client init warning:', err);
      }
    }
    this.syncCloudAuthUi();
    this.adaptCloudModeUi();
    await this.fetchData();
    this.handleUrlDeepLink();
    this.setupDateDisplay();
    this.bindEvents();
    await this.fetchChatHistory();
    if (this.state.settings && this.state.settings.chat_model) {
      this.state.chat_model = this.state.settings.chat_model;
      const modelSelect = document.getElementById('chat-model-select');
      if (modelSelect) modelSelect.value = this.state.chat_model;
    }
    this.startClassroomPolling();
    if (this.client && this.client.isCloudMode()) {
      await this.renderPushSettings();
    }
  }

  handleUrlDeepLink() {
    try {
      const params = new URLSearchParams(window.location.search);
      const tab = params.get('tab');
      const taskId = params.get('taskId');
      if (tab && ['dashboard', 'tasks', 'scheduler', 'subjects', 'chat', 'settings'].includes(tab)) {
        this.switchTab(tab);
      }
      if (taskId) {
        const matched = (this.state.tasks || []).find(t => t.task_id === taskId);
        if (matched) {
          if (!tab) this.switchTab('tasks');
          this.openTaskDetailModal(taskId);
        }
      }
    } catch (_) {}
  }

  initTheme() {
    let saved = 'light';
    try {
      saved = window.localStorage.getItem('studysprint_theme_v2') || 'light';
    } catch (_) {
      saved = 'light';
    }
    this.applyTheme(saved);
  }

  applyTheme(theme) {
    const isLight = theme !== 'dark';
    document.body.classList.toggle('light-theme', isLight);
    document.body.classList.toggle('dark-theme', !isLight);
    const toggleBtn = document.getElementById('btn-theme-toggle');
    if (toggleBtn) {
      toggleBtn.setAttribute('aria-pressed', isLight ? 'false' : 'true');
      toggleBtn.title = isLight ? 'Switch to Charcoal Dark Mode' : 'Switch to Light Paper Mode';
    }
  }

  toggleTheme() {
    const isCurrentlyLight = document.body.classList.contains('light-theme');
    const nextTheme = isCurrentlyLight ? 'dark' : 'light';
    this.applyTheme(nextTheme);
    try {
      window.localStorage.setItem('studysprint_theme_v2', nextTheme);
    } catch (_) {
      // Ignore storage quota / private mode failures
    }
  }

  syncCloudAuthUi() {
    const pill = document.getElementById('btn-cloud-auth-pill');
    if (!pill || !this.client) return;
    if (!this.client.isCloudMode()) {
      pill.classList.add('hidden');
      return;
    }
    pill.classList.remove('hidden');
    if (this.client.user) {
      const email = this.client.user.email || 'Account';
      pill.textContent = `Sign Out (${email.split('@')[0]})`;
      pill.title = `Signed in as ${email}`;
    } else {
      pill.textContent = 'Sign In';
      pill.title = 'Sign in to StudySprint Cloud';
    }
  }

  openCloudAuthModal() {
    const errEl = document.getElementById('cloud-auth-error');
    if (errEl) errEl.classList.add('hidden');
    document.getElementById('modal-cloud-auth')?.classList.remove('hidden');
  }

  closeCloudAuthModal() {
    document.getElementById('modal-cloud-auth')?.classList.add('hidden');
  }

  async handleCloudAuthAction() {
    if (!this.client || !this.client.isCloudMode()) return;
    if (this.client.user) {
      await this.client.signOut();
      this.syncCloudAuthUi();
      this.showToast('Signed out from StudySprint Cloud.');
      await this.fetchData();
      this.openCloudAuthModal();
    } else {
      this.openCloudAuthModal();
    }
  }

  async submitCloudAuthForm(isSignUp = false) {
    const email = document.getElementById('auth-email-input')?.value.trim() || '';
    const password = document.getElementById('auth-password-input')?.value || '';
    const errEl = document.getElementById('cloud-auth-error');
    if (errEl) errEl.classList.add('hidden');
    try {
      if (isSignUp) {
        const res = await this.client.signUp(email, password);
        if (!res.session) {
          this.showToast('Account created! Check your email to confirm, then sign in.');
          return;
        }
      } else {
        await this.client.signIn(email, password);
      }
      this.closeCloudAuthModal();
      this.syncCloudAuthUi();
      this.showToast('Signed in to StudySprint Cloud!');
      await this.fetchData();
    } catch (err) {
      if (errEl) {
        errEl.textContent = err.message || 'Authentication failed.';
        errEl.classList.remove('hidden');
      }
    }
  }

  openQuickFocusFromNav() {
    const pending = (this.state.tasks || []).filter(t => t.status === 'pending');
    if (pending.length === 0) {
      this.switchTab('tasks');
      this.showToast('Add or pick a pending task to start Focus mode.');
      return;
    }
    const sorted = [...pending].sort((a, b) => (Number(b.priority_score) || 0) - (Number(a.priority_score) || 0));
    this.openFocusTimer(sorted[0].task_id);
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
    const bindInput = (id, fn) => document.getElementById(id)?.addEventListener('input', fn);
    const bindChange = (id, fn) => document.getElementById(id)?.addEventListener('change', fn);
    const bindSubmit = (id, fn) => document.getElementById(id)?.addEventListener('submit', e => {
      e.preventDefault();
      fn(e);
    });

    // Form sliders & inputs
    bindInput('form-task-difficulty', () => this.updateTaskFormSliders());
    bindInput('form-task-prep', () => this.updateTaskFormSliders());
    bindInput('form-task-priority', () => this.updateTaskFormSliders());
    bindInput('whatif-daily-hours', e => this.onWhatIfSliderInput(e.target.value));
    bindInput('task-search-input', () => this.onTaskSearchChange());
    bindInput('setting-daily-hours', e => {
      const prev = document.getElementById('setting-hours-preview');
      if (prev) prev.textContent = `${parseFloat(e.target.value).toFixed(1)} hrs`;
      this.markSettingsDirty();
    });
    bindInput('setting-horizon', e => {
      const prev = document.getElementById('setting-horizon-preview');
      if (prev) prev.textContent = `${e.target.value} days`;
      this.markSettingsDirty();
    });
    bindInput('setting-semester', () => this.markSettingsDirty());

    // Select & checkbox changes
    ['filter-subject-select', 'filter-type-select', 'filter-source-select', 'sort-task-select'].forEach(id => {
      bindChange(id, () => this.onTaskFilterChange());
    });
    bindChange('chat-model-select', e => this.setChatModel(e.target.value));
    ['setting-classroom-auto-sync', 'setting-classroom-interval', 'setting-classroom-auto-complete', 'setting-classroom-ai-estimate'].forEach(id => {
      bindChange(id, () => this.markSettingsDirty());
    });
    bindChange('focus-custom-minutes', e => this.onFocusCustomChange(e.target.value));

    // Form submissions
    bindSubmit('task-form', () => this.submitTaskForm());
    bindSubmit('subject-form', () => this.submitSubjectForm());
    bindSubmit('cloud-auth-form', () => this.submitCloudAuthForm());

    // Chat enter-to-send
    document.getElementById('full-chat-input')?.addEventListener('keydown', e => {
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        this.sendChatMessage('full');
      }
    });
    document.getElementById('floating-chat-input')?.addEventListener('keydown', e => {
      if (e.key === 'Enter') {
        e.preventDefault();
        this.sendChatMessage('floating');
      }
    });

    // Modal backdrop clicks
    const modalClosers = {
      'modal-task': () => this.closeTaskModal(),
      'modal-subject': () => this.closeSubjectModal(),
      'modal-score-explain': () => this.closeScoreExplainModal(),
      'modal-task-detail': () => this.closeTaskDetailModal(),
      'modal-cloud-auth': () => this.closeCloudAuthModal()
    };
    Object.entries(modalClosers).forEach(([modalId, closeFn]) => {
      document.getElementById(modalId)?.addEventListener('click', e => {
        if (e.target && e.target.id === modalId) closeFn();
      });
    });

    // Delegated click handler for all data-action controls (strict CSP safe)
    document.addEventListener('click', e => {
      const target = e.target && e.target.closest ? e.target.closest('[data-action]') : null;
      if (!target) return;
      const action = target.dataset.action;
      if (target.dataset.stopPropagation === 'true') e.stopPropagation();

      switch (action) {
        case 'switch-tab': this.switchTab(target.dataset.tab); break;
        case 'classroom-pill-click': this.handleClassroomPillClick(); break;
        case 'toggle-floating-chat': this.toggleFloatingChat(); break;
        case 'toggle-theme': this.toggleTheme(); break;
        case 'cloud-auth-action': this.handleCloudAuthAction(); break;
        case 'open-new-task-modal': this.openNewTaskModal(target.dataset.subjectId || null); break;
        case 'open-quick-focus': this.openQuickFocusFromNav(); break;
        case 'classroom-banner-action': this.handleClassroomBannerAction(); break;
        case 'dismiss-reconnect-banner': this.dismissReconnectBanner(); break;
        case 'export-ics': this.exportScheduleIcs(); break;
        case 'reset-whatif': this.resetWhatIfPreview(); break;
        case 'apply-whatif': this.applyWhatIfCapacity(); break;
        case 'set-task-layout': this.setTaskLayoutMode(target.dataset.mode); break;
        case 'set-task-filter': this.setTaskFilterView(target.dataset.view); break;
        case 'open-new-subject-modal': this.openNewSubjectModal(); break;
        case 'send-preset-prompt': this.sendPresetPrompt(target.dataset.prompt || ''); break;
        case 'clear-chat-history': this.clearChatHistory(); break;
        case 'send-chat': this.sendChatMessage(target.dataset.source || 'full'); break;
        case 'save-settings': this.saveSettings(); break;
        case 'seed-sample-data': this.seedSampleData(); break;
        case 'reset-workspace': this.resetWorkspace(); break;
        case 'add-classroom-mapping': this.addClassroomMappingRow(); break;
        case 'disconnect-classroom': this.disconnectClassroom(); break;
        case 'save-classroom-settings': this.saveClassroomSettings(); break;
        case 'toggle-push': this.togglePushNotifications(); break;
        case 'send-test-push': this.sendTestPushNotification(); break;
        case 'close-modal': modalClosers[target.dataset.modal]?.(); break;
        case 'toggle-drawer-size': this.toggleDrawerSize(); break;
        case 'open-chat-tab': this.switchTab('chat'); this.closeFloatingChat(); break;
        case 'close-floating-chat': this.closeFloatingChat(); break;
        case 'close-focus-timer': this.closeFocusTimer(); break;
        case 'set-focus-preset': this.setFocusPreset(Number(target.dataset.minutes || 25)); break;
        case 'toggle-focus-timer': this.toggleFocusTimer(); break;
        case 'log-stop-focus-timer': this.logAndStopFocusTimer(false); break;
        case 'reset-focus-timer': this.resetFocusTimer(); break;
        case 'log-focus-1m': this.logAndStopFocusTimer(false, true); break;
        case 'cloud-signup': this.submitCloudAuthForm(true); break;
        case 'open-focus-timer':
          if (target.dataset.closeDetail === 'true') this.closeTaskDetailModal();
          this.openFocusTimer(target.dataset.taskId);
          break;
        case 'complete-task':
          this.completeTask(target.dataset.taskId);
          if (target.dataset.closeDetail === 'true') this.closeTaskDetailModal();
          break;
        case 'reopen-task':
          this.reopenTask(target.dataset.taskId);
          if (target.dataset.closeDetail === 'true') this.closeTaskDetailModal();
          break;
        case 'delete-task': this.deleteTask(target.dataset.taskId); break;
        case 'open-task-detail': this.openTaskDetailModal(target.dataset.taskId); break;
        case 'open-score-explain': this.openScoreExplainModal(target.dataset.taskId); break;
        case 'solve-task-ai': this.solveTaskWithAI(target.dataset.taskId); break;
        case 'close-subject-folder': this.closeSubjectFolder(); break;
        case 'toggle-folder-group': this.toggleFolderGroup(target.dataset.groupKey); break;
        case 'delete-subject': this.deleteSubject(target.dataset.subjectId); break;
      }
    });

    // Dismiss floating assistant and modals on Escape
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        this.closeFloatingChat();
        this.closeTaskModal();
        this.closeSubjectModal();
        this.closeScoreExplainModal();
        this.closeTaskDetailModal();
        this.closeCloudAuthModal();
      }
    });
  }

  // =========================================================================
  // API DATA LAYER
  // =========================================================================
  async fetchData() {
    try {
      const data = await this.client.getBootstrap();

      this.state.settings = data.settings || {};
      this.state.subjects = data.subjects || [];
      this.state.tasks = data.tasks || [];
      this.state.metrics = data.metrics || {};
      this.state.subject_analytics = data.subject_analytics || [];
      this.state.deadline_breakdown = data.deadline_breakdown || {};
      this.state.insights = data.insights || [];
      this.state.study_plan = data.study_plan || {};

      if (data.classroom) {
        this.state.classroom = data.classroom;
        if (this.state.lastClassroomRevision === null && typeof data.classroom.revision === 'number') {
          this.state.lastClassroomRevision = data.classroom.revision;
        }
        if (this.state.lastToastedClassroomSyncAt === null) {
          this.state.lastToastedClassroomSyncAt = (data.classroom.last_summary && data.classroom.last_summary.synced_at) || data.classroom.last_sync || '';
        }
        this.renderClassroomStatus();
      }

      if (this.state.whatIfHours !== null) {
        await this.fetchWhatIfPreview(this.state.whatIfHours, true);
      }

      this.syncCloudAuthUi();
      this.adaptCloudModeUi();
      this.renderAll();

      if (data.auth_required && this.client.isCloudMode()) {
        this.openCloudAuthModal();
      }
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

    // Update mobile bottom navigation pills
    document.querySelectorAll('.mobile-nav-item').forEach(btn => {
      btn.classList.toggle('active', btn.dataset.mobileTab === tabName);
    });

    // Update view panels
    document.querySelectorAll('.view-tab').forEach(view => {
      view.classList.toggle('active', view.id === `tab-${tabName}`);
    });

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
    const barFillEl = document.getElementById('capacity-bar-fill');
    const utilBadge = document.getElementById('capacity-util-badge');
    const capCaption = document.getElementById('capacity-caption-text');

    if (todayPlannedEl) todayPlannedEl.textContent = todayHours.toFixed(1);
    if (todayMaxEl) todayMaxEl.textContent = `/ ${dailyCap.toFixed(1)}h`;

    const ratio = Math.min(todayHours / (dailyCap || 1), 1.0);
    if (barFillEl) {
      barFillEl.style.width = `${Math.round(ratio * 100)}%`;
      barFillEl.classList.toggle('is-at-cap', todayHours >= dailyCap);
    }

    if (ringEl) {
      const radius = 48;
      const circumference = 2 * Math.PI * radius; // ~301.59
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
        ringEl.style.stroke = 'var(--accent-indigo)';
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
          const matchedTask = tasks.find(t => t.task_id === sess.task_id) || {};
          const row = document.createElement('div');
          row.className = 'session-row';
          const subColor = this.getSafeHexColor(sess.subject_color || this.getSubjectColor(sess.subject_id));
          const sessTitle = sess.task_title || sess.title || matchedTask.title || 'Study Session';
          const splitBadge = sess.is_split
            ? `<span class="split-tag">${sess.split_part ? `Split: Part ${sess.split_part}` : 'Split Session'}</span>`
            : '';
          const classroomBadge = this.renderClassroomBadgeHtml(
            sess.source || matchedTask.source,
            sess.external_url || sess.classroom_url || matchedTask.external_url || matchedTask.classroom_url
          );

          row.innerHTML = `
            <div class="session-left">
              <div class="session-sub-chip" style="background: ${subColor};"></div>
              <div class="session-info">
                <span class="session-title">${this.escapeHtml(sessTitle)}</span>
                <div class="session-meta">
                  <span>${this.escapeHtml(sess.subject_name || matchedTask.subject_name || '')}</span>
                  <span>•</span>
                  <span>Priority: ${Math.round(sess.priority_score || 0)}</span>
                  ${splitBadge}
                  ${classroomBadge}
                </div>
              </div>
            </div>
            <div class="session-right">
              <span class="session-duration-badge">${(sess.allocated_hours || 0).toFixed(1)} hrs</span>
              <button type="button" class="btn-focus-trigger" title="Start Pomodoro Focus Timer" data-action="open-focus-timer" data-task-id="${this.escapeHtml(sess.task_id)}">
                <span>Start Focus</span>
              </button>
              <button type="button" class="btn-complete-quick" title="Mark Task Complete" data-action="complete-task" data-task-id="${this.escapeHtml(sess.task_id)}">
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
          const classroomBadge = this.renderClassroomBadgeHtml(t.source, t.external_url || t.classroom_url);
          card.innerHTML = `
            <div>
              <h4 class="urgent-title">${this.escapeHtml(t.title)}</h4>
              <div class="urgent-sub">
                <span>Due: ${this.escapeHtml(t.deadline)}</span>
                <span>•</span>
                <span>${this.escapeHtml(t.subject_name)}</span>
                ${classroomBadge ? `<span>•</span> ${classroomBadge}` : ''}
              </div>
            </div>
            <div style="display: flex; align-items: center; gap: 8px;">
              <span class="score-pill-mini">${Math.round(t.priority_score || 0)}</span>
              <button type="button" class="btn-complete-quick" title="Mark Complete" data-action="complete-task" data-task-id="${this.escapeHtml(t.task_id)}">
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
    const { study_plan, settings, tasks } = this.state;
    const isPreview = this.state.whatIfHours !== null && this.state.whatIfPlan;
    const activePlan = isPreview ? this.state.whatIfPlan : (study_plan || {});
    const dailyCap = parseFloat(isPreview ? this.state.whatIfHours : (settings.daily_study_hours || 4.0));
    const horizonDays = activePlan.horizon_days || activePlan.planning_horizon_days || parseInt(settings.planning_horizon_days || 7);

    const daysGrid = document.getElementById('schedule-days-container');
    const summaryBadge = document.getElementById('scheduler-summary-badge');
    const infeasibleBanner = document.getElementById('infeasible-alert-banner');
    const infeasibleDesc = document.getElementById('infeasible-desc-text');

    if (summaryBadge) {
      summaryBadge.textContent = `${(activePlan.total_allocated_hours || 0).toFixed(1)}h Planned Across ${horizonDays} Days${isPreview ? ' (What-If Preview)' : ''}`;
    }

    if (this.state.whatIfHours === null) {
      this.syncWhatIfControlsFromSettings();
    }

    // Infeasible task alerts
    const infeasibleList = activePlan.infeasible_tasks || [];
    if (infeasibleList.length > 0) {
      if (infeasibleBanner) infeasibleBanner.classList.remove('hidden');
      if (infeasibleDesc) {
        const titles = infeasibleList.map(item => {
          const tTitle = item.task ? item.task.title : (item.title || 'Task');
          const reqHrs = item.remaining_unallocated_hours ?? item.remaining_hours ?? 0;
          return `"${tTitle}" (${reqHrs}h unallocated)`;
        }).join(', ');
        infeasibleDesc.textContent = `Warning: The following tasks cannot be accommodated prior to their deadline within your ${dailyCap.toFixed(1)}h/day capacity limit: ${titles}. Consider extending daily hours in Settings.`;
      }
    } else {
      if (infeasibleBanner) infeasibleBanner.classList.add('hidden');
    }

    if (!daysGrid) return;
    daysGrid.innerHTML = '';

    const dailyPlan = activePlan.daily_plan || [];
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
          const matchedTask = (tasks || []).find(t => t.task_id === sess.task_id) || {};
          const sessTitle = sess.task_title || sess.title || matchedTask.title || 'Study Session';
          const subColor = this.getSafeHexColor(sess.subject_color || this.getSubjectColor(sess.subject_id));
          const splitText = sess.is_split ? (sess.split_part ? `• Split Part ${sess.split_part}` : '• Split Session') : '';
          const classroomBadge = this.renderClassroomBadgeHtml(
            sess.source || matchedTask.source,
            sess.external_url || sess.classroom_url || matchedTask.external_url || matchedTask.classroom_url
          );

          sessionsHtml += `
            <div class="day-session-item">
              <div style="display: flex; align-items: center; gap: 10px; min-width: 0;">
                <div class="session-sub-chip" style="background: ${subColor}; height: 28px;"></div>
                <div style="min-width: 0;">
                  <div style="font-size: 13.5px; font-weight: 600; color: var(--text-heading); display: flex; align-items: center; gap: 6px; flex-wrap: wrap;">
                    <span>${this.escapeHtml(sessTitle)}</span>
                    ${classroomBadge}
                  </div>
                  <div style="font-size: 11px; color: var(--text-muted);">${this.escapeHtml(sess.subject_name || matchedTask.subject_name || '')} ${splitText}</div>
                </div>
              </div>
              <span class="session-duration-badge" style="font-size: 11.5px; padding: 3px 8px;">${(sess.allocated_hours || 0).toFixed(1)}h</span>
            </div>`;
        });
      }

      shell.innerHTML = `
        <div class="bezel-core day-card-core">
          <div class="day-header-row">
            <div>
              <div class="card-eyebrow">${idx === 0 ? "Today's Schedule" : `Day +${idx}`}</div>
              <h3 class="day-date-title">${this.escapeHtml(day.date)} (${this.escapeHtml(day.day_name)})</h3>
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
  // TASKS RENDERING & FILTERING (SUBJECT FOLDERS + ALL TASKS)
  // =========================================================================
  setTaskLayoutMode(mode) {
    this.state.taskLayoutMode = mode === 'list' ? 'list' : 'folders';
    if (this.state.taskLayoutMode === 'list') {
      this.state.activeFolderSubjectId = null;
    }
    this.renderTasks();
  }

  openSubjectFolder(subjectId) {
    this.state.taskLayoutMode = 'folders';
    this.state.activeFolderSubjectId = subjectId;
    this.renderTasks();
  }

  closeSubjectFolder() {
    this.state.activeFolderSubjectId = null;
    this.renderTasks();
  }

  openSubjectFromSubjectsTab(subjectId) {
    this.state.taskLayoutMode = 'folders';
    this.state.activeFolderSubjectId = subjectId;
    this.switchTab('tasks');
    this.renderTasks();
  }

  toggleFolderCompletedSection() {
    this.toggleFolderGroup('completed');
  }

  toggleFolderGroup(groupKey) {
    if (!this.state.folderCollapsedGroups) {
      this.state.folderCollapsedGroups = { overdue: false, upcoming: false, completed: true };
    }
    const next = !this.state.folderCollapsedGroups[groupKey];
    this.state.folderCollapsedGroups[groupKey] = next;
    if (groupKey === 'completed') {
      this.state.folderCompletedCollapsed = next;
    }
    this.renderTasks();
  }

  setTaskFilterView(view) {
    const normalized = ['all', 'pending', 'missing', 'completed'].includes(view) ? view : 'pending';
    this.state.taskFilterView = normalized;
    const pillIds = {
      all: 'btn-view-all',
      pending: 'btn-view-pending',
      missing: 'btn-view-missing',
      completed: 'btn-view-completed'
    };
    Object.entries(pillIds).forEach(([key, id]) => {
      const el = document.getElementById(id);
      if (el) el.classList.toggle('active', normalized === key);
    });
    if (normalized === 'completed' || normalized === 'all') {
      this.state.folderCompletedCollapsed = false;
      if (this.state.folderCollapsedGroups) {
        this.state.folderCollapsedGroups.completed = false;
      }
    }
    this.renderTasks();
  }

  matchesTaskStatusView(task, view) {
    if (!task) return false;
    if (view === 'all') return true;
    if (view === 'completed') return task.status === 'completed';
    if (view === 'missing') {
      return task.status === 'pending' && (Boolean(task.is_missing) || this.isTaskOverdue(task));
    }
    return task.status === 'pending';
  }

  onTaskFilterChange() {
    this.renderTasks();
  }

  onTaskSearchChange() {
    const val = document.getElementById('task-search-input').value;
    this.state.searchQuery = val.trim().toLowerCase();
    this.renderTasks();
  }

  getTodayIsoDate() {
    return this.state.date || new Date().toISOString().split('T')[0];
  }

  isTaskOverdue(task) {
    if (!task || task.status !== 'pending' || !task.deadline) return false;
    return String(task.deadline) < this.getTodayIsoDate();
  }

  matchesTaskFilters(task, { filterSub = 'ALL', filterType = 'ALL', filterSource = 'ALL', searchQuery = '' } = {}) {
    const matchSub = (filterSub === 'ALL' || task.subject_id === filterSub);
    const matchType = (filterType === 'ALL' || task.task_type === filterType);
    const taskSource = (task.source || 'manual').toLowerCase();
    const matchSource = (filterSource === 'ALL' || taskSource === filterSource);
    const matchSearch = (!searchQuery ||
      (task.title && task.title.toLowerCase().includes(searchQuery)) ||
      (task.subject_name && task.subject_name.toLowerCase().includes(searchQuery)) ||
      (task.description && task.description.toLowerCase().includes(searchQuery)));
    return matchSub && matchType && matchSource && matchSearch;
  }

  sortTasksList(list, sortBy) {
    return [...list].sort((a, b) => {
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
  }

  createTaskCardElement(task) {
    const shell = document.createElement('div');
    shell.className = 'bezel-shell task-card-shell';

    const prio = Math.round(parseFloat(task.priority_score) || 0);
    let tierClass = 'tier-low';
    if (prio >= 70) tierClass = 'tier-high';
    else if (prio >= 40) tierClass = 'tier-med';

    const isCompleted = task.status === 'completed';
    const isMissing = !isCompleted && Boolean(task.is_missing);
    const isOverdue = !isCompleted && this.isTaskOverdue(task);
    const isMissingOrOverdue = isMissing || isOverdue;
    const missingLabel = isMissing ? 'Missing' : 'Overdue';
    const subColor = this.getSafeHexColor(task.subject_color || this.getSubjectColor(task.subject_id), '#6366f1');
    const classroomBadge = this.renderClassroomBadgeHtml(task.source, task.external_url || task.classroom_url);
    const safeClassroomUrl = this.getSafeExternalUrl(task.external_url || task.classroom_url);
    const classroomActionBtn = safeClassroomUrl
      ? `<a class="btn-classroom-link" href="${this.escapeHtml(safeClassroomUrl)}" target="_blank" rel="noopener noreferrer" title="Open Assignment in Google Classroom">Open in Classroom ↗</a>`
      : '';
    const solveActionHtml = this.renderTaskSolveActionHtml(task, false);
    const estHours = parseFloat(task.estimated_hours || 0).toFixed(1);
    const remHours = parseFloat(task.remaining_hours ?? task.estimated_hours ?? 0).toFixed(1);

    shell.innerHTML = `
      <div class="bezel-core task-card-core">
        <div class="task-top-meta">
          <div style="display: flex; align-items: center; gap: 6px; flex-wrap: wrap;">
            <span class="subject-badge-pill">
              <span class="subject-dot" style="background: ${subColor};"></span>
              ${this.escapeHtml(task.subject_name || 'Uncategorized')}
            </span>
            ${classroomBadge}
          </div>
          <span class="priority-score-pill ${tierClass}">
            <span>Priority</span>
            <strong>${prio}</strong>
          </span>
        </div>

        <div class="task-main-info">
          <h3 class="task-title task-title-clickable" style="${isCompleted ? 'text-decoration: line-through; opacity: 0.72;' : ''}" title="Open task details" data-action="open-task-detail" data-task-id="${this.escapeHtml(task.task_id)}">${this.escapeHtml(task.title)}</h3>
          <div class="task-top-badges">
            <span class="task-meta-badge">Due: ${this.escapeHtml(task.deadline || 'No due date')}</span>
            <span class="task-meta-badge is-hours" title="${remHours}h remaining of ${estHours}h">${estHours}h est.</span>
            ${isMissingOrOverdue ? `<span class="task-meta-badge is-overdue">${missingLabel}</span>` : ''}
          </div>
          <p class="task-desc">${this.escapeHtml(task.description || 'No additional topics specified.')}</p>
        </div>

        <div class="task-specs-row">
          <div class="spec-item">
            <span class="spec-label">Type</span>
            <span class="spec-val">${this.escapeHtml(task.task_type || 'Assignment')}</span>
          </div>
          <div class="spec-item">
            <span class="spec-label">Difficulty</span>
            <span class="spec-val">Lvl ${task.difficulty || 3}/5</span>
          </div>
          <div class="spec-item">
            <span class="spec-label">Status</span>
            <span class="spec-val">${isCompleted ? 'Completed' : (isMissingOrOverdue ? 'Overdue' : 'Active')}</span>
          </div>
        </div>

        <div class="task-bottom-actions">
          <div class="task-action-links">
            ${classroomActionBtn}
            ${solveActionHtml}
            <button type="button" class="btn-explain-trigger" data-action="open-task-detail" data-task-id="${this.escapeHtml(task.task_id)}">
              <span>Details</span>
            </button>
            <button type="button" class="btn-explain-trigger" data-action="open-score-explain" data-task-id="${this.escapeHtml(task.task_id)}">
              <span>Why this score?</span>
              <span>↗</span>
            </button>
          </div>

          <div class="task-btn-cluster">
            ${isCompleted ? `
              <button type="button" class="btn-reopen-pill" data-action="reopen-task" data-task-id="${this.escapeHtml(task.task_id)}">
                <span>Reopen</span>
              </button>
            ` : `
              <button type="button" class="btn-focus-trigger" title="Start Pomodoro Focus Timer" data-action="open-focus-timer" data-task-id="${this.escapeHtml(task.task_id)}">
                <span>Start Focus</span>
              </button>
              <button type="button" class="btn-complete-pill" data-action="complete-task" data-task-id="${this.escapeHtml(task.task_id)}">
                <span>Complete</span>
                <span>✓</span>
              </button>
            `}
            <button type="button" class="btn-delete-icon" title="Delete Task" data-action="delete-task" data-task-id="${this.escapeHtml(task.task_id)}">
              <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2"><polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>
            </button>
          </div>
        </div>
      </div>`;

    return shell;
  }

  renderTasks() {
    const { tasks, subjects, taskFilterView, searchQuery, taskLayoutMode, activeFolderSubjectId } = this.state;
    const filterSubEl = document.getElementById('filter-subject-select');
    const filterTypeEl = document.getElementById('filter-type-select');
    const filterSourceEl = document.getElementById('filter-source-select');
    const sortByEl = document.getElementById('sort-task-select');

    const filterSub = filterSubEl ? filterSubEl.value : 'ALL';
    const filterType = filterTypeEl ? filterTypeEl.value : 'ALL';
    const filterSource = filterSourceEl ? filterSourceEl.value : 'ALL';
    const sortBy = sortByEl ? sortByEl.value : 'priority_desc';

    // Update subjects dropdown in filter island
    this.updateSubjectDropdowns();

    // Sync layout mode pills
    const btnFolders = document.getElementById('btn-tasks-mode-folders');
    const btnList = document.getElementById('btn-tasks-mode-list');
    if (btnFolders) btnFolders.classList.toggle('active', taskLayoutMode === 'folders');
    if (btnList) btnList.classList.toggle('active', taskLayoutMode === 'list');

    // Counts for status tabs
    const allCount = tasks.length;
    const pendingCount = tasks.filter(t => t.status === 'pending').length;
    const missingCount = tasks.filter(t => this.matchesTaskStatusView(t, 'missing')).length;
    const completedCount = tasks.filter(t => t.status === 'completed').length;
    const badgeAll = document.getElementById('tab-badge-all');
    const badgePending = document.getElementById('tab-badge-pending');
    const badgeMissing = document.getElementById('tab-badge-missing');
    const badgeCompleted = document.getElementById('tab-badge-completed');
    if (badgeAll) badgeAll.textContent = allCount;
    if (badgePending) badgePending.textContent = pendingCount;
    if (badgeMissing) badgeMissing.textContent = missingCount;
    if (badgeCompleted) badgeCompleted.textContent = completedCount;

    const container = document.getElementById('tasks-list-container');
    const breadcrumbBar = document.getElementById('folder-breadcrumb-bar');
    if (!container) return;

    if (taskLayoutMode === 'list') {
      if (breadcrumbBar) breadcrumbBar.classList.add('hidden');
      container.classList.remove('is-folders-mode', 'is-folder-detail-mode');
      container.innerHTML = '';

      let filtered = tasks.filter(t =>
        this.matchesTaskStatusView(t, taskFilterView) &&
        this.matchesTaskFilters(t, { filterSub, filterType, filterSource, searchQuery })
      );
      filtered = this.sortTasksList(filtered, sortBy);

      if (filtered.length === 0) {
        container.innerHTML = `
          <div class="empty-day-state" style="grid-column: 1 / -1; padding: 60px 0;">
            <span>No tasks found matching current filters.</span>
          </div>`;
        return;
      }

      filtered.forEach(task => container.appendChild(this.createTaskCardElement(task)));
      return;
    }

    // FOLDERS MODE
    const subjectIds = new Set(subjects.map(s => s.subject_id));
    if (activeFolderSubjectId !== null) {
      const isUncat = activeFolderSubjectId === '__uncategorized__';
      const hasUncatTasks = tasks.some(t => !t.subject_id || !subjectIds.has(t.subject_id));
      if ((!isUncat && !subjectIds.has(activeFolderSubjectId)) || (isUncat && !hasUncatTasks)) {
        this.state.activeFolderSubjectId = null;
      }
    }

    if (this.state.activeFolderSubjectId !== null) {
      this.renderOpenSubjectFolder({
        container,
        breadcrumbBar,
        folderId: this.state.activeFolderSubjectId,
        subjectIds,
        filterType,
        filterSource,
        searchQuery,
        sortBy,
        taskFilterView
      });
    } else {
      this.renderSubjectFoldersGrid({
        container,
        breadcrumbBar,
        subjectIds,
        filterSub,
        filterType,
        filterSource,
        searchQuery,
        taskFilterView
      });
    }
  }

  renderSubjectFoldersGrid({ container, breadcrumbBar, subjectIds, filterSub, filterType, filterSource, searchQuery, taskFilterView }) {
    if (breadcrumbBar) breadcrumbBar.classList.add('hidden');
    container.classList.remove('is-folder-detail-mode');
    container.classList.add('is-folders-mode');
    container.innerHTML = '';

    const { tasks, subjects } = this.state;
    const folders = subjects.map(sub => ({
      id: sub.subject_id,
      name: sub.name,
      icon: this.getSubjectMonogram(sub),
      color: this.getSafeHexColor(sub.color),
      isUncategorized: false,
      tasks: tasks.filter(t => t.subject_id === sub.subject_id)
    }));

    const uncategorizedTasks = tasks.filter(t => !t.subject_id || !subjectIds.has(t.subject_id));
    if (uncategorizedTasks.length > 0) {
      folders.push({
        id: '__uncategorized__',
        name: 'Uncategorized',
        icon: 'UN',
        color: '#64748B',
        isUncategorized: true,
        tasks: uncategorizedTasks
      });
    }

    const hasActiveFilter = (filterSub !== 'ALL' || filterType !== 'ALL' || filterSource !== 'ALL' || Boolean(searchQuery));
    const visibleFolders = folders.filter(folder => {
      if (filterSub !== 'ALL') {
        if (folder.isUncategorized) return false;
        if (folder.id !== filterSub) return false;
      }
      const matchingTasks = folder.tasks.filter(t =>
        this.matchesTaskFilters(t, { filterSub: 'ALL', filterType, filterSource, searchQuery })
      );
      if (hasActiveFilter && matchingTasks.length === 0) return false;
      if (taskFilterView === 'missing') {
        return matchingTasks.some(t => this.matchesTaskStatusView(t, 'missing'));
      }
      if (taskFilterView === 'completed' && !hasActiveFilter) {
        const hasCompleted = matchingTasks.some(t => t.status === 'completed');
        if (!hasCompleted && folder.tasks.length > 0) return false;
      }
      return true;
    });

    if (visibleFolders.length === 0) {
      container.innerHTML = `
        <div class="empty-day-state" style="grid-column: 1 / -1; padding: 60px 0;">
          <span>No subject folders match the current filters.</span>
        </div>`;
      return;
    }

    visibleFolders.forEach(folder => {
      const matching = folder.tasks.filter(t =>
        this.matchesTaskFilters(t, { filterSub: 'ALL', filterType, filterSource, searchQuery })
      );
      const viewMatching = matching.filter(t => this.matchesTaskStatusView(t, taskFilterView));
      const pendingTasks = matching.filter(t => t.status === 'pending');
      const missingOrOverdueCount = pendingTasks.filter(t => Boolean(t.is_missing) || this.isTaskOverdue(t)).length;
      const classroomCount = matching.filter(t => (t.source || 'manual').toLowerCase() === 'classroom' && t.status === 'pending').length;
      const hoursSource = taskFilterView === 'completed' ? viewMatching : pendingTasks;
      const totalEstimatedHours = hoursSource.reduce((sum, t) => sum + (parseFloat(t.estimated_hours) || 0), 0);

      const upcomingDeadlines = pendingTasks
        .map(t => t.deadline)
        .filter(Boolean)
        .sort();
      const nextDue = upcomingDeadlines.length > 0 ? upcomingDeadlines[0] : '';

      const shell = document.createElement('div');
      shell.className = 'bezel-shell subject-folder-card';
      shell.setAttribute('data-folder-id', folder.id);
      shell.onclick = () => this.openSubjectFolder(folder.id);

      shell.innerHTML = `
        <div class="bezel-core subject-folder-core">
          <div class="folder-accent-bar" style="background: ${folder.color};"></div>
          <div>
            <div class="folder-card-top">
              <div class="folder-icon-cluster">
                <div class="folder-glyph" style="border-color: ${folder.color}40; background: ${folder.color}14;">
                  <svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="${folder.color}" stroke-width="1.9"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>
                </div>
                <span class="folder-subject-dot" style="background: ${folder.color};"></span>
              </div>
              <span class="folder-open-arrow">Open →</span>
            </div>
            <h3 class="folder-title" style="margin-top: 10px;">${this.escapeHtml(folder.name)}</h3>
          </div>

          <div class="folder-badges-row">
            <span class="folder-pill is-pending">${pendingTasks.length} pending</span>
            <span class="folder-pill is-hours">${totalEstimatedHours.toFixed(1)}h est.</span>
            ${missingOrOverdueCount > 0 ? `<span class="folder-pill is-overdue">${missingOrOverdueCount} missing</span>` : ''}
            ${classroomCount > 0 ? `<span class="folder-pill is-classroom">${classroomCount} Classroom</span>` : ''}
          </div>

          <div class="folder-card-footer">
            <span class="folder-next-due ${nextDue ? '' : 'is-caught-up'}">
              ${nextDue ? `Next due ${this.escapeHtml(nextDue)}` : 'All caught up'}
            </span>
            <span class="folder-open-arrow">${matching.length} total</span>
          </div>
        </div>`;

      container.appendChild(shell);
    });
  }

  renderOpenSubjectFolder({ container, breadcrumbBar, folderId, subjectIds, filterType, filterSource, searchQuery, sortBy, taskFilterView = 'pending' }) {
    const { tasks, subjects } = this.state;
    const isUncat = folderId === '__uncategorized__';
    const subject = isUncat ? null : subjects.find(s => s.subject_id === folderId);
    const folderName = subject ? subject.name : 'Uncategorized';
    const folderIcon = subject ? this.getSubjectMonogram(subject) : 'UN';
    const folderColor = subject ? this.getSafeHexColor(subject.color) : '#64748B';

    if (breadcrumbBar) {
      breadcrumbBar.classList.remove('hidden');
      const addTargetAttr = subject ? ` data-subject-id="${this.escapeHtml(subject.subject_id)}"` : '';
      const addLabel = subject ? `+ Add Task to ${this.escapeHtml(folderName)}` : '+ Add Task';
      breadcrumbBar.innerHTML = `
        <div class="folder-breadcrumb-left">
          <button type="button" id="btn-folder-back" class="folder-back-btn" data-action="close-subject-folder">
            <span>← All Folders</span>
          </button>
          <span class="folder-crumb-sep">/</span>
          <span class="folder-crumb-current">
            <span class="subject-dot" style="background: ${folderColor};"></span>
            <span>${this.escapeHtml(folderName)}</span>
          </span>
        </div>
        <button type="button" id="btn-add-task-to-folder" class="btn-island-primary" data-action="open-new-task-modal"${addTargetAttr}>
          <span>${addLabel}</span>
        </button>`;
    }

    container.classList.remove('is-folders-mode');
    container.classList.add('is-folder-detail-mode');
    container.innerHTML = '';

    const folderTasks = tasks.filter(t => {
      const inFolder = isUncat ? (!t.subject_id || !subjectIds.has(t.subject_id)) : (t.subject_id === folderId);
      if (!inFolder) return false;
      const matchesMeta = this.matchesTaskFilters(t, { filterSub: 'ALL', filterType, filterSource, searchQuery });
      if (!matchesMeta) return false;
      if (taskFilterView === 'missing') return this.matchesTaskStatusView(t, 'missing');
      if (taskFilterView === 'completed') return t.status === 'completed';
      return true;
    });

    if (folderTasks.length === 0) {
      container.innerHTML = `
        <div class="empty-day-state" style="padding: 60px 0;">
          <span>No tasks in ${this.escapeHtml(folderName)} matching current filters.</span>
        </div>`;
      return;
    }

    const overdue = this.sortTasksList(
      folderTasks.filter(t => t.status === 'pending' && (Boolean(t.is_missing) || this.isTaskOverdue(t))),
      sortBy
    );
    const upcoming = this.sortTasksList(
      folderTasks.filter(t => t.status === 'pending' && !Boolean(t.is_missing) && !this.isTaskOverdue(t)),
      sortBy
    );
    const completed = this.sortTasksList(
      folderTasks.filter(t => t.status === 'completed'),
      sortBy
    );

    const collapsedMap = this.state.folderCollapsedGroups || {
      overdue: false,
      upcoming: false,
      completed: this.state.folderCompletedCollapsed
    };

    const renderGroup = (groupKey, title, items, { isOverdue = false, collapsed = false } = {}) => {
      if (items.length === 0) return;
      const section = document.createElement('div');
      section.className = 'folder-group-section';

      const header = document.createElement('div');
      header.className = 'folder-group-header';
      header.innerHTML = `
        <button type="button" class="folder-group-title-btn" data-action="toggle-folder-group" data-group-key="${this.escapeHtml(groupKey)}">
          <span>${collapsed ? '▸' : '▾'}</span>
          <span>${this.escapeHtml(title)}</span>
          <span class="folder-group-count ${isOverdue ? 'is-overdue' : ''}">${items.length}</span>
        </button>`;
      section.appendChild(header);

      if (!collapsed) {
        const grid = document.createElement('div');
        grid.className = 'folder-group-grid';
        items.forEach(t => grid.appendChild(this.createTaskCardElement(t)));
        section.appendChild(grid);
      }
      container.appendChild(section);
    };

    renderGroup('overdue', 'Overdue / Missing', overdue, {
      isOverdue: true,
      collapsed: Boolean(collapsedMap.overdue)
    });
    if (taskFilterView !== 'missing' && taskFilterView !== 'completed') {
      renderGroup('upcoming', 'Upcoming / Active', upcoming, {
        collapsed: Boolean(collapsedMap.upcoming)
      });
    }
    if (taskFilterView !== 'missing') {
      renderGroup('completed', 'Completed', completed, {
        collapsed: taskFilterView === 'completed' ? false : Boolean(collapsedMap.completed)
      });
    }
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
  getSubjectMonogram(sub) {
    const rawIcon = String((sub && sub.icon) || '').trim();
    const isCorruptedOrEmoji =
      !rawIcon ||
      rawIcon.toLowerCase() === 'book' ||
      rawIcon.includes('ðŸ') ||
      rawIcon.includes('\uFFFD') ||
      /[^\x20-\x7E]/.test(rawIcon);

    if (!isCorruptedOrEmoji && /^[A-Za-z0-9]{1,3}$/.test(rawIcon)) {
      return rawIcon.toUpperCase();
    }

    const cleanName = String((sub && sub.name) || 'Course')
      .replace(/[^\x20-\x7E]/g, ' ')
      .replace(/\s+/g, ' ')
      .trim();

    const tokens = cleanName
      .split(/[\s\-_/:&()]+/)
      .map(w => w.trim())
      .filter(Boolean);

    const codeCandidate = tokens.find(t =>
      /^[A-Z]{2,3}$/.test(t) && !['PE', 'OE', 'SEM', 'LAB', 'AND', 'FOR', 'THE'].includes(t)
    );
    if (codeCandidate) return codeCandidate.slice(0, 2);

    const words = tokens.filter(t =>
      t.length > 0 && !['pe', 'oe', 'i', 'ii', 'iii', 'iv', 'v', 'the', 'and', 'of', 'in', 'for', 'to', 'lab'].includes(t.toLowerCase())
    );
    const pool = words.length > 0 ? words : tokens;
    if (pool.length >= 2) {
      return (pool[0][0] + pool[1][0]).toUpperCase();
    }
    if (pool.length === 1) {
      return pool[0].slice(0, 2).toUpperCase();
    }
    return 'SB';
  }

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
      shell.className = 'bezel-shell subject-card-clickable';
      shell.setAttribute('data-subject-id', sub.subject_id);
      shell.onclick = () => this.openSubjectFromSubjectsTab(sub.subject_id);

      // Find analytics for this subject
      const analytics = subject_analytics.find(a => a.subject_id === sub.subject_id) || {};
      const subTasks = tasks.filter(t => t.subject_id === sub.subject_id);
      const totalCount = subTasks.length;
      const completedCount = subTasks.filter(t => t.status === 'completed').length;
      const pct = totalCount > 0 ? Math.round((completedCount / totalCount) * 100) : 0;
      const remHours = (analytics.remaining_hours || 0).toFixed(1);
      const monogram = this.getSubjectMonogram(sub);
      const accent = this.getSafeHexColor(sub.color);

      shell.innerHTML = `
        <div class="bezel-core subject-card-core">
          <div>
            <div class="sub-header-line">
              <div class="sub-icon-avatar sub-monogram-badge" style="border: 1px solid ${accent}; border-left: 4px solid ${accent};">
                <span>${this.escapeHtml(monogram)}</span>
              </div>
              <button type="button" class="btn-delete-icon" title="Delete Subject" data-action="delete-subject" data-subject-id="${this.escapeHtml(sub.subject_id)}" data-stop-propagation="true">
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
            <div class="day-progress-fill" style="width: ${pct}%; background: ${accent};"></div>
          </div>
        </div>`;

      container.appendChild(shell);
    });
  }

  // =========================================================================
  // ACTIONS: TASKS (CREATE, COMPLETE, REOPEN, DELETE)
  // =========================================================================
  openNewTaskModal(preselectSubjectId = null) {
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
    if (preselectSubjectId) {
      const subjectSelect = document.getElementById('form-task-subject');
      if (subjectSelect && Array.from(subjectSelect.options).some(opt => opt.value === preselectSubjectId)) {
        subjectSelect.value = preselectSubjectId;
      }
    }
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
      const data = await this.client.saveTask(taskId, payload);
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
      const data = await this.client.completeTask(taskId);
      if (!data.success) throw new Error(data.error || 'Error marking task complete');
      this.showToast(data.message || 'Task marked complete!');
      await this.fetchData();
    } catch (err) {
      this.showToast(err.message, 'error');
    }
  }

  async reopenTask(taskId) {
    try {
      const data = await this.client.reopenTask(taskId);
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
      const data = await this.client.deleteTask(taskId);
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
    document.getElementById('form-sub-icon').value = 'book';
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
      const data = await this.client.saveSubject(subId, payload);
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
      const data = await this.client.deleteSubject(subjectId, false);
      if (!data.success) {
        if (confirm(`${data.error}\nDo you want to delete this subject and all its associated tasks?`)) {
          const dataForce = await this.client.deleteSubject(subjectId, true);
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

  renderTaskSolveActionHtml(task, compact = false) {
    const isCloud = Boolean(this.client && this.client.isCloudMode());
    const safeDraftUrl = this.getSafeExternalUrl(task.draft_url || task.solution_doc_url);
    const isSolving = Boolean(this.state.solvingTaskIds.has(task.task_id) || task.draft_status === 'solving');
    const safeId = this.escapeHtml(task.task_id);

    if (isSolving) {
      return `<button type="button" class="btn-solve-ai is-solving" disabled title="Generating structured Google Doc draft...">
        <span class="btn-solve-spinner" aria-hidden="true"></span>
        <span>Solving...</span>
      </button>`;
    }

    if (safeDraftUrl) {
      const openBtn = `<a class="btn-ai-draft-link" href="${this.escapeHtml(safeDraftUrl)}" target="_blank" rel="noopener noreferrer" title="Open AI Solution Draft in Google Docs">Open AI Draft ↗</a>`;
      if (isCloud && !compact) {
        return `${openBtn}<button type="button" class="btn-regen-ai" title="Regenerate AI Google Doc Draft" data-action="solve-task-ai" data-task-id="${safeId}">Regenerate</button>`;
      }
      return openBtn;
    }

    if (isCloud) {
      const failedHint = task.draft_status === 'failed'
        ? 'Previous AI solve failed — click to retry'
        : 'Generate structured Google Doc solution & time estimate with Gemini';
      return `<button type="button" class="btn-solve-ai" title="${this.escapeHtml(failedHint)}" data-action="solve-task-ai" data-task-id="${safeId}">
        <span>${task.draft_status === 'failed' ? 'Retry Solve with AI' : 'Solve with AI'}</span>
      </button>`;
    }
    return '';
  }

  openTaskDetailModal(taskId) {
    this.state.detailTaskId = taskId;
    this.renderTaskDetailModal(taskId);
    document.getElementById('modal-task-detail')?.classList.remove('hidden');
  }

  closeTaskDetailModal() {
    this.state.detailTaskId = null;
    document.getElementById('modal-task-detail')?.classList.add('hidden');
  }

  renderTaskDetailModal(taskId) {
    const task = (this.state.tasks || []).find(t => t.task_id === taskId);
    if (!task) return;

    const subBadge = document.getElementById('detail-subject-badge');
    const titleEl = document.getElementById('detail-task-title');
    const badgesEl = document.getElementById('detail-task-badges');
    const descEl = document.getElementById('detail-task-desc');
    const actionsEl = document.getElementById('detail-task-actions');

    const isCompleted = task.status === 'completed';
    const isMissingOrOverdue = !isCompleted && (Boolean(task.is_missing) || this.isTaskOverdue(task));
    const estHours = parseFloat(task.estimated_hours || 0).toFixed(1);
    const remHours = parseFloat(task.remaining_hours ?? task.estimated_hours ?? 0).toFixed(1);

    if (subBadge) {
      subBadge.textContent = `${task.subject_name || 'Uncategorized'} • ${task.task_type || 'Assignment'}`;
    }
    if (titleEl) {
      titleEl.textContent = task.title || 'Assignment';
    }
    if (badgesEl) {
      badgesEl.innerHTML = `
        <span class="task-meta-badge">Due: ${this.escapeHtml(task.deadline || 'No due date')}</span>
        <span class="task-meta-badge is-hours">${estHours}h est. (${remHours}h left)</span>
        <span class="task-meta-badge">Priority ${Math.round(parseFloat(task.priority_score) || 0)}</span>
        ${isMissingOrOverdue ? `<span class="task-meta-badge is-overdue">${task.is_missing ? 'Missing' : 'Overdue'}</span>` : ''}
        ${isCompleted ? `<span class="task-meta-badge">Completed</span>` : ''}
      `;
    }
    if (descEl) {
      descEl.textContent = task.description || 'No additional instructions provided.';
    }
    if (actionsEl) {
      const safeClassroomUrl = this.getSafeExternalUrl(task.external_url || task.classroom_url);
      const classroomBtn = safeClassroomUrl
        ? `<a class="btn-classroom-link" href="${this.escapeHtml(safeClassroomUrl)}" target="_blank" rel="noopener noreferrer">Open in Classroom ↗</a>`
        : '';
      const solveHtml = this.renderTaskSolveActionHtml(task, false);
      const safeId = this.escapeHtml(task.task_id);
      const statusBtn = isCompleted
        ? `<button type="button" class="btn-reopen-pill" data-action="reopen-task" data-task-id="${safeId}" data-close-detail="true">Reopen</button>`
        : `<button type="button" class="btn-focus-trigger" data-action="open-focus-timer" data-task-id="${safeId}" data-close-detail="true">Start Focus</button>
           <button type="button" class="btn-complete-pill" data-action="complete-task" data-task-id="${safeId}" data-close-detail="true">Complete ✓</button>`;

      actionsEl.innerHTML = `
        <div class="task-action-links">${classroomBtn}${solveHtml}</div>
        <div class="task-btn-cluster">${statusBtn}</div>
      `;
    }
  }

  async solveTaskWithAI(taskId) {
    if (!this.client || !this.client.isCloudMode()) {
      this.showToast('On-demand AI solving is available in Cloud Mode.', 'error');
      return;
    }
    if (!this.client.user) {
      this.openCloudAuthModal();
      return;
    }
    if (this.state.solvingTaskIds.has(taskId)) return;

    this.state.solvingTaskIds.add(taskId);
    const localTask = (this.state.tasks || []).find(t => t.task_id === taskId);
    if (localTask) localTask.draft_status = 'solving';

    this.renderTasks();
    if (this.state.detailTaskId === taskId) this.renderTaskDetailModal(taskId);

    try {
      const result = await this.client.solveTaskWithAI(taskId);
      if (localTask) {
        localTask.draft_url = result.draft_url;
        localTask.solution_doc_url = result.draft_url;
        localTask.draft_status = 'ready';
        if (result.estimated_hours !== undefined && result.estimated_hours !== null) {
          localTask.estimated_hours = Number(result.estimated_hours);
          if (localTask.status !== 'completed') {
            localTask.remaining_hours = Number(result.estimated_hours);
          }
        }
      }
      this.state.solvingTaskIds.delete(taskId);
      this.renderTasks();
      if (this.state.detailTaskId === taskId) this.renderTaskDetailModal(taskId);
      this.showToast('AI draft created! Ready in Google Docs.');
      await this.fetchData();
      if (this.state.detailTaskId === taskId) this.renderTaskDetailModal(taskId);
    } catch (err) {
      this.state.solvingTaskIds.delete(taskId);
      if (localTask) localTask.draft_status = 'failed';
      this.renderTasks();
      if (this.state.detailTaskId === taskId) this.renderTaskDetailModal(taskId);
      this.showToast(err.message || 'Failed to solve assignment with AI.', 'error');
    }
  }

  // =========================================================================
  // SETTINGS, CLASSROOM SYNC, FOCUS TIMER, ICS & WHAT-IF SIMULATOR
  // =========================================================================
  getSubjectColor(subjectId) {
    const sub = (this.state.subjects || []).find(s => s.subject_id === subjectId);
    return this.getSafeHexColor(sub && sub.color, '#3B82F6');
  }

  getSafeHexColor(color, fallback = '#3B82F6') {
    const trimmed = String(color || '').trim();
    return /^#[0-9a-fA-F]{3,8}$/.test(trimmed) ? trimmed : fallback;
  }

  getSafeExternalUrl(url) {
    const trimmed = String(url || '').trim();
    if (!trimmed || !/^https?:\/\//i.test(trimmed)) return '';
    return trimmed;
  }

  renderClassroomBadgeHtml(source, externalUrl) {
    if (String(source || '').toLowerCase() !== 'classroom') return '';
    const safeUrl = this.getSafeExternalUrl(externalUrl);
    const linkHtml = safeUrl
      ? `<a class="classroom-ext-link" href="${this.escapeHtml(safeUrl)}" target="_blank" rel="noopener noreferrer" title="Open in Google Classroom" aria-label="Open in Google Classroom">↗</a>`
      : '';
    return `<span class="classroom-badge-group"><span class="classroom-badge-chip">Classroom</span>${linkHtml}</span>`;
  }

  markSettingsDirty() {
    this.state.settingsDirty = true;
  }

  renderSettingsValues() {
    if (this.state.settingsDirty) return;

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

    // Classroom Auto-Sync settings
    const elAuto = document.getElementById('setting-classroom-auto-sync');
    const elInt = document.getElementById('setting-classroom-interval');
    const elComp = document.getElementById('setting-classroom-auto-complete');
    const elAi = document.getElementById('setting-classroom-ai-estimate');

    if (elAuto) elAuto.checked = s.classroom_auto_sync !== false;
    if (elInt) elInt.value = String(s.classroom_sync_interval_min || 15);
    if (elComp) elComp.checked = s.classroom_auto_complete !== false;
    if (elAi) elAi.checked = s.classroom_ai_estimate !== false;

    const rawMap = s.classroom_subject_map && typeof s.classroom_subject_map === 'object' ? s.classroom_subject_map : {};
    this.state.classroomSubjectMapDraft = Object.entries(rawMap).map(([course, subjectId]) => ({
      course: String(course || ''),
      subjectId: String(subjectId || '')
    }));
    this.renderClassroomMappingList();
  }

  renderClassroomMappingList() {
    const listEl = document.getElementById('classroom-subject-map-list');
    if (!listEl) return;

    const draft = this.state.classroomSubjectMapDraft || [];
    const subjects = this.state.subjects || [];

    if (draft.length === 0) {
      listEl.innerHTML = `<div class="classroom-map-empty">No custom mappings yet. Unmapped Classroom courses are auto-created cleanly as subjects.</div>`;
      return;
    }

    listEl.innerHTML = '';
    draft.forEach((row, idx) => {
      const rowEl = document.createElement('div');
      rowEl.className = 'classroom-map-row';

      const courseInput = document.createElement('input');
      courseInput.type = 'text';
      courseInput.className = 'form-input';
      courseInput.placeholder = 'Classroom Course Name';
      courseInput.value = row.course || '';
      courseInput.addEventListener('input', (e) => {
        this.state.classroomSubjectMapDraft[idx].course = e.target.value;
        this.markSettingsDirty();
      });

      const subjectSelect = document.createElement('select');
      subjectSelect.className = 'dropdown-filter';
      const defaultOpt = document.createElement('option');
      defaultOpt.value = '';
      defaultOpt.textContent = 'Select Subject...';
      subjectSelect.appendChild(defaultOpt);

      subjects.forEach(s => {
        const opt = document.createElement('option');
        opt.value = s.subject_id;
        opt.textContent = s.name;
        subjectSelect.appendChild(opt);
      });

      if (row.subjectId) {
        const matched = subjects.find(s => s.subject_id === row.subjectId || s.name.toLowerCase() === row.subjectId.toLowerCase());
        subjectSelect.value = matched ? matched.subject_id : '';
      }

      subjectSelect.addEventListener('change', (e) => {
        this.state.classroomSubjectMapDraft[idx].subjectId = e.target.value;
        this.markSettingsDirty();
      });

      const removeBtn = document.createElement('button');
      removeBtn.type = 'button';
      removeBtn.className = 'btn-delete-icon';
      removeBtn.title = 'Remove mapping';
      removeBtn.innerHTML = '&times;';
      removeBtn.addEventListener('click', () => this.removeClassroomMappingRow(idx));

      rowEl.appendChild(courseInput);
      rowEl.appendChild(subjectSelect);
      rowEl.appendChild(removeBtn);
      listEl.appendChild(rowEl);
    });
  }

  addClassroomMappingRow() {
    if (!Array.isArray(this.state.classroomSubjectMapDraft)) {
      this.state.classroomSubjectMapDraft = [];
    }
    this.state.classroomSubjectMapDraft.push({ course: '', subjectId: '' });
    this.markSettingsDirty();
    this.renderClassroomMappingList();
  }

  removeClassroomMappingRow(idx) {
    if (!Array.isArray(this.state.classroomSubjectMapDraft)) return;
    this.state.classroomSubjectMapDraft.splice(idx, 1);
    this.markSettingsDirty();
    this.renderClassroomMappingList();
  }

  collectClassroomSubjectMap() {
    const out = {};
    (this.state.classroomSubjectMapDraft || []).forEach(row => {
      const course = String(row.course || '').trim();
      const target = String(row.subjectId || '').trim();
      if (course && target) {
        out[course] = target;
      }
    });
    return out;
  }

  async saveSettings() {
    const dailyHours = parseFloat(document.getElementById('setting-daily-hours').value);
    const horizon = parseInt(document.getElementById('setting-horizon').value);
    const semester = document.getElementById('setting-semester').value;

    const payload = {
      daily_study_hours: dailyHours,
      planning_horizon_days: horizon,
      semester: semester,
      chat_model: this.state.chat_model || (this.state.settings && this.state.settings.chat_model) || 'qwen/qwen3.8-27b'
    };

    try {
      const data = await this.client.saveSettings(payload);
      if (!data.success) throw new Error(data.error);

      this.state.settingsDirty = false;
      this.showToast('Settings saved successfully!');
      await this.fetchData();
    } catch (err) {
      this.showToast(err.message, 'error');
    }
  }

  async saveClassroomSettings() {
    const autoSync = Boolean(document.getElementById('setting-classroom-auto-sync')?.checked);
    const intervalMin = parseInt(document.getElementById('setting-classroom-interval')?.value || '15', 10);
    const autoComplete = Boolean(document.getElementById('setting-classroom-auto-complete')?.checked);
    const aiEstimate = Boolean(document.getElementById('setting-classroom-ai-estimate')?.checked);
    const subjectMap = this.collectClassroomSubjectMap();

    const payload = {
      classroom_auto_sync: autoSync,
      classroom_sync_interval_min: intervalMin,
      classroom_auto_complete: autoComplete,
      classroom_ai_estimate: aiEstimate,
      classroom_subject_map: subjectMap
    };

    try {
      const data = await this.client.saveSettings(payload);
      if (!data.success) throw new Error(data.error || 'Failed to save Classroom settings.');

      this.state.settingsDirty = false;
      this.showToast('Classroom auto-sync settings saved!');
      await this.fetchData();
    } catch (err) {
      this.showToast(err.message, 'error');
    }
  }

  // =========================================================================
  // GOOGLE CLASSROOM LIVE STATUS, POLLING & ACTIONS
  // =========================================================================
  startClassroomPolling() {
    if (this.classroomPollTimer) clearInterval(this.classroomPollTimer);
    this.pollClassroomStatus(true);

    this.classroomPollTimer = setInterval(() => {
      if (document.visibilityState === 'visible') {
        this.pollClassroomStatus(false);
      }
    }, 15000);

    if (!this._visibilityBound) {
      this._visibilityBound = true;
      document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'visible') {
          this.pollClassroomStatus(false);
        }
      });
    }
  }

  scheduleFastClassroomPoll() {
    if (this.fastPollTimer) clearTimeout(this.fastPollTimer);
    this.fastPollTimer = setTimeout(() => {
      this.fastPollTimer = null;
      const c = this.state.classroom || {};
      if (document.visibilityState === 'visible' || c.connecting) {
        this.pollClassroomStatus(false);
      } else if (c.syncing) {
        this.scheduleFastClassroomPoll();
      }
    }, 2000);
  }

  adaptCloudModeUi() {
    const isCloud = Boolean(this.client && this.client.isCloudMode());

    const settingsSub = document.getElementById('settings-hero-subtext');
    if (settingsSub) {
      settingsSub.textContent = isCloud
        ? 'Configure daily study hours, scheduling horizon, and Supabase Cloud Sync preferences.'
        : 'Configure daily study hours, scheduling horizon, and manage local CSV persistence.';
    }

    const dsTitle = document.getElementById('settings-dataset-title');
    if (dsTitle) {
      dsTitle.textContent = isCloud ? 'Cloud Workspace Controls' : 'Dataset & Persistence Controls';
    }
    const dsDesc = document.getElementById('settings-dataset-desc');
    if (dsDesc) {
      dsDesc.textContent = isCloud
        ? 'StudySprint persists your subjects, tasks, and settings in your Supabase Cloud account.'
        : 'StudySprint persists all tasks and subjects locally in lightweight atomic CSV files (`subjects.csv` and `study_tasks.csv`).';
    }
    const seedRow = document.getElementById('settings-seed-row');
    if (seedRow) {
      seedRow.classList.toggle('hidden', isCloud);
    }

    const crEyebrow = document.getElementById('classroom-settings-eyebrow');
    if (crEyebrow) {
      crEyebrow.textContent = isCloud ? 'Supabase & Apps Script Sync' : 'Automated Academic Ingestion';
    }
    const crTitle = document.getElementById('classroom-settings-title');
    if (crTitle) {
      crTitle.textContent = isCloud ? 'Google Classroom Cloud Sync' : 'Google Classroom Auto-Sync';
    }
    const crDesc = document.getElementById('classroom-settings-desc');
    if (crDesc) {
      crDesc.textContent = isCloud
        ? 'Automated hourly sync runs via Google Apps Script into Supabase and updates your workspace live.'
        : 'Persistent 1-time browser login with automatic background assignment syncing, deduplication, and subject mapping.';
    }
    const localToggles = document.getElementById('classroom-local-toggles');
    if (localToggles) {
      localToggles.classList.toggle('hidden', isCloud);
    }
    const saveClassroomLabel = document.querySelector('#btn-save-classroom-settings span:first-child');
    if (saveClassroomLabel) {
      saveClassroomLabel.textContent = isCloud ? 'Save Subject Mapping' : 'Save Classroom Settings';
    }

    const pushCard = document.getElementById('push-settings-card');
    if (pushCard) {
      pushCard.classList.toggle('hidden', !isCloud);
    }
    if (isCloud) {
      this.renderPushSettings();
    }
  }

  async renderPushSettings() {
    if (!this.client || !this.client.isCloudMode()) return;
    const statusEl = document.getElementById('push-settings-status');
    const metaEl = document.getElementById('push-settings-meta');
    const hintBox = document.getElementById('push-vapid-hint');
    const hintText = document.getElementById('push-vapid-hint-text');
    const toggleBtn = document.getElementById('btn-push-toggle');
    const toggleLabel = document.getElementById('btn-push-toggle-label');
    const testBtn = document.getElementById('btn-push-test');
    if (!statusEl) return;

    const st = await this.client.getPushSubscriptionState();
    const signedIn = Boolean(this.client.user);

    if (hintBox) hintBox.classList.add('hidden');
    if (!st.supported) {
      statusEl.textContent = 'Unsupported Browser';
      if (metaEl) metaEl.textContent = 'Install as a PWA on Android Chrome or desktop Edge/Chrome to enable notifications.';
      if (toggleBtn) toggleBtn.disabled = true;
      if (testBtn) testBtn.disabled = true;
      return;
    }

    if (!st.vapidConfigured) {
      statusEl.textContent = 'VAPID Key Needed';
      if (metaEl) metaEl.textContent = 'Set VAPID_PUBLIC_KEY in web/js/config.js to subscribe this device.';
      if (hintBox) hintBox.classList.remove('hidden');
      if (hintText) hintText.textContent = 'Add your public VAPID key to web/js/config.js and VAPID keys to Cloudflare Pages env vars.';
      if (toggleBtn) toggleBtn.disabled = true;
      if (testBtn) testBtn.disabled = true;
      return;
    }

    if (st.permission === 'denied') {
      statusEl.textContent = 'Permission Blocked';
      if (metaEl) metaEl.textContent = 'Notifications are blocked for this site in your browser settings.';
      if (hintBox) hintBox.classList.remove('hidden');
      if (hintText) hintText.textContent = 'Reset notification permissions in your browser address bar lock/site-settings icon.';
      if (toggleBtn) toggleBtn.disabled = true;
      if (testBtn) testBtn.disabled = true;
      return;
    }

    if (!signedIn) {
      statusEl.textContent = 'Sign In Required';
      if (metaEl) metaEl.textContent = 'Sign in to link Web Push notifications to your StudySprint Cloud account.';
      if (toggleBtn) toggleBtn.disabled = false;
      if (toggleLabel) toggleLabel.textContent = 'Enable Push Alerts';
      if (testBtn) testBtn.disabled = true;
      return;
    }

    if (toggleBtn) toggleBtn.disabled = false;
    if (st.subscribed) {
      statusEl.textContent = 'Active on This Device';
      if (metaEl) metaEl.textContent = 'Receiving new assignment alerts and 24-hour deadline reminders.';
      if (toggleLabel) toggleLabel.textContent = 'Disable Push Alerts';
      if (testBtn) testBtn.disabled = false;
    } else {
      statusEl.textContent = 'Off';
      if (metaEl) metaEl.textContent = 'Click Enable Push Alerts to subscribe this device.';
      if (toggleLabel) toggleLabel.textContent = 'Enable Push Alerts';
      if (testBtn) testBtn.disabled = true;
    }
  }

  async togglePushNotifications() {
    if (!this.client || !this.client.isCloudMode()) return;
    if (!this.client.user) {
      this.openCloudAuthModal();
      return;
    }
    const toggleBtn = document.getElementById('btn-push-toggle');
    if (toggleBtn) toggleBtn.disabled = true;
    try {
      const st = await this.client.getPushSubscriptionState();
      if (st.subscribed) {
        await this.client.disableWebPush();
        this.showToast('Push notifications disabled on this device.');
      } else {
        await this.client.enableWebPush();
        this.showToast('Push notifications enabled for this device!');
      }
      await this.renderPushSettings();
    } catch (err) {
      this.showToast(err.message || 'Could not update push subscription.', 'error');
      await this.renderPushSettings();
    }
  }

  async sendTestPushNotification() {
    if (!this.client || !this.client.isCloudMode()) return;
    if (!this.client.user) {
      this.openCloudAuthModal();
      return;
    }
    const testBtn = document.getElementById('btn-push-test');
    if (testBtn) testBtn.disabled = true;
    try {
      const res = await this.client.sendTestPush();
      const count = res.sent || 0;
      this.showToast(count > 0 ? `Test notification delivered (${count} device${count === 1 ? '' : 's'})!` : 'No active subscriptions found.');
    } catch (err) {
      this.showToast(err.message || 'Failed to send test alert.', 'error');
    } finally {
      await this.renderPushSettings();
    }
  }

  async pollClassroomStatus(isInitial = false) {
    try {
      const data = await this.client.getClassroomStatus();
      if (!data) return;

      const prevState = this.state.classroom || {};
      const prevNeedsLogin = Boolean(prevState.needs_login);
      const prevError = String(prevState.last_error || '');
      const prevConnecting = Boolean(prevState.connecting);
      const prevSyncing = Boolean(prevState.syncing);
      const prevLastSync = String(prevState.last_sync || '');
      this.state.classroom = data;

      if (data.cloud_mode || (this.client && this.client.isCloudMode())) {
        this.state.classroomBannerDismissed = true;
        this.renderClassroomStatus();
        if (!isInitial && data.last_sync && data.last_sync !== prevLastSync) {
          await this.fetchData();
        }
        return;
      }

      const nextError = String(data.last_error || '');
      if ((data.needs_login && !prevNeedsLogin) || (nextError && nextError !== prevError)) {
        this.state.classroomBannerDismissed = false;
      }

      this.renderClassroomStatus();

      if (!isInitial) {
        const finishedBusy = (prevConnecting || prevSyncing) && !data.connecting && !data.syncing;
        if (nextError && (nextError !== prevError || finishedBusy)) {
          this.showToast(nextError, 'error');
        } else if (prevConnecting && !data.connecting && data.connected && !data.needs_login && !nextError) {
          this.showToast('Google Classroom connected! Syncing assignments...', 'success');
        }
      }

      const rev = typeof data.revision === 'number' ? data.revision : 0;
      const syncAt = (data.last_summary && data.last_summary.synced_at) || '';
      if (isInitial || this.state.lastClassroomRevision === null) {
        const prevRev = this.state.lastClassroomRevision;
        this.state.lastClassroomRevision = rev;
        this.state.lastToastedClassroomSyncAt = syncAt || data.last_sync || '';
        if (prevRev !== null && rev > prevRev) {
          await this.fetchData();
        }
      } else if (rev > this.state.lastClassroomRevision) {
        this.state.lastClassroomRevision = rev;
        await this.fetchData();
        if (!isInitial && syncAt && syncAt !== this.state.lastToastedClassroomSyncAt) {
          const msg = this.formatClassroomSyncSummary(data.last_summary);
          if (msg) {
            this.state.lastToastedClassroomSyncAt = syncAt;
            this.showToast(msg, 'success');
          }
        }
      }

      if (data.syncing || data.connecting) {
        this.scheduleFastClassroomPoll();
      } else if (this.fastPollTimer) {
        clearTimeout(this.fastPollTimer);
        this.fastPollTimer = null;
      }
    } catch (err) {
      // Quietly ignore transient poll failures
    }
  }

  formatClassroomSyncSummary(summary) {
    if (!summary) return '';
    const parts = [];
    if (summary.added > 0) parts.push(`+${summary.added} new assignment${summary.added === 1 ? '' : 's'}`);
    if (summary.updated > 0) parts.push(`${summary.updated} updated`);
    if (summary.completed > 0) parts.push(`${summary.completed} completed`);
    if (parts.length === 0) return '';
    return `Classroom synced: ${parts.join(', ')}`;
  }

  formatTimeAgo(isoString) {
    if (!isoString) return 'Ready';
    const dt = new Date(isoString);
    if (Number.isNaN(dt.getTime())) return 'Ready';
    const diffMs = Math.max(0, Date.now() - dt.getTime());
    const mins = Math.floor(diffMs / 60000);
    if (mins < 1) return 'Just now';
    if (mins < 60) return `${mins}m ago`;
    const hrs = Math.floor(mins / 60);
    if (hrs < 24) return `${hrs}h ago`;
    return `${Math.floor(hrs / 24)}d ago`;
  }

  renderClassroomStatus() {
    const c = this.state.classroom || {};
    const isCloud = Boolean(c.cloud_mode || (this.client && this.client.isCloudMode()));
    const connected = Boolean(c.connected);
    const connecting = Boolean(c.connecting);
    const syncing = Boolean(c.syncing);
    const needsLogin = Boolean(c.needs_login);
    const lastError = String(c.last_error || '').trim();
    const pwReady = c.playwright_ready !== false;
    const installHint = c.install_hint || '';
    const signedIn = Boolean(this.client && this.client.user);

    const pill = document.getElementById('classroom-status-pill');
    if (pill) {
      pill.classList.remove('is-disconnected', 'is-needs-login', 'is-syncing', 'is-live', 'has-error');
      const textEl = pill.querySelector('.classroom-pill-text');
      if (isCloud) {
        if (syncing) {
          pill.classList.add('is-syncing');
          pill.disabled = true;
          if (textEl) textEl.textContent = 'Syncing Classroom...';
          pill.title = 'Pulling latest courses and assignments from Google Classroom...';
        } else if (!signedIn) {
          pill.disabled = false;
          pill.classList.add('is-disconnected');
          if (textEl) textEl.textContent = 'Cloud Sign In';
          pill.title = 'Sign in to load your synced Google Classroom tasks from Supabase.';
        } else if (c.last_sync) {
          pill.disabled = false;
          pill.classList.add('is-live');
          const ago = this.formatTimeAgo(c.last_sync);
          if (textEl) textEl.textContent = `Cloud Sync • ${ago}`;
          pill.title = 'Click to sync Google Classroom and refresh tasks from Supabase.';
        } else {
          pill.disabled = false;
          pill.classList.add('is-disconnected');
          if (textEl) textEl.textContent = 'Refresh Sync';
          pill.title = 'Click to sync Google Classroom and fetch latest tasks.';
        }
      } else if (connecting) {
        pill.classList.add('is-syncing');
        pill.disabled = true;
        if (textEl) textEl.textContent = 'Waiting for Login...';
        pill.title = 'Complete Google Classroom sign-in in the browser window.';
      } else if (syncing) {
        pill.classList.add('is-syncing');
        pill.disabled = true;
        if (textEl) textEl.textContent = 'Syncing Classroom...';
        pill.title = 'Fetching latest Google Classroom assignments...';
      } else if (!connected || needsLogin) {
        pill.classList.add(needsLogin ? 'is-needs-login' : 'is-disconnected');
        if (lastError) pill.classList.add('has-error');
        pill.disabled = false;
        if (textEl) textEl.textContent = needsLogin ? 'Reconnect' : 'Connect Classroom';
        if (lastError) {
          pill.title = lastError;
        } else {
          pill.title = !pwReady && installHint
            ? `Setup required: ${installHint}`
            : 'Click to connect Google Classroom (1-time browser login)';
        }
      } else {
        pill.classList.add('is-live');
        if (lastError) pill.classList.add('has-error');
        pill.disabled = false;
        const ago = this.formatTimeAgo(c.last_sync);
        if (textEl) textEl.textContent = `Classroom Live • ${ago}`;
        if (lastError) {
          pill.title = lastError;
        } else {
          pill.title = !pwReady && installHint
            ? `Setup required: ${installHint}`
            : 'Click to sync Google Classroom now';
        }
      }
    }

    const banner = document.getElementById('classroom-reconnect-banner');
    const bannerTitle = document.getElementById('classroom-reconnect-title');
    const bannerSub = document.getElementById('classroom-reconnect-sub');
    const bannerActionLabel = document.getElementById('btn-classroom-banner-action-label');
    if (banner) {
      if (!isCloud && (needsLogin || Boolean(lastError)) && !this.state.classroomBannerDismissed) {
        banner.classList.remove('hidden');
        if (bannerTitle) {
          if (needsLogin) {
            bannerTitle.textContent = 'Google Classroom session expired';
          } else {
            bannerTitle.textContent = connected
              ? 'Google Classroom sync error'
              : 'Google Classroom connection issue';
          }
        }
        if (bannerSub) {
          bannerSub.textContent = lastError
            || 'Your persistent Classroom login expired. Reconnect in one click to resume automatic assignment sync.';
        }
        if (bannerActionLabel) {
          bannerActionLabel.textContent = (!connected || needsLogin)
            ? 'Reconnect Google Classroom'
            : 'Retry Sync';
        }
      } else {
        banner.classList.add('hidden');
      }
    }

    // Settings card status summary & hint
    const hintBox = document.getElementById('classroom-playwright-hint');
    const hintCode = document.getElementById('classroom-playwright-hint-code');
    if (hintBox) {
      if (!isCloud && !pwReady && installHint) {
        hintBox.classList.remove('hidden');
        if (hintCode) hintCode.textContent = installHint;
      } else {
        hintBox.classList.add('hidden');
      }
    }

    const settingsStatus = document.getElementById('classroom-settings-status');
    const settingsMeta = document.getElementById('classroom-settings-meta');
    const primaryBtn = document.getElementById('btn-classroom-connect-sync');
    const disconnectBtn = document.getElementById('btn-classroom-disconnect');

    if (isCloud) {
      if (settingsStatus) {
        settingsStatus.textContent = !signedIn
          ? 'Sign In Required'
          : (c.last_sync ? 'Cloud Sync Active' : 'Cloud Ready');
      }
      if (settingsMeta) {
        settingsMeta.textContent = !signedIn
          ? 'Sign in with your Supabase account to view synced tasks.'
          : (c.last_sync ? `Last cloud sync ${this.formatTimeAgo(c.last_sync)}` : 'No sync log recorded yet. Click Refresh Sync.');
      }
      if (primaryBtn) {
        primaryBtn.disabled = syncing;
        primaryBtn.textContent = syncing ? 'Syncing...' : (signedIn ? 'Refresh Sync' : 'Sign In to Cloud');
      }
      if (disconnectBtn) {
        disconnectBtn.classList.add('hidden');
      }
      return;
    }

    if (settingsStatus) {
      if (connecting) settingsStatus.textContent = 'Waiting for 1-Time Login...';
      else if (syncing) settingsStatus.textContent = 'Syncing Classroom...';
      else if (needsLogin) settingsStatus.textContent = 'Session Expired (Reconnect Required)';
      else if (connected) settingsStatus.textContent = 'Connected & Live';
      else settingsStatus.textContent = 'Not Connected';
    }

    if (settingsMeta) {
      if (lastError) {
        settingsMeta.textContent = lastError;
      } else if (c.last_sync) {
        settingsMeta.textContent = `Last synced ${this.formatTimeAgo(c.last_sync)}`;
      } else if (connected) {
        settingsMeta.textContent = 'Ready for automatic background sync.';
      } else {
        settingsMeta.textContent = 'Connect once to enable background syncing.';
      }
    }

    if (primaryBtn) {
      primaryBtn.disabled = connecting || syncing;
      primaryBtn.textContent = (!connected || needsLogin) ? 'Connect Google Classroom' : 'Sync Now';
    }

    if (disconnectBtn) {
      disconnectBtn.classList.toggle('hidden', !connected);
      disconnectBtn.disabled = connecting;
    }
  }

  dismissReconnectBanner() {
    this.state.classroomBannerDismissed = true;
    const banner = document.getElementById('classroom-reconnect-banner');
    if (banner) banner.classList.add('hidden');
  }

  async handleClassroomBannerAction() {
    if (this.client && this.client.isCloudMode()) {
      await this.handleClassroomPillClick();
      return;
    }
    const c = this.state.classroom || {};
    if (c.connecting || c.syncing) return;
    if (!c.connected || c.needs_login) {
      await this.connectClassroom();
    } else {
      await this.triggerClassroomSync();
    }
  }

  async handleClassroomPillClick() {
    if (this.client && this.client.isCloudMode()) {
      if (!this.client.user) {
        this.openCloudAuthModal();
        return;
      }
      const c = this.state.classroom || {};
      if (c.syncing) return;
      this.state.classroom = { ...c, syncing: true };
      this.renderClassroomStatus();
      try {
        const res = await this.client.syncCloudClassroom();
        await this.fetchData();
        if (res && res.ok) {
          const s = res.summary || {};
          this.showToast(`Synced Classroom: +${s.added || 0} new (${s.fetched || 0} pending)`);
        } else if (res && res.fallback) {
          this.showToast(res.error || 'Refreshed Supabase cache (re-deploy Apps Script Web App once for live Classroom sync).');
        } else {
          this.showToast('Synced latest tasks from cloud');
        }
      } catch (err) {
        await this.fetchData().catch(() => {});
        this.showToast(err.message || 'Failed to sync Classroom.', 'error');
      } finally {
        if (this.state.classroom) this.state.classroom.syncing = false;
        this.renderClassroomStatus();
      }
      return;
    }
    const c = this.state.classroom || {};
    if (c.connecting || c.syncing) return;
    if (!c.connected || c.needs_login) {
      await this.connectClassroom();
    } else {
      await this.triggerClassroomSync();
    }
  }

  async handleClassroomSettingsPrimaryAction() {
    await this.handleClassroomPillClick();
  }

  async connectClassroom() {
    if (this.client && this.client.isCloudMode()) {
      await this.handleClassroomPillClick();
      return;
    }
    const prevState = this.state.classroom || {};
    if (prevState.playwright_ready !== false) {
      this.showToast('Opening Google Classroom sign-in window...');
      this.state.classroom = { ...prevState, connecting: true, last_error: '' };
      this.renderClassroomStatus();
    }

    try {
      const res = await fetch('/api/classroom/connect', { method: 'POST' });
      let data = {};
      try {
        data = await res.json();
      } catch (_) {
        data = {};
      }

      const status = data.status || {};
      if (status && Object.keys(status).length > 0) {
        this.state.classroom = status;
      } else if (!res.ok || data.success === false) {
        this.state.classroom = {
          ...prevState,
          connecting: false,
          last_error: data.error || prevState.last_error || 'Failed to launch Classroom login.'
        };
      }

      const errMsg = data.error || (this.state.classroom && this.state.classroom.last_error) || '';
      if (!res.ok || data.success === false) {
        this.state.classroomBannerDismissed = false;
        this.renderClassroomStatus();
        this.showToast(errMsg || 'Failed to launch Classroom login.', 'error');
        return;
      }

      this.renderClassroomStatus();
      if (errMsg) {
        this.state.classroomBannerDismissed = false;
        this.renderClassroomStatus();
        this.showToast(errMsg, 'error');
        return;
      }
      if (data.started === false && data.message) {
        this.showToast(data.message);
      }
      this.scheduleFastClassroomPoll();
    } catch (err) {
      const errMsg = err.message || 'Failed to launch Classroom login';
      this.state.classroom = { ...prevState, connecting: false, last_error: errMsg };
      this.state.classroomBannerDismissed = false;
      this.renderClassroomStatus();
      this.showToast(errMsg, 'error');
    }
  }

  async triggerClassroomSync() {
    if (this.client && this.client.isCloudMode()) {
      await this.handleClassroomPillClick();
      return;
    }
    try {
      this.state.classroom = { ...(this.state.classroom || {}), syncing: true };
      this.renderClassroomStatus();

      const res = await fetch('/api/classroom/sync', { method: 'POST' });
      const data = await res.json();
      if (data.status) {
        this.state.classroom = data.status;
        this.renderClassroomStatus();
      }
      this.showToast(data.message || 'Classroom sync started...');
      this.scheduleFastClassroomPoll();
    } catch (err) {
      this.showToast(err.message || 'Failed to trigger Classroom sync', 'error');
      await this.pollClassroomStatus(false);
    }
  }

  async disconnectClassroom() {
    if (this.client && this.client.isCloudMode()) {
      return;
    }
    if (!confirm('Disconnect Google Classroom? Saved session cookies will be cleared, while existing tasks remain in your list.')) return;
    try {
      const res = await fetch('/api/classroom/disconnect', { method: 'POST' });
      const data = await res.json();
      if (!res.ok || data.success === false) {
        throw new Error(data.error || 'Could not disconnect Google Classroom.');
      }
      this.state.classroom = data.status || { connected: false, needs_login: false };
      this.state.classroomBannerDismissed = false;
      this.renderClassroomStatus();
      this.showToast(data.message || 'Google Classroom disconnected.');
      await this.fetchData();
    } catch (err) {
      this.showToast(err.message, 'error');
    }
  }

  // =========================================================================
  // LIVE FOCUS TIMER (POMODORO) LINKED TO TASKS
  // =========================================================================
  openFocusTimer(taskId) {
    const task = (this.state.tasks || []).find(t => t.task_id === taskId);
    if (!task) {
      this.showToast('Task not found for focus timer.', 'error');
      return;
    }

    if (this.state.focusTimer.intervalId) {
      clearInterval(this.state.focusTimer.intervalId);
    }

    const mins = this.state.focusTimer.presetMinutes || 25;
    this.state.focusTimer = {
      visible: true,
      taskId: task.task_id,
      taskTitle: task.title || 'Focus Session',
      subjectName: task.subject_name || 'Study Task',
      remainingHours: parseFloat(task.remaining_hours || 0),
      presetMinutes: mins,
      totalSeconds: mins * 60,
      remainingSeconds: mins * 60,
      isRunning: false,
      targetEndMs: null,
      intervalId: null,
      isLoggingSession: false
    };

    const hintEl = document.getElementById('focus-timer-hint');
    if (hintEl) hintEl.classList.add('hidden');

    const widget = document.getElementById('focus-timer-widget');
    if (widget) widget.classList.remove('hidden');

    this.renderFocusTimer();
  }

  setFocusPreset(minutes) {
    const clamped = Math.max(1, Math.min(180, parseInt(minutes, 10) || 25));
    const ft = this.state.focusTimer;
    if (ft.intervalId) {
      clearInterval(ft.intervalId);
      ft.intervalId = null;
    }
    ft.isRunning = false;
    ft.targetEndMs = null;
    ft.presetMinutes = clamped;
    ft.totalSeconds = clamped * 60;
    ft.remainingSeconds = clamped * 60;

    const hintEl = document.getElementById('focus-timer-hint');
    if (hintEl) hintEl.classList.add('hidden');

    this.renderFocusTimer();
  }

  onFocusCustomChange(rawVal) {
    const mins = Math.max(1, Math.min(180, parseInt(rawVal, 10) || 25));
    this.setFocusPreset(mins);
  }

  toggleFocusTimer() {
    const ft = this.state.focusTimer;
    if (!ft.taskId) return;

    if (ft.isRunning) {
      if (ft.targetEndMs) {
        ft.remainingSeconds = Math.max(0, Math.ceil((ft.targetEndMs - Date.now()) / 1000));
      }
      if (ft.intervalId) {
        clearInterval(ft.intervalId);
        ft.intervalId = null;
      }
      ft.isRunning = false;
      ft.targetEndMs = null;
    } else {
      if (ft.remainingSeconds <= 0) {
        ft.remainingSeconds = ft.totalSeconds;
      }
      ft.isRunning = true;
      ft.targetEndMs = Date.now() + ft.remainingSeconds * 1000;
      const hintEl = document.getElementById('focus-timer-hint');
      if (hintEl) hintEl.classList.add('hidden');
      ft.intervalId = setInterval(() => this.tickFocusTimer(), 250);
    }

    this.renderFocusTimer();
  }

  tickFocusTimer() {
    const ft = this.state.focusTimer;
    if (!ft.isRunning || !ft.targetEndMs) return;

    const rem = Math.max(0, Math.ceil((ft.targetEndMs - Date.now()) / 1000));
    ft.remainingSeconds = rem;
    this.updateFocusCountdownDisplay();

    if (rem <= 0) {
      if (ft.intervalId) {
        clearInterval(ft.intervalId);
        ft.intervalId = null;
      }
      ft.isRunning = false;
      ft.targetEndMs = null;
      this.renderFocusTimer();
      this.logAndStopFocusTimer(true);
    }
  }

  resetFocusTimer() {
    const ft = this.state.focusTimer;
    if (ft.intervalId) {
      clearInterval(ft.intervalId);
      ft.intervalId = null;
    }
    ft.isRunning = false;
    ft.targetEndMs = null;
    ft.remainingSeconds = ft.totalSeconds;
    const hintEl = document.getElementById('focus-timer-hint');
    if (hintEl) hintEl.classList.add('hidden');
    this.renderFocusTimer();
  }

  closeFocusTimer() {
    const ft = this.state.focusTimer;
    if (ft.intervalId) {
      clearInterval(ft.intervalId);
      ft.intervalId = null;
    }
    ft.isRunning = false;
    ft.targetEndMs = null;
    ft.visible = false;
    const widget = document.getElementById('focus-timer-widget');
    if (widget) widget.classList.add('hidden');
  }

  async logAndStopFocusTimer(autoCompleted = false, forceMinimumOneMinute = false) {
    const ft = this.state.focusTimer;
    if (!ft.taskId || ft.isLoggingSession) return;

    if (ft.isRunning && ft.targetEndMs) {
      ft.remainingSeconds = Math.max(0, Math.ceil((ft.targetEndMs - Date.now()) / 1000));
    }

    const elapsedSeconds = Math.max(0, ft.totalSeconds - ft.remainingSeconds);

    if (!autoCompleted && !forceMinimumOneMinute && elapsedSeconds < 60) {
      const hintEl = document.getElementById('focus-timer-hint');
      if (hintEl) {
        hintEl.innerHTML = `<span>Focus at least 1 minute before logging.</span><button type="button" class="focus-quick-log-btn" data-action="log-focus-1m">Log 1m</button>`;
        hintEl.classList.remove('hidden');
      }
      this.showToast('Focus at least 1 minute before logging.', 'error');
      return;
    }

    if (ft.intervalId) {
      clearInterval(ft.intervalId);
      ft.intervalId = null;
    }
    ft.isRunning = false;
    ft.targetEndMs = null;

    const minutesToLog = autoCompleted
      ? Math.max(1, Math.round(ft.totalSeconds / 60))
      : Math.max(1, Math.round(elapsedSeconds / 60));

    ft.isLoggingSession = true;
    const logBtn = document.getElementById('focus-log-stop-btn');
    if (logBtn) logBtn.disabled = true;

    try {
      const data = await this.client.logFocusSession(ft.taskId, minutesToLog);

      const updatedTask = data.task || {};
      const remHrsText = typeof updatedTask.remaining_hours === 'number'
        ? `${updatedTask.remaining_hours.toFixed(1)}h left`
        : '';
      const prepText = typeof updatedTask.preparation_level === 'number'
        ? `${Math.round(updatedTask.preparation_level)}% prep`
        : '';
      const detail = [remHrsText, prepText].filter(Boolean).join(', ');

      this.showToast(`Logged ${minutesToLog}m focus session${detail ? ` (${detail})` : ''}!`);
      this.closeFocusTimer();
      await this.fetchData();
    } catch (err) {
      this.showToast(err.message, 'error');
    } finally {
      ft.isLoggingSession = false;
      if (logBtn) logBtn.disabled = false;
    }
  }

  updateFocusCountdownDisplay() {
    const ft = this.state.focusTimer;
    const mins = Math.floor(ft.remainingSeconds / 60);
    const secs = ft.remainingSeconds % 60;
    const displayEl = document.getElementById('focus-countdown-display');
    if (displayEl) {
      displayEl.textContent = `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
    }
  }

  renderFocusTimer() {
    const ft = this.state.focusTimer;
    const subjEl = document.getElementById('focus-task-subject');
    const titleEl = document.getElementById('focus-task-title');
    const remEl = document.getElementById('focus-task-remaining');
    const dotEl = document.getElementById('focus-live-dot');
    const toggleLabel = document.getElementById('focus-start-pause-label');
    const customInput = document.getElementById('focus-custom-minutes');
    const p25 = document.getElementById('focus-preset-25');
    const p50 = document.getElementById('focus-preset-50');

    if (subjEl) subjEl.textContent = ft.subjectName || 'Focus Session';
    if (titleEl) titleEl.textContent = ft.taskTitle || 'Select a task';
    if (remEl) remEl.textContent = `${Number(ft.remainingHours || 0).toFixed(1)}h left`;
    if (dotEl) dotEl.classList.toggle('is-running', ft.isRunning);
    if (toggleLabel) toggleLabel.textContent = ft.isRunning ? 'Pause' : 'Start';
    if (customInput) customInput.value = ft.presetMinutes;
    if (p25) p25.classList.toggle('active', ft.presetMinutes === 25);
    if (p50) p50.classList.toggle('active', ft.presetMinutes === 50);

    this.updateFocusCountdownDisplay();
  }

  // =========================================================================
  // STUDY PLAN .ICS EXPORT & WHAT-IF CAPACITY SIMULATOR
  // =========================================================================
  exportScheduleIcs() {
    this.client.exportScheduleIcs(this.state.study_plan);
    this.showToast('Downloading studysprint-plan.ics...');
  }

  syncWhatIfControlsFromSettings() {
    const s = this.state.settings || {};
    const savedCap = Math.max(1.0, Math.min(12.0, parseFloat(s.daily_study_hours || 4.0)));
    const slider = document.getElementById('whatif-daily-hours');
    const label = document.getElementById('whatif-hours-label');
    const badge = document.getElementById('whatif-infeasible-status');

    if (slider) slider.value = savedCap;
    if (label) label.textContent = `${savedCap.toFixed(1)}h / day`;

    const savedInf = (this.state.study_plan && Array.isArray(this.state.study_plan.infeasible_tasks))
      ? this.state.study_plan.infeasible_tasks.length
      : 0;
    if (badge) {
      badge.textContent = `${savedInf} infeasible ${savedInf === 1 ? 'task' : 'tasks'} at ${savedCap.toFixed(1)}h/day`;
      badge.classList.toggle('has-infeasible', savedInf > 0);
    }
  }

  onWhatIfSliderInput(rawVal) {
    const hours = Math.max(1.0, Math.min(12.0, parseFloat(rawVal) || 4.0));
    this.state.whatIfHours = hours;

    const label = document.getElementById('whatif-hours-label');
    if (label) label.textContent = `${hours.toFixed(1)}h / day (Preview)`;

    if (this.state.whatIfDebounceTimer) {
      clearTimeout(this.state.whatIfDebounceTimer);
    }
    this.state.whatIfDebounceTimer = setTimeout(() => {
      this.fetchWhatIfPreview(hours, false);
    }, 150);
  }

  async fetchWhatIfPreview(hours, silent = false) {
    const horizon = parseInt((this.state.settings && this.state.settings.planning_horizon_days) || 7, 10);
    try {
      const data = await this.client.previewSchedule(hours, horizon);
      if (this.state.whatIfHours === null) return;

      this.state.whatIfPlan = data.study_plan || {};

      const previewInf = Array.isArray(this.state.whatIfPlan.infeasible_tasks)
        ? this.state.whatIfPlan.infeasible_tasks.length
        : 0;
      const savedInf = (this.state.study_plan && Array.isArray(this.state.study_plan.infeasible_tasks))
        ? this.state.study_plan.infeasible_tasks.length
        : 0;
      const savedCap = parseFloat((this.state.settings && this.state.settings.daily_study_hours) || 4.0);

      const badge = document.getElementById('whatif-infeasible-status');
      if (badge) {
        let text = `${previewInf} infeasible ${previewInf === 1 ? 'task' : 'tasks'} at ${hours.toFixed(1)}h/day`;
        if (previewInf !== savedInf) {
          text += ` (vs ${savedInf} at ${savedCap.toFixed(1)}h)`;
        }
        badge.textContent = text;
        badge.classList.toggle('has-infeasible', previewInf > 0);
      }

      this.renderStudyPlan();
    } catch (err) {
      if (!silent) this.showToast(err.message, 'error');
    }
  }

  async applyWhatIfCapacity() {
    const slider = document.getElementById('whatif-daily-hours');
    const hours = this.state.whatIfHours !== null
      ? this.state.whatIfHours
      : parseFloat(slider ? slider.value : 4.0);

    try {
      const data = await this.client.saveSettings({ daily_study_hours: hours });
      if (!data.success) throw new Error(data.error || 'Failed to apply capacity.');

      this.state.whatIfHours = null;
      this.state.whatIfPlan = null;
      this.state.settingsDirty = false;
      this.showToast(`Daily study capacity applied: ${hours.toFixed(1)}h/day`);
      await this.fetchData();
    } catch (err) {
      this.showToast(err.message, 'error');
    }
  }

  resetWhatIfPreview() {
    if (this.state.whatIfDebounceTimer) {
      clearTimeout(this.state.whatIfDebounceTimer);
      this.state.whatIfDebounceTimer = null;
    }
    this.state.whatIfHours = null;
    this.state.whatIfPlan = null;
    this.renderStudyPlan();
  }

  async seedSampleData() {
    if (this.client && this.client.isCloudMode()) {
      this.showToast('Demo seeding is disabled in Cloud Mode.', 'error');
      return;
    }
    if (!confirm('Populate 5 course subjects and 16 diverse academic tasks?')) return;
    try {
      const data = await this.client.seedSampleData();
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
      const data = await this.client.resetWorkspace();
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
      const data = await this.client.getChatHistory();
      if (data && data.success) {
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
          <button type="button" class="welcome-chip-btn" data-action="send-preset-prompt" data-prompt="What should I study today?">
            <span>📅</span>
            <span>What should I study today?</span>
          </button>
          <button type="button" class="welcome-chip-btn" data-action="send-preset-prompt" data-prompt="Which deadlines are coming up?">
            <span>⏳</span>
            <span>Which deadlines are coming up?</span>
          </button>
          <button type="button" class="welcome-chip-btn" data-action="send-preset-prompt" data-prompt="Which subject needs the most attention?">
            <span>🎯</span>
            <span>Which subject needs the most attention?</span>
          </button>
          <button type="button" class="welcome-chip-btn" data-action="send-preset-prompt" data-prompt="Help me plan my next 2 hours.">
            <span>⏱️</span>
            <span>Help me plan my next 2 hours.</span>
          </button>
          <button type="button" class="welcome-chip-btn" data-action="send-preset-prompt" data-prompt="Explain my study progress.">
            <span>📊</span>
            <span>Explain my study progress.</span>
          </button>
          <button type="button" class="welcome-chip-btn" data-action="send-preset-prompt" data-prompt="I feel overwhelmed by my pending tasks. What should I do first?">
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
      const data = await this.client.sendChatMessage(text, this.state.chat_model, this.state.chat_history);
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
      const data = await this.client.clearChatHistory();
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

if ('serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch(() => {});
  });
}
