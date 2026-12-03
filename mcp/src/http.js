// Universal PC MCP - HTTP transport (Streamable HTTP), OAuth 2.1, control panel API
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { StreamableHTTPServerTransport } from '@modelcontextprotocol/sdk/server/streamableHttp.js';
import { createMcpServer } from './server.js';
import { OAuthStore } from './oauth.js';
import { PKG_ROOT, VERSION } from './core/util.js';

const BODY_LIMIT = 4 * 1024 * 1024;
// Do not log arbitrary user-agent, redirect URLs or credentials.
function oauthLog() {}
function canonicalBase(value) {
 const u=new URL(value);
 if(u.username||u.password||u.pathname!=='/'||u.search||u.hash||
    (u.protocol!=='https:'&&!(u.protocol==='http:'&&['127.0.0.1','localhost','[::1]'].includes(u.hostname))))throw Error('Canonical HTTP origin must be HTTPS or loopback HTTP');
 return u.origin;
}

function sendJson(res, status, obj, extraHeaders = {}) {
  const body = JSON.stringify(obj);
  res.writeHead(status, { 'content-type': 'application/json; charset=utf-8', 'content-length': Buffer.byteLength(body), ...extraHeaders });
  res.end(body);
}

function sendHtml(res, status, html) {
  res.writeHead(status, { 'content-type': 'text/html; charset=utf-8' });
  res.end(html);
}

function readBody(req, limit = BODY_LIMIT) {
  return new Promise((resolve, reject) => {
    let size = 0;
    const chunks = [];
    req.on('data', (c) => {
      size += c.length;
      if (size > limit) { reject(new Error('Request body too large')); req.destroy(); return; }
      chunks.push(c);
    });
    req.on('end', () => resolve(Buffer.concat(chunks)));
    req.on('error', reject);
  });
}

async function readJsonBody(req) {
  const buf = await readBody(req);
  if (!buf.length) return {};
  return JSON.parse(buf.toString('utf8'));
}

function readFormBody(buf) {
  const out = {};
  for (const [k, v] of new URLSearchParams(buf.toString('utf8'))) out[k] = v;
  return out;
}

function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

function appendQuery(uri, params) {
  const u = new URL(uri);
  for (const [k, v] of Object.entries(params)) if (v != null) u.searchParams.set(k, v);
  return u.toString();
}

export async function startHttpServer(ctx, registry, opts = {}) {
  const host = opts.host ?? ctx.config.host ?? '127.0.0.1';
  const port = Number(opts.port ?? ctx.config.port ?? 7331);
  if(!['127.0.0.1','::1'].includes(host)||!Number.isInteger(port)||port<0||port>65535)throw Error('HTTP listener must be loopback');
  if(ctx.config.auth?.mode==='none')throw Error('Unauthenticated HTTP is disabled');
  const configuredBase=opts.publicBaseUrl??ctx.config.auth?.publicBaseUrl;
  let base=configuredBase?canonicalBase(configuredBase):null;
  if(!base&&port===0&&!opts.oauthFile)throw Error('Ephemeral listener requires isolated OAuth state');
  let oauth;
  const sessions = new Map();
  const approvalAttempts = new Map();
  const profile=ctx.config.auth?.oauthAllowedTools??['ark_runtime_capabilities'];
  if(ctx.config.auth?.oauthFullAccess!==true && (!Array.isArray(profile)||profile.some(n=>typeof n!=='string'||!registry.isOAuthSafe(n))))throw Error('OAuth profile contains a tool not reviewed for limited OAuth; owner-equivalent access requires explicit full-access mode');
  const allowedTools=ctx.config.auth?.oauthFullAccess===true?null:new Set(profile);
  const ownerAuthorized=req=>ctx.security.verifyBearer(String(req.headers.authorization||''))||
    ctx.security.verifyBearer('Bearer '+String(req.headers['x-upcm-token']||''));
  const isAuthorized = req => {
    const h=String(req.headers.authorization||'');
    if(ctx.security.verifyBearer(h))return {kind:'owner',key:crypto.createHash('sha256').update(h).digest('hex')};
    const m=/^Bearer\s+(\S+)$/i.exec(h);
    if(m&&oauth.validate(m[1],base+'/mcp'))return {kind:'oauth',key:crypto.createHash('sha256').update(m[1]).digest('hex')};
    return null;
  };
  const panelAuthorized = ownerAuthorized;

  const challenge = (res, req) => {
    const meta = `${base}/.well-known/oauth-protected-resource/mcp`;
    res.writeHead(401, {
      'content-type': 'application/json; charset=utf-8',
      'www-authenticate': `Bearer realm="universal-pc-mcp", resource_metadata="${meta}"`,
    });
    res.end(JSON.stringify({ error: 'unauthorized', error_description: 'Bearer token or OAuth access token required' }));
  };

  async function handleMcp(req,res,parsedBody,auth) {
    const sid=req.headers['mcp-session-id'];
    let entry=sid?sessions.get(String(sid)):null;
    if(sid&&(!entry||entry.key!==auth.key||entry.kind!==auth.kind))return sendJson(res,404,{error:'unknown_session'});
    if(!entry){
      if(req.method!=='POST'||parsedBody?.method!=='initialize')return sendJson(res,400,{error:'initialization_required'});
      if(sessions.size>=64)return sendJson(res,503,{error:'session_limit'});
      const transport=new StreamableHTTPServerTransport({
        sessionIdGenerator:()=>crypto.randomUUID(),
        onsessioninitialized:id=>sessions.set(id,{transport,key:auth.key,kind:auth.kind}),
        enableJsonResponse:true,
      });
      transport.onclose=()=>{if(transport.sessionId)sessions.delete(transport.sessionId);};
      const server=createMcpServer(registry,ctx,{allowedTools:auth.kind==='oauth'?allowedTools:null});
      await server.connect(transport);
      entry={transport,key:auth.key,kind:auth.kind};
    }
    await entry.transport.handleRequest(req,res,parsedBody);
  }

  const server = http.createServer(async (req, res) => {
    const url = new URL(req.url, 'http://localhost');
    const p = url.pathname;
    const origin = req.headers.origin;
    const localHost=host==='::1'?'[::1]':host;
    const localOrigin='http://'+localHost+':'+server.address().port;
    const hosts=new Set([new URL(base).host,new URL(localOrigin).host]);
    if(!hosts.has(String(req.headers.host||'').toLowerCase()))return sendJson(res,403,{error:'invalid_host'});
    if(origin&&origin!==base&&origin!==localOrigin)return sendJson(res,403,{error:'invalid_origin'});
    res.setHeader('cache-control','no-store');
    res.setHeader('referrer-policy','no-referrer');
    res.setHeader('x-content-type-options','nosniff');
    res.setHeader('x-frame-options','DENY');
    if (origin) {
      res.setHeader('access-control-allow-origin', origin);
      res.setHeader('vary', 'Origin');
      res.setHeader('access-control-allow-headers', 'authorization, content-type, mcp-session-id, mcp-protocol-version, x-upcm-token');
      res.setHeader('access-control-allow-methods', 'GET, POST, DELETE, OPTIONS');
      res.setHeader('access-control-expose-headers', 'mcp-session-id');
    }
    if (req.method === 'OPTIONS') { res.writeHead(204); res.end(); return; }

    try {
      if (p === '/health' && req.method === 'GET') {
        return sendJson(res, 200, {
          status: 'ok',
        });
      }

      // ---- OAuth discovery ----
      if ((p === '/.well-known/oauth-protected-resource' || p === '/.well-known/oauth-protected-resource/mcp') && req.method === 'GET') {
        return sendJson(res, 200, {
          resource: `${base}/mcp`,
          authorization_servers: [base],
          scopes_supported: ['mcp'],
          bearer_methods_supported: ['header'],
        });
      }
      if (p === '/.well-known/oauth-authorization-server' && req.method === 'GET') {
        return sendJson(res, 200, {
          issuer: base,
          authorization_endpoint: `${base}/oauth/authorize`,
          token_endpoint: `${base}/oauth/token`,
          registration_endpoint: `${base}/oauth/register`,
          response_types_supported: ['code'],
          grant_types_supported: ['authorization_code', 'refresh_token'],
          token_endpoint_auth_methods_supported: ['none'],
          code_challenge_methods_supported: ['S256'],
          scopes_supported: ['mcp'],
          resource_indicators_supported: true,
          client_id_metadata_document_supported: false,
        });
      }
      if (p === '/oauth/register' && req.method === 'POST') {
        const body = await readJsonBody(req);
        const client = oauth.registerClient({ redirect_uris: body.redirect_uris, client_name: body.client_name });
        oauthLog('register', { client: client.client_id.slice(0, 8), name: client.client_name, redirect: client.redirect_uris[0], ua: String(req.headers['user-agent'] || '').slice(0, 100) });
        return sendJson(res, 201, client);
      }
      if (p === '/oauth/authorize' && req.method === 'GET') {
        const q = url.searchParams;
        const clientId = q.get('client_id') || '';
        const redirectUri = q.get('redirect_uri') || '';
        const challengeStr = q.get('code_challenge') || '';
        const method = q.get('code_challenge_method') || '';
        const state = q.get('state') || '';
        const resource = q.get('resource') || '';
        const scope = q.get('scope') || 'mcp';
        const client = oauth.getClient(clientId);
        const errors = [];
        if (!client) errors.push('Unknown client_id (dynamic registration required first).');
        if (client && !client.redirect_uris.includes(redirectUri)) errors.push('redirect_uri is not registered.');
        try{oauth.checkRequest({client_id:clientId,redirect_uri:redirectUri,code_challenge:challengeStr,code_challenge_method:method,resource,scope});if(q.get('response_type')!=='code')throw Error('response_type must be code');}catch(e){errors.push(e.message);}
        oauthLog('authorize', { client: String(clientId).slice(0, 8), challenge: !!challengeStr, errors, ua: String(req.headers['user-agent'] || '').slice(0, 100) });
        if (errors.length) return sendHtml(res, 400, `<h1>OAuth error</h1><ul>${errors.map((e) => `<li>${esc(e)}</li>`).join('')}</ul>`);
        const html = `<!doctype html><html><head><meta charset="utf-8"><title>Authorize Universal PC MCP</title>
<style>body{font-family:Segoe UI,Arial,sans-serif;background:#0f1115;color:#e6e6e6;max-width:560px;margin:60px auto;padding:0 20px}
input{width:100%;padding:10px;margin:8px 0;background:#171a21;border:1px solid #2b3038;color:#e6e6e6;border-radius:6px}
button{background:#3b82f6;color:#fff;border:0;padding:10px 18px;border-radius:6px;cursor:pointer}
code{background:#171a21;padding:2px 6px;border-radius:4px}.muted{color:#8a93a3;font-size:13px}</style></head>
<body><h1>Authorize Universal PC MCP</h1>
<p>Client: <b>${esc(client.client_name)}</b> (<code>${esc(clientId)}</code>)</p>
<p>Redirect: <code>${esc(redirectUri)}</code></p>
<p class="muted">This grants the configured OAuth tool profile. Full-access mode runs with the workstation user's privileges. Only approve a request you initiated.</p>
<form method="post" action="/oauth/approve">
<input type="hidden" name="client_id" value="${esc(clientId)}">
<input type="hidden" name="redirect_uri" value="${esc(redirectUri)}">
<input type="hidden" name="code_challenge" value="${esc(challengeStr)}">
<input type="hidden" name="code_challenge_method" value="S256">
<input type="hidden" name="state" value="${esc(state)}">
<input type="hidden" name="resource" value="${esc(resource)}">
<input type="hidden" name="scope" value="${esc(scope)}">
<label>Owner token (from <code>secrets\\token.txt</code> or the panel)</label>
<input type="password" name="owner_token" autocomplete="off" required>
<button type="submit">Approve</button>
</form></body></html>`;
        return sendHtml(res, 200, html);
      }
      if (p === '/oauth/approve' && req.method === 'POST') {
        const ip = req.socket.remoteAddress || 'unknown';
        const now = Date.now();
        for(const [key,value] of approvalAttempts)if(value.reset<now)approvalAttempts.delete(key);
        if(!approvalAttempts.has(ip)&&approvalAttempts.size>=1024)return sendHtml(res,429,'Too many attempts');
        const rec = approvalAttempts.get(ip) || { count: 0, reset: now + 60000 };
        if (now > rec.reset) { rec.count = 0; rec.reset = now + 60000; }
        rec.count++;
        approvalAttempts.set(ip, rec);
        if (rec.count > 20) return sendHtml(res, 429, '<h1>Too many attempts</h1>');
        const form = readFormBody(await readBody(req, 1024 * 1024));
        const ownerOk = ctx.security.verifyBearer('Bearer '+String(form.owner_token||''));
        oauthLog('approve', { ok: ownerOk, client: String(form.client_id || '').slice(0, 8), ip: req.socket.remoteAddress, ua: String(req.headers['user-agent'] || '').slice(0, 100) });
        if (!ownerOk) {
          return sendHtml(res, 403, '<h1>Invalid owner token</h1><p>Authorization denied.</p>');
        }
        try {
          const code = oauth.createCode({
            client_id: form.client_id,
            redirect_uri: form.redirect_uri,
            code_challenge: form.code_challenge,
            code_challenge_method: form.code_challenge_method,
            resource: form.resource,
            scope: form.scope,
          });
          const location = appendQuery(form.redirect_uri, { code, state: form.state || null });
          res.writeHead(302, { location });
          return res.end();
        } catch (e) {
          return sendHtml(res, 400, `<h1>Authorization failed</h1><p>${esc(e.message)}</p>`);
        }
      }
      if (p === '/oauth/token' && req.method === 'POST') {
        const raw = await readBody(req, 1024 * 1024);
        const ct = String(req.headers['content-type'] || '');
        const body = ct.includes('application/json') ? JSON.parse(raw.toString('utf8') || '{}') : readFormBody(raw);
        try {
          if (body.grant_type === 'authorization_code') {
            const tok = oauth.exchangeCode({
              code: body.code, client_id: body.client_id, redirect_uri: body.redirect_uri, code_verifier: body.code_verifier,resource:body.resource,
            });
            oauthLog('token', { grant_type: body.grant_type, ok: true, client: String(body.client_id || '').slice(0, 8) });
            return sendJson(res, 200, tok, { 'cache-control': 'no-store', pragma: 'no-cache' });
          }
          if (body.grant_type === 'refresh_token') {
            const tok = oauth.refresh({ refresh_token: body.refresh_token, client_id: body.client_id,resource:body.resource });
            oauthLog('token', { grant_type: body.grant_type, ok: true, client: String(body.client_id || '').slice(0, 8) });
            return sendJson(res, 200, tok, { 'cache-control': 'no-store', pragma: 'no-cache' });
          }
          oauthLog('token', { grant_type: body.grant_type, ok: false, error: 'unsupported_grant_type' });
          return sendJson(res, 400, { error: 'unsupported_grant_type' });
        } catch (e) {
          oauthLog('token', { grant_type: body.grant_type, ok: false, error: e.message, client: String(body.client_id || '').slice(0, 8) });
          return sendJson(res, 400, { error: 'invalid_grant', error_description: e.message });
        }
      }

      // ---- Control panel API ----
      if (p === '/api/status' && req.method === 'GET') {
        if (!panelAuthorized(req)) return sendJson(res, 401, { error: 'unauthorized' });
        return sendJson(res, 200, {
          server: {
            name: 'Universal PC MCP', version: VERSION, pid: process.pid, uptime_sec: Math.round((Date.now() - registry.startedAt) / 1000),
            transport: 'http', host, port, stop_active: ctx.security.stopped(), tools: registry.tools.size,
            memory_mb: Math.round(process.memoryUsage().rss / 1024 / 1024), node: process.version,
          },
          oauth: oauth.stats(),
          tasks: ctx.tasks.summary(),
          terminals: ctx.terminals.list().length,
          browser_running: !!ctx.browser?.context,
          roots: ctx.security.roots,
          protected: ctx.config.protectedWritePaths || [],
          deny_read: ctx.config.denyReadPaths || [],
        });
      }
      if (p === '/api/tasks' && req.method === 'GET') {
        if (!panelAuthorized(req)) return sendJson(res, 401, { error: 'unauthorized' });
        return sendJson(res, 200, { tasks: ctx.tasks.list({ limit: 100 }) });
      }
      if (p === '/api/logs' && req.method === 'GET') {
        if (!panelAuthorized(req)) return sendJson(res, 401, { error: 'unauthorized' });
        const limit = Math.min(Number(url.searchParams.get('limit')) || 100, 1000);
        return sendJson(res, 200, ctx.security.readAuditTail(limit, 0));
      }
      if (p === '/api/metrics' && req.method === 'GET') {
        if (!panelAuthorized(req)) return sendJson(res, 401, { error: 'unauthorized' });
        return sendJson(res, 200, registry.metricsSnapshot());
      }
      if (p === '/api/server/stop' && req.method === 'POST') {
        if (!panelAuthorized(req)) return sendJson(res, 401, { error: 'unauthorized' });
        ctx.security.audit({ tool: 'panel.server_stop', args: {}, ok: true });
        sendJson(res, 200, { stopping: true, note: 'Detached background tasks keep running.' });
        setTimeout(async () => {
          const name = port === Number(ctx.config.port || 7331) ? 'server.pid' : `server-${port}.pid`;
          try { fs.unlinkSync(path.join(PKG_ROOT, 'state', name)); } catch { /* ignore */ }
          try { await close(); } catch { /* ignore */ }
          process.exit(0);
        }, 400);
        return;
      }
      if (p === '/api/stop' && req.method === 'POST') {
        if (!panelAuthorized(req)) return sendJson(res, 401, { error: 'unauthorized' });
        return sendJson(res, 200, await ctx.stopAll());
      }
      if (p === '/api/clear-stop' && req.method === 'POST') {
        if (!panelAuthorized(req)) return sendJson(res, 401, { error: 'unauthorized' });
        ctx.security.setStop(false);
        return sendJson(res, 200, { stop_active: false });
      }
      if (p === '/api/roots' && req.method === 'POST') {
        if (!panelAuthorized(req)) return sendJson(res, 401, { error: 'unauthorized' });
        const body = await readJsonBody(req);
        try {
          const roots = ctx.security.updateRoots(body.roots || []);
          ctx.config = ctx.security.config;
          ctx.security.audit({ tool: 'panel.update_roots', args: { roots }, ok: true });
          return sendJson(res, 200, { roots });
        } catch (e) {
          return sendJson(res, 400, { error: e.message, code: e.code || 'INVALID_PARAMS' });
        }
      }
      if (p === '/api/token/rotate' && req.method === 'POST') {
        if (!panelAuthorized(req)) return sendJson(res, 401, { error: 'unauthorized' });
        const t = ctx.security.rotateToken();
        oauth.revokeAll();
        for(const entry of sessions.values())try{await entry.transport.close()}catch{}
        sessions.clear();
        ctx.security.audit({ tool: 'panel.rotate_token', args: {}, ok: true });
        return sendJson(res, 200, { token: t, warning: 'Store it now; it is not shown again.' });
      }

      // ---- MCP endpoint ----
      if (p === '/mcp') {
        if (req.method !== 'POST' && req.method !== 'GET' && req.method !== 'DELETE') {
          return sendJson(res, 405, { error: 'method_not_allowed' });
        }
        const authKind = isAuthorized(req);
        oauthLog('mcp', { method: req.method, authorized: !!authKind, kind: authKind?.kind || 'none', ua: String(req.headers['user-agent'] || '').slice(0, 100) });
        if (!authKind) return challenge(res, req);
        let parsedBody;
        if (req.method === 'POST') {
          const raw = await readBody(req);
          if (raw.length) {
            try { parsedBody = JSON.parse(raw.toString('utf8')); } catch {
              return sendJson(res, 400, { jsonrpc: '2.0', error: { code: -32700, message: 'Parse error' }, id: null });
            }
          }
        }
        return await handleMcp(req,res,parsedBody,authKind);
      }

      if (p === '/' || p === '/panel' || p === '/panel/') {
        const file = path.join(PKG_ROOT, 'panel', 'index.html');
        if (fs.existsSync(file)) return sendHtml(res, 200, fs.readFileSync(file, 'utf8'));
        return sendHtml(res, 404, '<h1>Panel not found</h1>');
      }

      return sendJson(res, 404, { error: 'not_found', path: p });
    } catch (e) {
      if (!res.headersSent) sendJson(res, 500, { error: 'internal_error', message: String(e.message || e) });
      else res.end();
    }
  });

  server.requestTimeout=30000;server.headersTimeout=10000;server.maxHeadersCount=64;
  await new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(port,host,()=>{
      try{
        const actual=server.address().port;
        base=base||canonicalBase('http://'+(host==='::1'?'[::1]':host)+':'+actual);
        oauth=new OAuthStore({file:opts.oauthFile,resource:base+'/mcp'});
        ctx.oauthEnabled=true;ctx.oauth=oauth;resolve();
      }catch(e){server.close();reject(e);}
    });
  });

  const close = async () => {
    for (const t of sessions.values()) { try { await t.transport.close(); } catch { /* ignore */ } }
    sessions.clear();
    await new Promise((resolve) => server.close(() => resolve()));
  };

  return {server,close,url:base,oauth};
}