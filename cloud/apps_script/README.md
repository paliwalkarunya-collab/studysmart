# StudySprint Google Apps Script Cloud Sync

Standalone Google Apps Script (`V8` runtime) that fetches pending Google Classroom coursework (with automatic Gmail fallback), drafts AI study/solution docs into Google Drive via Gemini + Groq waterfall, upserts subjects and tasks into Supabase, and optionally sends Telegram alerts.

## 1. Create the Apps Script Project
1. Open [script.google.com](https://script.google.com) and click **New project**.
2. Replace the contents of `Code.gs` with [Code.gs](./Code.gs).
3. In the left sidebar, click **Services (+)** and add **Google Classroom API** (identifier `Classroom`).

## 2. Configure Script Properties
Go to **Project Settings → Script Properties** and add:

| Property | Required | Notes |
| --- | --- | --- |
| `SUPABASE_URL` | Yes | e.g. `https://<project-id>.supabase.co` |
| `SUPABASE_SECRET_KEY` | Yes | Supports both `sb_secret_...` and legacy `eyJ...` `service_role` JWT |
| `SUPABASE_USER_ID` | Yes | Target Supabase user UUID |
| `GEMINI_API_KEY` | Recommended | Google AI Studio key for `gemini-3.8-flash` / `gemini-3.5-flash-lite` |
| `GROQ_API_KEY` | Optional | Text-only fallback using `openai/gpt-oss-120b` |
| `TELEGRAM_BOT_TOKEN` | Optional | Bot token for per-assignment alerts |
| `TELEGRAM_CHAT_ID` | Optional | Target chat/user ID for Telegram alerts |
| `DRIVE_ROOT_FOLDER_NAME` | Optional | Defaults to `StudySprint Solutions` |

> **Note:** If `sb_secret_...` returns HTTP `401` due to `UrlFetchApp` User-Agent filtering, switch `SUPABASE_SECRET_KEY` to your project's legacy `service_role` JWT key.

## 3. Test & Enable Hourly Sync
1. In the Apps Script editor, select **`testSingleRun`** and click **Run** (grant Classroom, Gmail, Drive, Docs, and external URL permissions on the first run).
2. Check **Execution log** for `fetched`, `added`, and `skipped` counts, and confirm the drafted doc appears under **Google Drive → StudySprint Solutions**.
3. Select **`installHourlyTrigger`** and click **Run** once to schedule `runHourlySync()` every hour automatically.
