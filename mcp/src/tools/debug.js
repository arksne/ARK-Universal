// Universal PC MCP - debugging engine (CDP for Node, crash analysis, profiling)
import fs from 'node:fs';
import path from 'node:path';
import { S, P } from '../registry.js';
import { ok } from '../core/result.js';
import { err, psRun, truncateUtf8, sleep, STATE_DIR } from '../core/util.js';

class CdpClient {
  constructor(url) {
    this.url = url;
    this.ws = null;
    this.nextId = 0;
    this.pending = new Map();
    this.handlers = new Map();
    this.scriptUrls = new Map();
    this.breakpoints = new Map();
    this.paused = null;
  }

  connect(timeoutMs = 10000) {
    return new Promise((resolve, reject) => {
      const ws = new WebSocket(this.url);
      this.ws = ws;
      const timer = setTimeout(() => { try { ws.close(); } catch { /* ignore */ } reject(new Error('CDP connect timeout')); }, timeoutMs);
      ws.onopen = () => { clearTimeout(timer); resolve(); };
      ws.onerror = () => { clearTimeout(timer); reject(new Error(`CDP WebSocket error: ${this.url}`)); };
      ws.onclose = () => { this.closed = true; for(const p of this.pending.values())p.reject(new Error('Inspector disconnected'));this.pending.clear(); };
      ws.onmessage = (ev) => {
        let msg;
        try { msg = JSON.parse(ev.data); } catch { return; }
        if (msg.id && this.pending.has(msg.id)) {
          const p = this.pending.get(msg.id);
          this.pending.delete(msg.id);
          if (msg.error) p.reject(new Error(msg.error.message || 'CDP error'));
          else p.resolve(msg.result);
          return;
        }
        if (msg.method) {
          if (msg.method === 'Debugger.paused') this.paused = msg.params;
          if (msg.method === 'Debugger.resumed') this.paused = null;
          if (msg.method === 'Debugger.scriptParsed') this.scriptUrls.set(msg.params.scriptId, msg.params.url);
          for (const cb of this.handlers.get(msg.method) || []) cb(msg.params);
        }
      };
    });
  }

  on(event, cb) {
    if (!this.handlers.has(event)) this.handlers.set(event, []);
    this.handlers.get(event).push(cb);
  }

  send(method, params = {}, timeoutMs = 15000) {
    const id = ++this.nextId;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => { this.pending.delete(id); reject(new Error(`CDP timeout: ${method}`)); }, timeoutMs);
      this.pending.set(id, {
        resolve: (v) => { clearTimeout(timer); resolve(v); },
        reject: (e) => { clearTimeout(timer); reject(e); },
      });
      try { this.ws.send(JSON.stringify({ id, method, params })); } catch (e) { clearTimeout(timer); this.pending.delete(id); reject(e); }
    });
  }

  close() { try { this.ws.close(); } catch { /* ignore */ } }
}

const dbg = { client: null, wsUrl: null, pid: null, attachedAt: null };

async function findWsUrl(port = 9229) {
  const res = await fetch(`http://127.0.0.1:${port}/json/list`, { signal: AbortSignal.timeout(4000) });
  if (!res.ok) throw err('DEBUGGER_NOT_FOUND', `No debugger endpoint on port ${port}`);
  const list = await res.json();
  const entry = list.find((x) => x.webSocketDebuggerUrl);
  if (!entry) throw err('DEBUGGER_NOT_FOUND', `No WebSocket debugger URL on port ${port}`);
  return entry.webSocketDebuggerUrl;
}

function frameSummary(f) {
  return { function: f.functionName || '(anonymous)', url: f.url || null, line: (f.location?.lineNumber ?? 0) + 1, column: (f.location?.columnNumber ?? 0) + 1, call_frame_id: f.callFrameId };
}

function parseStack(text) {
  const frames = [];
  const lines = text.split(/\r?\n/);
  for (const line of lines) {
    let m = /^\s+at\s+(?:(.+?)\s+\()?([^()\s]+):(\d+):(\d+)\)?$/.exec(line);
    if (m) { frames.push({ function: m[1] || '(anonymous)', file: m[2], line: Number(m[3]), column: Number(m[4]), lang: 'js' }); continue; }
    m = /^\s*File "([^"]+)", line (\d+), in (.+)$/.exec(line);
    if (m) { frames.push({ function: m[3], file: m[1], line: Number(m[2]), lang: 'python' }); continue; }
    m = /^\s*(\d+):\s+(.+)$/.exec(line);
    if (m && /rust|panicked/i.test(text)) { frames.push({ function: m[2].slice(0, 200), line: Number(m[1]), lang: 'rust' }); continue; }
  }
  return frames;
}

function analyzeCrashText(text) {
  const out = { error_type: null, message: null, frames: parseStack(text), signals: [] };
  const patterns = [
    [/FATAL ERROR: (.+)/i, 'node_fatal'],
    [/([A-Za-z_][\w.]*(?:Error|Exception)):\s*(.+)/m, 'exception'],
    [/thread '([^']+)' panicked at ([^:]+):(\d+):(\d+):\s*(.+)?/m, 'rust_panic'],
    [/Unhandled exception\.\s*([^:\n]+):\s*(.+)/m, 'dotnet_unhandled'],
    [/Traceback \(most recent call last\)/m, 'python_traceback'],
    [/segmentation fault|access violation|EXCEPTION_ACCESS_VIOLATION/i, 'native_crash'],
  ];
  for (const [re, kind] of patterns) {
    const m = re.exec(text);
    if (m) {
      out.signals.push(kind);
      if (!out.error_type && m[1]) out.error_type = m[1].trim();
      if (!out.message && m[2]) out.message = m[2].trim();
    }
  }
  if (!out.error_type && out.frames.length) out.error_type = 'stack_trace_only';
  const files = [...new Set(out.frames.map((f) => f.file).filter(Boolean))].slice(0, 10);
  out.files = files;
  out.summary = out.error_type
    ? `${out.error_type}${out.message ? `: ${out.message.slice(0, 300)}` : ''} (${out.frames.length} frames)`
    : `No recognized crash signature; ${out.frames.length} stack frames found`;
  return out;
}

async function readCrashInput(args,ctx) {
 const cap=2*1024*1024;
 if(typeof args.text==='string'){
  if(Buffer.byteLength(args.text)>cap)throw err('INVALID_PARAMS','Crash text exceeds budget');
  return args.text;
 }
 if(args.task_id){
  if(!ctx.tasks.get(args.task_id))throw err('TASK_NOT_FOUND','Unknown task');
  return ['stderr','stdout'].map(stream=>ctx.tasks.readOutput(args.task_id,stream,0,cap/2).text).join('\n');
 }
 if(args.path){
  const abs=ctx.security.resolve(args.path,{mustExist:true});
  if(!fs.statSync(abs).isFile())throw err('INVALID_PARAMS','Regular log file required');
  const fd=fs.openSync(abs,'r');try{const b=Buffer.alloc(cap);return b.subarray(0,fs.readSync(fd,b,0,cap,0)).toString('utf8')}finally{fs.closeSync(fd)}
 }
 throw err('INVALID_PARAMS','Provide text, path or task_id');
}
export function register(registry, ctx) {
  const tools = [];

  tools.push({
    name: 'analyze_crash', group: 'debug', description: 'Analyze a crash log/stack trace and extract error type, message and frames.', annotations: { readOnlyHint: true },
    inputSchema: S({ path: P.string('Log/dump file'), text: P.string('Raw text'), task_id: P.string('Task id whose stderr/stdout to analyze') }),
    handler: async (args) => ok(analyzeCrashText(await readCrashInput(args,ctx))),
  });

  tools.push({
    name: 'inspect_stacktrace', group: 'debug', description: 'Parse stack frames from text or a file.', annotations: { readOnlyHint: true },
    inputSchema: S({ path: P.string('File'), text: P.string('Raw text'), task_id: P.string('Task id'), limit: P.integer('Max frames (default 50)') }),
    handler: async (args) => {
      const text = await readCrashInput(args,ctx);
      const frames = parseStack(text).slice(0, Math.min(Number(args.limit) || 50, 500));
      return ok({ count: frames.length, frames });
    },
  });

  tools.push({
    name: 'inspect_process', group: 'debug', description: 'Inspect a process: path, command line, threads, handles, window.', annotations: { readOnlyHint: true },
    inputSchema: S({ pid: P.integer('Process id') }, ['pid']),
    handler: async (args) => {
      const r = await psRun('proc.ps1', 'info', { pid: args.pid });
      if (!r.ok) throw err('PROCESS_NOT_FOUND', r.error || `Process ${args.pid} not found`);
      const res = await psRun('proc.ps1', 'resources', { pid: args.pid }, { timeoutMs: 30000 }).catch(() => null);
      return ok({ process: r, resources: res && res.ok ? res : null });
    },
  });

  tools.push({
    name: 'attach_debugger', group: 'debug', description: 'Attach to a Node.js inspector (CDP) by ws_url or pid/port (default 9229).', annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ ws_url: P.string('WebSocket debugger URL'), pid: P.integer('Node process pid'), port: P.integer('Inspector port (default 9229)') }),
    handler: async (args) => {
      if(ctx.config.debug?.enabled!==true)throw err('DEBUG_DISABLED','Debugger attach requires explicit local owner configuration');
      const url = args.ws_url || await findWsUrl(Number(args.port) || 9229);
      let u;try{u=new URL(url)}catch{throw err('INVALID_PARAMS','Invalid inspector URL')}
      if(u.protocol!=='ws:'||!['127.0.0.1','localhost','[::1]'].includes(u.hostname)||u.username||u.password||u.hash)throw err('INVALID_PARAMS','Loopback inspector required');
      if (dbg.client) { dbg.client.close(); dbg.client = null; }
      const c = new CdpClient(url);
      await c.connect();
      await c.send('Runtime.enable');
      await c.send('Debugger.enable');
      await c.send('Runtime.runIfWaitingForDebugger').catch(() => {});
      dbg.client = c; dbg.wsUrl = url; dbg.pid = args.pid || null; dbg.attachedAt = new Date().toISOString();
      return ok({ attached: true, ws_url: url, pid: args.pid || null });
    },
  });

  tools.push({
    name: 'debugger_status', group: 'debug', description: 'State of the attached debugger.', annotations: { readOnlyHint: true },
    inputSchema: S(),
    handler: async () => ok({
      attached: !!dbg.client, ws_url: dbg.wsUrl, pid: dbg.pid, attached_at: dbg.attachedAt,
      paused: !!dbg.client?.paused, reason: dbg.client?.paused?.reason || null,
      scripts: dbg.client ? dbg.client.scriptUrls.size : 0,
      breakpoints: dbg.client ? [...dbg.client.breakpoints.entries()].map(([id, b]) => ({ id, ...b })) : [],
    }),
  });

  tools.push({
    name: 'set_breakpoint', group: 'debug', description: 'Set a breakpoint by script URL (or urlRegex) and line.', annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ url: P.string('Script URL'), url_regex: P.string('Regex matching script URL'), line: P.integer('Line number (1-based)'), column: P.integer('Column (0-based)'), condition: P.string('Optional condition') }, ['line']),
    handler: async (args) => {
      if (!dbg.client) throw err('NOT_ATTACHED', 'Attach the debugger first');
      if (!args.url && !args.url_regex) throw err('INVALID_PARAMS', 'Provide url or url_regex');
      const params = { lineNumber: Math.max(0, Number(args.line) - 1), condition: args.condition || undefined };
      if (args.url_regex) params.urlRegex = String(args.url_regex);
      else params.url = String(args.url);
      if (args.column != null) params.columnNumber = Number(args.column);
      const res = await dbg.client.send('Debugger.setBreakpointByUrl', params);
      const record = { breakpoint_id: res.breakpointId, url: args.url || null, url_regex: args.url_regex || null, line: args.line, locations: res.locations || [] };
      dbg.client.breakpoints.set(res.breakpointId, record);
      return ok(record);
    },
  });

  tools.push({
    name: 'remove_breakpoint', group: 'debug', description: 'Remove a breakpoint by id.', annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ breakpoint_id: P.string('Breakpoint id') }, ['breakpoint_id']),
    handler: async (args) => {
      if (!dbg.client) throw err('NOT_ATTACHED', 'Attach the debugger first');
      await dbg.client.send('Debugger.removeBreakpoint', { breakpointId: String(args.breakpoint_id) });
      dbg.client.breakpoints.delete(String(args.breakpoint_id));
      return ok({ removed: args.breakpoint_id });
    },
  });

  tools.push({
    name: 'debugger_continue', group: 'debug', description: 'Resume execution.', annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S(),
    handler: async () => {
      if (!dbg.client) throw err('NOT_ATTACHED', 'Attach the debugger first');
      dbg.client.paused = null;
      await dbg.client.send('Debugger.resume');
      return ok({ resumed: true });
    },
  });

  tools.push({
    name: 'debugger_step', group: 'debug', description: 'Step over/into/out.', annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ kind: P.string('over (default) | into | out') }),
    handler: async (args) => {
      if (!dbg.client) throw err('NOT_ATTACHED', 'Attach the debugger first');
      const kind = String(args.kind || 'over');
      const method = kind === 'into' ? 'Debugger.stepInto' : kind === 'out' ? 'Debugger.stepOut' : 'Debugger.stepOver';
      await dbg.client.send(method);
      return ok({ stepped: kind });
    },
  });

  tools.push({
    name: 'inspect_callstack', group: 'debug', description: 'Call stack of the paused debugger.', annotations: { readOnlyHint: true },
    inputSchema: S({ limit: P.integer('Max frames (default 50)') }),
    handler: async (args) => {
      if (!dbg.client) throw err('NOT_ATTACHED', 'Attach the debugger first');
      if (!dbg.client.paused) return ok({ paused: false, frames: [] });
      const frames = dbg.client.paused.callFrames.slice(0, Math.min(Number(args.limit) || 50, 200)).map(frameSummary);
      return ok({ paused: true, reason: dbg.client.paused.reason, frames });
    },
  });

  tools.push({
    name: 'inspect_variables', group: 'debug', description: 'Variables in the paused frame scopes.', annotations: { readOnlyHint: true },
    inputSchema: S({ frame_index: P.integer('Frame index (default 0)'), scope: P.string('Scope type filter: local, closure, global'), max_vars: P.integer('Max variables (default 100)') }),
    handler: async (args) => {
      if (!dbg.client) throw err('NOT_ATTACHED', 'Attach the debugger first');
      const paused = dbg.client.paused;
      if (!paused) throw err('NOT_PAUSED', 'Program is running; set a breakpoint or pause it first');
      const frame = paused.callFrames[Number(args.frame_index) || 0];
      if (!frame) throw err('FRAME_NOT_FOUND', 'Frame index out of range');
      const maxVars = Math.min(Number(args.max_vars) || 100, 500);
      const out = [];
      for (const s of frame.scopeChain) {
        if (args.scope && s.type !== args.scope) continue;
        if (!s.object?.objectId) continue;
        const props = await dbg.client.send('Runtime.getProperties', { objectId: s.object.objectId, ownProperties: true });
        for (const p of props.result || []) {
          if (out.length >= maxVars) break;
          const v = p.value || {};
          out.push({ scope: s.type, name: p.name, type: v.type || null, value: v.value !== undefined ? v.value : v.description, object_id: v.objectId || null });
        }
      }
      return ok({ frame: frameSummary(frame), count: out.length, variables: out });
    },
  });

  tools.push({
    name: 'inspect_threads', group: 'debug', description: 'List debugger targets/threads (Node inspector exposes the main thread and workers).', annotations: { readOnlyHint: true },
    inputSchema: S(),
    handler: async () => {
      if (!dbg.client) throw err('NOT_ATTACHED', 'Attach the debugger first');
      let targets = [];
      try { targets = (await dbg.client.send('Target.getTargets')).targetInfos || []; } catch { /* older protocol */ }
      const main = { id: 'main', type: 'node', title: 'main thread', state: dbg.client.paused ? 'paused' : 'running' };
      return ok({ threads: [main, ...targets.map((t) => ({ id: t.targetId, type: t.type, title: t.title, state: 'running' }))] });
    },
  });

  const sampleProcess = async (pid, durationMs, intervalMs = 500) => {
    const samples = [];
    const deadline = Date.now() + Math.max(500, Math.min(durationMs, 60000));
    while (Date.now() < deadline) {
      const r = await psRun('proc.ps1', 'resources', { pid }, { timeoutMs: 15000 }).catch(() => null);
      if (r && r.ok) samples.push({ ts: Date.now(), cpu_percent: r.cpu_percent, memory_mb: r.memory_mb, threads: r.threads });
      else break;
      await sleep(Math.max(200, intervalMs));
    }
    const cpus = samples.map((s) => s.cpu_percent).filter((x) => typeof x === 'number');
    const mems = samples.map((s) => s.memory_mb).filter((x) => typeof x === 'number');
    return {
      samples: samples.length,
      cpu: { avg: cpus.length ? +(cpus.reduce((a, b) => a + b, 0) / cpus.length).toFixed(1) : null, max: cpus.length ? Math.max(...cpus) : null },
      memory: { avg: mems.length ? +(mems.reduce((a, b) => a + b, 0) / mems.length).toFixed(1) : null, max: mems.length ? Math.max(...mems) : null, delta: mems.length > 1 ? +(mems[mems.length - 1] - mems[0]).toFixed(1) : null },
      raw: samples,
    };
  };

  tools.push({
    name: 'profile_cpu', group: 'debug', description: 'Sample CPU usage of a process over time.', annotations: { readOnlyHint: false },
    inputSchema: S({ pid: P.integer('Process id'), duration_ms: P.integer('Duration (default 5000)'), interval_ms: P.integer('Sample interval (default 500)') }, ['pid']),
    handler: async (args) => ok({ pid: args.pid, ...(await sampleProcess(args.pid, Number(args.duration_ms) || 5000, Number(args.interval_ms) || 500)) }),
  });

  tools.push({
    name: 'profile_memory', group: 'debug', description: 'Sample working set memory of a process over time.', annotations: { readOnlyHint: false },
    inputSchema: S({ pid: P.integer('Process id'), duration_ms: P.integer('Duration (default 5000)'), interval_ms: P.integer('Sample interval (default 500)') }, ['pid']),
    handler: async (args) => ok({ pid: args.pid, ...(await sampleProcess(args.pid, Number(args.duration_ms) || 5000, Number(args.interval_ms) || 500)) }),
  });

  tools.push({
    name: 'profile_gpu', group: 'debug', description: 'GPU utilization via nvidia-smi (when present) and controller info.', annotations: { readOnlyHint: true },
    inputSchema: S(),
    handler: async () => {
      const r = await psRun('sys.ps1', 'gpu', {}, { timeoutMs: 60000 });
      if (!r.ok) throw err('GPU_INFO_FAILED', r.error || 'GPU info failed');
      if (!r.nvidia_smi) {
        return ok({ controllers: r.controllers, note: 'nvidia-smi is not installed; per-process GPU profiling is unavailable. Controller data only.' });
      }
      return ok({ controllers: r.controllers, nvidia_smi: r.nvidia_smi });
    },
  });

  tools.push({
    name: 'analyze_performance', group: 'debug', description: 'Sample system or process performance and summarize bottlenecks.', annotations: { readOnlyHint: true },
    inputSchema: S({ pid: P.integer('Process id (optional)'), duration_ms: P.integer('Duration (default 5000)') }),
    handler: async (args) => {
      if (args.pid) {
        const p = await sampleProcess(args.pid, Number(args.duration_ms) || 5000, 500);
        const findings = [];
        if ((p.cpu.max ?? 0) > 80) findings.push('High CPU: process peaks above 80% of one core-equivalent sample.');
        if ((p.memory.delta ?? 0) > 50) findings.push(`Memory grew by ${p.memory.delta} MB during sampling (possible leak).`);
        if (!findings.length) findings.push('No obvious CPU or memory anomaly in the sampling window.');
        return ok({ scope: 'process', pid: args.pid, metrics: p, findings });
      }
      const before = await psRun('sys.ps1', 'resources', {}, { timeoutMs: 30000 });
      await sleep(Math.min(Number(args.duration_ms) || 5000, 30000));
      const after = await psRun('sys.ps1', 'resources', {}, { timeoutMs: 30000 });
      const findings = [];
      if (after.ok && after.cpu_percent > 80) findings.push(`System CPU is high: ${after.cpu_percent}%`);
      if (after.ok && after.memory_used_percent > 90) findings.push(`Memory pressure: ${after.memory_used_percent}% used`);
      if (!findings.length) findings.push('System resources look normal in this window.');
      return ok({ scope: 'system', before: before.ok ? before : null, after: after.ok ? after : null, findings });
    },
  });

  registry.addAll(tools);
}