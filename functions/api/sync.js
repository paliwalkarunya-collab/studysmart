const ALLOWED_ORIGIN = 'https://studysmart-dfn.pages.dev';

function jsonResponse(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      'Access-Control-Allow-Origin': ALLOWED_ORIGIN,
      'Access-Control-Allow-Methods': 'POST, OPTIONS',
      'Access-Control-Allow-Headers': 'Content-Type, Authorization',
      'Vary': 'Origin'
    }
  });
}

export async function onRequestOptions() {
  return new Response(null, {
    status: 204,
    headers: {
      'Access-Control-Allow-Origin': ALLOWED_ORIGIN,
      'Access-Control-Allow-Methods': 'POST, OPTIONS',
      'Access-Control-Allow-Headers': 'Content-Type, Authorization',
      'Vary': 'Origin'
    }
  });
}

async function verifySupabaseJwt(token, env) {
  const supabaseUrl = String(env.SUPABASE_URL || '').trim().replace(/\/+$/, '');
  const apiKey = String(
    env.SUPABASE_PUBLISHABLE_KEY || env.SUPABASE_ANON_KEY || env.SUPABASE_SECRET_KEY || ''
  ).trim();
  if (!supabaseUrl || !apiKey) {
    throw new Error('Server missing SUPABASE_URL or Supabase API key binding.');
  }
  const resp = await fetch(`${supabaseUrl}/auth/v1/user`, {
    method: 'GET',
    headers: { apikey: apiKey, Authorization: `Bearer ${token}` }
  });
  if (!resp.ok) return null;
  const user = await resp.json();
  return user && user.id ? user : null;
}

export async function onRequestPost(context) {
  const { request, env } = context;

  const authHeader = request.headers.get('Authorization') || '';
  const match = /^Bearer\s+(.+)$/i.exec(authHeader.trim());
  if (!match) {
    return jsonResponse({ success: false, ok: false, error: 'Missing Authorization Bearer token.' }, 401);
  }

  let user;
  try {
    user = await verifySupabaseJwt(match[1].trim(), env);
  } catch (err) {
    return jsonResponse({ success: false, ok: false, error: err.message }, 500);
  }
  if (!user) {
    return jsonResponse({ success: false, ok: false, error: 'Invalid or expired Supabase session token.' }, 401);
  }
  const ownerId = String(env.OWNER_USER_ID || '').trim();
  if (ownerId && user.id !== ownerId) {
    return jsonResponse({ success: false, ok: false, error: 'Forbidden: account not authorized.' }, 403);
  }

  const solveUrl = String(env.APPS_SCRIPT_SOLVE_URL || '').trim();
  const solveSecret = String(env.SOLVE_WEBHOOK_SECRET || '').trim();
  if (!solveUrl || !solveSecret) {
    return jsonResponse({
      success: true,
      ok: false,
      fallback: true,
      error: 'APPS_SCRIPT_SOLVE_URL or SOLVE_WEBHOOK_SECRET not configured.'
    });
  }

  try {
    const asResp = await fetch(solveUrl, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      redirect: 'follow',
      body: JSON.stringify({
        secret: solveSecret,
        action: 'sync',
        user_id: user.id
      })
    });

    const rawText = await asResp.text();
    let result = null;
    try {
      result = JSON.parse(rawText);
    } catch (_) {
      result = null;
    }

    if (!asResp.ok || !result || !result.ok) {
      const errMsg = (result && result.error) ? result.error : `Apps Script HTTP ${asResp.status}`;
      const isOldDeployment = /Missing required task_id/i.test(errMsg);
      return jsonResponse({
        success: true,
        ok: false,
        fallback: isOldDeployment,
        error: isOldDeployment
          ? 'Re-deploy the updated Apps Script Web App once to enable on-demand Classroom sync.'
          : errMsg
      }, isOldDeployment ? 200 : 502);
    }

    return jsonResponse({
      success: true,
      ok: true,
      summary: result.summary || {}
    });
  } catch (err) {
    return jsonResponse({
      success: false,
      ok: false,
      error: err.message || 'Failed to trigger Apps Script sync.'
    }, 502);
  }
}
