const GEMINI_MODEL = 'gemini-3.5-flash-lite';
const GROQ_MODEL = 'openai/gpt-oss-120b';

function jsonResponse(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      'Access-Control-Allow-Origin': '*',
      'Access-Control-Allow-Methods': 'POST, OPTIONS',
      'Access-Control-Allow-Headers': 'Content-Type, Authorization'
    }
  });
}

export async function onRequestOptions() {
  return new Response(null, {
    status: 204,
    headers: {
      'Access-Control-Allow-Origin': '*',
      'Access-Control-Allow-Methods': 'POST, OPTIONS',
      'Access-Control-Allow-Headers': 'Content-Type, Authorization'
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

async function callGemini(apiKey, systemPrompt, userPrompt) {
  const url = `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(GEMINI_MODEL)}:generateContent?key=${encodeURIComponent(apiKey)}`;
  const resp = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      systemInstruction: { parts: [{ text: systemPrompt }] },
      contents: [{ role: 'user', parts: [{ text: userPrompt }] }],
      generationConfig: { temperature: 0.4, maxOutputTokens: 1536 }
    })
  });
  if (!resp.ok) {
    const errText = await resp.text();
    throw new Error(`Gemini HTTP ${resp.status}: ${errText.slice(0, 200)}`);
  }
  const data = await resp.json();
  const parts = data?.candidates?.[0]?.content?.parts || [];
  const reply = parts.map(p => p.text || '').join('\n').trim();
  if (!reply) throw new Error('Gemini returned empty output.');
  return reply;
}

async function callGroq(apiKey, systemPrompt, userPrompt, history = []) {
  const messages = [{ role: 'system', content: systemPrompt }];
  for (const turn of (history || []).slice(-8)) {
    if (turn && (turn.role === 'user' || turn.role === 'assistant') && turn.content) {
      messages.push({ role: turn.role, content: String(turn.content) });
    }
  }
  messages.push({ role: 'user', content: userPrompt });

  const resp = await fetch('https://api.groq.com/openai/v1/chat/completions', {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${apiKey}`,
      'Content-Type': 'application/json'
    },
    body: JSON.stringify({
      model: GROQ_MODEL,
      messages,
      temperature: 0.4,
      max_tokens: 1536
    })
  });
  if (!resp.ok) {
    const errText = await resp.text();
    throw new Error(`Groq HTTP ${resp.status}: ${errText.slice(0, 200)}`);
  }
  const data = await resp.json();
  const reply = data?.choices?.[0]?.message?.content?.trim() || '';
  if (!reply) throw new Error('Groq returned empty output.');
  return reply;
}

export async function onRequestPost(context) {
  const { request, env } = context;

  const authHeader = request.headers.get('Authorization') || '';
  const match = /^Bearer\s+(.+)$/i.exec(authHeader.trim());
  if (!match) {
    return jsonResponse({ success: false, error: 'Missing Authorization Bearer token.' }, 401);
  }

  let user;
  try {
    user = await verifySupabaseJwt(match[1].trim(), env);
  } catch (err) {
    return jsonResponse({ success: false, error: err.message }, 500);
  }
  if (!user) {
    return jsonResponse({ success: false, error: 'Invalid or expired Supabase session token.' }, 401);
  }

  let body;
  try {
    body = await request.json();
  } catch (_) {
    return jsonResponse({ success: false, error: 'Invalid JSON request body.' }, 400);
  }

  const mode = String(body.mode || 'chat').toLowerCase();
  const message = String(body.message || '').trim();
  const taskInfo = body.task || null;
  if (!message && !taskInfo) {
    return jsonResponse({ success: false, error: 'Prompt message or task payload is required.' }, 400);
  }

  const tasksContext = Array.isArray(body.context?.tasks) ? body.context.tasks : [];
  const systemPrompt = mode === 'breakdown'
    ? 'You are StudySprint AI. Return a concise step-by-step task breakdown, time estimate in hours (ESTIMATED_HOURS: X.X), and concrete first step. Avoid filler.'
    : `You are StudySprint AI, an academic productivity assistant. Pending tasks context: ${JSON.stringify(tasksContext).slice(0, 3000)}. Give concise, actionable advice grounded in these tasks.`;

  const userPrompt = taskInfo
    ? `Break down this task and estimate study hours:\nTitle: ${taskInfo.title || ''}\nSubject: ${taskInfo.subject_name || ''}\nDue: ${taskInfo.deadline || 'N/A'}\nDetails: ${taskInfo.description || message}`
    : message;

  let reply = '';
  let usedModel = '';
  const errors = [];

  if (env.GEMINI_API_KEY) {
    try {
      reply = await callGemini(env.GEMINI_API_KEY, systemPrompt, userPrompt);
      usedModel = GEMINI_MODEL;
    } catch (err) {
      errors.push(err.message);
    }
  }

  if (!reply && env.GROQ_API_KEY) {
    try {
      reply = await callGroq(env.GROQ_API_KEY, systemPrompt, userPrompt, body.history || []);
      usedModel = GROQ_MODEL;
    } catch (err) {
      errors.push(err.message);
    }
  }

  if (!reply) {
    return jsonResponse({
      success: false,
      error: errors.length ? errors.join(' | ') : 'No AI provider keys configured on Cloudflare Pages.'
    }, 502);
  }

  const estMatch = /ESTIMATED_HOURS:\s*([0-9]+(?:\.[0-9]+)?)/i.exec(reply);
  return jsonResponse({
    success: true,
    user_id: user.id,
    model: usedModel,
    estimated_hours: estMatch ? parseFloat(estMatch[1]) : null,
    reply
  });
}
