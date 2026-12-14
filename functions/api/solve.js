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
    headers: {
      apikey: apiKey,
      Authorization: `Bearer ${token}`
    }
  });
  if (!resp.ok) return null;
  const user = await resp.json();
  return user && user.id ? user : null;
}

function getSupabaseRestConfig(env, userToken) {
  const baseUrl = String(env.SUPABASE_URL || '').trim().replace(/\/+$/, '');
  const secretKey = String(env.SUPABASE_SECRET_KEY || env.SUPABASE_SERVICE_ROLE_KEY || '').trim();
  const pubKey = String(env.SUPABASE_PUBLISHABLE_KEY || env.SUPABASE_ANON_KEY || '').trim();
  const apiKey = secretKey || pubKey;
  if (!baseUrl || !apiKey) {
    throw new Error('Server missing SUPABASE_URL or Supabase REST key binding.');
  }
  const headers = {
    apikey: apiKey,
    'Content-Type': 'application/json'
  };
  if (secretKey) {
    if (!secretKey.startsWith('sb_secret_')) {
      headers.Authorization = `Bearer ${secretKey}`;
    }
  } else if (userToken) {
    headers.Authorization = `Bearer ${userToken}`;
  }
  return { baseUrl, headers };
}

async function supabaseRest(env, userToken, path, opts = {}) {
  const cfg = getSupabaseRestConfig(env, userToken);
  const cleanPath = String(path || '').replace(/^\/+/, '');
  const resp = await fetch(`${cfg.baseUrl}/rest/v1/${cleanPath}`, {
    method: opts.method || 'GET',
    headers: { ...cfg.headers, ...(opts.headers || {}) },
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined
  });
  const text = await resp.text();
  if (!resp.ok) {
    throw new Error(`Supabase REST HTTP ${resp.status}: ${text.slice(0, 240)}`);
  }
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch (_) {
    return text;
  }
}

function parseClassroomIds(task) {
  let courseId = String(task.classroom_course_id || '').trim();
  let workId = String(task.classroom_work_id || '').trim();
  if (courseId && workId) return { courseId, workId };

  for (const raw of [task.classroom_id, task.classroom_url]) {
    const m = /\/c\/([^/?#]+)\/a\/([^/?#]+)/.exec(String(raw || ''));
    if (m) {
      return { courseId: m[1], workId: m[2] };
    }
  }
  return { courseId: '', workId: '' };
}

async function setDraftStatus(env, userToken, taskId, userId, status, extra = {}) {
  try {
    await supabaseRest(
      env,
      userToken,
      `tasks?id=eq.${encodeURIComponent(taskId)}&user_id=eq.${encodeURIComponent(userId)}`,
      {
        method: 'PATCH',
        headers: { Prefer: 'return=minimal' },
        body: { draft_status: status, ...extra }
      }
    );
  } catch (_) {
    // Best-effort status reset
  }
}

export async function onRequestPost(context) {
  const { request, env } = context;

  const authHeader = request.headers.get('Authorization') || '';
  const match = /^Bearer\s+(.+)$/i.exec(authHeader.trim());
  if (!match) {
    return jsonResponse({ success: false, ok: false, error: 'Missing Authorization Bearer token.' }, 401);
  }

  const userToken = match[1].trim();
  let user;
  try {
    user = await verifySupabaseJwt(userToken, env);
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

  let body;
  try {
    body = await request.json();
  } catch (_) {
    return jsonResponse({ success: false, ok: false, error: 'Invalid JSON request body.' }, 400);
  }

  const taskId = String(body.task_id || '').trim();
  if (!taskId) {
    return jsonResponse({ success: false, ok: false, error: 'task_id is required.' }, 400);
  }

  let taskRow = null;
  try {
    const rows = await supabaseRest(
      env,
      userToken,
      `tasks?id=eq.${encodeURIComponent(taskId)}&user_id=eq.${encodeURIComponent(user.id)}&select=*`,
      { method: 'GET' }
    );
    taskRow = Array.isArray(rows) && rows[0] ? rows[0] : null;
  } catch (err) {
    return jsonResponse({ success: false, ok: false, error: err.message }, 500);
  }

  if (!taskRow) {
    return jsonResponse({ success: false, ok: false, error: 'Task not found for signed-in user.' }, 404);
  }

  const solveUrl = String(env.APPS_SCRIPT_SOLVE_URL || '').trim();
  const solveSecret = String(env.SOLVE_WEBHOOK_SECRET || '').trim();
  if (!solveUrl || !solveSecret) {
    return jsonResponse({
      success: false,
      ok: false,
      error: 'Cloudflare Pages missing APPS_SCRIPT_SOLVE_URL or SOLVE_WEBHOOK_SECRET.'
    }, 500);
  }

  const { courseId, workId } = parseClassroomIds(taskRow);

  await setDraftStatus(env, userToken, taskId, user.id, 'solving');

  try {
    const asResp = await fetch(solveUrl, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      redirect: 'follow',
      body: JSON.stringify({
        secret: solveSecret,
        task_id: taskRow.id,
        classroom_course_id: courseId,
        classroom_work_id: workId,
        title: taskRow.title,
        subject_name: taskRow.subject_name,
        description: taskRow.description,
        due_date: taskRow.due_date
      })
    });

    const rawText = await asResp.text();
    let result = null;
    try {
      result = JSON.parse(rawText);
    } catch (_) {
      result = null;
    }

    if (!asResp.ok || !result || !result.ok || !result.draft_url) {
      const errDetail = (result && result.error)
        ? result.error
        : `Apps Script Web App failed (HTTP ${asResp.status}): ${rawText.slice(0, 180)}`;
      await setDraftStatus(env, userToken, taskId, user.id, 'failed');
      return jsonResponse({ success: false, ok: false, error: errDetail }, 502);
    }

    const estHours = result.estimated_hours ?? taskRow.estimated_hours ?? 2.0;
    await setDraftStatus(env, userToken, taskId, user.id, 'ready', {
      draft_url: result.draft_url,
      solution_doc_url: result.draft_url,
      estimated_hours: estHours,
      remaining_hours: taskRow.status === 'completed' ? 0 : estHours
    });

    return jsonResponse({
      success: true,
      ok: true,
      task_id: taskId,
      draft_url: result.draft_url,
      estimated_hours: estHours,
      draft_status: 'ready',
      model: result.model || ''
    });
  } catch (err) {
    await setDraftStatus(env, userToken, taskId, user.id, 'failed');
    return jsonResponse({
      success: false,
      ok: false,
      error: err.message || 'Failed to invoke Apps Script solver.'
    }, 502);
  }
}
