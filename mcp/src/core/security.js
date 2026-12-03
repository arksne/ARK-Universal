// Universal PC MCP - security core: config, bearer auth, path sandbox, audit, kill switch
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import {
  PKG_ROOT, STATE_DIR, ensureDirSync, readJsonSync, writeJsonAtomicSync,
  nowIso, err, isSubPath, expandUserPath,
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
    } catch (e) {
      if(e.code!=='ENOENT')throw err('INVALID_PATH','Cannot resolve path safely');
      try { if(fs.lstatSync(cur).isSymbolicLink())throw err('INVALID_PATH','Broken link'); } catch (x) { if(x.code!=='ENOENT')throw x; }
      const parent = path.dirname(cur);
      if (parent === cur) throw err('INVALID_PATH','Unresolved path root');
      rest.unshift(path.basename(cur));
      cur = parent;
    }
  }
  throw err('INVALID_PATH','Path resolution depth exceeded');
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
    this.auditPath=AUDIT_PATH;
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
    const auditPath=this.auditPath||AUDIT_PATH;
    try {
      ensureDirSync(path.dirname(auditPath));
      const maxBytes = Number(this.config.audit.maxBytes) || 8 * 1024 * 1024;
      try {
        const st = fs.statSync(auditPath);
        if (st.size > maxBytes) {
          const rotated = `${auditPath}.${Date.now()}.old`;
          fs.renameSync(auditPath, rotated);
          const dir = path.dirname(auditPath);
          const olds = fs.readdirSync(dir).filter((f) => f.startsWith('audit.jsonl.') && f.endsWith('.old')).sort();
          while (olds.length > 3) fs.unlinkSync(path.join(dir, olds.shift()));
        }
      } catch { /* no log yet */ }
      const line = JSON.stringify({ts:nowIso(),pid:process.pid,tool:String(entry.tool||'').slice(0,120),ok:entry.ok===true,error_code:typeof entry.error_code==='string'&&/^[A-Z0-9_]{1,80}$/.test(entry.error_code)?entry.error_code:null,duration_ms:entry.duration_ms||0});
      fs.appendFileSync(auditPath, line + '\n', 'utf8');
    } catch { /* auditing must never break a tool call */ }
  }

  readAuditTail(limit = 100, offset = 0) {
    const auditPath=this.auditPath||AUDIT_PATH;
    try {
      const lines = fs.readFileSync(auditPath, 'utf8').trim().split(/\r?\n/).filter(Boolean);
      const slice = lines.slice(Math.max(0, lines.length - limit - offset), lines.length - offset);
      return {total:lines.length,entries:slice.flatMap(l=>{try{const e=JSON.parse(l);return [{ts:e.ts,pid:e.pid,tool:e.tool,ok:e.ok===true,error_code:e.error_code,duration_ms:e.duration_ms}];}catch{return [];}})};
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
    const list = [...(this.config.denyReadPaths || []),SECRETS_DIR,STATE_DIR,CONFIG_PATH];
    for (const d of list) {
      const raw=path.resolve(expandUserPath(d));
      const names=[normForCompare(raw),normForCompare(realpathDeep(raw))];
      if(names.some(dn=>n===dn||n.startsWith(dn+'\\')||(mode==='write'&&dn.startsWith(n+'\\')))) {
        throw err('PATH_DENIED', `Access to protected path is denied: ${absPath}`);
      }
    }
  }

  assertWritable(absPath) {
    if (this.config.allowSystemWrite) return;
    const n = normForCompare(absPath);
    for (const p of this.config.protectedWritePaths || []) {
      const raw=path.resolve(expandUserPath(p));
      const names=[normForCompare(raw),normForCompare(realpathDeep(raw))];
      if(names.some(pn=>n===pn||n.startsWith(pn+'\\')||pn.startsWith(n+'\\'))) {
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
    // Reject device/UNC paths, ADS, DOS devices and Win32 ambiguous components.
    if (expanded.includes('\0') || /^[\\/]{2}/.test(expanded) || /^[a-z]:[^\\/]/i.test(expanded) || expanded.replace(/^[a-z]:/i,'').includes(':') ||
        expanded.split(/[\\/]/).some(c=>c!=='.'&&c!=='..'&&(/[. ]$/.test(c)||/^(con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\.|$)/i.test(c)))) throw err('INVALID_PATH','Ambiguous or device path');
    const abs = path.resolve(expanded);
    const real = this.assertInRoots(abs);
    this.assertNotDenied(abs, write ? 'write' : 'read');
    this.assertNotDenied(real, write ? 'write' : 'read');
    if (write) { this.assertWritable(abs);this.assertWritable(real); }
    if (mustExist && !fs.existsSync(real)) throw err('NOT_FOUND','Path does not exist');
    if(fs.existsSync(real)){const st=fs.statSync(real);if(st.isFile()&&st.nlink>1)throw err('PATH_DENIED','Hardlinked file is not supported');}
    return real;
  }

  // For bulk file tools: fail closed if any descendant is protected or a link.
  assertTree(rawPath,{write=false,maxEntries=20000}={}) {
    const root=this.resolve(rawPath,{write,mustExist:true});
    const stack=[root];let count=0;
    while(stack.length){
      const p=stack.pop();
      if(++count>maxEntries)throw err('PATH_BUDGET','Tree entry budget exceeded');
      this.resolve(p,{write,mustExist:true});
      const st=fs.lstatSync(p);
      if(st.isSymbolicLink() || (st.isFile()&&st.nlink>1))throw err('PATH_DENIED','Linked tree entries are not supported');
      if(st.isDirectory())for(const name of fs.readdirSync(p))stack.push(path.join(p,name));
    }
    return root;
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