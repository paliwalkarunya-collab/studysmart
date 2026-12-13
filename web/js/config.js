/**
 * StudySprint Public Runtime Configuration.
 *
 * Leave SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY blank for Local Mode (python run.py).
 * Populate both with your Supabase project's public URL and publishable/anon key
 * (e.g. sb_publishable_...) when deploying to Cloudflare Pages.
 * NEVER place Supabase secret/service_role, Gemini, or Groq API keys here.
 */
window.STUDYSPRINT_CONFIG = window.STUDYSPRINT_CONFIG || {
  SUPABASE_URL: '',
  SUPABASE_PUBLISHABLE_KEY: '',
  AI_PROXY_PATH: '/api/ai'
};
