// Push relay for the App Store build of the Astro Rig Monitor iPhone app.
//
// An App Store app has one APNs key (its publisher's), which can't be handed out with the
// open-source monitor. So monitors set to `[ios] relay = "..."` send each push here, and this
// Worker signs it with the key (a Worker secret) and passes it to Apple.
//
// It only passes on the monitor's own two kinds of push (Live Activity start / update / end,
// and the lasting ALERT notification), checked field by field, size-capped and rate-limited.
// A device token is known only to that phone and the monitor it registered with, so the relay
// can't be used to reach anyone else's phone. It keeps nothing and logs nothing about rigs.

const HOSTS = {
  development: 'https://api.sandbox.push.apple.com',
  production: 'https://api.push.apple.com',
};
const MAX_BODY = 6 * 1024;          // what a monitor sends, with room
const MAX_PAYLOAD = 4 * 1024;       // Apple's limit for these pushes
const TOKEN_LIFE_MS = 40 * 60 * 1000;

const LIVE_KEYS = new Set(['timestamp', 'event', 'attributes-type', 'attributes', 'content-state',
  'stale-date', 'dismissal-date', 'input-push-token', 'alert']);
const ALERT_KEYS = new Set(['alert', 'sound', 'interruption-level', 'thread-id']);
const LOOKS = new Set(['idle', 'ok', 'warn', 'alert', 'fault']);

const json = (obj, status = 200) => new Response(JSON.stringify(obj), {
  status, headers: { 'content-type': 'application/json' },
});

const str = (v, max) => typeof v === 'string' && v.length <= max;
const num = (v) => typeof v === 'number' && Number.isFinite(v);

function checkAlert(a) {
  if (typeof a !== 'object' || a === null || Array.isArray(a)) return false;
  for (const [k, v] of Object.entries(a)) {
    if (k === 'title' || k === 'body') { if (!str(v, 200)) return false; }
    else if (k === 'sound') { if (v !== 'default') return false; }
    else return false;
  }
  return true;
}

function checkState(s) {
  if (typeof s !== 'object' || s === null || !Array.isArray(s.rigs) || s.rigs.length > 8) return false;
  if (!LOOKS.has(s.worst) || !num(s.ts)) return false;
  if (Object.keys(s).some((k) => !['rigs', 'worst', 'ts'].includes(k))) return false;
  return s.rigs.every((r) => typeof r === 'object' && r !== null
    && str(r.id, 64) && str(r.name, 64) && LOOKS.has(r.look) && str(r.text, 120)
    && (r.figure === null || r.figure === undefined || str(r.figure, 16))
    // the graph: up to 30 recent figures (null for gaps) and the rig's alert level
    && (r.trend === undefined || (Array.isArray(r.trend) && r.trend.length <= 30
        && r.trend.every((v) => v === null || (num(v) && v >= 0 && v < 1000))))
    && (r.lim === undefined || (num(r.lim) && r.lim > 0 && r.lim < 1000))
    && Object.keys(r).every((k) => ['id', 'name', 'look', 'figure', 'text', 'trend', 'lim'].includes(k)));
}

// Returns an error message, or '' if the push is one the monitor really sends.
export function check(req) {
  if (!str(req.token, 200) || !/^[0-9a-fA-F]{32,200}$/.test(req.token)) return 'bad token';
  if (!(req.env in HOSTS)) return 'bad env';
  if (req.priority !== 5 && req.priority !== 10) return 'bad priority';
  const p = req.payload;
  if (typeof p !== 'object' || p === null || Object.keys(p).length !== 1 || typeof p.aps !== 'object') {
    return 'bad payload';
  }
  const aps = p.aps;
  if (req.push_type === 'liveactivity') {
    if (Object.keys(aps).some((k) => !LIVE_KEYS.has(k))) return 'unknown field';
    if (!['start', 'update', 'end'].includes(aps.event) || !num(aps.timestamp)) return 'bad event';
    if (!checkState(aps['content-state'])) return 'bad content-state';
    if (aps.alert !== undefined && !checkAlert(aps.alert)) return 'bad alert';
    for (const k of ['stale-date', 'dismissal-date']) if (aps[k] !== undefined && !num(aps[k])) return 'bad ' + k;
    if (aps.event === 'start') {
      if (aps['attributes-type'] !== 'RigActivityAttributes') return 'bad attributes-type';
      const at = aps.attributes;
      if (typeof at !== 'object' || at === null || Object.keys(at).join() !== 'title' || !str(at.title, 64)) {
        return 'bad attributes';
      }
      if (aps['input-push-token'] !== undefined && aps['input-push-token'] !== 1) return 'bad input-push-token';
    } else if (aps['attributes-type'] !== undefined || aps.attributes !== undefined
               || aps['input-push-token'] !== undefined) {
      return 'start fields on ' + aps.event;
    }
  } else if (req.push_type === 'alert') {
    if (Object.keys(aps).some((k) => !ALERT_KEYS.has(k))) return 'unknown field';
    if (!checkAlert(aps.alert) || aps.alert.title === undefined) return 'bad alert';
    if (aps.sound !== undefined && aps.sound !== 'default') return 'bad sound';
    if (aps['interruption-level'] !== undefined && aps['interruption-level'] !== 'time-sensitive') {
      return 'bad interruption-level';
    }
    if (aps['thread-id'] !== undefined && !str(aps['thread-id'], 64)) return 'bad thread-id';
  } else {
    return 'bad push_type';
  }
  return '';
}

// ---- the APNs token (ES256 JWT), made with WebCrypto and kept for 40 minutes

const b64url = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf)))
  .replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
const b64urlText = (s) => b64url(new TextEncoder().encode(s));

let cached = null;   // { jwt, made }
let keyPromise = null;

function importKey(pem) {
  const der = Uint8Array.from(atob(pem.replace(/-----[^-]+-----/g, '').replace(/\s+/g, '')), (c) => c.charCodeAt(0));
  return crypto.subtle.importKey('pkcs8', der, { name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign']);
}

async function providerToken(env, force = false) {
  const now = Date.now();
  if (!force && cached && now - cached.made < TOKEN_LIFE_MS) return cached.jwt;
  keyPromise = keyPromise || importKey(env.APNS_KEY);
  const key = await keyPromise;
  const head = b64urlText(JSON.stringify({ alg: 'ES256', kid: env.KEY_ID }));
  const body = b64urlText(JSON.stringify({ iss: env.TEAM_ID, iat: Math.floor(now / 1000) }));
  const sig = await crypto.subtle.sign({ name: 'ECDSA', hash: 'SHA-256' }, key, new TextEncoder().encode(`${head}.${body}`));
  cached = { jwt: `${head}.${body}.${b64url(sig)}`, made: now };
  return cached.jwt;
}

async function toApple(env, req, payload) {
  const topic = env.BUNDLE_ID + (req.push_type === 'liveactivity' ? '.push-type.liveactivity' : '');
  const send = async (jwt) => fetch(`${HOSTS[req.env]}/3/device/${req.token}`, {
    method: 'POST',
    headers: {
      authorization: `bearer ${jwt}`,
      'apns-topic': topic,
      'apns-push-type': req.push_type,
      'apns-priority': String(req.priority),
      'apns-expiration': String(Math.floor(Date.now() / 1000) + 3600),
      'content-type': 'application/json',
    },
    body: payload,
  });
  let r = await send(await providerToken(env));
  let text = await r.text();
  let reason = '';
  try { reason = text ? JSON.parse(text).reason || '' : ''; } catch { reason = text.slice(0, 100); }
  if (r.status === 403 && (reason === 'ExpiredProviderToken' || reason === 'InvalidProviderToken')) {
    r = await send(await providerToken(env, true));
    text = await r.text();
    try { reason = text ? JSON.parse(text).reason || '' : ''; } catch { reason = text.slice(0, 100); }
  }
  return { status: r.status, reason };
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === '/' && request.method === 'GET') {
      return json({ ok: true, service: 'Astro Rig Monitor push relay', version: 1, bundle: env.BUNDLE_ID });
    }
    if (url.pathname !== '/v1/push' || request.method !== 'POST') return json({ error: 'not found' }, 404);

    const ip = request.headers.get('cf-connecting-ip') || 'unknown';
    if (env.PER_IP && !(await env.PER_IP.limit({ key: ip })).success) return json({ error: 'slow down' }, 429);

    const raw = await request.text();
    if (raw.length > MAX_BODY) return json({ error: 'too big' }, 413);
    let req;
    try { req = JSON.parse(raw); } catch { return json({ error: 'not JSON' }, 400); }
    if (typeof req !== 'object' || req === null) return json({ error: 'not JSON' }, 400);
    const bad = check(req);
    if (bad) return json({ error: bad }, 422);
    const payload = JSON.stringify(req.payload);
    if (payload.length > MAX_PAYLOAD) return json({ error: 'payload too big' }, 413);
    if (env.PER_TOKEN && !(await env.PER_TOKEN.limit({ key: req.token })).success) {
      return json({ error: 'slow down' }, 429);
    }
    if (!env.APNS_KEY) return json({ error: 'relay has no key' }, 503);

    try {
      const { status, reason } = await toApple(env, req, payload);
      return json({ status, reason });
    } catch (e) {
      return json({ error: 'Apple unreachable', detail: String(e).slice(0, 200) }, 502);
    }
  },
};
