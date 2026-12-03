#!/usr/bin/env node
// Universal PC MCP - entry point
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js';
import { buildContext, createMcpServer } from './server.js';
import { startHttpServer } from './http.js';
import { STATE_DIR, ensureDirSync, nowIso, VERSION } from './core/util.js';

const LOG_FILE = path.join(STATE_DIR, 'server.log');

function log(msg) {
  const line = `[${nowIso()}] ${msg}`;
  try {
    ensureDirSync(STATE_DIR);
    fs.appendFileSync(LOG_FILE, line + '\n', 'utf8');
  } catch { /* ignore */ }
  process.stderr.write(line + '\n');
}

function parseArgs(argv) {
  const out = { transport: null, port: null, host: null };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--transport' || a === '-t') out.transport = argv[++i];
    else if (a.startsWith('--transport=')) out.transport = a.split('=')[1];
    else if (a === '--port') out.port = Number(argv[++i]);
    else if (a.startsWith('--port=')) out.port = Number(a.split('=')[1]);
    else if (a === '--host') out.host = argv[++i];
    else if (a.startsWith('--host=')) out.host = a.split('=')[1];
    else if (a === '--version' || a === '-v') { process.stdout.write(VERSION + '\n'); process.exit(0); }
    else if (a === '--help' || a === '-h') {
      process.stdout.write('Universal PC MCP\nUsage: node src/index.js [--transport http|stdio] [--port 7331] [--host 127.0.0.1]\n');
      process.exit(0);
    }
  }
  return out;
}

// MCP clients (and the SDK) may launch this server with a sanitized environment.
// Restore the real machine+user PATH so spawned commands (node, npm, python...) resolve.
function ensurePath() {
  // MCP clients may strip PATHEXT/ComSpec etc.; PowerShell then cannot resolve "node",
  // "npm" or "python" even though PATH is correct.
  const defaults = {
    PATHEXT: '.COM;.EXE;.BAT;.CMD;.VBS;.VBE;.JS;.JSE;.WSF;.WSH;.MSC',
    ComSpec: 'C:\\Windows\\System32\\cmd.exe',
    SystemRoot: 'C:\\Windows',
    windir: 'C:\\Windows',
    SystemDrive: 'C:',
    ProgramFiles: 'C:\\Program Files',
    'ProgramFiles(x86)': 'C:\\Program Files (x86)',
    ProgramW6432: 'C:\\Program Files',
    TEMP: 'C:\\Windows\\Temp',
    TMP: 'C:\\Windows\\Temp',
    NUMBER_OF_PROCESSORS: String(os.cpus().length),
    PROCESSOR_ARCHITECTURE: 'AMD64',
    APPDATA: path.join(os.homedir(), 'AppData', 'Roaming'),
    LOCALAPPDATA: path.join(os.homedir(), 'AppData', 'Local'),
    USERPROFILE: os.homedir(),
    USERNAME: os.userInfo().username,
  };
  for (const [key, value] of Object.entries(defaults)) {
    if (!process.env[key]) process.env[key] = value;
  }
  try {
    const r = spawnSync('pwsh', ['-NoProfile', '-NonInteractive', '-Command',
      "$m=[Environment]::GetEnvironmentVariable('Path','Machine'); $u=[Environment]::GetEnvironmentVariable('Path','User'); \"$m`n$u\""],
    { encoding: 'utf8', timeout: 15000, windowsHide: true });
    if (r.status === 0 && r.stdout) {
      const parts = [];
      for (const block of [process.env.PATH || '', ...r.stdout.split(/\r?\n/)]) {
        for (const p of block.split(';')) {
          const v = p.trim();
          if (v) parts.push(v);
        }
      }
      const out = [];
      const seen = new Set();
      for (const p of parts) {
        const k = p.toLowerCase();
        if (!seen.has(k)) { seen.add(k); out.push(p); }
      }
      process.env.PATH = out.join(';');
    }
  } catch { /* keep the inherited PATH */ }
}

async function main() {
  ensurePath();
  const args = parseArgs(process.argv.slice(2));
  const transport = args.transport || process.env.UPCM_TRANSPORT || 'stdio';
  ensureDirSync(STATE_DIR);
  const { ctx, registry } = buildContext({ transport });
  log(`Universal PC MCP ${VERSION} starting (transport=${transport}, tools=${registry.tools.size})`);

  if (transport === 'stdio') {
    const server = createMcpServer(registry, ctx);
    await server.connect(new StdioServerTransport());
    log('stdio transport connected');
    return;
  }

  const host = args.host || ctx.config.host || '127.0.0.1';
  const port = Number(args.port || ctx.config.port || 7331);
  const { server, close, url } = await startHttpServer(ctx, registry, { host, port });
  ensureDirSync(STATE_DIR);
  const isDefaultPort = port === Number(ctx.config.port || 7331);
  const pidFile = path.join(STATE_DIR, isDefaultPort ? 'server.pid' : `server-${port}.pid`);
  fs.writeFileSync(pidFile, String(process.pid), 'utf8');
  log(`HTTP MCP endpoint: ${url}/mcp | panel: ${url}/panel | pid ${process.pid}`);

  let shuttingDown = false;
  const shutdown = async (signal) => {
    if (shuttingDown) return;
    shuttingDown = true;
    log(`Received ${signal}, shutting down HTTP server (background tasks keep running)`);
    try { await close(); } catch { /* ignore */ }
    try { fs.unlinkSync(pidFile); } catch { /* ignore */ }
    process.exit(0);
  };
  process.on('SIGINT', () => shutdown('SIGINT'));
  process.on('SIGTERM', () => shutdown('SIGTERM'));
  process.on('uncaughtException', (e) => { log(`uncaughtException: ${e.stack || e}`); });
  process.on('unhandledRejection', (e) => { log(`unhandledRejection: ${e && e.stack ? e.stack : e}`); });
}

main().catch((e) => {
  log(`FATAL: ${e && e.stack ? e.stack : e}`);
  process.exit(1);
});