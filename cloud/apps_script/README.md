# StudySprint Cloud Sync, On-Demand AI Docs Solver & Web Push Setup

Standalone Google Apps Script (`V8` runtime) paired with Cloudflare Pages Functions (`/api/solve`, `/api/push`) and Supabase.

## 1. Supabase Database Migration
- Fresh install: run [supabase_schema.sql](../supabase_schema.sql) in the Supabase SQL Editor.
- Existing database upgrade: run [supabase_push_migration.sql](../supabase_push_migration.sql) in the Supabase SQL Editor.

## 2. Google Apps Script Project
1. Open [script.google.com](https://script.google.com) and replace `Code.gs` with [Code.gs](./Code.gs).
2. In **Services (+)**, add **Google Classroom API** (`Classroom`).
3. Under **Project Settings → Script Properties**, set:

| Property | Required | Notes |
| --- | --- | --- |
| `SUPABASE_URL` | Yes | e.g. `https://<project-id>.supabase.co` |
| `SUPABASE_SECRET_KEY` | Yes | `sb_secret_...` or legacy `service_role` JWT |
| `SUPABASE_USER_ID` | Yes | Target Supabase user UUID |
| `GEMINI_API_KEY` | Yes (for Solve) | Google AI Studio key for `gemini-3.8-flash` / `gemini-3.5-flash-lite` |
| `GROQ_API_KEY` | Optional | Fallback model (`openai/gpt-oss-120b`) |
| `SOLVE_WEBHOOK_SECRET` | Yes (for Solve) | Shared secret verified by `doPost(e)` |
| `PUSH_ENDPOINT_URL` | Optional | e.g. `https://<your-pages-domain>/api/push` |
| `PUSH_WEBHOOK_SECRET` | Optional | Shared secret sent as `X-Push-Secret` |
| `APP_BASE_URL` | Optional | Public PWA URL for notification click deep links |
| `USER_CONTEXT` | Optional | Course abbreviation context for Gemini |
| `DRIVE_ROOT_FOLDER_NAME` | Optional | Defaults to `StudySprint Solutions` |
| `MAX_ASSIGNMENT_AGE_DAYS` | Optional | Defaults to `30` |

## 3. Deploy Apps Script Web App (`doPost` Solver)
1. Click **Deploy → New deployment → Web app**.
2. Set **Execute as**: `Me`, **Who has access**: `Anyone`.
3. Copy the `/exec` URL and add both `APPS_SCRIPT_SOLVE_URL` and `SOLVE_WEBHOOK_SECRET` to **Cloudflare Pages → Settings → Environment variables**.
4. Also add `SUPABASE_URL`, `SUPABASE_SECRET_KEY`, `PUSH_WEBHOOK_SECRET`, `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, and `VAPID_SUBJECT` (`mailto:...`) to Cloudflare Pages, and set `VAPID_PUBLIC_KEY` in `web/js/config.js`.

## 4. Test & Schedule Sync
1. Run `testSingleRun` in Apps Script (`runHourlySync()` syncs assignments only without calling Gemini automatically).
2. Run `installHourlyTrigger` once to schedule automatic hourly sync + 24-hour deadline Web Push alerts.
