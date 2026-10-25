# StudySprint — Comprehensive Viva Examination Guide (20 Questions & Answers)

This guide is curated specifically for a second-year B.Tech Data Analytics and Visualization (DAV) semester viva. It equips students to confidently explain every component of StudySprint, from statistical transformations to scheduling mechanics.

---

### Q1: What is the primary objective of the StudySprint project?
**Answer:**  
StudySprint is an intelligent student productivity and study planning application designed to eliminate academic decision paralysis. It aggregates assignments, exams, and projects, normalizes heterogeneous task attributes, calculates an explainable Weighted Priority Score, generates capacity-constrained daily study plans via greedy scheduling, and provides descriptive data visualizations to track study velocity.

---

### Q2: What specific problem does StudySprint solve for college students?
**Answer:**  
Students frequently struggle with balancing competing deadlines across 5–7 subjects. They either procrastinate on difficult tasks until deadlines become critical or work on low-importance tasks simply because they are easy. StudySprint objectively balances deadline urgency, task difficulty, individual preparation gaps, and subjective personal importance into a single actionable workflow.

---

### Q3: Why does StudySprint use a rule-based algorithm instead of a trained Machine Learning model?
**Answer:**  
1. **Data Availability (Cold Start):** An individual student starts with zero historical task records. A machine learning model requires thousands of labeled rows to avoid catastrophic overfitting.
2. **Determinism and Transparency:** A student needs to understand *why* a task is scheduled today. Rule-based linear models allow students to inspect exact feature weights, whereas black-box neural networks or ensemble models cannot be easily explained.
3. **No Drift or Inaccuracy:** Academic deadlines are strict deterministic constraints. A rule-based system guarantees that a task due tomorrow is strictly prioritized without hallucinated predictions.

---

### Q4: State the exact Weighted Priority Scoring formula used in StudySprint.
**Answer:**  
$$\text{Priority Score} = 0.30 \times U + 0.20 \times D + 0.20 \times G + 0.30 \times P$$
Where:
- $U$ = Urgency Score ($0$ to $100$)
- $D$ = Normalized Difficulty Score ($20$ to $100$)
- $G$ = Preparation Gap ($0$ to $100$)
- $P$ = Normalized Student Personal Priority ($20$ to $100$)

All features are normalized to a uniform $0 - 100$ scale before applying the linear weights.

---

### Q5: How is the Urgency Score ($U$) mathematically derived?
**Answer:**  
It is derived deterministically from the temporal difference $\Delta d = \text{Deadline Date} - \text{Current Reference Date}$:
- Overdue ($\Delta d < 0$) or Due Today ($\Delta d = 0$): $100.0$
- Due in 1 day: $90.0$
- Due in 2 days: $80.0$
- Due in 3 days: $70.0$
- Due in 4 days: $60.0$
- Due in 5 days: $50.0$
- Due in 6 days: $40.0$
- Due in 7 days: $30.0$
- Due in 8 to 14 days: $20.0$
- More than 14 days: $10.0$
*(If a task is marked completed, $U = 0.0$ so completed tasks never count as overdue).*

---

### Q6: What is Feature Scaling/Normalization and why is it necessary here?
**Answer:**  
Raw features have completely different measurement units:
- Difficulty: $1$ to $5$ scale
- Personal Priority: $1$ to $5$ scale
- Preparation Level: $0\%$ to $100\%$ scale
- Deadline: Discrete calendar dates

Without normalization, a feature measured on a $0-100$ scale would completely dominate features measured on a $1-5$ scale regardless of weights. By scaling every feature into a standardized $[0, 100]$ range, the mathematical weights ($0.30, 0.20, 0.20, 0.30$) maintain their true intended relative influence.

---

### Q7: What is the "Preparation Gap" and why is it an inverted metric?
**Answer:**  
The user reports their current "Preparation Level" (from $0\%$ to $100\%$). A high preparation level means the student already understands the topic and needs less urgent revision. Therefore, we invert it:
$$\text{Preparation Gap} = 100 - \text{Preparation Level}$$
A student with $10\%$ preparation has a $90\%$ gap, which correctly raises the task's priority.

---

### Q8: What role does Pandas play in this architecture?
**Answer:**  
Pandas is used for data manipulation and analysis:
- Reading and writing CSV data (`pd.read_csv`, `to_csv`).
- Cleaning missing values and type casting with `.fillna()` and `.astype()`.
- Slicing and filtering pending versus completed tasks.
- Grouping tasks by subject (`df.groupby('subject_id')`) to aggregate total tasks, completed counts, and total study hours.
- Computing statistical summaries such as completion percentages and average preparation gaps.

---

### Q9: What role does NumPy play in the project?
**Answer:**  
NumPy provides vectorized numerical operations:
- Computing mean preparation gaps across subjects with `np.mean()`.
- Generating discrete bins for histogram distribution analysis with `np.histogram()`.
- Generating coordinate arrays for chart layout spacing (`np.arange()`).

---

### Q10: How do Matplotlib and Seaborn contribute to the DAV aspect of the project?
**Answer:**  
They produce publication-quality, communicative visual artifacts:
1. **Donut chart:** Immediate visual ratio of Completed vs Pending tasks.
2. **Horizontal Stacked Bar Chart:** Subject-wise task distribution.
3. **Bar Charts:** Completion rates and average preparation gaps per subject.
4. **Proximity Histograms:** Categorical distribution of impending deadlines and priority tiers.
5. **Cumulative Area/Line Plot:** Visualizing actual task completion trends over time based on ISO completion timestamps.

---

### Q11: How does the Greedy Study Plan Scheduler work?
**Answer:**  
1. **Filter:** Extracts all pending tasks with remaining hours $> 0$.
2. **Sort:** Orders tasks deterministically by:
   - Descending Priority Score
   - Ascending Deadline
   - Alphabetical Title
3. **Capacity Allocation:** Iterates through day buckets within a user-selected horizon (e.g., 7 days) with a fixed daily capacity (e.g., 4.0 hours).
4. **Multi-day Splitting:** If a 5-hour task encounters a day with only 2 hours left, it allocates 2 hours on that day and carries over the remaining 3 hours to subsequent days before the deadline.
5. **Constraint Enforcement:** Tasks are strictly barred from being scheduled after their deadline, and completed tasks are completely excluded.

---

### Q12: What happens if a task cannot fit before its deadline?
**Answer:**  
The scheduler identifies it as an **Infeasible Task**. The application explicitly displays a warning card showing:
- How many hours were allocated.
- How many hours could not be scheduled before the deadline.
- Actionable recommendations (e.g. increase daily study hours or request an extension).

---

### Q13: How is task completion implemented, and why is it critical to use unique IDs?
**Answer:**  
When the user clicks the completion toggle, the system queries the database by the unique, immutable `task_id` (e.g. `TSK-1003`), never by index or title. It:
1. Sets `status = 'completed'`.
2. Records the exact ISO 8601 timestamp in `completed_at`.
3. Sets `remaining_hours = 0.0`.
4. Saves immediately to `study_tasks.csv`.
5. Removes the task from the pending schedule and updates all analytics instantly.
Using unique IDs prevents race conditions, indexing errors, and accidental multiple-task updates when filters are active.

---

### Q14: How does the "Reopen Task" workflow work?
**Answer:**  
If a student marks a task completed by mistake:
1. They navigate to the "Completed Tasks" view.
2. Clicking "Reopen" resets `status = 'pending'`, clears `completed_at`, restores `remaining_hours` to `estimated_hours`, and recalculates its live priority score.
3. It immediately reappears on the Dashboard and in the Study Plan without duplicating records.

---

### Q15: How does StudySprint ensure data persistence without a SQL database?
**Answer:**  
It uses structured flat CSV files (`study_tasks.csv` and `subjects.csv`) and a JSON file (`settings.json`). Writes are made atomic by first writing to a `.tmp` file and then executing an OS-level atomic replace (`os.replace`), preventing file corruption if the user terminates the app during a write.

---

### Q16: How does the application handle tie-breaking when two tasks have identical priority scores?
**Answer:**  
StudySprint uses a deterministic multi-key sort:
1. Primary: $\text{Priority Score}$ (descending)
2. Secondary: $\text{Deadline Date}$ (ascending — earlier deadline wins)
3. Tertiary: $\text{Task Title}$ (case-insensitive alphabetical order)
This guarantees consistency across reruns.

---

### Q17: Why is it important that completed tasks do not count as overdue?
**Answer:**  
If an assignment had a deadline of yesterday and the student finished it yesterday, its deadline date is in the past. If the system simply checked `deadline < today`, it would falsely report the finished assignment as an overdue pending item, distorting dashboard metrics and student stress levels. StudySprint strictly excludes completed tasks from overdue metrics.

---

### Q18: What is the difference between a planned study session and completed work?
**Answer:**  
A planned session is merely an allocation of future time. StudySprint strictly adheres to the principle that passing time does not equate to completed work. Tasks remain pending until the student explicitly confirms completion via the interface.

---

### Q19: What are the current limitations of the StudySprint architecture?
**Answer:**  
1. **Single-User Local Storage:** Uses local CSV/JSON files, which is ideal for single-student personal privacy and offline use, but not designed for concurrent multi-device synchronization.
2. **Fixed Daily Capacity:** Assumes uniform daily study capacity unless manually updated in settings, whereas students may have fluctuating daily commitments.
3. **Rule-Based Weights:** The weights ($0.30, 0.20, 0.20, 0.30$) are currently fixed based on academic heuristics rather than dynamically learned per student over years of historical data.

---

### Q20: How can this project be extended in the future?
**Answer:**  
1. **Adaptive Weight Learning:** Using reinforcement learning or user feedback to tune individual feature weights based on which tasks the student completes first.
2. **Calendar Integration:** Exporting generated study plans directly into Google Calendar or iCal format via `.ics` feeds.
3. **Pomodoro Timer Integration:** Allowing students to track real study duration alongside estimated duration.
