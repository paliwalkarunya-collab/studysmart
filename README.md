# ⚡ StudySprint — Smart Study Planner

> **College Data Analytics & Visualization (DAV) Project**  
> *A modern, intuitive student productivity application designed to eliminate academic decision paralysis through transparent data analytics and capacity-constrained scheduling.*

---

## 📌 Project Overview
StudySprint is a full-stack student productivity web application built from scratch for a second-year B.Tech Data Analytics and Visualization (DAV) semester project. 

Instead of presenting an academic report, StudySprint feels like a modern SaaS productivity tool (inspired by Linear, Notion, and Todoist) that college students would use daily. It tracks subjects, assignments, exams, and projects, dynamically calculating an **explainable Weighted Priority Score** and generating daily capacity-constrained study schedules.

### Core Workflow
$$\text{Add Subjects} \longrightarrow \text{Add Tasks} \longrightarrow \text{Generate Study Plan} \longrightarrow \text{Complete Tasks (1-Click)} \longrightarrow \text{Track Visual Analytics}$$

---

## 🚀 Key Features

1. **Dashboard:**
   - Real-time KPI metric cards (Pending, Completed, Overdue, Remaining Workload, Weekly Deadlines).
   - "Today's Study Plan" with planned vs. available study hours indicator.
   - Upcoming deadlines proximity badges (Overdue, Today, Tomorrow, This Week, Later).
   - One-click task completion that immediately updates storage and metrics.

2. **Personalized Study Plan (Greedy Capacity Scheduler):**
   - Allocates study sessions based on live priority scores.
   - Strictly respects daily study capacity (e.g. 4.0 hours/day).
   - Automatically splits large tasks across consecutive days.
   - Detects and flags **Infeasible Tasks** that cannot fit before their deadline.
   - Never schedules completed tasks or tasks past their deadline.

3. **My Tasks (Dual-View Workflow):**
   - **Pending Tasks View:** Displays active tasks with priority badges, deadline categories, remaining hours, and a "Why this task?" score breakdown popover.
   - **Completed Tasks View:** Preserves completed task history with completion timestamps and a **🔄 Reopen Task** button.
   - Multi-criteria filtering by subject, task type, and keyword search, plus sorting by priority score, deadline, or duration.

4. **My Subjects:**
   - Add, edit, and delete course subjects.
   - Real-time subject-wise task counts, completion percentages, remaining study hours, and upcoming deadlines.
   - Cascading protection: prevents accidental deletion when tasks exist unless confirmed.

5. **Personal Analytics & Data Visualizations (Matplotlib & Seaborn):**
   - **Task Status Ratio:** Donut chart of completed vs. pending tasks.
   - **Subject Workload:** Stacked horizontal bar chart of tasks per subject.
   - **Completion Velocity:** Subject-wise completion percentages.
   - **Deadline Proximity:** Categorical distribution of impending deadlines.
   - **Priority Tier Distribution:** Histogram of High ($\ge 70$), Medium ($40-69$), and Low ($< 40$) priority tasks.
   - **Preparation Gap Analysis:** Average preparation gaps per subject.
   - **Historical Progress:** Authentic cumulative completion trend curve over time (distinguishes real historical timestamps from fabricated curves).
   - **Automated Insights:** Natural-language data insights highlighting urgent deadlines, heaviest subject workloads, and largest preparation gaps.

6. **DAV Methodology & Viva Preparation:**
   - Dedicated in-app pages explaining data preprocessing, feature normalization, mathematical weights, and 20 comprehensive viva Q&As.

---

## 🧮 Weighted Priority Scoring Algorithm (Option A)

StudySprint uses a deterministic, transparent formula:

$$\text{Priority Score} = 0.30 \times U + 0.20 \times D + 0.20 \times G + 0.30 \times P$$

Every input is scaled to a standard $0 - 100$ range:
- **Urgency ($U$):** 
  - Overdue / Today: $100$
  - Tomorrow: $90$
  - Due in 2 days: $80$
  - Due in 3 days: $70$
  - Due in 4 days: $60$
  - Due in 5 days: $50$
  - Due in 6 days: $40$
  - Due in 7 days: $30$
  - Due in 8–14 days: $20$
  - More than 14 days: $10$
  *(Completed tasks receive $U = 0.0$ and are never flagged as overdue).*
- **Difficulty Score ($D$):** $(\text{Difficulty} / 5) \times 100$
- **Preparation Gap ($G$):** $100 - \text{Preparation Level}\%$
- **Student Priority Score ($P$):** $(\text{Personal Priority} / 5) \times 100$

Tasks are sorted by:
1. Descending Priority Score
2. Earliest Deadline
3. Task Title (case-insensitive alphabetical order)

---

## 📂 Project Architecture

```
studysprint/
├── app.py                      # Main Streamlit web application & navigation
├── utils.py                    # Priority algorithm, urgency mapping, sorting, explanations
├── storage.py                  # Atomic CSV & JSON persistence, CRUD operations, sample data
├── scheduler.py                # Greedy capacity-constrained scheduling engine
├── analytics.py                # Aggregations, metrics, insights, Matplotlib/Seaborn figures
├── requirements.txt            # Project dependencies
├── README.md                   # Project documentation and guide
├── algorithm_explanation.md    # Detailed mathematical breakdown with worked example
├── viva_questions.md           # 20 viva examination questions & answers
├── subjects.csv                # Persistent subject records
├── study_tasks.csv             # Persistent task records with timestamps and scores
├── settings.json               # Persistent user preferences & configuration
└── tests/                      # Automated test suite (Pytest)
    ├── __init__.py
    ├── test_priority.py        # Tests for scoring formula, normalization, and tie-breaking
    ├── test_storage.py         # Tests for CRUD, persistence, and safe deletion
    ├── test_task_completion.py # Tests for completion, timestamping, reopening, and metrics
    ├── test_scheduler.py       # Tests for capacity limits, multi-day splits, and infeasibility
    └── test_analytics.py       # Tests for empty dataset safety, aggregations, and charts
```

---

## 🛠️ Installation & Setup

### Prerequisites
- Python 3.9 or higher

### 1. Clone or Open Workspace
```bash
cd "studysprint"
```

### 2. Create and Activate Virtual Environment
On macOS / Linux:
```bash
python3 -m venv .venv
source .venv/bin/activate
```
On Windows:
```cmd
python -m venv .venv
.venv\Scripts\activate
```

### 3. Install Dependencies
```bash
pip install -r requirements.txt
```

### 4. Run Automated Tests
Verify that all 25 tests pass:
```bash
pytest -v
```

### 5. Launch the Modern High-End Web Application (No Streamlit Needed)
Run the dedicated high-performance Vanguard server:
```bash
python run.py
```
Open your browser at `http://localhost:5000` (automatically opens in your default browser).

*(Alternative Legacy Streamlit UI: `streamlit run app.py` at `http://localhost:8501`)*

---

## 🧪 Automated Testing & Quality Assurance
The test suite in `tests/` covers:
- **Priority Algorithm:** Boundary conditions, exact formula math, urgency step-downs, tie-breaking, and explanation generation.
- **Task Completion Lifecycle:** One-click completion, timestamp recording, remaining work zeroing, completed task exclusion from overdue counts, and lossless task reopening.
- **Scheduler:** Capacity limit enforcement, multi-day task splitting, deadline adherence, and infeasible task detection.
- **Storage:** Atomicity, missing file handling, duplicate subject prevention, and sample data seeding/reset.
- **Analytics:** Clean handling of empty datasets without exceptions, subject grouping, and Matplotlib/Seaborn plot rendering.

---

## ⚠️ Limitations & Future Work
1. **Local CSV Storage:** Optimized for personal privacy and offline use on a single machine; future versions could add cloud synchronization.
2. **Fixed Daily Hours:** Assumes a uniform daily study capacity unless customized in Settings; future enhancements could support a variable calendar timetable.
3. **Calendar Integration:** Future extensions could export generated daily study schedules directly into Google Calendar or Apple iCal (`.ics`).
