// Universal PC MCP - shared utilities
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import crypto from 'node:crypto';
import { spawn, spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

export const PKG_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
export const IS_WIN = process.platform === 'win32';
export const NATIVE_DIR = path.join(PKG_ROOT, 'src', 'native');
export const STATE_DIR = path.join(PKG_ROOT, 'state');
export const PWSH = process.env.UPCM_PWSH || 'pwsh';
export const VERSION = '3.0.0-rc.1';

export class ToolError extends Error {
  constructor(code, message, extra = {}) {
    super(message);
    this.name = 'ToolError';
    this.code = code;
    this.extra = extra;
  }
}
export const err = (code, message, extra) => new ToolError(code, message, extra);

export const nowIso = () => new Date().toISOString();
export const uid = (p = 'id') => `${p}_${Date.now().toString(36)}_${crypto.randomBytes(4).toString('hex')}`;

export function ensureDirSync(p) { fs.mkdirSync(p, { recursive: true }); }
export async function ensureDir(p) { await fsp.mkdir(p, { recursive: true }); }

export function readJsonSync(p, dflt = null) {
  try { return JSON.parse(fs.readFileSync(p, 'utf8')); } catch { return dflt; }
}
export async function readJson(p, dflt = null) {
  try { return JSON.parse(await fsp.readFile(p, 'utf8')); } catch { return dflt; }
}
export async function writeJsonAtomic(p, obj) {
  await ensureDir(path.dirname(p));
  const tmp = `${p}.${process.pid}.${crypto.randomUUID()}.tmp`;
  await fsp.writeFile(tmp, JSON.stringify(obj, null, 2), 'utf8');
  await fsp.rename(tmp, p);
}
export function writeJsonAtomicSync(p, obj) {
  ensureDirSync(path.dirname(p));
  const tmp = `${p}.${process.pid}.${crypto.randomUUID()}.tmp`;
  fs.writeFileSync(tmp, JSON.stringify(obj, null, 2), 'utf8');
  fs.renameSync(tmp, p);
}

export async function hashFile(p, algo = 'sha256') {
  return await new Promise((resolve, reject) => {
    const h = crypto.createHash(algo);
    const s = fs.createReadStream(p);
    s.on('data', (d) => h.update(d));
    s.on('error', reject);
    s.on('end', () => resolve(h.digest('hex')));
  });
}

export function hashBuffer(buf, algo = 'sha256') {
  return crypto.createHash(algo).update(buf).digest('hex');
}

export function decodeBuf(buf, enc = 'utf8') {
  if (enc === 'utf8') return buf.toString('utf8');
  try { return new TextDecoder(enc).decode(buf); } catch { return buf.toString('utf8'); }
}

export function killTree(pid) {
  if (!pid) return;
  try {
    if (IS_WIN) {
      spawnSync('taskkill', ['/PID', String(pid), '/T', '/F'], { windowsHide: true, stdio: 'ignore' });
    } else {
      try { process.kill(-pid, 'SIGKILL'); } catch { process.kill(pid, 'SIGKILL'); }
    }
  } catch { /* process already gone */ }
}

/**
 * Spawn a process and collect its output.
 * opts: { cwd, env, timeoutMs, shell, windowsHide, input, encoding, maxBuffer }
 */
export function runProcess(cmd, args = [], opts = {}) {
  const {
    cwd, env, timeoutMs = 0, shell = false, windowsHide = true,
    input = null, encoding = 'utf8', maxBuffer = 8 * 1024 * 1024, detached = false,
  } = opts;
  return new Promise((resolve) => {
    const started = Date.now();
    let child;
    try {
      child = spawn(cmd, args, {
        cwd, shell, windowsHide, detached,
        env: { ...process.env, ...(env || {}) },
        stdio: ['pipe', 'pipe', 'pipe'],
      });
    } catch (e) {
      resolve({ code: -1, stdout: '', stderr: String(e.message || e), durationMs: 0, pid: null, timedOut: false, error: String(e.message || e) });
      return;
    }
    const outChunks = [];
    const errChunks = [];
    let outLen = 0, errLen = 0, killed = false,outTruncated=false,errTruncated=false;
    child.stdout.on('data',d=>{const n=Math.min(d.length,Math.max(0,maxBuffer-outLen));if(n)outChunks.push(d.subarray(0,n));outLen+=n;outTruncated ||= n<d.length;});
    child.stderr.on('data',d=>{const n=Math.min(d.length,Math.max(0,maxBuffer-errLen));if(n)errChunks.push(d.subarray(0,n));errLen+=n;errTruncated ||= n<d.length;});
    const timer = timeoutMs > 0 ? setTimeout(() => { killed = true; killTree(child.pid); }, timeoutMs) : null;
    child.on('error', (e) => {
      if (timer) clearTimeout(timer);
      resolve({
        code: -1, stdout: decodeBuf(Buffer.concat(outChunks), encoding), stderr: String(e.message || e),
        durationMs: Date.now() - started, pid: child.pid ?? null, timedOut: false, error: String(e.message || e),
      });
    });
    child.on('close', (code, signal) => {
      if (timer) clearTimeout(timer);
      resolve({
        code: killed ? -2 : (code ?? -1),
        stdout: decodeBuf(Buffer.concat(outChunks), encoding),
        stderr: decodeBuf(Buffer.concat(errChunks), encoding),
        durationMs: Date.now() - started,
        pid: child.pid ?? null,
        signal: signal || null,
        timedOut: killed,truncated:outTruncated||errTruncated,stdoutTruncated:outTruncated,stderrTruncated:errTruncated,
      });
    });
    try {
      if (input != null) child.stdin.end(input);
      else child.stdin.end();
    } catch { /* stdin closed */ }
  });
}

export function psPath(scriptName) {
  return path.join(NATIVE_DIR, scriptName);
}

/** Run one of the native .ps1 scripts: pwsh -File <script> -Action <action> -PayloadB64 <b64 json> */
export async function psRun(scriptName, action, payload = {}, opts = {}) {
  const b64 = Buffer.from(JSON.stringify(payload ?? {}), 'utf8').toString('base64');
  const res = await runProcess(PWSH, [
    '-NoLogo', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
    '-File', psPath(scriptName), '-Action', action, '-PayloadB64', b64,
  ], { timeoutMs: opts.timeoutMs ?? 120000, windowsHide: true, encoding: 'utf8', env: opts.env });
  if (res.code !== 0) {
    throw err('PS_FAILED', (res.stderr || '').trim() || `PowerShell script ${scriptName}:${action} failed with exit code ${res.code}`, {
      stdout: res.stdout, stderr: res.stderr, exit_code: res.code, duration_ms: res.durationMs,
    });
  }
  const line = res.stdout.trim().split(/\r?\n/).filter(Boolean).pop() || '{}';
  try { return JSON.parse(line); } catch {
    throw err('PS_BAD_OUTPUT', `PowerShell script ${scriptName}:${action} returned non-JSON output`, { stdout: res.stdout, stderr: res.stderr });
  }
}

/** Run an arbitrary PowerShell script (encoded command, avoids quoting problems). */
export async function pwshJson(script, opts = {}) {
  const preamble = "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; try { ";
  const suffix = " } catch { @{ error = $_.Exception.Message; kind='PowerShellError' } | ConvertTo-Json -Depth 12 -Compress }";
  const full = preamble + script + suffix;
  const enc = Buffer.from(full, 'utf16le').toString('base64');
  const res = await runProcess(PWSH, [
    '-NoLogo', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', enc,
  ], { timeoutMs: opts.timeoutMs ?? 60000, windowsHide: true, encoding: 'utf8' });
  if (res.code !== 0) {
    throw err('PS_FAILED', (res.stderr || '').trim() || `PowerShell failed with exit code ${res.code}`, {
      stdout: res.stdout, stderr: res.stderr, exit_code: res.code, duration_ms: res.durationMs,
    });
  }
  const text = res.stdout.trim();
  if (!text) return {};
  try { return JSON.parse(text.split(/\r?\n/).filter(Boolean).pop()); } catch {
    throw err('PS_BAD_OUTPUT', 'PowerShell returned non-JSON output', { stdout: res.stdout, stderr: res.stderr });
  }
}

/** Run an ad-hoc PowerShell script body that receives $p (hashtable from payload). */
export async function pwshPayload(scriptBody, payload = {}, opts = {}) {
  const b64 = Buffer.from(JSON.stringify(payload ?? {}), 'utf8').toString('base64');
  const full = `$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; $p=@{}; try { $raw=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('${b64}')); if($raw -and $raw.Trim() -ne '{}'){ $o=$raw|ConvertFrom-Json; foreach($x in $o.PSObject.Properties){ $p[$x.Name]=$x.Value } } } catch {}; try { ${scriptBody} } catch { @{ ok=$false; error=$_.Exception.Message } | ConvertTo-Json -Depth 10 -Compress }`;
  const enc = Buffer.from(full, 'utf16le').toString('base64');
  const res = await runProcess(PWSH, ['-NoLogo', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', enc], {
    timeoutMs: opts.timeoutMs ?? 120000, windowsHide: true, encoding: 'utf8',
  });
  if (res.code !== 0) {
    throw err('PS_FAILED', (res.stderr || '').trim() || `PowerShell script failed with exit code ${res.code}`, { stdout: res.stdout, stderr: res.stderr, exit_code: res.code });
  }
  const text = res.stdout.trim();
  if (!text) return { ok: true };
  try { return JSON.parse(text.split(/\r?\n/).filter(Boolean).pop()); } catch {
    throw err('PS_BAD_OUTPUT', 'PowerShell returned non-JSON output', { stdout: res.stdout, stderr: res.stderr });
  }
}

/** Truncate a string to maxBytes of UTF-8 without cutting a code point in half. */
export function truncateUtf8(text, maxBytes) {
  const buf = Buffer.from(text, 'utf8');
  if (buf.length <= maxBytes) return { text, truncated: false, bytes: buf.length };
  let cut = maxBytes;
  while (cut > 0 && (buf[cut] & 0xc0) === 0x80) cut--;
  return { text: buf.subarray(0, cut).toString('utf8'), truncated: true, bytes: cut };
}

/** Page a text by lines (1-based offset, next_cursor is the next line number as string). */
export function paginateLines(text, offset = 1, limit = 2000) {
  const lines = text.split(/\r?\n/);
  const total = lines.length;
  const start = Math.max(1, Math.min(Number(offset) || 1, total + 1));
  const lim = Math.max(1, Number(limit) || 2000);
  const slice = lines.slice(start - 1, start - 1 + lim);
  const last = start - 1 + slice.length;
  const truncated = last < total;
  return { text: slice.join('\n'), total_lines: total, start_line: start, end_line: last, truncated, next_cursor: truncated ? String(last + 1) : null };
}

export function expandUserPath(p) {
  if (typeof p !== 'string') return p;
  let s = p.trim();
  if (s === '~') return os.homedir();
  if (s.startsWith('~/') || s.startsWith('~\\')) return path.join(os.homedir(), s.slice(2));
  return s.replace(/%([^%]+)%/g, (m, k) => (process.env[k] != null ? process.env[k] : m));
}

export function isSubPath(child, parent) {
  const rel = path.relative(parent, child);
  return rel === '' || (!rel.startsWith('..') && !path.isAbsolute(rel));
}

export function sleep(ms) { return new Promise((r) => setTimeout(r, ms)); }

export function sanitizeForJson(value, depth = 0) {
  if (depth > 8) return '[deep]';
  if (value == null) return value;
  const t = typeof value;
  if (t === 'string' || t === 'number' || t === 'boolean') return value;
  if (t === 'bigint') return value.toString();
  if (t === 'function') return '[function]';
  if (Buffer.isBuffer(value)) return `[Buffer ${value.length} bytes]`;
  if (Array.isArray(value)) return value.map((v) => sanitizeForJson(v, depth + 1));
  if (t === 'object') {
    const out = {};
    for (const [k, v] of Object.entries(value)) {
      if (v === undefined) continue;
      out[k] = sanitizeForJson(v, depth + 1);
    }
    return out;
  }
  return String(value);
}

export function redact(obj) {
  const SECRET_KEY = /(token|password|passwd|secret|api[_-]?key|authorization|cookie|credential)/i;
  const walk = (v, depth = 0) => {
    if (depth > 6 || v == null) return v;
    if (Array.isArray(v)) return v.map((x) => walk(x, depth + 1));
    if (typeof v === 'object') {
      const o = {};
      for (const [k, val] of Object.entries(v)) {
        o[k] = SECRET_KEY.test(k) ? '***redacted***' : walk(val, depth + 1);
      }
      return o;
    }
    if (typeof v === 'string' && v.length > 500) return v.slice(0, 500) + '...';
    return v;
  };
  return walk(obj);
}