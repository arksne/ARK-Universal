// Universal PC MCP - persistent background task manager
import fs from 'node:fs';
import path from 'node:path';
import { spawn } from 'node:child_process';
import {
  PKG_ROOT, STATE_DIR, ensureDirSync, uid, nowIso, readJsonSync, writeJsonAtomicSync,
  truncateUtf8, err, sleep,
} from './util.js';

export const TASK_DIR = path.join(STATE_DIR, 'tasks');
const RUNNER = path.join(PKG_ROOT, 'src', 'core', 'runner.mjs');

function pidAlive(pid) {
  if (!pid) return false;
  try { process.kill(pid, 0); return true; } catch (e) { return e.code === 'EPERM'; }
}

export class TaskManager {
  constructor({ security, maxOutputBytes = 200000 }) {
    this.security = security;
    this.maxOutputBytes = maxOutputBytes;
    ensureDirSync(TASK_DIR);
    this.tasks = new Map();
    this._load();
  }

  _taskDir(id) { return path.join(TASK_DIR, id); }

  _load() {
    let dirs = [];
    try { dirs = fs.readdirSync(TASK_DIR, { withFileTypes: true }).filter((d) => d.isDirectory()).map((d) => d.name); } catch { return; }
    for (const id of dirs) {
      const meta = readJsonSync(path.join(this._taskDir(id), 'meta.json'), null);
      if (!meta) continue;
      this.tasks.set(id, { meta, waiters: new Set(), canceled: false, paused: false });
      this.refresh(id);
    }
  }

  _save(id) {
    const t = this.tasks.get(id);
    if (!t) return;
    writeJsonAtomicSync(path.join(this._taskDir(id), 'meta.json'), t.meta);
  }

  async start({ command, args = [], cwd = null, shell = false, encoding = 'utf8', name = null, kind = 'command', env = null }) {
    if (!command || typeof command !== 'string') throw err('INVALID_PARAMS', 'command is required');
    const id = uid('t');
    const dir = this._taskDir(id);
    ensureDirSync(dir);
    const meta = {
      id,
      name: name || path.basename(String(command)).slice(0, 80),
      kind,
      command,
      args,
      cwd,
      shell: !!shell,
      encoding,
      status: 'starting',
      pid: null,
      runner_pid: null,
      started_at: nowIso(),
      ended_at: null,
      exit_code: null,
      duration_ms: null,
      error: null,
      stdout_bytes: 0,
      stderr_bytes: 0,
      artifacts: [],
    };
    writeJsonAtomicSync(path.join(dir, 'cmd.json'), { command, args, cwd, shell: !!shell, encoding, env: env || {} });
    this.tasks.set(id, { meta, waiters: new Set(), canceled: false, paused: false });
    this._save(id);

    const runner = spawn(process.execPath, [RUNNER, dir], {
      detached: true,
      stdio: 'ignore',
      windowsHide: true,
      cwd: PKG_ROOT,
      env: { ...process.env, ...(env || {}) },
    });
    runner.unref();
    meta.runner_pid = runner.pid ?? null;
    meta.pid = runner.pid ?? null;
    meta.status = 'running';
    this._save(id);
    return meta;
  }

  get(id) { return this.tasks.get(String(id)) || null; }

  refresh(id) {
    const t = this.tasks.get(id);
    if (!t) return null;
    const dir = this._taskDir(id);
    const exit = readJsonSync(path.join(dir, 'exit.json'), null);
    if (exit) {
      if (t.meta.status === 'running' || t.meta.status === 'starting' || t.meta.status === 'paused') {
        t.meta.ended_at = exit.ended_at || nowIso();
        if (t.canceled) {
          t.meta.status = 'canceled';
        } else if (exit.exit_code === 0) {
          t.meta.status = 'completed';
        } else {
          t.meta.status = 'failed';
        }
        t.meta.exit_code = exit.exit_code ?? null;
        t.meta.error = exit.error || null;
        t.meta.duration_ms = t.meta.started_at && t.meta.ended_at
          ? new Date(t.meta.ended_at).getTime() - new Date(t.meta.started_at).getTime() : null;
        this._save(id);
        for (const w of t.waiters) w(t.meta);
        t.waiters.clear();
      }
    } else if (t.meta.status === 'running' || t.meta.status === 'starting') {
      const childPid = Number(fs.existsSync(path.join(dir, 'pid.txt')) ? fs.readFileSync(path.join(dir, 'pid.txt'), 'utf8').trim() : 0);
      if (childPid) t.meta.pid = childPid;
      const alive = pidAlive(t.meta.runner_pid) || pidAlive(t.meta.pid);
      if (!alive && t.meta.status !== 'canceled') {
        t.meta.status = 'orphaned';
        t.meta.ended_at = nowIso();
        t.meta.error = t.meta.error || 'Process exited without writing a result (server restart or forced kill)';
        this._save(id);
      }
    }
    try {
      const st = fs.statSync(path.join(dir, 'stdout.log'));
      t.meta.stdout_bytes = st.size;
    } catch { /* no output yet */ }
    try {
      const st = fs.statSync(path.join(dir, 'stderr.log'));
      t.meta.stderr_bytes = st.size;
    } catch { /* no output yet */ }
    return t.meta;
  }

  async wait(id, timeoutMs = 0) {
    const t = this.get(id);
    if (!t) throw err('TASK_NOT_FOUND', `Unknown task: ${id}`);
    const deadline = Date.now() + (timeoutMs > 0 ? timeoutMs : 0);
    for (;;) {
      const meta = this.refresh(id);
      if (['completed', 'failed', 'canceled', 'orphaned'].includes(meta.status)) return meta;
      if (timeoutMs > 0 && Date.now() >= deadline) return meta;
      await new Promise((resolve) => {
        const timer = setTimeout(resolve, 200);
        t.waiters.add((m) => { clearTimeout(timer); resolve(m); });
      });
    }
  }

  readOutput(id, stream = 'stdout', offset = 0, limit = null) {
    const t = this.get(id);
    if (!t) throw err('TASK_NOT_FOUND', `Unknown task: ${id}`);
    const file = path.join(this._taskDir(id), stream === 'stderr' ? 'stderr.log' : 'stdout.log');
    let buf;
    try { buf = fs.readFileSync(file); } catch { buf = Buffer.alloc(0); }
    const start = Math.max(0, Number(offset) || 0);
    const max = Math.max(1, Number(limit) || this.maxOutputBytes);
    const slice = buf.subarray(start, start + max);
    const truncated = start + slice.length < buf.length;
    return {
      text: slice.toString('utf8'),
      bytes_total: buf.length,
      offset: start,
      truncated,
      next_cursor: truncated ? String(start + slice.length) : null,
    };
  }

  async cancel(id) {
    const t = this.get(id);
    if (!t) throw err('TASK_NOT_FOUND', `Unknown task: ${id}`);
    if (['completed', 'failed', 'canceled', 'orphaned'].includes(t.meta.status)) {
      return { task_id: id, status: t.meta.status, message: 'Task already finished' };
    }
    t.canceled = true;
    const { killTree } = await import('./util.js');
    if (t.meta.runner_pid) killTree(t.meta.runner_pid);
    if (t.meta.pid && t.meta.pid !== t.meta.runner_pid) killTree(t.meta.pid);
    await sleep(300);
    const dir = this._taskDir(id);
    if (!fs.existsSync(path.join(dir, 'exit.json'))) {
      writeJsonAtomicSync(path.join(dir, 'exit.json'), { exit_code: null, canceled: true, ended_at: nowIso() });
    }
    const meta = this.refresh(id);
    return { task_id: id, status: meta.status, exit_code: meta.exit_code };
  }

  async pause(id) {
    const t = this.refresh(id);
    if (!t) throw err('TASK_NOT_FOUND', `Unknown task: ${id}`);
    if (t.status !== 'running') throw err('TASK_NOT_RUNNING', `Task ${id} is ${t.status}, cannot pause`);
    const { psRun } = await import('./util.js');
    const target = Number(fs.existsSync(path.join(this._taskDir(id), 'pid.txt'))
      ? fs.readFileSync(path.join(this._taskDir(id), 'pid.txt'), 'utf8').trim() : t.pid);
    if (!target) throw err('TASK_NO_PID', 'Task has no process id');
    const r = await psRun('proc.ps1', 'suspend', { pid: target });
    if (!r.ok) throw err('PAUSE_FAILED', r.error || 'Suspend failed');
    this.get(id).paused = true;
    this.get(id).meta.status = 'paused';
    this._save(id);
    return { task_id: id, status: 'paused', pid: target };
  }

  async resume(id) {
    const t = this.refresh(id);
    if (!t) throw err('TASK_NOT_FOUND', `Unknown task: ${id}`);
    if (t.status !== 'paused') throw err('TASK_NOT_RUNNING', `Task ${id} is ${t.status}, cannot resume`);
    const { psRun } = await import('./util.js');
    const target = Number(fs.existsSync(path.join(this._taskDir(id), 'pid.txt'))
      ? fs.readFileSync(path.join(this._taskDir(id), 'pid.txt'), 'utf8').trim() : t.pid);
    const r = await psRun('proc.ps1', 'resume', { pid: target });
    if (!r.ok) throw err('RESUME_FAILED', r.error || 'Resume failed');
    this.get(id).paused = false;
    this.get(id).meta.status = 'running';
    this._save(id);
    return { task_id: id, status: 'running', pid: target };
  }

  list({ status = null, limit = 100 } = {}) {
    const out = [];
    for (const id of this.tasks.keys()) {
      const meta = this.refresh(id);
      if (!meta) continue;
      if (status && meta.status !== status) continue;
      out.push(meta);
    }
    return out.sort((a, b) => (a.started_at < b.started_at ? 1 : -1)).slice(0, Math.max(1, Number(limit) || 100));
  }

  cleanup(id, { force = false } = {}) {
    const t = this.refresh(id);
    if (!t) throw err('TASK_NOT_FOUND', `Unknown task: ${id}`);
    if (['running', 'starting', 'paused'].includes(t.status) && !force) {
      throw err('TASK_RUNNING', `Task ${id} is still ${t.status}; cancel it first or pass force=true`);
    }
    const dir = this._taskDir(id);
    try { fs.rmSync(dir, { recursive: true, force: true }); } catch (e) { throw err('CLEANUP_FAILED', String(e.message || e)); }
    this.tasks.delete(id);
    return { removed: id };
  }

  addArtifact(id, artifact) {
    const t = this.get(id);
    if (!t) throw err('TASK_NOT_FOUND', `Unknown task: ${id}`);
    t.meta.artifacts.push(artifact);
    this._save(id);
    return artifact;
  }

  async killAll() {
    const results = [];
    for (const [id, t] of this.tasks.entries()) {
      if (['running', 'starting', 'paused'].includes(t.meta.status)) {
        try { results.push(await this.cancel(id)); } catch (e) { results.push({ task_id: id, error: String(e.message || e) }); }
      }
    }
    return results;
  }

  summary() {
    const counts = {};
    for (const id of this.tasks.keys()) {
      const s = this.refresh(id)?.status || 'unknown';
      counts[s] = (counts[s] || 0) + 1;
    }
    return { total: this.tasks.size, by_status: counts };
  }
}