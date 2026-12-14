const ALLOWED_ORIGIN = 'https://studysmart-dfn.pages.dev';
const encoder = new TextEncoder();

function jsonResponse(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      'Access-Control-Allow-Origin': ALLOWED_ORIGIN,
      'Access-Control-Allow-Methods': 'POST, OPTIONS',
      'Access-Control-Allow-Headers': 'Content-Type, Authorization, X-Push-Secret',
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
      'Access-Control-Allow-Headers': 'Content-Type, Authorization, X-Push-Secret',
      'Vary': 'Origin'
    }
  });
}

async function timingSafeSecretMatch(provided, expected) {
  if (!provided || !expected) return false;
  const [ha, hb] = await Promise.all([
    crypto.subtle.digest('SHA-256', encoder.encode(provided)),
    crypto.subtle.digest('SHA-256', encoder.encode(expected))
  ]);
  if (typeof crypto.subtle.timingSafeEqual === 'function') {
    return crypto.subtle.timingSafeEqual(ha, hb);
  }
  const a = new Uint8Array(ha);
  const b = new Uint8Array(hb);
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a[i] ^ b[i];
  return diff === 0;
}

function isAllowedPushEndpoint(rawUrl) {
  try {
    const parsed = new URL(String(rawUrl || '').trim());
    if (parsed.protocol !== 'https:' || parsed.username || parsed.password) return false;
    const host = parsed.hostname.toLowerCase();
    return (
      host === 'fcm.googleapis.com' ||
      host === 'updates.push.services.mozilla.com' ||
      host === 'web.push.apple.com' ||
      host.endsWith('.push.apple.com') ||
      host.endsWith('.notify.windows.com')
    );
  } catch (_) {
    return false;
  }
}

function b64uEncode(bytes) {
  const arr = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  let bin = '';
  for (let i = 0; i < arr.length; i++) {
    bin += String.fromCharCode(arr[i]);
  }
  return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/g, '');
}

function b64uDecode(str) {
  const clean = String(str || '').trim().replace(/-/g, '+').replace(/_/g, '/');
  const pad = clean.length % 4 === 0 ? '' : '='.repeat(4 - (clean.length % 4));
  const bin = atob(clean + pad);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) {
    out[i] = bin.charCodeAt(i);
  }
  return out;
}

function concatBytes(...arrays) {
  let total = 0;
  for (const a of arrays) total += a.length;
  const out = new Uint8Array(total);
  let offset = 0;
  for (const a of arrays) {
    out.set(a, offset);
    offset += a.length;
  }
  return out;
}

async function hmacSha256(keyBytes, dataBytes) {
  const key = await crypto.subtle.importKey(
    'raw',
    keyBytes,
    { name: 'HMAC', hash: 'SHA-256' },
    false,
    ['sign']
  );
  const sig = await crypto.subtle.sign('HMAC', key, dataBytes);
  return new Uint8Array(sig);
}

async function hkdfExpand(prkBytes, infoBytes, length) {
  const infoAndCounter = concatBytes(infoBytes, Uint8Array.of(0x01));
  const okm = await hmacSha256(prkBytes, infoAndCounter);
  return okm.slice(0, length);
}

async function createVapidAuthHeader(endpoint, vapidPublicKey, vapidPrivateKey, vapidSubject) {
  const pubBytes = b64uDecode(vapidPublicKey);
  if (pubBytes.length !== 65 || pubBytes[0] !== 0x04) {
    throw new Error('Invalid VAPID_PUBLIC_KEY format (expected 65-byte uncompressed P-256 key).');
  }
  const privBytes = b64uDecode(vapidPrivateKey);
  if (privBytes.length !== 32) {
    throw new Error('Invalid VAPID_PRIVATE_KEY format (expected 32-byte raw P-256 scalar).');
  }

  const jwk = {
    kty: 'EC',
    crv: 'P-256',
    x: b64uEncode(pubBytes.slice(1, 33)),
    y: b64uEncode(pubBytes.slice(33, 65)),
    d: b64uEncode(privBytes),
    ext: true
  };

  const signingKey = await crypto.subtle.importKey(
    'jwk',
    jwk,
    { name: 'ECDSA', namedCurve: 'P-256' },
    false,
    ['sign']
  );

  const origin = new URL(endpoint).origin;
  const headerB64 = b64uEncode(encoder.encode(JSON.stringify({ typ: 'JWT', alg: 'ES256' })));
  const payloadObj = {
    aud: origin,
    exp: Math.floor(Date.now() / 1000) + 12 * 3600,
    sub: vapidSubject || 'mailto:notifications@studysprint.app'
  };
  const payloadB64 = b64uEncode(encoder.encode(JSON.stringify(payloadObj)));
  const unsigned = `${headerB64}.${payloadB64}`;

  const sigBuffer = await crypto.subtle.sign(
    { name: 'ECDSA', hash: 'SHA-256' },
    signingKey,
    encoder.encode(unsigned)
  );
  const jwt = `${unsigned}.${b64uEncode(new Uint8Array(sigBuffer))}`;
  return `vapid t=${jwt}, k=${b64uEncode(pubBytes)}`;
}

async function encryptWebPushPayload(subscription, payloadObject, customSalt = null) {
  const uaPublicBytes = b64uDecode(subscription.p256dh);
  const authSecret = b64uDecode(subscription.auth);
  if (uaPublicBytes.length !== 65 || uaPublicBytes[0] !== 0x04) {
    throw new Error('Invalid subscription p256dh key.');
  }
  if (authSecret.length !== 16) {
    throw new Error('Invalid subscription auth secret.');
  }

  const asKeyPair = await crypto.subtle.generateKey(
    { name: 'ECDH', namedCurve: 'P-256' },
    true,
    ['deriveBits']
  );
  const asPublicBytes = new Uint8Array(await crypto.subtle.exportKey('raw', asKeyPair.publicKey));
  const uaPublicKey = await crypto.subtle.importKey(
    'raw',
    uaPublicBytes,
    { name: 'ECDH', namedCurve: 'P-256' },
    true,
    []
  );

  const sharedSecret = new Uint8Array(
    await crypto.subtle.deriveBits(
      { name: 'ECDH', public: uaPublicKey },
      asKeyPair.privateKey,
      256
    )
  );

  const salt = customSalt || crypto.getRandomValues(new Uint8Array(16));

  // RFC 8291 Section 3.3 Key Derivation
  const prkKey = await hmacSha256(authSecret, sharedSecret);
  const keyInfo = concatBytes(encoder.encode('WebPush: info\0'), uaPublicBytes, asPublicBytes);
  const ikm = await hkdfExpand(prkKey, keyInfo, 32);

  // RFC 8188 Content Encryption Key and Nonce
  const prk = await hmacSha256(salt, ikm);
  const cek = await hkdfExpand(prk, encoder.encode('Content-Encoding: aes128gcm\0'), 16);
  const nonce = await hkdfExpand(prk, encoder.encode('Content-Encoding: nonce\0'), 12);

  const aesKey = await crypto.subtle.importKey(
    'raw',
    cek,
    { name: 'AES-GCM' },
    false,
    ['encrypt']
  );

  const plaintext = encoder.encode(JSON.stringify(payloadObject));
  const paddedPlaintext = concatBytes(plaintext, Uint8Array.of(0x02));
  const ciphertext = new Uint8Array(
    await crypto.subtle.encrypt(
      { name: 'AES-GCM', iv: nonce, tagLength: 128 },
      aesKey,
      paddedPlaintext
    )
  );

  // RFC 8188 Header: salt (16B) || rs (4B BE = 4096) || idlen (1B = 65) || asPublicBytes (65B)
  const rsBytes = new Uint8Array(4);
  new DataView(rsBytes.buffer).setUint32(0, 4096, false);
  const idlenByte = Uint8Array.of(asPublicBytes.length);

  return concatBytes(salt, rsBytes, idlenByte, asPublicBytes, ciphertext);
}

async function sendWebPush(subscription, payloadObj, env) {
  if (!isAllowedPushEndpoint(subscription.endpoint)) {
    throw new Error('Blocked disallowed push subscription endpoint.');
  }
  const bodyBytes = await encryptWebPushPayload(subscription, payloadObj);
  const authHeader = await createVapidAuthHeader(
    subscription.endpoint,
    env.VAPID_PUBLIC_KEY,
    env.VAPID_PRIVATE_KEY,
    env.VAPID_SUBJECT
  );

  const resp = await fetch(subscription.endpoint, {
    method: 'POST',
    headers: {
      Authorization: authHeader,
      'Content-Encoding': 'aes128gcm',
      'Content-Type': 'application/octet-stream',
      TTL: '86400',
      Urgency: 'high'
    },
    body: bodyBytes
  });

  return {
    ok: resp.ok,
    status: resp.status,
    expired: resp.status === 404 || resp.status === 410
  };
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

function buildSupabaseRestHeaders(env, userToken = '', preferSecret = false) {
  const baseUrl = String(env.SUPABASE_URL || '').trim().replace(/\/+$/, '');
  const secretKey = String(env.SUPABASE_SECRET_KEY || env.SUPABASE_SERVICE_ROLE_KEY || '').trim();
  const pubKey = String(env.SUPABASE_PUBLISHABLE_KEY || env.SUPABASE_ANON_KEY || '').trim();
  const apiKey = preferSecret ? secretKey : (secretKey || pubKey);
  if (!baseUrl || !apiKey) {
    throw new Error(preferSecret ? 'Server missing SUPABASE_URL or SUPABASE_SECRET_KEY.' : 'Server missing Supabase config.');
  }
  const headers = { apikey: apiKey, 'Content-Type': 'application/json' };
  if (secretKey && apiKey === secretKey) {
    if (!secretKey.startsWith('sb_secret_')) headers.Authorization = `Bearer ${secretKey}`;
  } else if (userToken) {
    headers.Authorization = `Bearer ${userToken}`;
  }
  return { baseUrl, headers };
}

async function supabaseRest(env, path, opts = {}, userToken = '', preferSecret = false) {
  const { baseUrl, headers } = buildSupabaseRestHeaders(env, userToken, preferSecret);
  const cleanPath = String(path || '').replace(/^\/+/, '');
  const resp = await fetch(`${baseUrl}/rest/v1/${cleanPath}`, {
    method: opts.method || 'GET',
    headers: { ...headers, ...(opts.headers || {}) },
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined
  });
  const text = await resp.text();
  if (!resp.ok) {
    throw new Error(`Supabase REST HTTP ${resp.status}: ${text.slice(0, 200)}`);
  }
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch (_) {
    return text;
  }
}

export async function onRequestPost(context) {
  const { request, env } = context;

  let body;
  try {
    body = await request.json();
  } catch (_) {
    return jsonResponse({ success: false, ok: false, error: 'Invalid JSON request body.' }, 400);
  }

  const pushSecretHeader = String(request.headers.get('X-Push-Secret') || '').trim();
  const expectedSecret = String(env.PUSH_WEBHOOK_SECRET || '').trim();
  const isWebhookCaller = await timingSafeSecretMatch(pushSecretHeader, expectedSecret);

  let targetUserId = '';
  let userToken = '';

  if (isWebhookCaller) {
    targetUserId = String(body.user_id || '').trim();
    if (!targetUserId) {
      return jsonResponse({ success: false, ok: false, error: 'user_id is required for webhook push.' }, 400);
    }
  } else {
    const authHeader = request.headers.get('Authorization') || '';
    const match = /^Bearer\s+(.+)$/i.exec(authHeader.trim());
    if (!match) {
      return jsonResponse({ success: false, ok: false, error: 'Unauthorized: missing Bearer token or X-Push-Secret.' }, 401);
    }
    userToken = match[1].trim();
    const user = await verifySupabaseJwt(userToken, env).catch(() => null);
    if (!user) {
      return jsonResponse({ success: false, ok: false, error: 'Invalid or expired Supabase session token.' }, 401);
    }
    const ownerId = String(env.OWNER_USER_ID || '').trim();
    if (ownerId && user.id !== ownerId) {
      return jsonResponse({ success: false, ok: false, error: 'Forbidden: account not authorized.' }, 403);
    }
    targetUserId = user.id;

    if (body.action && body.action !== 'test') {
      return jsonResponse({ success: false, ok: false, error: `Unsupported action: ${body.action}` }, 400);
    }
  }

  if (!env.VAPID_PUBLIC_KEY || !env.VAPID_PRIVATE_KEY) {
    return jsonResponse({
      success: false,
      ok: false,
      error: 'Cloudflare Pages missing VAPID_PUBLIC_KEY or VAPID_PRIVATE_KEY.'
    }, 500);
  }

  let subscriptions = [];
  try {
    subscriptions = await supabaseRest(
      env,
      `push_subscriptions?user_id=eq.${encodeURIComponent(targetUserId)}&select=*`,
      { method: 'GET' },
      userToken,
      isWebhookCaller
    ) || [];
  } catch (err) {
    return jsonResponse({ success: false, ok: false, error: err.message }, 500);
  }

  if (!Array.isArray(subscriptions) || subscriptions.length === 0) {
    return jsonResponse({
      success: true,
      ok: true,
      sent: 0,
      failed: 0,
      removed: 0,
      message: 'No active push subscriptions for user.'
    });
  }

  const notificationPayload = {
    title: String(body.title || (isWebhookCaller ? 'StudySprint Update' : 'StudySprint Alerts Active')),
    body: String(body.body || (isWebhookCaller ? 'You have a coursework update in StudySprint.' : 'Push notifications are active on this device.')),
    url: String(body.url || '/'),
    tag: String(body.tag || `studysprint-${Date.now()}`)
  };

  let sent = 0;
  let failed = 0;
  let removed = 0;
  const errors = [];

  for (const sub of subscriptions) {
    try {
      const res = await sendWebPush(sub, notificationPayload, env);
      if (res.ok) {
        sent++;
      } else {
        failed++;
        errors.push(`Push delivery failed (HTTP ${res.status})`);
        if (res.expired && sub.id) {
          await supabaseRest(
            env,
            `push_subscriptions?id=eq.${encodeURIComponent(sub.id)}&user_id=eq.${encodeURIComponent(targetUserId)}`,
            { method: 'DELETE', headers: { Prefer: 'return=minimal' } },
            userToken,
            isWebhookCaller
          ).catch(() => {});
          removed++;
        }
      }
    } catch (err) {
      failed++;
      errors.push(err.message || String(err));
    }
  }

  return jsonResponse({
    success: sent > 0 || failed === 0,
    ok: sent > 0 || failed === 0,
    sent,
    failed,
    removed,
    errors: errors.slice(0, 5)
  }, sent > 0 || failed === 0 ? 200 : 502);
}
