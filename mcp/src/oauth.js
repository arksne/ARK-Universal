// Universal PC MCP - minimal OAuth 2.1 authorization server (PKCE S256, DCR)
// ChatGPT custom connectors only support OAuth or no auth; a bearer token typed
// into the connector UI is not available.
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { STATE_DIR, ensureDirSync, readJsonSync, writeJsonAtomicSync, nowIso, err } from './core/util.js';

const ACCESS_TTL_SEC = 3600;
const REFRESH_TTL_SEC = 30 * 24 * 3600;
const CODE_TTL_SEC = 600;

function b64url(buf) { return Buffer.from(buf).toString('base64url'); }

export class OAuthStore {
  constructor() {
    this.file = path.join(STATE_DIR, 'oauth.json');
    ensureDirSync(STATE_DIR);
    this.data = readJsonSync(this.file, null) || { clients: {}, codes: {}, tokens: {}, refresh: {} };
    this.prune();
  }

  save() { writeJsonAtomicSync(this.file, this.data); }

  prune() {
    const now = Date.now();
    let changed = false;
    for (const [k, v] of Object.entries(this.data.codes)) if (v.expires_at < now) { delete this.data.codes[k]; changed = true; }
    for (const [k, v] of Object.entries(this.data.tokens)) if (v.expires_at < now) { delete this.data.tokens[k]; changed = true; }
    for (const [k, v] of Object.entries(this.data.refresh)) if (v.expires_at < now) { delete this.data.refresh[k]; changed = true; }
    if (changed) this.save();
  }

  registerClient({ redirect_uris, client_name }) {
    if (!Array.isArray(redirect_uris) || !redirect_uris.length) throw err('INVALID_PARAMS', 'redirect_uris must be a non-empty array');
    for (const u of redirect_uris) {
      let parsed;
      try { parsed = new URL(String(u)); } catch { throw err('INVALID_PARAMS', `Invalid redirect_uri: ${u}`); }
      const local = ['localhost', '127.0.0.1'].includes(parsed.hostname);
      if (parsed.protocol !== 'https:' && !(parsed.protocol === 'http:' && local)) {
        throw err('INVALID_PARAMS', `redirect_uri must be https or localhost: ${u}`);
      }
    }
    const client_id = crypto.randomUUID();
    this.data.clients[client_id] = {
      client_id,
      client_name: String(client_name || 'MCP client').slice(0, 120),
      redirect_uris: redirect_uris.map(String),
      token_endpoint_auth_method: 'none',
      grant_types: ['authorization_code', 'refresh_token'],
      response_types: ['code'],
      created_at: nowIso(),
    };
    this.save();
    return this.data.clients[client_id];
  }

  getClient(id) { return this.data.clients[id] || null; }

  createCode({ client_id, redirect_uri, code_challenge, code_challenge_method, resource, scope }) {
    const client = this.getClient(client_id);
    if (!client) throw err('INVALID_CLIENT', 'Unknown client_id');
    if (!client.redirect_uris.includes(redirect_uri)) throw err('INVALID_REQUEST', 'redirect_uri is not registered for this client');
    if (!code_challenge || code_challenge_method !== 'S256') throw err('INVALID_REQUEST', 'PKCE S256 code_challenge is required');
    const code = crypto.randomBytes(24).toString('hex');
    this.data.codes[code] = {
      code, client_id, redirect_uri, code_challenge, code_challenge_method,
      resource: resource || null, scope: scope || 'mcp',
      expires_at: Date.now() + CODE_TTL_SEC * 1000, created_at: nowIso(),
    };
    this.save();
    return code;
  }

  exchangeCode({ code, client_id, redirect_uri, code_verifier }) {
    this.prune();
    const rec = this.data.codes[code];
    if (!rec) throw err('INVALID_GRANT', 'Unknown or expired authorization code');
    delete this.data.codes[code];
    this.save();
    if (client_id && rec.client_id !== client_id) throw err('INVALID_GRANT', 'client_id mismatch');
    if (redirect_uri && rec.redirect_uri !== redirect_uri) throw err('INVALID_GRANT', 'redirect_uri mismatch');
    if (!code_verifier) throw err('INVALID_GRANT', 'code_verifier is required');
    const challenge = b64url(crypto.createHash('sha256').update(String(code_verifier)).digest());
    if (challenge !== rec.code_challenge) throw err('INVALID_GRANT', 'PKCE verification failed');
    return this.issueToken({ client_id: rec.client_id, scope: rec.scope, resource: rec.resource });
  }

  issueToken({ client_id, scope = 'mcp', resource = null }) {
    const access_token = crypto.randomBytes(32).toString('hex');
    const refresh_token = crypto.randomBytes(32).toString('hex');
    this.data.tokens[access_token] = {
      access_token, client_id, scope, resource,
      expires_at: Date.now() + ACCESS_TTL_SEC * 1000, created_at: nowIso(),
    };
    this.data.refresh[refresh_token] = {
      refresh_token, client_id, scope, resource,
      expires_at: Date.now() + REFRESH_TTL_SEC * 1000, created_at: nowIso(),
    };
    this.save();
    return {
      access_token, token_type: 'Bearer', expires_in: ACCESS_TTL_SEC,
      refresh_token, scope,
    };
  }

  refresh({ refresh_token, client_id }) {
    this.prune();
    const rec = this.data.refresh[refresh_token];
    if (!rec) throw err('INVALID_GRANT', 'Unknown or expired refresh token');
    if (client_id && rec.client_id !== client_id) throw err('INVALID_GRANT', 'client_id mismatch');
    delete this.data.refresh[refresh_token];
    return this.issueToken({ client_id: rec.client_id, scope: rec.scope, resource: rec.resource });
  }

  validate(accessToken) {
    const rec = this.data.tokens[accessToken];
    if (!rec) return null;
    if (rec.expires_at < Date.now()) { delete this.data.tokens[accessToken]; this.save(); return null; }
    return rec;
  }

  stats() {
    this.prune();
    return {
      clients: Object.keys(this.data.clients).length,
      active_tokens: Object.keys(this.data.tokens).length,
      pending_codes: Object.keys(this.data.codes).length,
    };
  }
}