// Universal PC MCP - background task management and emergency stop
import { S, P } from '../registry.js';
import { ok } from '../core/result.js';
import { err } from '../core/util.js';

export function register(registry, ctx) {
  const tools = [];

  tools.push({
    name: 'start_task',
    group: 'tasks',
    description: 'Start a background command and return its persistent task id.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({
      command: P.string('Shell command'), cwd: P.string('Working directory'),
      shell: P.string('powershell (default) or cmd'), name: P.string('Task label'),
    }, ['command']),
    handler: async (args) => {
      const cwd = args.cwd ? ctx.security.resolveDir(args.cwd) : ctx.security.roots[0];
      const isCmd = String(args.shell || '').toLowerCase() === 'cmd';
      const t = await ctx.tasks.start({
        command: isCmd ? 'cmd.exe' : 'pwsh',
        args: isCmd ? ['/d', '/s', '/c', String(args.command)] : ['-NoLogo', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-Command', String(args.command)],
        cwd, name: args.name || 'task', kind: 'task',
      });
      return ok({ task_id: t.id, status: t.status, pid: t.pid, cwd }, { task_id: t.id });
    },
  });

  tools.push({
    name: 'list_tasks', group: 'tasks', description: 'List tasks with their status.', annotations: { readOnlyHint: true },
    inputSchema: S({ status: P.string('Filter: running, completed, failed, canceled, orphaned, paused'), limit: P.integer('Max entries (default 100)') }),
    handler: async (args) => {
      const tasks = ctx.tasks.list({ status: args.status || null, limit: args.limit || 100 });
      return ok({ count: tasks.length, tasks });
    },
  });

  tools.push({
    name: 'get_task_status', group: 'tasks', description: 'Status of one task.', annotations: { readOnlyHint: true },
    inputSchema: S({ task_id: P.string('Task id') }, ['task_id']),
    handler: async (args) => {
      const meta = ctx.tasks.refresh(args.task_id);
      if (!meta) throw err('TASK_NOT_FOUND', `Unknown task: ${args.task_id}`);
      return ok(meta);
    },
  });

  tools.push({
    name: 'get_task_output', group: 'tasks', description: 'Read task stdout/stderr with pagination.', annotations: { readOnlyHint: true },
    inputSchema: S({ task_id: P.string('Task id'), stream: P.string('stdout (default) or stderr'), offset: P.integer('Byte offset'), limit: P.integer('Max bytes') }, ['task_id']),
    handler: async (args) => {
      ctx.tasks.refresh(args.task_id);
      const r = ctx.tasks.readOutput(args.task_id, args.stream === 'stderr' ? 'stderr' : 'stdout', args.offset || 0, args.limit || null);
      return ok({ task_id: args.task_id, stream: args.stream || 'stdout', output: r.text, bytes_total: r.bytes_total, offset: r.offset }, { truncated: r.truncated, next_cursor: r.next_cursor });
    },
  });

  tools.push({
    name: 'get_task_result', group: 'tasks', description: 'Full task result: status, exit code, output tails, artifacts.', annotations: { readOnlyHint: true },
    inputSchema: S({ task_id: P.string('Task id'), tail_bytes: P.integer('Output tail size (default 4000)') }, ['task_id']),
    handler: async (args) => {
      const meta = ctx.tasks.refresh(args.task_id);
      if (!meta) throw err('TASK_NOT_FOUND', `Unknown task: ${args.task_id}`);
      const tail = Math.min(Number(args.tail_bytes) || 4000, 100000);
      const out = ctx.tasks.readOutput(args.task_id, 'stdout', Math.max(0, (ctx.tasks.get(args.task_id)?.meta.stdout_bytes || 0) - tail), tail);
      const errOut = ctx.tasks.readOutput(args.task_id, 'stderr', Math.max(0, (ctx.tasks.get(args.task_id)?.meta.stderr_bytes || 0) - tail), tail);
      return ok({ ...meta, stdout_tail: out.text, stderr_tail: errOut.text });
    },
  });

  tools.push({
    name: 'cancel_task', group: 'tasks', description: 'Request cancellation through the Windows Job Object supervisor; confirmation requires zero active job processes.', annotations: { readOnlyHint: false, destructiveHint: true },
    inputSchema: S({ task_id: P.string('Task id') }, ['task_id']),
    handler: async (args) => ok(await ctx.tasks.cancel(args.task_id)),
  });

  tools.push({
    name: 'pause_task', group: 'tasks', description: 'Pause a running task (suspend its process).', annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ task_id: P.string('Task id') }, ['task_id']),
    handler: async (args) => ok(await ctx.tasks.pause(args.task_id)),
  });

  tools.push({
    name: 'resume_task', group: 'tasks', description: 'Resume a paused task.', annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ task_id: P.string('Task id') }, ['task_id']),
    handler: async (args) => ok(await ctx.tasks.resume(args.task_id)),
  });

  tools.push({
    name: 'retry_task', group: 'tasks', description: 'Re-run a finished task with the same command.', annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ task_id: P.string('Task id') }, ['task_id']),
    handler: async (args) => {
      const meta = ctx.tasks.refresh(args.task_id);
      if (!meta) throw err('TASK_NOT_FOUND', `Unknown task: ${args.task_id}`);
      if (!['completed','failed','canceled'].includes(meta.status) || meta.receipt_verified!==true) throw err('TASK_RUNNING','Task lacks confirmed terminal receipt; cannot retry safely');
      const cmd = meta.command;
      const cmdFile = await import('node:fs');
      const path = await import('node:path');
      const { STATE_DIR } = await import('../core/util.js');
      let spec = null;
      try { spec = JSON.parse(cmdFile.readFileSync(path.join(STATE_DIR, 'tasks', meta.id, 'cmd.json'), 'utf8')); } catch { /* ignore */ }
      const t = await ctx.tasks.start({
        command: spec?.command || cmd, args: spec?.args || meta.args || [], cwd: meta.cwd,
        shell: spec?.shell ?? meta.shell, encoding: spec?.encoding || meta.encoding, name: `${meta.name} (retry)`, kind: meta.kind,
      });
      return ok({ task_id: t.id, retried_from: args.task_id, status: t.status }, { task_id: t.id });
    },
  });

  tools.push({
    name: 'get_task_logs', group: 'tasks', description: 'Combined stdout+stderr for a task.', annotations: { readOnlyHint: true },
    inputSchema: S({ task_id: P.string('Task id'), limit: P.integer('Max bytes per stream (default 50000)') }, ['task_id']),
    handler: async (args) => {
      ctx.tasks.refresh(args.task_id);
      const limit = Math.min(Number(args.limit) || 50000, 200000);
      const out = ctx.tasks.readOutput(args.task_id, 'stdout', 0, limit);
      const errOut = ctx.tasks.readOutput(args.task_id, 'stderr', 0, limit);
      return ok({ task_id: args.task_id, stdout: out.text, stderr: errOut.text, truncated: out.truncated || errOut.truncated, next_cursor: out.next_cursor });
    },
  });

  tools.push({
    name: 'cleanup_task', group: 'tasks', description: 'Delete a finished task and its logs.', annotations: { readOnlyHint: false, destructiveHint: true },
    inputSchema: S({ task_id: P.string('Task id'), force: P.boolean('Legacy flag; cannot remove running or uncertain tasks') }, ['task_id']),
    handler: async (args) => ok(ctx.tasks.cleanup(args.task_id, { force: !!args.force })),
  });

  tools.push({
    name: 'emergency_stop', group: 'control', description: 'Activate the kill switch and request task cancellation; report unconfirmed processes. Legacy or unconfirmed tasks and other backends remain outside this guarantee.', annotations: { readOnlyHint: false, destructiveHint: true },
    inputSchema: S(),
    handler: async () => {
      if (ctx.stopAll) return ok(await ctx.stopAll());
      ctx.security.setStop(true);
      const killedTasks = await ctx.tasks.killAll();
      const terminals = ctx.terminals.closeAll();
      let browser = null;
      if (ctx.browser) { try { browser = await ctx.browser.close(); } catch { browser = { closed: false }; } }
      return ok({ stop_active: true, killed_tasks: killedTasks, terminals, browser, all_processes_confirmed_stopped:false, scope:'Managed Windows jobs drain their process groups; orphaned tasks, other backends and external processes are not globally confirmed stopped' });
    },
  });

  tools.push({
    name: 'clear_emergency_stop', group: 'control', description: 'Clear the kill switch so tools work again.', annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S(),
    handler: async () => {
      ctx.security.setStop(false);
      return ok({ stop_active: false });
    },
  });

  registry.addAll(tools);
}