// Detached task runner. Spawned by the MCP server as a separate process so that
// long-running commands survive server restarts. Writes UTF-8 logs + exit.json.
import fs from 'node:fs';
import path from 'node:path';
import { spawn } from 'node:child_process';

const taskDir = process.argv[2];
if (!taskDir) process.exit(2);

const cfg = JSON.parse(fs.readFileSync(path.join(taskDir, 'cmd.json'), 'utf8'));
const outPath = path.join(taskDir, 'stdout.log');
const errPath = path.join(taskDir, 'stderr.log');
const exitPath = path.join(taskDir, 'exit.json');
const pidPath = path.join(taskDir, 'pid.txt');

const outStream = fs.createWriteStream(outPath, { flags: 'a' });
const errStream = fs.createWriteStream(errPath, { flags: 'a' });

function makeDecoder(enc) {
  if (!enc || enc === 'utf8') return { decode: (buf) => buf.toString('utf8'), end: () => '' };
  try {
    const td = new TextDecoder(enc);
    return { decode: (buf) => td.decode(buf, { stream: true }), end: () => td.decode() };
  } catch {
    return { decode: (buf) => buf.toString('utf8'), end: () => '' };
  }
}
const outDec = makeDecoder(cfg.encoding);
const errDec = makeDecoder(cfg.encoding);

function quoteArg(value) {
  const s = String(value);
  if (s === '') return '""';
  if (/[\s"&|<>^()%!]/.test(s)) return `"${s.replace(/"/g, '""')}"`;
  return s;
}

let child;
try {
  let spawnCmd = cfg.command;
  let spawnArgs = cfg.args || [];
  if (cfg.shell) {
    // npm/npx/pnpm/yarn are .cmd shims on Windows: run them through cmd.exe with proper quoting.
    spawnCmd = 'cmd.exe';
    spawnArgs = ['/d', '/s', '/c', [cfg.command, ...spawnArgs].map(quoteArg).join(' ')];
  }
  child = spawn(spawnCmd, spawnArgs, {
    cwd: cfg.cwd || undefined,
    shell: false,
    windowsHide: true,
    env: { ...process.env, ...(cfg.env || {}) },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
} catch (e) {
  fs.writeFileSync(exitPath, JSON.stringify({ exit_code: -1, error: String(e.message || e), ended_at: new Date().toISOString() }));
  process.exit(1);
}

if (child.pid) {
  try { fs.writeFileSync(pidPath, String(child.pid)); } catch { /* ignore */ }
}

child.stdout.on('data', (buf) => { const s = outDec.decode(buf); if (s) outStream.write(s); });
child.stderr.on('data', (buf) => { const s = errDec.decode(buf); if (s) errStream.write(s); });

function finish(code, signal, error) {
  try { const rest = outDec.end(); if (rest) outStream.write(rest); } catch { /* ignore */ }
  try { const rest = errDec.end(); if (rest) errStream.write(rest); } catch { /* ignore */ }
  const payload = {
    exit_code: code,
    signal: signal || null,
    ended_at: new Date().toISOString(),
    error: error || null,
  };
  try { fs.writeFileSync(exitPath, JSON.stringify(payload)); } catch { /* ignore */ }
  outStream.end(() => errStream.end(() => process.exit(0)));
  setTimeout(() => process.exit(0), 1500);
}

child.on('error', (e) => finish(-1, null, String(e.message || e)));
child.on('close', (code, signal) => finish(code == null ? -1 : code, signal, null));