// End-to-end check through a public tunnel: discovery, OAuth (PKCE), initialize, tools/list
import fs from 'node:fs';
import crypto from 'node:crypto';

const base = String(process.argv[2] || '').replace(/\/$/, '');
if (!base) { console.error('usage: node tests/quick-tunnel-check.mjs https://host'); process.exit(2); }
const localToken = fs.readFileSync('secrets/token.txt', 'utf8').trim();

const results = [];
function check(name, ok, detail = '') {
  results.push({ name, ok, detail });
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? ' — ' + detail : ''}`);
}
function mcpParse(text, id) {
  const trimmed = text.trim();
  if (trimmed.startsWith('{')) {
    const j = JSON.parse(trimmed);
    return Array.isArray(j) ? (j.find((x) => x.id === id) || j[0]) : j;
  }
  for (const line of trimmed.split(/\r?\n/)) {
    if (!line.startsWith('data:')) continue;
    const raw = line.slice(5).trim();
    if (!raw) continue;
    try {
      const j = JSON.parse(raw);
      if (j.id === id || j.result || j.error) return j;
    } catch { /* keep scanning */ }
  }
  return null;
}

// 1. health
const health = await fetch(`${base}/health`, { signal: AbortSignal.timeout(15000) });
const healthJson = await health.json();
check('public /health', health.status === 200 && healthJson.status === 'ok', `pid=${healthJson.pid}`);

// 2. protected resource metadata
const prmRes = await fetch(`${base}/.well-known/oauth-protected-resource`);
const prm = await prmRes.json();
check('protected-resource metadata', prmRes.status === 200 && prm.resource === `${base}/mcp`, prm.resource);

// 3. authorization server metadata
const asRes = await fetch(`${base}/.well-known/oauth-authorization-server`);
const as = await asRes.json();
check('authorization-server metadata', asRes.status === 200 && as.issuer === base && as.code_challenge_methods_supported.includes('S256'), as.token_endpoint);

// 4. unauthenticated MCP is rejected
const unauth = await fetch(`${base}/mcp`, {
  method: 'POST',
  headers: { 'content-type': 'application/json', accept: 'application/json, text/event-stream' },
  body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'initialize', params: { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'tunnel-check', version: '1' } } }),
});
check('unauthenticated /mcp -> 401', unauth.status === 401, `status=${unauth.status}`);

// 5. dynamic client registration
const redirect = 'https://chatgpt.com/connector_platform_oauth_redirect';
const regRes = await fetch(`${base}/oauth/register`, {
  method: 'POST', headers: { 'content-type': 'application/json' },
  body: JSON.stringify({ redirect_uris: [redirect], client_name: 'Quick tunnel check' }),
});
const reg = await regRes.json();
check('dynamic client registration', regRes.status === 201 && !!reg.client_id, reg.client_name);

// 6. authorize + owner approval
const verifier = crypto.randomBytes(32).toString('base64url');
const challenge = crypto.createHash('sha256').update(verifier).digest('base64url');
const authUrl = new URL(`${base}/oauth/authorize`);
for (const [k, v] of Object.entries({
  response_type: 'code', client_id: reg.client_id, redirect_uri: redirect,
  code_challenge: challenge, code_challenge_method: 'S256', state: 'tunnel-check', scope: 'mcp', resource: `${base}/mcp`,
})) authUrl.searchParams.set(k, v);
const authPage = await fetch(authUrl);
const authHtml = await authPage.text();
check('consent page', authPage.status === 200 && authHtml.includes('Authorize Universal PC MCP'), `status=${authPage.status}`);

const approve = await fetch(`${base}/oauth/approve`, {
  method: 'POST', headers: { 'content-type': 'application/x-www-form-urlencoded' }, redirect: 'manual',
  body: new URLSearchParams({
    client_id: reg.client_id, redirect_uri: redirect, code_challenge: challenge,
    code_challenge_method: 'S256', state: 'tunnel-check', resource: `${base}/mcp`, scope: 'mcp', owner_token: localToken,
  }),
});
const location = approve.headers.get('location') || '';
const code = location ? new URL(location).searchParams.get('code') : null;
check('owner approval -> code', approve.status === 302 && !!code, `status=${approve.status}`);

// 7. token exchange
const tokenRes = await fetch(`${base}/oauth/token`, {
  method: 'POST', headers: { 'content-type': 'application/x-www-form-urlencoded' },
  body: new URLSearchParams({ grant_type: 'authorization_code', code, client_id: reg.client_id, redirect_uri: redirect, code_verifier: verifier }),
});
const tok = await tokenRes.json();
check('PKCE token exchange', tokenRes.status === 200 && !!tok.access_token, `expires_in=${tok.expires_in}`);

// 8. initialize with OAuth token
const authHeaders = { authorization: `Bearer ${tok.access_token}`, 'content-type': 'application/json', accept: 'application/json, text/event-stream', 'mcp-protocol-version': '2025-06-18' };
const initRes = await fetch(`${base}/mcp`, {
  method: 'POST', headers: authHeaders,
  body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'initialize', params: { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'tunnel-check', version: '1' } } }),
});
const initText = await initRes.text();
const initMsg = mcpParse(initText, 1);
const sessionId = initRes.headers.get('mcp-session-id');
check('OAuth initialize', initRes.status === 200 && !!initMsg?.result && sessionId, `session=${sessionId ? 'yes' : 'no'}`);

// 9. initialized notification + tools/list
const sidHeaders = { ...authHeaders, ...(sessionId ? { 'mcp-session-id': sessionId } : {}) };
await fetch(`${base}/mcp`, { method: 'POST', headers: sidHeaders, body: JSON.stringify({ jsonrpc: '2.0', method: 'notifications/initialized' }) });
const listRes = await fetch(`${base}/mcp`, {
  method: 'POST', headers: sidHeaders,
  body: JSON.stringify({ jsonrpc: '2.0', id: 2, method: 'tools/list', params: {} }),
});
const listMsg = mcpParse(await listRes.text(), 2);
const tools = listMsg?.result?.tools || [];
check('tools/list through tunnel', listRes.status === 200 && tools.length >= 180, `${tools.length} tools`);

const failed = results.filter((r) => !r.ok);
console.log(`\n${failed.length === 0 ? 'ALL CHECKS PASSED' : failed.length + ' CHECK(S) FAILED'}`);
process.exit(failed.length ? 1 : 0);