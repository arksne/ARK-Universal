// Universal PC MCP - security core: config, bearer auth, path sandbox, audit, kill switch
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import {
  PKG_ROOT, STATE_DIR, ensureDirSync, readJsonSync, writeJsonAtomicSync,
  nowIso, err, isSubPath, expandUserPath, redact,
} from './util.js';

const CONFIG_PATH = path.join(PKG_ROOT, 'config.json');
const SECRETS_DIR = path.join(PKG_ROOT, 'secrets');
const TOKEN_PATH = path.join(SECRETS_DIR, 'token.txt');
const AUDIT_PATH = path.join(STATE_DIR, 'audit.jsonl');

function realpathDeep(p) {
  let cur = p;
  const rest = [];
  for (let i = 0; i < 64; i++) {
    try {
      const real = fs.realpathSync.native(cur);
      return rest.length ? path.join(real, ...rest) : real;
    } catch {
      const parent = path.dirname(cur);
      if (parent === cur) return p;
      rest.unshift(path.basename(cur));
      cur = parent;
    }
  }
  return p;
}

function normForCompare(p) {
  return path.resolve(p).replace(/\//g, '\\').replace(/\\+$/, '').toLowerCase();
}

export class Security {
  constructor(configPath = CONFIG_PATH) {
    this.configPath = configPath;
    this.config = readJsonSync(configPath, null);
    if (!this.config) throw new Error(`config.json not found or invalid at ${configPath}`);
    ensureDirSync(STATE_DIR);
    ensureDirSync(SECRETS_DIR);
    this.stopFile = path.join(STATE_DIR, 'STOP');
    this.token = this.loadToken();
    this.roots = [];
    this.reloadRoots();
  }

  reloadRoots() {
    this.roots = (this.config.roots || []).map((r) => path.resolve(expandUserPath(r)));
    this.rootPaths = this.roots.map((r) => realpathDeep(r));
  }

  saveConfig() {
    writeJsonAtomicSync(this.configPath, this.config);
    this.reloadRoots();
  }

  loadToken() {
    try {
      const t = fs.readFileSync(TOKEN_PATH, 'utf8').trim();
      if (t) return t;
    } catch { /* create below */ }
    const t = crypto.randomBytes(32).toString('hex');
    fs.writeFileSync(TOKEN_PATH, `${t}\n`, { encoding: 'utf8', mode: 0o600 });
    return t;
  }

  rotateToken() {
    const t = crypto.randomBytes(32).toString('hex');
    fs.writeFileSync(TOKEN_PATH, `${t}\n`, { encoding: 'utf8', mode: 0o600 });
    this.token = t;
    return t;
  }

  verifyBearer(header) {
    if (typeof header !== 'string') return false;
    const m = /^Bearer\s+(\S+)$/i.exec(header.trim());
    if (!m) return false;
    const a = Buffer.from(m[1], 'utf8');
    const b = Buffer.from(this.token, 'utf8');
    return a.length === b.length && crypto.timingSafeEqual(a, b);
  }

  stopped() { return fs.existsSync(this.stopFile); }
  setStop(on = true) {
    if (on) fs.writeFileSync(this.stopFile, nowIso(), 'utf8');
    else { try { fs.unlinkSync(this.stopFile); } catch { /* already off */ } }
  }

  audit(entry) {
    if (!(this.config.audit && this.config.audit.enabled)) return;
    try {
      ensureDirSync(STATE_DIR);
      const maxBytes = Number(this.config.audit.maxBytes) || 8 * 1024 * 1024;
      try {
        const st = fs.statSync(AUDIT_PATH);
        if (st.size > maxBytes) {
          const rotated = `${AUDIT_PATH}.${Date.now()}.old`;
          fs.renameSync(AUDIT_PATH, rotated);
          const dir = path.dirname(AUDIT_PATH);
          const olds = fs.readdirSync(dir).filter((f) => f.startsWith('audit.jsonl.') && f.endsWith('.old')).sort();
          while (olds.length > 3) fs.unlinkSync(path.join(dir, olds.shift()));
        }
      } catch { /* no log yet */ }
      const line = JSON.stringify({ ts: nowIso(), pid: process.pid, ...redact(entry) });
      fs.appendFileSync(AUDIT_PATH, line + '\n', 'utf8');
    } catch { /* auditing must never break a tool call */ }
  }

  readAuditTail(limit = 100, offset = 0) {
    try {
      const lines = fs.readFileSync(AUDIT_PATH, 'utf8').trim().split(/\r?\n/).filter(Boolean);
      const slice = lines.slice(Math.max(0, lines.length - limit - offset), lines.length - offset);
      return { total: lines.length, entries: slice.map((l) => { try { return JSON.parse(l); } catch { return { raw: l }; } }) };
    } catch { return { total: 0, entries: [] }; }
  }

  assertInRoots(absPath) {
    const real = realpathDeep(absPath);
    for (const root of this.rootPaths) {
      if (isSubPath(normForCompare(real), normForCompare(root))) return real;
    }
    throw err('PATH_OUTSIDE_ROOTS', `Path is outside allowed roots: ${absPath}. Allowed roots: ${this.roots.join('; ')}`);
  }

  assertNotDenied(absPath, mode) {
    const n = normForCompare(absPath);
    const list = mode === 'read'
      ? [...(this.config.denyReadPaths || [])]
      : [...(this.config.denyReadPaths || [])];
    for (const d of list) {
      const dn = normForCompare(expandUserPath(d));
      if (n === dn || n.startsWith(dn + '\\')) {
        throw err('PATH_DENIED', `Access to protected path is denied: ${absPath}`);
      }
    }
  }

  assertWritable(absPath) {
    if (this.config.allowSystemWrite) return;
    const n = normForCompare(absPath);
    for (const p of this.config.protectedWritePaths || []) {
      const pn = normForCompare(expandUserPath(p));
      if (n === pn || n.startsWith(pn + '\\')) {
        throw err('PATH_PROTECTED', `Writing to protected system path is not allowed: ${absPath}. Set allowSystemWrite=true in config.json to override.`);
      }
    }
  }

  /** Resolve, expand and validate a path against the sandbox. */
  resolve(rawPath, { write = false, mustExist = false } = {}) {
    if (typeof rawPath !== 'string' || !rawPath.trim()) {
      throw err('INVALID_PATH', 'path must be a non-empty string');
    }
    const expanded = expandUserPath(rawPath);
    const abs = path.resolve(expanded);
    if (abs.startsWith('\\\\?\\') || abs.startsWith('\\\\.\\')) {
      throw err('INVALID_PATH', 'Windows device paths are not allowed');
    }
    this.assertInRoots(abs);
    this.assertNotDenied(abs, write ? 'write' : 'read');
    if (write) this.assertWritable(abs);
    if (mustExist) {
      let exists = false;
      try { exists = fs.existsSync(abs); } catch { exists = false; }
      if (!exists) throw err('NOT_FOUND', `Path does not exist: ${abs}`);
    }
    return abs;
  }

  resolveDir(rawPath, opts = {}) {
    const abs = this.resolve(rawPath, { mustExist: true, ...opts });
    let st;
    try { st = fs.statSync(abs); } catch { st = null; }
    if (!st || !st.isDirectory()) throw err('NOT_A_DIRECTORY', `Not a directory: ${abs}`);
    return abs;
  }

  updateRoots(roots) {
    if (!Array.isArray(roots) || roots.length === 0) throw err('INVALID_PARAMS', 'roots must be a non-empty array');
    const normalized = roots.map((r) => {
      if (typeof r !== 'string' || !r.trim()) throw err('INVALID_PARAMS', 'each root must be a non-empty string');
      const abs = path.resolve(expandUserPath(r));
      if (!fs.existsSync(abs)) throw err('NOT_FOUND', `Root does not exist: ${abs}`);
      return abs;
    });
    this.config.roots = normalized;
    this.saveConfig();
    return this.roots;
  }
}