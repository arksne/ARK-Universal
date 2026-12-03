// Universal PC MCP - persistent terminal sessions
import { spawn } from 'node:child_process';
import crypto from 'node:crypto';
import { uid, nowIso, err, killTree } from './util.js';

export class TerminalManager {
  constructor({ security }) {
    this.security = security;
    this.sessions = new Map();
  }

  async start({ shell = 'powershell', cwd = null, name = null } = {}) {
    const sh = String(shell || 'powershell').toLowerCase();
    if(!['cmd','cmd.exe','powershell','pwsh'].includes(sh))throw err('INVALID_PARAMS','Unknown terminal shell');
    if(this.security?.stopped?.())throw err('STOP_ACTIVE','Emergency stop is active');
    if(this.sessions.size>=4)throw err('SESSION_LIMIT','Maximum four terminal sessions');
    const isCmd = sh === 'cmd' || sh === 'cmd.exe';
    const workdir = cwd ? this.security.resolveDir(cwd) : this.security.roots[0];
    const id = uid('term');
    const markerPrefix = `__UPCM_DONE_${crypto.randomBytes(4).toString('hex')}__`;

    const exe = isCmd ? 'cmd.exe' : 'pwsh';
    const args = isCmd
      ? ['/Q', '/K', 'chcp 65001>nul']
      : ['-NoLogo', '-NoProfile', '-NonInteractive', '-NoExit', '-Command', '-'];

    const child = spawn(exe, args, {
      cwd: workdir,
      windowsHide: true,
      stdio: ['pipe', 'pipe', 'pipe'],
      env: { ...process.env, TERM: 'dumb' },
    });

    const session = {
      id,
      name: name || `${isCmd ? 'cmd' : 'pwsh'} session`,
      shell: isCmd ? 'cmd' : 'powershell',
      cwd: workdir,
      pid: child.pid,
      created_at: nowIso(),
      buffer: '',
      stderr: '',
      pending: null,
      markerPrefix,
      alive: true,
      child,
      seq: 0,
    };

    child.stdout.setEncoding('utf8');
    child.stderr.setEncoding('utf8');
    child.stdout.on('data', (chunk) => {
      session.buffer += chunk;
      if(session.buffer.length>1048576){session.buffer=session.buffer.slice(-1048576);session.truncated=true;}
      this._checkMarker(session);
    });
    child.stderr.on('data', (chunk) => {
      session.stderr += chunk;
      if(session.stderr.length>1048576){session.stderr=session.stderr.slice(-1048576);session.truncated=true;}
      this._checkMarker(session);
    });
    child.on('close', (code) => {
      session.alive = false;
      session.exit_code = code;
      if (session.pending) {
        session.pending.resolve({ completed: true, closed: true, exit_code: code });
        session.pending = null;
      }
    });
    child.on('error', (e) => {
      session.alive = false;
      session.error = String(e.message || e);
      if (session.pending) { session.pending.resolve({ completed: false, error: session.error }); session.pending = null; }
    });

    this.sessions.set(id, session);

    const init = isCmd
      ? ''
      : '$OutputEncoding=[Console]::OutputEncoding=[Text.Encoding]::UTF8; [Console]::InputEncoding=[Text.Encoding]::UTF8; function prompt { "" }; $PSDefaultParameterValues["Out-Default:OutVariable"]=$null';
    if (init) this._write(session, init + '\n');
    await new Promise((r) => setTimeout(r, 600));
    return this.info(id);
  }

  _write(session, text) {
    try {
      session.child.stdin.write(text);
      return true;
    } catch { return false; }
  }

  _checkMarker(session) {
    const p = session.pending;
    if (!p) return;
    const idx = session.buffer.indexOf(p.marker);
    if (idx === -1) return;
    let output = session.buffer.slice(0, idx);
    session.buffer = session.buffer.slice(idx + p.marker.length);
    output = output.replace(/^\r?\n/, '').replace(/\r?\n$/, '');
    // eslint-disable-next-line no-control-regex
    output = output.replace(/\x1b\[[0-9;?]*[a-zA-Z]/g, '');
    session.pending = null;
    p.resolve({ completed: true, output, duration_ms: Date.now() - p.startedAt });
  }

  info(id) {
    const s = this.sessions.get(id);
    if (!s) throw err('SESSION_NOT_FOUND', `Unknown terminal session: ${id}`);
    return {
      session_id: s.id,
      name: s.name,
      shell: s.shell,
      cwd: s.cwd,
      pid: s.pid,
      alive: s.alive,
      created_at: s.created_at,
      buffered_chars: s.buffer.length,
      exit_code: s.exit_code ?? null,
    };
  }

  list() {
    return [...this.sessions.values()].map((s) => this.info(s.id));
  }

  async send(id, command, { timeoutMs = 60000, wait = true } = {}) {
    const s = this.sessions.get(id);
    if (!s) throw err('SESSION_NOT_FOUND', `Unknown terminal session: ${id}`);
    if(this.security?.stopped?.())throw err('STOP_ACTIVE','Emergency stop is active');
    if(s.pending)throw err('SESSION_BUSY','A terminal command is still pending');
    if (!s.alive) throw err('SESSION_CLOSED', `Terminal session ${id} is closed`);
    if (typeof command !== 'string' || !command.trim()) throw err('INVALID_PARAMS', 'command must be a non-empty string');
    if(command.length>65536)throw err('INVALID_PARAMS','Terminal command exceeds limit');
    if (!wait) {
      if(!this._write(s, command + '\n'))throw err('SESSION_WRITE_FAILED','Could not write to terminal stdin');
      return { session_id: id, sent: true, waited: false, output: '', stderr: '' };
    }
    // Drain any buffered prompt output before executing.
    s.buffer = '';
    s.stderr = '';s.truncated=false;
    s.seq++;
    const marker = `${s.markerPrefix}${s.seq}__`;
    const startedAt = Date.now();
    const promise = new Promise((resolve) => {
      s.pending = { resolve, marker, startedAt };
      const timer = setTimeout(() => {
        if (s.pending && s.pending.marker === marker) {
          const pending = s.pending;
          s.pending = null;
          let out = s.buffer;
          s.buffer = '';
          // eslint-disable-next-line no-control-regex
          out = out.replace(/\x1b\[[0-9;?]*[a-zA-Z]/g, '');
          pending.resolve({ completed: false, output: out, timed_out: true, duration_ms: Date.now() - startedAt });
        }
      }, Math.max(1000, Number(timeoutMs) || 60000));
      const origResolve = resolve;
      s.pending.resolve = (v) => { clearTimeout(timer); origResolve(v); };
    });
    const full=s.shell==='cmd'?`${command}\r\necho ${marker}\r\n`:`${command}\nWrite-Output "${marker}"\n`;
    if (!this._write(s, full)) throw err('SESSION_WRITE_FAILED', 'Could not write to terminal stdin');
    const result = await promise;
    if (result.closed) throw err('SESSION_CLOSED', `Terminal session ${id} closed while running the command`, { exit_code: result.exit_code });
    const stderr = s.stderr;
    s.stderr = '';
    return {
      session_id: id,
      completed: !!result.completed,
      timed_out: !!result.timed_out,
      output: result.output || '',
      truncated:!!s.truncated,
      stderr,
      duration_ms: result.duration_ms ?? (Date.now() - startedAt),
    };
  }

  interrupt(id) {
    const s = this.sessions.get(id);
    if (!s) throw err('SESSION_NOT_FOUND', `Unknown terminal session: ${id}`);
    const ok = this._write(s, '\x03');
    if (s.pending) {
      const p = s.pending;
      s.pending = null;
      p.resolve({ completed: false, interrupted: true, output: s.buffer, duration_ms: Date.now() - p.startedAt });
    }
    return { session_id: id, interrupted: ok };
  }

  read(id) {
    const s = this.sessions.get(id);
    if (!s) throw err('SESSION_NOT_FOUND', `Unknown terminal session: ${id}`);
    const out = s.buffer;
    const errOut = s.stderr;
    s.buffer = '';
    s.stderr = '';
    return { session_id:id,output:out,stderr:errOut,truncated:!!s.truncated };
  }

  close(id) {
    const s = this.sessions.get(id);
    if (!s) throw err('SESSION_NOT_FOUND', `Unknown terminal session: ${id}`);
    if(s.alive&&s.child.exitCode===null&&s.child.signalCode===null)killTree(s.pid);
    s.alive = false;
    this.sessions.delete(id);
    return { session_id:id,closed:true,tree_confirmed:false,scope:'best-effort legacy terminal shutdown' };
  }

  closeAll() {
    const ids = [...this.sessions.keys()];
    for (const id of ids) { try { this.close(id); } catch { /* gone */ } }
    return { closed: ids };
  }
}