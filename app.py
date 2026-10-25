"""StudySprint — Smart Study Planner.

College Data Analytics & Visualization (DAV) Full-Stack Web Application.
Built with Streamlit, Pandas, NumPy, Matplotlib, and Seaborn.
"""

import os
from datetime import date, datetime, timedelta
import pandas as pd
import streamlit as st

from utils import (
    calculate_task_priority,
    get_deadline_category,
    generate_recommendation_reason,
    sort_tasks
)
from storage import (
    load_settings,
    save_settings,
    load_subjects,
    add_subject,
    update_subject,
    delete_subject,
    load_tasks,
    save_tasks,
    add_task,
    complete_task,
    reopen_task,
    delete_task,
    seed_sample_data,
    reset_to_empty,
    SUBJECTS_FILE,
    TASKS_FILE,
    SETTINGS_FILE
)
from scheduler import generate_study_plan
from analytics import (
    calculate_overall_metrics,
    calculate_subject_analytics,
    calculate_deadline_breakdown,
    generate_automated_insights,
    plot_completion_status,
    plot_subject_workload,
    plot_subject_completion_pct,
    plot_deadline_distribution,
    plot_priority_distribution,
    plot_preparation_gaps,
    plot_completion_history
)

# Page configuration
st.set_page_config(
    page_title="StudySprint — Smart Study Planner",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom SaaS Styling (Clean, Crisp, Light-Mode Aesthetic)
st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
    
    html, body, [class*="css"] {
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
        color: #0F172A;
    }
    
    /* Top padding reduction */
    .block-container {
        padding-top: 1.8rem;
        padding-bottom: 3rem;
        max-width: 1200px;
    }
    
    /* Metric Cards */
    .metric-card {
        background-color: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        padding: 16px 20px;
        box-shadow: 0 1px 3px rgba(0,0,0,0.03);
        margin-bottom: 12px;
    }
    .metric-title {
        font-size: 0.82rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        color: #64748B;
        margin-bottom: 6px;
    }
    .metric-value {
        font-size: 1.75rem;
        font-weight: 700;
        color: #0F172A;
        line-height: 1.1;
    }
    .metric-subtitle {
        font-size: 0.8rem;
        color: #94A3B8;
        margin-top: 4px;
    }

    /* Task Card */
    .task-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 8px;
        padding: 14px 18px;
        margin-bottom: 10px;
        transition: border-color 0.15s ease;
    }
    .task-card:hover {
        border-color: #CBD5E1;
    }

    /* Badges */
    .badge {
        display: inline-block;
        padding: 3px 8px;
        border-radius: 5px;
        font-size: 0.75rem;
        font-weight: 600;
        margin-right: 6px;
    }
    .badge-overdue { background-color: #FEE2E2; color: #DC2626; border: 1px solid #FECACA; }
    .badge-today { background-color: #FEF3C7; color: #D97706; border: 1px solid #FDE68A; }
    .badge-tomorrow { background-color: #FFEDD5; color: #EA580C; border: 1px solid #FED7AA; }
    .badge-upcoming { background-color: #EFF6FF; color: #2563EB; border: 1px solid #DBEAFE; }
    .badge-completed { background-color: #DCFCE7; color: #16A34A; border: 1px solid #BBF7D0; }
    .badge-sub { background-color: #F1F5F9; color: #475569; border: 1px solid #E2E8F0; }
    .badge-priority-high { background-color: #FEE2E2; color: #B91C1C; font-weight: 700; }
    .badge-priority-med { background-color: #FEF3C7; color: #B45309; font-weight: 600; }
    .badge-priority-low { background-color: #F1F5F9; color: #64748B; font-weight: 500; }

    /* Clean Buttons */
    .stButton>button {
        border-radius: 6px;
        font-weight: 500;
        font-size: 0.88rem;
        padding: 0.35rem 0.85rem;
        transition: all 0.15s ease;
    }
    
    /* Header typography */
    h1, h2, h3 {
        color: #0F172A;
        font-weight: 700;
    }
</style>
""", unsafe_allow_html=True)


def init_app_state():
    """Initializes session state and loads persistent storage."""
    if "current_date" not in st.session_state:
        st.session_state.current_date = date.today()

    if "settings" not in st.session_state:
        st.session_state.settings = load_settings()

    if "refresh_counter" not in st.session_state:
        st.session_state.refresh_counter = 0


def refresh_data():
    """Triggers clean Streamlit rerun to sync state."""
    st.session_state.refresh_counter += 1
    st.rerun()


init_app_state()
cur_date = st.session_state.current_date
settings = st.session_state.settings

# Load live records from storage
tasks = load_tasks(reference_date=cur_date)
subjects = load_subjects()
metrics = calculate_overall_metrics(tasks, reference_date=cur_date)


# ==============================================================================
# SIDEBAR NAVIGATION
# ==============================================================================

with st.sidebar:
    st.markdown("### ⚡ **StudySprint**")
    st.caption("Smart Study Planner — DAV Project")
    st.markdown("---")

    nav_selection = st.radio(
        "Navigation",
        [
            "📊 Dashboard",
            "📅 My Study Plan",
            "✅ My Tasks",
            "📚 My Subjects",
            "📈 My Analytics",
            "⚙️ Settings",
            "📖 DAV Methodology",
            "🎓 Viva Preparation"
        ],
        index=0
    )

    st.markdown("---")
    st.caption(f"📅 **Date:** {cur_date.strftime('%a, %b %d, %Y')}")
    st.caption(f"🎯 **Target:** {settings.get('daily_study_hours', 4.0)}h daily study")
    
    # Quick sample data seeder if empty
    if len(tasks) == 0 and len(subjects) == 0:
        st.info("Your workspace is empty.")
        if st.button("📥 Load Sample Tasks", use_container_width=True):
            seed_sample_data(force=True, reference_date=cur_date)
            refresh_data()


# ==============================================================================
# ONBOARDING (FIRST TIME LAUNCH)
# ==============================================================================

if not settings.get("onboarding_completed", False) and len(tasks) == 0 and len(subjects) == 0:
    st.markdown("## 👋 Welcome to **StudySprint**")
    st.markdown("### *Plan smarter. Study with purpose.*")
    st.write(
        "StudySprint is a personalized academic study planner built on data analytics principles. "
        "It combines deadlines, difficulty, preparation gaps, and your personal priorities into a balanced, actionable schedule."
    )
    
    st.markdown("---")
    col_ob1, col_ob2, col_ob3 = st.columns(3)
    
    with col_ob1:
        st.markdown("#### 🚀 Explore with Sample Data")
        st.write("Instant demo with 6 realistic subjects, 22 academic tasks, varied deadlines, and interactive charts.")
        if st.button("Load Sample Workspace", type="primary", use_container_width=True):
            seed_sample_data(force=True, reference_date=cur_date)
            settings["onboarding_completed"] = True
            save_settings(settings)
            refresh_data()

    with col_ob2:
        st.markdown("#### ✍️ Quick Setup")
        st.write("Configure your study hours and add your current semester subjects.")
        with st.expander("Configure & Start", expanded=False):
            daily_hrs = st.number_input("Daily Available Study Hours", min_value=1.0, max_value=16.0, value=4.0, step=0.5)
            sem = st.text_input("Semester / Batch", value="Semester 4 - B.Tech CSE")
            sub_names = st.text_area("Enter Subjects (one per line)", value="Data Analytics & Visualization\nMachine Learning\nData Structures")
            if st.button("Complete Setup", use_container_width=True):
                settings["daily_study_hours"] = float(daily_hrs)
                settings["semester"] = sem
                settings["onboarding_completed"] = True
                save_settings(settings)
                for line in sub_names.split("\n"):
                    clean = line.strip()
                    if clean:
                        add_subject(clean)
                refresh_data()

    with col_ob3:
        st.markdown("#### 📄 Blank Workspace")
        st.write("Start from scratch with a completely clean slate.")
        if st.button("Start Blank", use_container_width=True):
            reset_to_empty()
            settings["onboarding_completed"] = True
            save_settings(settings)
            refresh_data()

    st.stop()


# ==============================================================================
# 1. DASHBOARD
# ==============================================================================

if nav_selection == "📊 Dashboard":
    st.markdown(f"## 📊 Study Dashboard")
    st.markdown(f"**Welcome back!** Here is your optimized study roadmap for **{cur_date.strftime('%A, %B %d, %Y')}**.")
    st.write("")

    # High-level metric cards
    m1, m2, m3, m4, m5 = st.columns(5)
    with m1:
        st.markdown(f"""
        <div class="metric-card">
            <div class="metric-title">Pending Tasks</div>
            <div class="metric-value">{metrics['pending_tasks']}</div>
            <div class="metric-subtitle">Across active subjects</div>
        </div>
        """, unsafe_allow_html=True)
    with m2:
        st.markdown(f"""
        <div class="metric-card">
            <div class="metric-title">Completed</div>
            <div class="metric-value" style="color:#10B981;">{metrics['completed_tasks']}</div>
            <div class="metric-subtitle">{metrics['completion_percentage']}% completion rate</div>
        </div>
        """, unsafe_allow_html=True)
    with m3:
        overdue_color = "#DC2626" if metrics['overdue_pending_tasks'] > 0 else "#0F172A"
        st.markdown(f"""
        <div class="metric-card">
            <div class="metric-title">Overdue Tasks</div>
            <div class="metric-value" style="color:{overdue_color};">{metrics['overdue_pending_tasks']}</div>
            <div class="metric-subtitle">Requiring immediate attention</div>
        </div>
        """, unsafe_allow_html=True)
    with m4:
        st.markdown(f"""
        <div class="metric-card">
            <div class="metric-title">Remaining Hours</div>
            <div class="metric-value">{metrics['remaining_study_hours']}h</div>
            <div class="metric-subtitle">Total estimated workload</div>
        </div>
        """, unsafe_allow_html=True)
    with m5:
        st.markdown(f"""
        <div class="metric-card">
            <div class="metric-title">Due This Week</div>
            <div class="metric-value" style="color:#D97706;">{metrics['due_today_tasks'] + metrics['due_this_week_tasks']}</div>
            <div class="metric-subtitle">{metrics['due_today_tasks']} due today</div>
        </div>
        """, unsafe_allow_html=True)

    st.write("")

    # Main section: Today's Plan & Deadlines
    col_today, col_deadlines = st.columns([1.5, 1])

    # Run scheduler for today
    daily_cap = float(settings.get("daily_study_hours", 4.0))
    horizon = int(settings.get("planning_horizon_days", 7))
    pref_days = settings.get("preferred_days", None)
    plan = generate_study_plan(tasks, daily_hours=daily_cap, horizon_days=horizon, reference_date=cur_date, preferred_days=pref_days)
    today_sessions = plan["today_sessions"]
    today_planned_hrs = sum(s["allocated_hours"] for s in today_sessions)

    with col_today:
        st.markdown(f"### 🎯 Today's Study Sessions")
        st.caption(f"**{today_planned_hrs:.1f}** of **{daily_cap:.1f}** available hours planned for today.")
        
        # Progress indicator of daily capacity
        cap_pct = min(1.0, today_planned_hrs / daily_cap) if daily_cap > 0 else 0.0
        st.progress(cap_pct)

        if not today_sessions:
            if metrics["pending_tasks"] == 0:
                st.success("🎉 You're all caught up! No pending study tasks.")
            else:
                st.info("No study sessions scheduled for today. Check your study plan or daily capacity settings.")
        else:
            for s in today_sessions:
                t_id = s["task_id"]
                p_score = s["priority_score"]
                p_badge_class = "badge-priority-high" if p_score >= 70 else "badge-priority-med" if p_score >= 40 else "badge-priority-low"
                
                with st.container():
                    st.markdown(f"""
                    <div class="task-card">
                        <div style="display:flex; justify-content:space-between; align-items:flex-start;">
                            <div>
                                <span class="badge badge-sub">{s['subject_name']}</span>
                                <span class="badge {p_badge_class}">Priority: {p_score:.0f}</span>
                                <span class="badge badge-upcoming">⏱️ {s['allocated_hours']} hrs</span>
                                <div style="font-size:1.02rem; font-weight:600; margin-top:6px; color:#0F172A;">{s['title']}</div>
                                <div style="font-size:0.8rem; color:#64748B; margin-top:3px;">📅 Deadline: {s['deadline']} &nbsp;•&nbsp; 💡 <i>{s['reason']}</i></div>
                            </div>
                        </div>
                    </div>
                    """, unsafe_allow_html=True)

                    btn_c1, btn_c2 = st.columns([1, 4])
                    with btn_c1:
                        if st.button("Mark Completed", key=f"dash_comp_{t_id}", use_container_width=True):
                            ok, msg = complete_task(t_id, reference_date=cur_date)
                            if ok:
                                st.toast(msg, icon="✅")
                                refresh_data()

    with col_deadlines:
        st.markdown("### ⏰ Upcoming Deadlines")
        pending_tasks = [t for t in tasks if str(t.get("status", "")).lower() == "pending"]
        sorted_by_deadline = sorted(
            pending_tasks,
            key=lambda x: str(x.get("deadline", "9999-12-31"))
        )[:6]

        if not sorted_by_deadline:
            st.info("No upcoming deadlines recorded.")
        else:
            for pt in sorted_by_deadline:
                cat = get_deadline_category(pt.get("deadline"), reference_date=cur_date, is_completed=False)
                badge_html = ""
                if cat == "overdue":
                    badge_html = '<span class="badge badge-overdue">Overdue</span>'
                elif cat == "due_today":
                    badge_html = '<span class="badge badge-today">Due Today</span>'
                elif cat == "due_tomorrow":
                    badge_html = '<span class="badge badge-tomorrow">Tomorrow</span>'
                elif cat == "within_7_days":
                    badge_html = '<span class="badge badge-upcoming">This Week</span>'
                else:
                    badge_html = '<span class="badge badge-sub">Later</span>'

                st.markdown(f"""
                <div style="border-bottom:1px solid #F1F5F9; padding:8px 0;">
                    <div style="display:flex; justify-content:space-between; align-items:center;">
                        <span style="font-size:0.88rem; font-weight:600; color:#1E293B;">{pt.get('title')[:32]}...</span>
                        {badge_html}
                    </div>
                    <div style="font-size:0.78rem; color:#64748B; margin-top:2px;">
                        {pt.get('subject_name')} &nbsp;•&nbsp; Due: {pt.get('deadline')}
                    </div>
                </div>
                """, unsafe_allow_html=True)

        st.markdown("<br>", unsafe_allow_html=True)
        st.markdown("#### ⚡ Quick Actions")
        qa1, qa2 = st.columns(2)
        with qa1:
            if st.button("➕ Add Task", use_container_width=True):
                st.session_state.open_add_task = True
                # navigate to My Tasks
                st.query_params["page"] = "tasks"
        with qa2:
            if st.button("📚 Add Subject", use_container_width=True):
                st.query_params["page"] = "subjects"


# ==============================================================================
# 2. MY STUDY PLAN
# ==============================================================================

elif nav_selection == "📅 My Study Plan":
    st.markdown("## 📅 Personalized Study Plan")
    st.write("Dynamic study allocation generated by the **Capacity-Constrained Greedy Scheduler** based on your live priority scores.")

    # Control bar
    c1, c2, c3 = st.columns([1, 1, 2])
    with c1:
        daily_cap = st.number_input("Daily Study Hours", min_value=1.0, max_value=16.0, value=float(settings.get("daily_study_hours", 4.0)), step=0.5)
    with c2:
        horizon = st.selectbox("Planning Horizon", options=[3, 5, 7, 10, 14, 21], index=2)
    with c3:
        st.write("")
        st.write("")
        if st.button("🔄 Refresh Study Plan", type="primary"):
            settings["daily_study_hours"] = float(daily_cap)
            settings["planning_horizon_days"] = int(horizon)
            save_settings(settings)
            refresh_data()

    # Generate plan
    plan = generate_study_plan(
        tasks,
        daily_hours=daily_cap,
        horizon_days=horizon,
        reference_date=cur_date,
        preferred_days=settings.get("preferred_days", None)
    )

    # Infeasible tasks warnings
    if plan["infeasible_tasks"]:
        st.warning(f"⚠️ **{len(plan['infeasible_tasks'])} Task(s) Exceed Available Capacity Before Deadline**")
        for inf in plan["infeasible_tasks"]:
            t_obj = inf["task"]
            st.markdown(f"""
            - **{t_obj.get('title')}** ({t_obj.get('subject_name')}): Needs **{inf['total_needed_hours']}h**, but only **{inf['allocated_hours']}h** could fit before deadline on **{inf['deadline']}**.  
              *Recommendation:* {inf['reason']}
            """)

    # Overdue tasks warning
    if plan["overdue_tasks"]:
        st.error(f"🚨 **{len(plan['overdue_tasks'])} Task(s) Have Passed Their Deadline**")
        for ov in plan["overdue_tasks"]:
            t_obj = ov["task"]
            st.markdown(f"- **{t_obj.get('title')}** was due on **{t_obj.get('deadline')}** ({ov['days_overdue']} days overdue). Prioritize immediate catch-up.")

    st.markdown("---")
    
    # Summary banner
    col_s1, col_s2, col_s3 = st.columns(3)
    with col_s1:
        st.metric("Total Scheduled Work", f"{plan['total_allocated_hours']} hours")
    with col_s2:
        st.metric("Total Capacity Available", f"{plan['total_capacity_hours']} hours")
    with col_s3:
        utilization = (plan['total_allocated_hours'] / plan['total_capacity_hours'] * 100) if plan['total_capacity_hours'] > 0 else 0
        st.metric("Capacity Utilization", f"{utilization:.1f}%")

    st.write("")

    # Schedule grouped by days
    for day in plan["daily_plan"]:
        is_today = (day["day_index"] == 0)
        day_label = f"{'⭐ Today — ' if is_today else ''}{day['display_date']} ({day['allocated_hours']}h / {day['capacity']}h planned)"
        
        with st.expander(day_label, expanded=(is_today or len(day["sessions"]) > 0)):
            if not day["sessions"]:
                st.caption("No sessions scheduled for this day.")
            else:
                for s in day["sessions"]:
                    t_id = s["task_id"]
                    p_score = s["priority_score"]
                    p_badge = "badge-priority-high" if p_score >= 70 else "badge-priority-med" if p_score >= 40 else "badge-priority-low"
                    split_tag = '<span class="badge badge-sub">Multi-Day Split</span>' if s.get("is_split") else ""

                    st.markdown(f"""
                    <div class="task-card">
                        <div style="display:flex; justify-content:space-between; align-items:center;">
                            <div>
                                <span class="badge badge-sub">{s['subject_name']}</span>
                                <span class="badge {p_badge}">Priority: {p_score:.0f}</span>
                                <span class="badge badge-upcoming">⏱️ {s['allocated_hours']} hrs</span>
                                {split_tag}
                                <div style="font-size:0.98rem; font-weight:600; margin-top:4px; color:#0F172A;">{s['title']}</div>
                                <div style="font-size:0.8rem; color:#64748B; margin-top:2px;">
                                    Deadline: {s['deadline']} &nbsp;•&nbsp; Reason: {s['reason']}
                                </div>
                            </div>
                        </div>
                    </div>
                    """, unsafe_allow_html=True)
                    
                    sc1, sc2 = st.columns([1, 4])
                    with sc1:
                        if st.button("Complete", key=f"sched_comp_{day['day_index']}_{t_id}", use_container_width=True):
                            ok, msg = complete_task(t_id, reference_date=cur_date)
                            if ok:
                                st.toast(msg, icon="✅")
                                refresh_data()


# ==============================================================================
# 3. MY TASKS
# ==============================================================================

elif nav_selection == "✅ My Tasks":
    st.markdown("## ✅ My Tasks")
    st.write("Manage your academic assignments, exams, and projects. Use the one-click completion control to update your progress.")

    # Top Add Task Expander
    with st.expander("➕ **Add New Task**", expanded=st.session_state.get("open_add_task", False)):
        if not subjects:
            st.warning("Please add at least one Subject before creating tasks.")
        else:
            with st.form("new_task_form", clear_on_submit=False):
                col_t1, col_t2 = st.columns(2)
                with col_t1:
                    sub_names = [s["name"] for s in subjects]
                    selected_sub_name = st.selectbox("Subject", options=sub_names)
                    task_title = st.text_input("Task Title", placeholder="e.g. Implement Dijkstra Algorithm Lab")
                    task_type = st.selectbox("Task Type", options=["Assignment", "Exam", "Revision", "Project", "Lab Practical", "Reading", "Other"])
                    deadline_val = st.date_input("Deadline Date", value=cur_date + timedelta(days=3))

                with col_t2:
                    p_priority = st.select_slider(
                        "Personal Priority (Student Importance)",
                        options=[1, 2, 3, 4, 5],
                        value=3,
                        format_func=lambda x: {1: "1 — Low", 2: "2 — Somewhat Low", 3: "3 — Medium", 4: "4 — High", 5: "5 — Very High"}[x]
                    )
                    difficulty_val = st.select_slider(
                        "Difficulty Level",
                        options=[1, 2, 3, 4, 5],
                        value=3,
                        format_func=lambda x: {1: "1 — Very Easy", 2: "2 — Easy", 3: "3 — Moderate", 4: "4 — Difficult", 5: "5 — Very Difficult"}[x]
                    )
                    prep_level = st.slider("Current Preparation Level (%)", min_value=0, max_value=100, value=50, step=5)
                    est_hours = st.number_input("Estimated Study Duration (Hours)", min_value=0.5, max_value=100.0, value=2.0, step=0.5)

                task_desc = st.text_area("Optional Notes / Description", placeholder="Specific topics to cover, rubric instructions, or dataset requirements...")
                
                btn_save = st.form_submit_button("Save Task", type="primary", use_container_width=True)

                if btn_save:
                    sub_obj = next(s for s in subjects if s["name"] == selected_sub_name)
                    ok, msg, _ = add_task(
                        subject_id=sub_obj["subject_id"],
                        subject_name=selected_sub_name,
                        title=task_title,
                        task_type=task_type,
                        deadline=deadline_val.isoformat(),
                        personal_priority=p_priority,
                        difficulty=difficulty_val,
                        preparation_level=float(prep_level),
                        estimated_hours=float(est_hours),
                        description=task_desc,
                        reference_date=cur_date
                    )
                    if ok:
                        st.session_state.open_add_task = False
                        st.toast(msg, icon="✅")
                        refresh_data()
                    else:
                        st.error(msg)

    # Search & Filter Bar
    st.write("")
    f_c1, f_c2, f_c3, f_c4 = st.columns([1.5, 1, 1, 1])
    with f_c1:
        search_query = st.text_input("🔍 Search tasks or subjects", placeholder="Filter by keyword...").lower().strip()
    with f_c2:
        sub_filter = st.selectbox("Filter Subject", options=["All Subjects"] + [s["name"] for s in subjects])
    with f_c3:
        type_filter = st.selectbox("Filter Type", options=["All Types", "Assignment", "Exam", "Revision", "Project", "Lab Practical", "Reading", "Other"])
    with f_c4:
        sort_by = st.selectbox("Sort By", options=["Priority Score (High-Low)", "Deadline (Earliest)", "Duration (Short-Long)"])

    # Separate Pending and Completed Views
    pending_list = [t for t in tasks if str(t.get("status", "")).lower() == "pending"]
    completed_list = [t for t in tasks if str(t.get("status", "")).lower() == "completed"]

    tab_pending, tab_completed = st.tabs([f"Pending Tasks ({len(pending_list)})", f"Completed Tasks ({len(completed_list)})"])

    with tab_pending:
        # Apply filters to pending tasks
        filtered_pending = pending_list
        if search_query:
            filtered_pending = [t for t in filtered_pending if search_query in t.get("title", "").lower() or search_query in t.get("subject_name", "").lower()]
        if sub_filter != "All Subjects":
            filtered_pending = [t for t in filtered_pending if t.get("subject_name") == sub_filter]
        if type_filter != "All Types":
            filtered_pending = [t for t in filtered_pending if t.get("task_type") == type_filter]

        # Apply sorting
        if sort_by == "Priority Score (High-Low)":
            filtered_pending = sort_tasks(filtered_pending, reference_date=cur_date)
        elif sort_by == "Deadline (Earliest)":
            filtered_pending = sorted(filtered_pending, key=lambda x: str(x.get("deadline", "9999-12-31")))
        elif sort_by == "Duration (Short-Long)":
            filtered_pending = sorted(filtered_pending, key=lambda x: float(x.get("remaining_hours", 2.0)))

        if not filtered_pending:
            if not pending_list:
                st.markdown("""
                <div style="text-align:center; padding: 40px 20px; background:#F8FAFC; border-radius:10px; border:1px dashed #CBD5E1;">
                    <h3>🎉 You're all caught up!</h3>
                    <p style="color:#64748B;">No pending tasks remain. Take a break or add a new task above.</p>
                </div>
                """, unsafe_allow_html=True)
            else:
                st.info("No pending tasks match the current search filters.")
        else:
            for pt in filtered_pending:
                t_id = pt["task_id"]
                p_score = pt.get("priority_score", 0.0)
                cat = get_deadline_category(pt.get("deadline"), reference_date=cur_date, is_completed=False)
                
                p_badge = "badge-priority-high" if p_score >= 70 else "badge-priority-med" if p_score >= 40 else "badge-priority-low"
                
                deadline_badge = ""
                if cat == "overdue":
                    deadline_badge = '<span class="badge badge-overdue">⚠️ Overdue</span>'
                elif cat == "due_today":
                    deadline_badge = '<span class="badge badge-today">📅 Due Today</span>'
                elif cat == "due_tomorrow":
                    deadline_badge = '<span class="badge badge-tomorrow">Due Tomorrow</span>'
                elif cat == "within_7_days":
                    deadline_badge = '<span class="badge badge-upcoming">This Week</span>'
                else:
                    deadline_badge = '<span class="badge badge-sub">Later</span>'

                with st.container():
                    st.markdown(f"""
                    <div class="task-card">
                        <div style="display:flex; justify-content:space-between; align-items:flex-start;">
                            <div style="flex:1;">
                                <span class="badge badge-sub">{pt.get('subject_name')}</span>
                                <span class="badge badge-sub">{pt.get('task_type')}</span>
                                {deadline_badge}
                                <span class="badge {p_badge}">Priority: {p_score:.1f}</span>
                                <div style="font-size:1.05rem; font-weight:600; margin-top:6px; color:#0F172A;">{pt.get('title')}</div>
                                <div style="font-size:0.83rem; color:#475569; margin-top:4px;">
                                    ⏱️ Remaining: <b>{pt.get('remaining_hours')}h</b> (Est: {pt.get('estimated_hours')}h) &nbsp;•&nbsp; 
                                    Difficulty: <b>{pt.get('difficulty')}/5</b> &nbsp;•&nbsp; 
                                    Prep Level: <b>{pt.get('preparation_level')}%</b> (Gap: {pt.get('preparation_gap')}%)
                                </div>
                                {f'<div style="font-size:0.8rem; color:#64748B; margin-top:4px;">{pt.get("description")}</div>' if pt.get("description") else ''}
                            </div>
                        </div>
                    </div>
                    """, unsafe_allow_html=True)

                    btn_c1, btn_c2, btn_c3 = st.columns([1.2, 1.2, 4])
                    with btn_c1:
                        if st.button("Mark Completed", key=f"list_comp_{t_id}", use_container_width=True):
                            ok, msg = complete_task(t_id, reference_date=cur_date)
                            if ok:
                                st.toast(msg, icon="✅")
                                refresh_data()
                    with btn_c2:
                        with st.popover("Why this task?"):
                            reason = generate_recommendation_reason(pt, reference_date=cur_date)
                            st.write(f"**Explanation:** {reason}")
                            st.markdown("---")
                            st.caption(f"• Urgency Sub-Score: **{pt.get('urgency_score')}/100**")
                            st.caption(f"• Difficulty Sub-Score: **{(pt.get('difficulty',3)/5)*100:.1f}/100**")
                            st.caption(f"• Preparation Gap: **{pt.get('preparation_gap')}/100**")
                            st.caption(f"• Student Priority Sub-Score: **{(pt.get('personal_priority',3)/5)*100:.1f}/100**")
                    with btn_c3:
                        pass

    with tab_completed:
        # Apply filters to completed tasks
        filtered_completed = completed_list
        if search_query:
            filtered_completed = [t for t in filtered_completed if search_query in t.get("title", "").lower() or search_query in t.get("subject_name", "").lower()]
        if sub_filter != "All Subjects":
            filtered_completed = [t for t in filtered_completed if t.get("subject_name") == sub_filter]

        if not filtered_completed:
            st.info("No completed tasks to display yet. Completed tasks will appear here.")
        else:
            for ct in filtered_completed:
                t_id = ct["task_id"]
                comp_at = ct.get("completed_at", "")
                comp_display = comp_at[:10] if comp_at else "Earlier"

                st.markdown(f"""
                <div class="task-card" style="opacity:0.85; background:#FAFAFA;">
                    <div style="display:flex; justify-content:space-between; align-items:flex-start;">
                        <div>
                            <span class="badge badge-completed">✅ Completed</span>
                            <span class="badge badge-sub">{ct.get('subject_name')}</span>
                            <span class="badge badge-sub">{ct.get('task_type')}</span>
                            <div style="font-size:1.02rem; font-weight:600; text-decoration:line-through; margin-top:5px; color:#475569;">{ct.get('title')}</div>
                            <div style="font-size:0.8rem; color:#64748B; margin-top:3px;">
                                Finished on: {comp_display} &nbsp;•&nbsp; Original Deadline: {ct.get('deadline')}
                            </div>
                        </div>
                    </div>
                </div>
                """, unsafe_allow_html=True)

                rc1, rc2 = st.columns([1.2, 5])
                with rc1:
                    if st.button("🔄 Reopen Task", key=f"reopen_{t_id}", use_container_width=True):
                        ok, msg = reopen_task(t_id, reference_date=cur_date)
                        if ok:
                            st.toast(msg, icon="↩️")
                            refresh_data()


# ==============================================================================
# 4. MY SUBJECTS
# ==============================================================================

elif nav_selection == "📚 My Subjects":
    st.markdown("## 📚 My Subjects")
    st.write("Manage your semester courses, monitor completion progress, and inspect workload balance.")

    # Add Subject Form
    with st.expander("➕ **Add New Subject**", expanded=False):
        with st.form("new_subject_form", clear_on_submit=True):
            col_s1, col_s2 = st.columns(2)
            with col_s1:
                sub_name = st.text_input("Subject Name", placeholder="e.g. Distributed Systems")
                sub_desc = st.text_input("Description / Notes", placeholder="e.g. Consensus protocols and CAP theorem")
            with col_s2:
                sub_color = st.color_picker("Subject Color", value="#2563EB")
                sub_icon = st.selectbox("Subject Icon", options=["📚", "💻", "📊", "🤖", "⚡", "☁️", "🛠️", "📐", "🔬"])

            submit_sub = st.form_submit_button("Add Subject", type="primary", use_container_width=True)
            if submit_sub:
                ok, msg, _ = add_subject(sub_name, sub_desc, sub_color, sub_icon)
                if ok:
                    st.toast(msg, icon="✅")
                    refresh_data()
                else:
                    st.error(msg)

    st.write("")

    # Display Subject Cards
    sub_df = calculate_subject_analytics(tasks, subjects, reference_date=cur_date)

    if not subjects:
        st.info("No subjects added yet. Add your first subject using the form above.")
    else:
        for s in subjects:
            s_id = s["subject_id"]
            row = sub_df[sub_df["subject_id"] == s_id].iloc[0] if not sub_df.empty and s_id in sub_df["subject_id"].values else None
            
            tot_tasks = row["total_tasks"] if row is not None else 0
            pend_tasks = row["pending_tasks"] if row is not None else 0
            comp_tasks = row["completed_tasks"] if row is not None else 0
            comp_pct = row["completion_pct"] if row is not None else 0.0
            rem_hrs = row["remaining_hours"] if row is not None else 0.0

            # Find next deadline for this subject
            sub_tasks = [t for t in tasks if t.get("subject_id") == s_id and str(t.get("status")).lower() == "pending"]
            next_deadline = min([t.get("deadline") for t in sub_tasks], default="None") if sub_tasks else "None"

            with st.container():
                st.markdown(f"""
                <div class="task-card" style="border-left: 5px solid {s.get('color', '#2563EB')};">
                    <div style="display:flex; justify-content:space-between; align-items:center;">
                        <div>
                            <span style="font-size:1.3rem; margin-right:6px;">{s.get('icon', '📚')}</span>
                            <span style="font-size:1.15rem; font-weight:700; color:#0F172A;">{s.get('name')}</span>
                            <div style="font-size:0.84rem; color:#64748B; margin-top:3px;">{s.get('description', '')}</div>
                        </div>
                        <div style="text-align:right;">
                            <span style="font-size:1.2rem; font-weight:700; color:#10B981;">{comp_pct:.0f}%</span>
                            <div style="font-size:0.75rem; color:#94A3B8;">completed</div>
                        </div>
                    </div>
                    <div style="display:flex; gap:18px; font-size:0.83rem; color:#475569; margin-top:10px; border-top:1px solid #F1F5F9; padding-top:8px;">
                        <span>📋 Total Tasks: <b>{tot_tasks}</b></span>
                        <span>⏳ Pending: <b>{pend_tasks}</b></span>
                        <span>✅ Completed: <b>{comp_tasks}</b></span>
                        <span>⏱️ Remaining Work: <b>{rem_hrs}h</b></span>
                        <span>📅 Next Deadline: <b>{next_deadline}</b></span>
                    </div>
                </div>
                """, unsafe_allow_html=True)

                del_c1, del_c2 = st.columns([1, 5])
                with del_c1:
                    with st.popover("🗑️ Delete"):
                        st.write(f"Delete subject **{s.get('name')}**?")
                        if pend_tasks > 0:
                            st.warning(f"This will also delete {pend_tasks} associated pending task(s).")
                        if st.button("Confirm Delete", key=f"del_sub_{s_id}", type="primary"):
                            ok, msg = delete_subject(s_id, force=True)
                            if ok:
                                st.toast(msg, icon="🗑️")
                                refresh_data()
                            else:
                                st.error(msg)


# ==============================================================================
# 5. MY ANALYTICS
# ==============================================================================

elif nav_selection == "📈 My Analytics":
    st.markdown("## 📈 Personal Study Analytics")
    st.write("Descriptive analytics and visual insights computed from your active semester study tasks.")

    # High-level numbers
    a1, a2, a3, a4, a5 = st.columns(5)
    a1.metric("Total Tasks", metrics["total_tasks"])
    a2.metric("Completed Tasks", metrics["completed_tasks"])
    a3.metric("Pending Tasks", metrics["pending_tasks"])
    a4.metric("Completion Rate", f"{metrics['completion_percentage']}%")
    a5.metric("Remaining Hours", f"{metrics['remaining_study_hours']}h")

    st.markdown("---")
    
    # Automated Insights Section
    st.markdown("### 💡 Automated Study Insights")
    insights = generate_automated_insights(tasks, subjects, reference_date=cur_date)
    for ins in insights:
        st.markdown(f"- {ins}")

    st.write("")
    st.markdown("### 📊 Visual Analytics Dashboard")

    sub_df = calculate_subject_analytics(tasks, subjects, reference_date=cur_date)
    deadline_dict = calculate_deadline_breakdown(tasks, reference_date=cur_date)

    # Visualization Row 1
    ch_r1_c1, ch_r1_c2 = st.columns(2)
    with ch_r1_c1:
        fig1 = plot_completion_status(metrics)
        st.pyplot(fig1, use_container_width=True)
    with ch_r1_c2:
        fig2 = plot_subject_workload(sub_df)
        st.pyplot(fig2, use_container_width=True)

    # Visualization Row 2
    ch_r2_c1, ch_r2_c2 = st.columns(2)
    with ch_r2_c1:
        fig3 = plot_subject_completion_pct(sub_df)
        st.pyplot(fig3, use_container_width=True)
    with ch_r2_c2:
        fig4 = plot_deadline_distribution(deadline_dict)
        st.pyplot(fig4, use_container_width=True)

    # Visualization Row 3
    ch_r3_c1, ch_r3_c2 = st.columns(2)
    with ch_r3_c1:
        fig5 = plot_priority_distribution(tasks)
        st.pyplot(fig5, use_container_width=True)
    with ch_r3_c2:
        fig6 = plot_preparation_gaps(sub_df)
        st.pyplot(fig6, use_container_width=True)

    # Visualization Row 4: Real Completion Trend History
    st.markdown("### 📈 Cumulative Progress Velocity")
    hist_fig = plot_completion_history(tasks)
    if hist_fig is not None:
        st.pyplot(hist_fig, use_container_width=True)
    else:
        st.info("ℹ️ Cumulative completion trend requires at least two distinct completion dates to generate an authentic velocity curve. Complete tasks across multiple days to view your progression history.")


# ==============================================================================
# 6. SETTINGS
# ==============================================================================

elif nav_selection == "⚙️ Settings":
    st.markdown("## ⚙️ Settings & Configuration")
    st.write("Configure your personal study preferences, capacity targets, and data persistence.")

    with st.form("settings_form"):
        col_st1, col_st2 = st.columns(2)
        with col_st1:
            new_daily_hrs = st.number_input(
                "Daily Available Study Hours",
                min_value=1.0,
                max_value=16.0,
                value=float(settings.get("daily_study_hours", 4.0)),
                step=0.5
            )
            new_horizon = st.selectbox(
                "Default Planning Horizon",
                options=[3, 5, 7, 10, 14, 21],
                index=[3, 5, 7, 10, 14, 21].index(settings.get("planning_horizon_days", 7))
            )
            semester_text = st.text_input("Semester / Batch", value=settings.get("semester", "Semester 4 - B.Tech CSE"))

        with col_st2:
            days_options = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
            current_pref = settings.get("preferred_days", days_options)
            pref_days_selected = st.multiselect("Preferred Study Days", options=days_options, default=current_pref)
            exam_text = st.text_input("Exam Period", value=settings.get("exam_period", "End-Term Exams 2026"))

        save_btn = st.form_submit_button("Save Preferences", type="primary")
        if save_btn:
            settings["daily_study_hours"] = float(new_daily_hrs)
            settings["planning_horizon_days"] = int(new_horizon)
            settings["preferred_days"] = pref_days_selected
            settings["semester"] = semester_text
            settings["exam_period"] = exam_text
            save_settings(settings)
            st.toast("Settings saved successfully!", icon="✅")
            refresh_data()

    st.markdown("---")
    st.markdown("### 💾 Data Management & Export")
    
    col_d1, col_d2 = st.columns(2)
    with col_d1:
        # CSV Exports
        if os.path.exists(TASKS_FILE):
            with open(TASKS_FILE, "r") as f:
                st.download_button(
                    "📥 Export Study Tasks (CSV)",
                    data=f.read(),
                    file_name="studysprint_tasks.csv",
                    mime="text/csv",
                    use_container_width=True
                )
        if os.path.exists(SUBJECTS_FILE):
            with open(SUBJECTS_FILE, "r") as f:
                st.download_button(
                    "📥 Export Subjects (CSV)",
                    data=f.read(),
                    file_name="studysprint_subjects.csv",
                    mime="text/csv",
                    use_container_width=True
                )

    with col_d2:
        with st.popover("⚠️ Reset to Sample Data"):
            st.write("This will replace current tasks and subjects with the 22 sample college tasks.")
            confirm_seed = st.checkbox("I understand and wish to proceed")
            if st.button("Reset Now", disabled=not confirm_seed, type="primary"):
                seed_sample_data(force=True, reference_date=cur_date)
                st.toast("Reset to sample data completed.", icon="📥")
                refresh_data()

        with st.popover("🗑️ Clear All Workspace Data"):
            st.write("This will clear all tasks and subjects, giving you a clean blank workspace.")
            confirm_clear = st.checkbox("Confirm permanent deletion of all data")
            if st.button("Clear All Data", disabled=not confirm_clear, type="primary"):
                reset_to_empty()
                st.toast("Workspace reset to empty.", icon="🗑️")
                refresh_data()


# ==============================================================================
# 7. DAV METHODOLOGY
# ==============================================================================

elif nav_selection == "📖 DAV Methodology":
    st.markdown("## 📖 Data Analytics & Visualization Methodology")
    st.write("Academic documentation of the analytical pipeline, feature engineering, and visualization techniques implemented in StudySprint.")

    st.markdown("""
    ### 1. Data Collection & Preprocessing
    StudySprint collects heterogeneous task attributes directly from the user through structured forms.
    - Missing categorical attributes are imputed with safe domain defaults via `.fillna()`.
    - Temporal features (deadlines, completion timestamps) are normalized into ISO 8601 format and processed using Python's `datetime` module.

    ### 2. Feature Engineering & Normalization
    Raw inputs are standardized onto a continuous $[0, 100]$ interval:
    - **Urgency ($U$):** Mapped piecewise using days remaining $\Delta d = \text{Deadline} - \text{Reference Date}$.
    - **Difficulty ($D$):** Normalized from a $1-5$ ordinal scale: $D = (\text{Difficulty} / 5) \times 100$.
    - **Preparation Gap ($G$):** Inverted from the student's self-assessed preparation level: $G = 100 - \text{Preparation Level}$.
    - **Student Priority ($P$):** Normalized from personal importance: $P = (\text{Priority} / 5) \times 100$.

    ### 3. Transparent Weighted Linear Scoring (Option A)
    Unlike opaque deep-learning models, StudySprint uses an explainable deterministic formula:
    $$\\text{Priority Score} = 0.30 \\times U + 0.20 \\times D + 0.20 \\times G + 0.30 \\times P$$
    This guarantees explainability during college viva examinations and ensures that academic urgency and user intent are mathematically preserved.

    ### 4. Greedy Capacity-Constrained Scheduling
    The scheduler uses an algorithmic greedy approach:
    1. Pending tasks are sorted by $\\text{Priority Score} \\downarrow$, $\\text{Deadline} \\uparrow$, and $\\text{Title} \\uparrow$.
    2. Daily capacities are initialized based on the user's available study hours.
    3. Tasks are allocated greedily to valid days on or before their deadline. Long tasks are automatically split across days when necessary.
    4. Tasks exceeding capacity are identified as **Infeasible**, giving students actionable warnings before deadlines arrive.

    ### 5. Role of Core Python Libraries
    - **Pandas:** Tabular structuring, grouped aggregations (`groupby('subject_id')`), filtering, and CSV persistence.
    - **NumPy:** Vectorized calculations, mean preparation gaps, and histogram binning.
    - **Matplotlib & Seaborn:** Generating clean, high-DPI visual figures (donuts, stacked bars, distributions, and velocity curves).
    """)


# ==============================================================================
# 8. VIVA PREPARATION
# ==============================================================================

elif nav_selection == "🎓 Viva Preparation":
    st.markdown("## 🎓 Viva Voce Preparation Guide")
    st.write("20 curated viva examination questions and answers tailored for a second-year B.Tech DAV practical evaluation.")

    viva_file = os.path.join(os.path.dirname(__file__), "viva_questions.md")
    if os.path.exists(viva_file):
        with open(viva_file, "r") as f:
            content = f.read()
            st.markdown(content)
    else:
        st.info("Viva questions guide available in viva_questions.md.")
