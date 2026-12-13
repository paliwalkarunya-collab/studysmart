/**
 * StudySprint Public Runtime Configuration.
 *
 * Leave SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY blank for Local Mode (python run.py).
 * Populate both with your Supabase project's public URL and publishable/anon key
 * (e.g. sb_publishable_...) when deploying to Cloudflare Pages.
 * NEVER place Supabase secret/service_role, Gemini, Groq, or VAPID PRIVATE keys here.
 */
window.STUDYSPRINT_CONFIG = window.STUDYSPRINT_CONFIG || {
  SUPABASE_URL: 'https://ijzklsflxcwjvwjbpvcn.supabase.co',
  SUPABASE_PUBLISHABLE_KEY: 'sb_publishable_kXa9Gfoewc7GkVhAj-sobg_E_SKyIDQ',
  AI_PROXY_PATH: '/api/ai',
  SOLVE_PROXY_PATH: '/api/solve',
  PUSH_PROXY_PATH: '/api/push',
  VAPID_PUBLIC_KEY: 'BEmxOsFDfzbRyQDTvwc6jfY3uDtPvIj6PRu3Ul0Dg6ebHhrTUw_szkE4OoiwuDhMYQtqd-Pw5GZeD809J-DKqUY'
};
