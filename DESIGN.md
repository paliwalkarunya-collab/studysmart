# Design System: StudySprint AI — Personal Study Assistant

## 1. Visual Theme & Atmosphere
An intellectually elevated, high-focus academic environment tailored for collegiate computer science and engineering scholars. The mood is disciplined yet fluid ("Daily App Balanced", Density: 7/10, Variance: 6/10, Motion: 6/10) — reminiscent of an advanced research studio or high-performance terminal workspace.

- **Spatial Strategy:** Modular bento grids, tactile double-bezel card shells, and precision dividers. Content never overlaps.
- **Micro-Interactions:** Hardware-accelerated spring transitions, subtle status pulses, and progressive cascade reveals.
- **Cognitive Ergonomics:** Generous line heights for academic synthesis, monospaced tabular figures for numerical study analytics, and unmistakable contrast between student inputs and AI guidance.

---

## 2. Color Palette & Roles
- **Canvas Void** (`#090D16`) — Ultra-deep obsidian base canvas background.
- **Card Core Surface** (`#0F172A`) — Inner container and message card surface.
- **Elevated Bezel Shell** (`#1E293B`) — Outer structural bezel boundary with 1px border.
- **Primary Ink** (`#F8FAFC`) — High-contrast white text for titles and student inputs.
- **Muted Slate Ink** (`#94A3B8`) — Secondary text for metadata, timestamps, and study guidelines.
- **Whisper Structural Line** (`rgba(255, 255, 255, 0.08)`) — 1px dividers, grid seams, and card outlines.
- **Electric Indigo Accent** (`#4F46E5`) — Primary action color, active tab indicators, and Send button fill.
- **Sky Blue Highlight** (`#38BDF8`) — AI badge text, high-priority score highlights, and active suggestion chips.
- **Emerald Velocity** (`#10B981`) — Completed task indicator and live backend status pulse.
- **Rose Urgency** (`#F43F5E`) — Critical deadline indicators (<24h).

---

## 3. Typography Rules
- **Display & Headlines:** `Outfit` (sans-serif), tracking -0.02em, tight letterform geometry with weight-driven hierarchy.
- **Body & Dialogue:** `Plus Jakarta Sans`, relaxed leading (1.6), optimal reading measure (<65ch).
- **Tabular Figures & Metrics:** `Space Grotesk` (monospace/semi-mono) for priority scores, countdown timers, hours remaining, and formula breakdowns.
- **Banned:** `Inter`, generic browser default serifs (`Times New Roman`, `Georgia`), and childish comic styles.

---

## 4. Component Stylings
- **Floating AI Assistant Trigger:**
  - Fixed position: bottom-right (`bottom: 28px; right: 28px; z-index: 999;`).
  - Pill button containing glowing AI spark/brain icon and bold label `StudySprint AI`.
  - Spring-physics hover elevation (`transform: translateY(-2px); box-shadow: 0 12px 30px rgba(79, 70, 229, 0.35)`).
- **StudySprint AI Chat Panel:**
  - Desktop floating dock (`width: 440px; height: 640px; max-height: 85vh`).
  - Expandable workspace toggle to expand into a spacious side-panel or full-page modal (`width: 820px; height: 85vh`).
  - Header with title, live context badge (`Connected • CS Workspace`), expand button, and minimize button.
  - Scrollable dialogue stream with smooth momentum scroll.
- **Message Bubbles:**
  - **Student (User):** Right-aligned, dark indigo tint (`rgba(79, 70, 229, 0.22)`), crisp 1px border (`rgba(99, 102, 241, 0.4)`), primary white text.
  - **StudySprint AI (Assistant):** Left-aligned, subtle obsidian core (`#131D31`), double-bezel boundary, formatted with markdown headings, bold accents, bullet points, and actionable task recommendation cards.
- **Suggested Question Chips:**
  - Rounded pill buttons with dark zinc fill (`rgba(255, 255, 255, 0.05)`), subtle hover glow, and 1-click automatic dispatch.
- **Typing Indicator:**
  - Three bouncing neon-cyan dots with staggered cubic-bezier rhythm.
- **Input Controls:**
  - Auto-growing multiline textarea, `Enter` to submit, `Shift+Enter` for newline, tactile circular Send button.

---

## 5. Layout Principles
- Clean non-overlapping spatial containment.
- Floating assistant does not obstruct action bars, modals, or primary navigation links.
- Responsive collapse on mobile (<768px): full-screen bottom sheet with fluid top-drag dismiss handle.

---

## 6. Motion & Interaction
- Spring curves: `cubic-bezier(0.16, 1, 0.3, 1)`.
- Infinite subtle breathing pulse on the floating AI launcher indicator dot.
- Staggered waterfall reveals on recommended task cards.

---

## 7. Anti-Patterns (Banned)
- NO frontend API key prompts or exposed credential fields.
- NO generic placeholders or fake hallucinated task names.
- NO neon outer glows with high saturation (>80%).
- NO pure black (`#000000`).
- NO 3-column equal card rows.
- NO blocking overlays that freeze the rest of the application.
