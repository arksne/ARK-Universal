// Universal PC MCP - terminal sessions and command execution
import path from 'node:path';
import fs from 'node:fs';
import { S, P } from '../registry.js';
import { ok, fail } from '../core/result.js';
import { err, uid, ensureDir, STATE_DIR } from '../core/util.js';

function maxOut(ctx) { return Number(ctx.config.maxOutputBytes) || 200000; }

async function collect(ctx, taskId) {
  const meta = ctx.tasks.refresh(taskId);
  const limit = maxOut(ctx);
  const out = ctx.tasks.readOutput(taskId, 'stdout', 0, limit);
  const errOut = ctx.tasks.readOutput(taskId, 'stderr', 0, limit);
  return {
    meta,
    stdout: out.text,
    stderr: errOut.text,
    truncated: out.truncated || errOut.truncated,
    next_cursor: out.truncated ? out.next_cursor : null,
  };
}

async function runTask(ctx, { command, args, cwd, shell, encoding, timeout_ms, background, name, env }) {
  const absCwd = cwd ? ctx.security.resolveDir(cwd) : ctx.security.roots[0];
  const timeout = Math.max(1000, Number(timeout_ms) || Number(ctx.config.defaultTimeoutMs) || 120000);
  const t = await ctx.tasks.start({ command, args, cwd: absCwd, shell: !!shell, encoding: encoding || 'utf8', name, kind: 'command', env });
  if (background) {
    return ok({ task_id: t.id, status: t.status, pid: t.pid, command: t.command, cwd: absCwd, hint: 'Poll get_task_status / get_task_output with this task_id' }, { task_id: t.id });
  }
  const meta = await ctx.tasks.wait(t.id, timeout);
  const c = await collect(ctx, t.id);
  const result={
    task_id: t.id,
    status: meta.status,
    pid: meta.pid,
    command: meta.command,
    cwd: absCwd,
    exit_code: meta.exit_code,
    duration_ms: meta.duration_ms,
    timed_out: meta.timed_out===true,
    wait_expired: ['starting','running','paused'].includes(meta.status),
    tree_confirmed: meta.tree_confirmed===true,
    stdout: c.stdout,
    stderr: c.stderr,
  };
  const extra={
    task_id: t.id,
    stdout: c.stdout,
    stderr: c.stderr,
    exit_code: meta.exit_code ?? (meta.status === 'running' ? null : 1),
    truncated: c.truncated,
    next_cursor: c.next_cursor,
  };
  return ['failed','canceled','orphaned'].includes(meta.status)?fail('COMMAND_FAILED',meta.error||meta.status,{...extra,result}):ok(result,extra);
}

export function register(registry, ctx) {
  const tools = [];

  tools.push({
    name: 'run_command',
    group: 'terminal',
    description: 'Run a shell command (PowerShell by default) with cwd, timeout, exit code, stdout/stderr. Use background=true for long jobs.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({
      command: P.string('Command text'), cwd: P.string('Working directory'),
      shell: P.string('powershell (default) or cmd'), timeout_ms: P.integer('Timeout in ms (default 120000)'),
      background: P.boolean('Return immediately with task_id'), name: P.string('Task label'),
    }, ['command']),
    handler: async (args) => {
      const shell = String(args.shell || 'powershell').toLowerCase();
      if(!['cmd','powershell'].includes(shell))throw err('INVALID_PARAMS','Unknown shell');
      if (shell === 'cmd') {
        return runTask(ctx, { command: 'cmd.exe', args: ['/d', '/s', '/c', String(args.command)], cwd: args.cwd, shell: false, encoding: 'utf8', timeout_ms: args.timeout_ms, background: args.background, name: args.name });
      }
      return runTask(ctx, { command: 'pwsh', args: ['-NoLogo', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-Command', String(args.command)], cwd: args.cwd, timeout_ms: args.timeout_ms, background: args.background, name: args.name });
    },
  });

  tools.push({
    name: 'run_powershell',
    group: 'terminal',
    description: 'Run a PowerShell script and return its output.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ script: P.string('PowerShell script'), cwd: P.string('Working directory'), timeout_ms: P.integer('Timeout ms'), background: P.boolean('Run in background') }, ['script']),
    handler: async (args) => runTask(ctx, { command: 'pwsh', args: ['-NoLogo', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-Command', String(args.script)], cwd: args.cwd, timeout_ms: args.timeout_ms, background: args.background, name: 'powershell' }),
  });

  tools.push({
    name: 'run_cmd',
    group: 'terminal',
    description: 'Run a command through cmd.exe.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ command: P.string('cmd.exe command line'), cwd: P.string('Working directory'), timeout_ms: P.integer('Timeout ms'), background: P.boolean('Run in background') }, ['command']),
    handler: async (args) => runTask(ctx, { command: 'cmd.exe', args: ['/d', '/s', '/c', String(args.command)], cwd: args.cwd, timeout_ms: args.timeout_ms, background: args.background, name: 'cmd' }),
  });

  tools.push({
    name: 'run_python',
    group: 'terminal',
    description: 'Run Python code (inline) or a Python file.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ code: P.string('Inline Python code'), file: P.string('Python file path'), args: P.array('Arguments for the file'), cwd: P.string('Working directory'), timeout_ms: P.integer('Timeout ms'), background: P.boolean('Run in background') }),
    handler: async (args) => {
      if (!args.code && !args.file) throw err('INVALID_PARAMS', 'Provide code or file');
      const env = { PYTHONIOENCODING: 'utf-8', PYTHONUTF8: '1' };
      if (args.code) return runTask(ctx, { command: 'python', args: ['-c', String(args.code)], cwd: args.cwd, timeout_ms: args.timeout_ms, background: args.background, env, name: 'python' });
      const file = ctx.security.resolve(args.file, { mustExist: true });
      return runTask(ctx, { command: 'python', args: [file, ...(args.args || [])], cwd: args.cwd, timeout_ms: args.timeout_ms, background: args.background, env, name: path.basename(file) });
    },
  });

  tools.push({
    name: 'run_node',
    group: 'terminal',
    description: 'Run Node.js code (inline) or a JavaScript file.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ code: P.string('Inline JavaScript'), file: P.string('JS file path'), args: P.array('Arguments'), cwd: P.string('Working directory'), timeout_ms: P.integer('Timeout ms'), background: P.boolean('Run in background') }),
    handler: async (args) => {
      if (!args.code && !args.file) throw err('INVALID_PARAMS', 'Provide code or file');
      if (args.code) return runTask(ctx, { command: 'node', args: ['-e', String(args.code)], cwd: args.cwd, timeout_ms: args.timeout_ms, background: args.background, name: 'node' });
      const file = ctx.security.resolve(args.file, { mustExist: true });
      return runTask(ctx, { command: 'node', args: [file, ...(args.args || [])], cwd: args.cwd, timeout_ms: args.timeout_ms, background: args.background, name: path.basename(file) });
    },
  });

  tools.push({
    name: 'run_rust',
    group: 'terminal',
    description: 'Compile and run a Rust source file, or run cargo in a Rust project.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ file: P.string('Rust file or project directory'), cwd: P.string('Working directory'), timeout_ms: P.integer('Timeout ms'), background: P.boolean('Run in background') }),
    handler: async (args) => {
      if (!args.file) throw err('INVALID_PARAMS', 'file is required');
      const abs = ctx.security.resolve(args.file, { mustExist: true });
      const st = fs.statSync(abs);
      if (st.isDirectory()) {
        if (!fs.existsSync(path.join(abs, 'Cargo.toml'))) throw err('NOT_A_PROJECT', 'Directory has no Cargo.toml');
        return runTask(ctx, { command: 'cargo', args: ['run'], cwd: abs, timeout_ms: args.timeout_ms || 300000, background: args.background, name: 'cargo run' });
      }
      const outDir = path.join(STATE_DIR, 'tmp');
      await ensureDir(outDir);
      const exe = path.join(outDir, `${uid('rust')}.exe`);
      const compile = await ctx.tasks.start({ command: 'rustc', args: [abs, '-o', exe], cwd: path.dirname(abs), name: 'rustc', kind: 'command' });
      const cmeta = await ctx.tasks.wait(compile.id, 300000);
      if (cmeta.status !== 'completed') {
        const c = await collect(ctx, compile.id);
        return ok({ stage: 'compile', task_id: compile.id, status: cmeta.status, exit_code: cmeta.exit_code, stdout: c.stdout, stderr: c.stderr }, { task_id: compile.id, stdout: c.stdout, stderr: c.stderr, exit_code: cmeta.exit_code ?? 1 });
      }
      return runTask(ctx, { command: exe, args: [], cwd: path.dirname(abs), timeout_ms: args.timeout_ms, background: args.background, name: path.basename(abs) });
    },
  });

  tools.push({
    name: 'start_terminal_session',
    group: 'terminal',
    description: 'Start a persistent PowerShell or cmd session that keeps cwd/state between calls.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ shell: P.string('powershell (default) or cmd'), cwd: P.string('Initial working directory'), name: P.string('Session label') }),
    handler: async (args) => {
      const info = await ctx.terminals.start({ shell: args.shell || 'powershell', cwd: args.cwd || null, name: args.name || null });
      return ok(info);
    },
  });

  tools.push({
    name: 'terminal_send',
    group: 'terminal',
    description: 'Send a command to a persistent terminal session and wait for its output.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ session_id: P.string('Session id'), command: P.string('Command'), timeout_ms: P.integer('Timeout ms (default 60000)'), wait: P.boolean('Wait for completion (default true)') }, ['session_id', 'command']),
    handler: async (args) => {
      const r = await ctx.terminals.send(args.session_id, args.command, { timeoutMs: args.timeout_ms, wait: args.wait !== false });
      return ok(r);
    },
  });

  tools.push({
    name: 'terminal_read',
    group: 'terminal',
    description: 'Read pending output from a terminal session.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ session_id: P.string('Session id') }, ['session_id']),
    handler: async (args) => ok(ctx.terminals.read(args.session_id)),
  });

  tools.push({
    name: 'terminal_interrupt',
    group: 'terminal',
    description: 'Send Ctrl+C to a terminal session.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ session_id: P.string('Session id') }, ['session_id']),
    handler: async (args) => ok(ctx.terminals.interrupt(args.session_id)),
  });

  tools.push({
    name: 'terminal_close',
    group: 'terminal',
    description: 'Close a terminal session (kills its process tree).',
    annotations: { readOnlyHint: false, destructiveHint: true },
    inputSchema: S({ session_id: P.string('Session id') }, ['session_id']),
    handler: async (args) => ok(ctx.terminals.close(args.session_id)),
  });

  tools.push({
    name: 'terminal_status',
    group: 'terminal',
    description: 'Status of one terminal session.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ session_id: P.string('Session id') }, ['session_id']),
    handler: async (args) => ok(ctx.terminals.info(args.session_id)),
  });

  tools.push({
    name: 'list_terminal_sessions',
    group: 'terminal',
    description: 'List persistent terminal sessions.',
    annotations: { readOnlyHint: true },
    inputSchema: S(),
    handler: async () => ok({ sessions: ctx.terminals.list() }),
  });

  registry.addAll(tools);
}