# StudySprint — Option A Weighted Priority Scoring Algorithm

## 1. Algorithm Overview
StudySprint uses a deterministic, rule-based **Weighted Priority Scoring Algorithm (Option A)** to rank academic study tasks dynamically.

Unlike black-box Machine Learning models that require thousands of labeled historical training records and can produce unpredictable outputs, this analytical rule-based model:
- Is 100% transparent, explainable, and verifiable.
- Calculates deterministic numerical scores from domain-specific features.
- Adapts dynamically as deadlines draw closer.
- Directly balances academic urgency, task complexity, student preparation deficit, and subjective self-prioritization.

---

## 2. Mathematical Formulation

$$\text{Priority Score} = 0.30 \times U + 0.20 \times D + 0.20 \times G + 0.30 \times P$$

Where:
- **$U$ (Urgency Score)** $\in [0, 100]$: Quantitative measure of time remaining until deadline.
- **$D$ (Difficulty Score)** $\in [20, 100]$: Normalized difficulty rating.
- **$G$ (Preparation Gap)** $\in [0, 100]$: Remaining academic preparation needed.
- **$P$ (Student Priority Score)** $\in [20, 100]$: Normalized student personal priority.

The final **Priority Score** ranges between **0.0 and 100.0**. Higher scores denote higher study precedence.

---

## 3. Feature Engineering & Normalization

All four features are scaled to a standard $0 - 100$ continuous range:

### A. Urgency Score ($U$)
Calculated from the date difference $\Delta d = \text{Deadline Date} - \text{Current Reference Date}$ in days:

$$\Delta d = (d_{\text{deadline}} - d_{\text{reference}}).\text{days}$$

| Days Remaining ($\Delta d$) | Category | Urgency Score ($U$) |
|---|---|---|
| $\Delta d < 0$ | Overdue | **100.0** |
| $\Delta d = 0$ | Due Today | **100.0** |
| $\Delta d = 1$ | Due in 1 Day (Tomorrow) | **90.0** |
| $\Delta d = 2$ | Due in 2 Days | **80.0** |
| $\Delta d = 3$ | Due in 3 Days | **70.0** |
| $\Delta d = 4$ | Due in 4 Days | **60.0** |
| $\Delta d = 5$ | Due in 5 Days | **50.0** |
| $\Delta d = 6$ | Due in 6 Days | **40.0** |
| $\Delta d = 7$ | Due in 7 Days (1 Week) | **30.0** |
| $8 \le \Delta d \le 14$ | Due in 2nd Week | **20.0** |
| $\Delta d > 14$ | Due in > 2 Weeks | **10.0** |

> **Critical Safety Constraint:** When a task is completed, $U = 0.0$. Completed tasks are never flagged as overdue.

### B. Difficulty Score ($D$)
Input: User rating from $1$ (Very Easy) to $5$ (Very Difficult).

$$D = \left(\frac{\text{Difficulty}}{5}\right) \times 100$$

- Level 1: $20.0$
- Level 2: $40.0$
- Level 3: $60.0$
- Level 4: $80.0$
- Level 5: $100.0$

### C. Preparation Gap ($G$)
Input: Self-reported student preparation percentage $\in [0, 100]\%$.

$$G = 100 - \text{Preparation Level}$$

- $100\%$ prepared $\implies G = 0.0$ (no preparation gap remaining)
- $50\%$ prepared $\implies G = 50.0$
- $0\%$ prepared $\implies G = 100.0$ (maximum preparation required)

### D. Student Priority Score ($P$)
Input: Personal priority rating from $1$ (Low) to $5$ (Very High).

$$P = \left(\frac{\text{Personal Priority}}{5}\right) \times 100$$

- Level 1 (Low): $20.0$
- Level 2 (Somewhat Low): $40.0$
- Level 3 (Medium): $60.0$
- Level 4 (High): $80.0$
- Level 5 (Very High): $100.0$

---

## 4. Worked Step-by-Step Example

### Problem Statement
A student has an upcoming **Machine Learning Mini-Quiz**:
- **Deadline:** Today ($\Delta d = 0$)
- **Difficulty:** $4$ (Difficult, out of 5)
- **Current Preparation Level:** $40\%$
- **Student Personal Priority:** $5$ (Very High, out of 5)

### Step 1: Compute Sub-Scores
1. **Urgency ($U$):** Because it is due today, $U = 100.0$.
2. **Difficulty ($D$):** $\frac{4}{5} \times 100 = 80.0$.
3. **Preparation Gap ($G$):** $100 - 40.0 = 60.0$.
4. **Student Priority ($P$):** $\frac{5}{5} \times 100 = 100.0$.

### Step 2: Apply Weighted Linear Combination
$$\text{Priority Score} = 0.30 \times (100.0) + 0.20 \times (80.0) + 0.20 \times (60.0) + 0.30 \times (100.0)$$
$$\text{Priority Score} = 30.0 + 16.0 + 12.0 + 30.0 = 88.0$$

The task receives a priority score of **88.0 / 100**, placing it in the **High Priority Tier ($\ge 70$)**.

---

## 5. Sorting and Tie-Breaking Strategy
When presenting tasks or feeding them into the scheduling engine, StudySprint applies a 3-level deterministic sort:
1. **Priority Score (Descending):** Highest score scheduled first.
2. **Deadline Date (Ascending):** If scores are tied, earlier deadlines take precedence.
3. **Task Title (Ascending / Case-Insensitive Alphabetical):** Guarantees a deterministic, stable sort.

---

## 6. Greedy Capacity-Constrained Scheduling Algorithm
The study plan generator distributes study workload across the user's available daily hours:
1. **Eligible Filtering:** Filter for pending tasks with remaining hours $> 0$.
2. **Priority Ordering:** Sort tasks using the 3-level sorting strategy above.
3. **Daily Buckets:** Create day buckets corresponding to the chosen horizon (e.g. 7 days), initialized with the student's daily study hours (e.g. 4.0h/day).
4. **Greedy Allocation:** For each prioritized task:
   - Identify valid days from Day 0 up to the task's deadline date.
   - Allocate task duration up to the remaining capacity of each valid day.
   - If a task exceeds a single day's available capacity, it is automatically **split** across consecutive days.
   - If the task cannot be fully scheduled before its deadline, the unallocated hours are flagged as **Infeasible**, prompting the student to either increase daily study hours or negotiate a deadline extension.
