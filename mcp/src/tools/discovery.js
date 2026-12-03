// Universal PC MCP - discovery, health, status, logs
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { S, P } from '../registry.js';
import { ok } from '../core/result.js';
import { runProcess, psRun, err, PKG_ROOT, VERSION, STATE_DIR } from '../core/util.js';

const ERROR_HELP = {
  TOOL_NOT_FOUND: 'Call list_commands to see valid tool names.',
  INVALID_PARAMS: 'Check the tool inputSchema via describe_command and pass required parameters.',
  PATH_OUTSIDE_ROOTS: 'The path is outside allowed roots. Add the folder in the panel (Permissions) or config.json roots.',
  PATH_DENIED: 'The path is in denyReadPaths (secrets/profiles). Edit config.json to change it.',
  PATH_PROTECTED: 'Writing to system paths is blocked. Set allowSystemWrite=true only if you accept the risk.',
  NOT_FOUND: 'Check the path/ref exists (list_directory, git_status).',
  FILE_EXISTS: 'Pass overwrite=true or choose a different name.',
  DEST_EXISTS: 'Pass overwrite=true or choose a different destination.',
  TASK_NOT_FOUND: 'Call list_tasks to see valid task ids.',
  TASK_RUNNING: 'Cancel the task first (cancel_task) or wait for completion.',
  PS_FAILED: 'A PowerShell helper failed. Run the action manually via run_powershell to see the raw error.',
  BROWSER_UNAVAILABLE: 'Install Chromium: cd ' + PKG_ROOT + '; npx playwright install chromium',
  BROWSER_LAUNCH_FAILED: 'Close stale browser profiles or run npx playwright install chromium.',
  SECRETS_DETECTED: 'Remove the secret from the diff or commit intentionally without the scan.',
  NOT_ATTACHED: 'Call attach_debugger with pid/port or ws_url first.',
  NOT_PAUSED: 'Set a breakpoint and wait for it to hit, or pause the process.',
  NO_TEST_RUNNER: 'Add a test script or install vitest/jest in the project.',
  UNSUPPORTED_PROJECT: 'Run detect_project_type and install the matching toolchain.',
  PUSH_DISABLED: 'Set git.allowPush=true in config.json if you really want pushes.',
  OLD_STRING_NOT_FOUND: 'read_file first and copy the exact text including whitespace.',
  AMBIGUOUS_MATCH: 'Provide a longer unique old_string or set replace_all=true.',
  PATCH_CONFLICT: 'Regenerate the patch from the current file content.',
  SERVER_NOT_FOUND: 'Call list_mcp_servers to see configured external servers.',
  STOP_ACTIVE: 'Emergency stop is active. Call clear_emergency_stop when you are ready to resume.',
};

export function register(registry, ctx) {
  const tools = [];

  tools.push({
    name: 'list_commands', group: 'discovery', description: 'List every tool this server exposes (name, group, short description).',
    annotations: { readOnlyHint: true },
    inputSchema: S({ group: P.string('Filter by group') }),
    handler: async (args) => {
      const toolsList = registry.list().map((t) => ({ name: t.name, group: registry.tools.get(t.name).group, title: t.title, description: t.description.slice(0, 180) }));
      const filtered = args.group ? toolsList.filter((t) => t.group === args.group) : toolsList;
      const groups = {};
      for (const t of toolsList) groups[t.group] = (groups[t.group] || 0) + 1;
      return ok({ count: filtered.length, total: toolsList.length, groups, tools: filtered });
    },
  });

  tools.push({
    name: 'describe_command', group: 'discovery', description: 'Full description and JSON input schema of one tool.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ name: P.string('Tool name') }, ['name']),
    handler: async (args) => ok(registry.describe(args.name)),
  });

  tools.push({
    name: 'list_capabilities', group: 'discovery', description: 'Server capabilities and enabled feature flags.',
    annotations: { readOnlyHint: true },
    inputSchema: S(),
    handler: async () => {
      const groups = {};
      for (const t of registry.tools.values()) groups[t.group] = (groups[t.group] || 0) + 1;
      return ok({
        version: VERSION,
        transport: ctx.transport,
        tools_total: registry.tools.size,
        groups,
        features: {
          filesystem: true,
          terminal_sessions: true,
          background_tasks: true,
          windows_gui: ctx.config.gui?.enabled !== false,
          browser: ctx.config.browser?.enabled !== false,
          git: true,
          git_push_allowed: ctx.config.git?.allowPush !== false,
          debugging_cdp: true,
          mcp_router: true,
          oauth: ctx.oauthEnabled === true,
          emergency_stop: true,
        },
        roots: ctx.security.roots,
        protected_write_paths: ctx.config.protectedWritePaths || [],
        deny_read_paths: ctx.config.denyReadPaths || [],
        allow_system_write: !!ctx.config.allowSystemWrite,
      });
    },
  });

  tools.push({
    name: 'health_check', group: 'discovery', description: 'Run real health checks: PowerShell, git, Python, roots writable, browser, tasks, disk.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ quick: P.boolean('Skip slower checks') }),
    handler: async (args) => {
      const checks = {};
      const started = Date.now();
      const pwsh = await runProcess('pwsh', ['-NoProfile', '-NonInteractive', '-Command', '$PSVersionTable.PSVersion.ToString()'], { timeoutMs: 15000 });
      checks.powershell = { ok: pwsh.code === 0, version: pwsh.stdout.trim(), ms: pwsh.durationMs };
      const git = await runProcess('git', ['--version'], { timeoutMs: 10000 });
      checks.git = { ok: git.code === 0, version: git.stdout.trim() };
      if (!args.quick) {
        const py = await runProcess('python', ['--version'], { timeoutMs: 10000 });
        checks.python = { ok: py.code === 0, version: (py.stdout || py.stderr).trim() };
      }
      checks.node = { ok: true, version: process.version };
      checks.roots = [];
      for (const root of ctx.security.roots) {
        const entry = { path: root, exists: fs.existsSync(root), writable: false };
        try {
          fs.accessSync(root, fs.constants.W_OK);
          entry.writable = true;
        } catch { /* not writable */ }
        checks.roots.push(entry);
      }
      const pwDir = path.join(PKG_ROOT, 'node_modules', 'playwright');
      const browsersDir = path.join(os.homedir(), 'AppData', 'Local', 'ms-playwright');
      checks.browser = {
        package: fs.existsSync(pwDir),
        browsers_downloaded: fs.existsSync(browsersDir),
        running: !!ctx.browser?.context,
      };
      checks.tasks = ctx.tasks.summary();
      checks.terminals = { sessions: ctx.terminals.list().length };
      checks.emergency_stop = { active: ctx.security.stopped() };
      checks.uptime_sec = Math.round((Date.now() - registry.startedAt) / 1000);
      const failed = Object.entries(checks).filter(([, v]) => v && typeof v === 'object' && v.ok === false).map(([k]) => k);
      return ok({ healthy: failed.length === 0, failed, checks, duration_ms: Date.now() - started });
    },
  });

  tools.push({
    name: 'server_status', group: 'discovery', description: 'Server runtime status: pid, uptime, transport, tasks, terminals, stop switch.',
    annotations: { readOnlyHint: true },
    inputSchema: S(),
    handler: async () => ok({
      name: 'Universal PC MCP',
      version: VERSION,
      pid: process.pid,
      uptime_sec: Math.round((Date.now() - registry.startedAt) / 1000),
      transport: ctx.transport,
      host: ctx.config.host,
      port: ctx.config.port,
      config_path: path.join(PKG_ROOT, 'config.json'),
      install_path: PKG_ROOT,
      token_present: !!(ctx.security.token && ctx.security.token.length > 0),
      oauth_enabled: ctx.oauthEnabled === true,
      emergency_stop_active: ctx.security.stopped(),
      roots: ctx.security.roots,
      tasks: ctx.tasks.summary(),
      terminals: ctx.terminals.list().length,
      browser_running: !!ctx.browser?.context,
      registered_tools: registry.tools.size,
      memory_mb: Math.round(process.memoryUsage().rss / 1024 / 1024),
      node: process.version,
    }),
  });

  tools.push({
    name: 'system_info', group: 'discovery', description: 'Hardware and OS summary.',
    annotations: { readOnlyHint: true },
    inputSchema: S(),
    handler: async () => {
      const r = await psRun('sys.ps1', 'info', {}, { timeoutMs: 60000 });
      if (!r.ok) throw err('PS_FAILED', r.error || 'system info failed');
      return ok(r);
    },
  });

  tools.push({
    name: 'get_metrics', group: 'discovery', description: 'Per-tool call counts, error counts and timings.',
    annotations: { readOnlyHint: true },
    inputSchema: S(),
    handler: async () => {
      const snap = registry.metricsSnapshot();
      const mem = process.memoryUsage();
      return ok({
        ...snap,
        process: { pid: process.pid, rss_mb: Math.round(mem.rss / 1024 / 1024), heap_mb: Math.round(mem.heapUsed / 1024 / 1024) },
        tasks: ctx.tasks.summary(),
      });
    },
  });

  tools.push({
    name: 'get_logs', group: 'discovery', description: 'Read the audit log (all mutating calls and errors).',
    annotations: { readOnlyHint: true },
    inputSchema: S({ limit: P.integer('Max entries (default 100)'), offset: P.integer('Skip newest N'), tool: P.string('Filter by tool name') }),
    handler: async (args) => {
      const r = ctx.security.readAuditTail(Math.min(Number(args.limit) || 100, 1000), Number(args.offset) || 0);
      let entries = r.entries;
      if (args.tool) entries = entries.filter((e) => e.tool === args.tool);
      return ok({ total_lines: r.total, count: entries.length, entries });
    },
  });

  tools.push({
    name: 'diagnose_error', group: 'discovery', description: 'Explain an error code and suggest a fix.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ error_code: P.string('Error code from a tool result'), context: P.string('Optional context') }, ['error_code']),
    handler: async (args) => {
      const code = String(args.error_code);
      const help = ERROR_HELP[code] || 'No specific guidance for this code. Read error_message, then inspect the target with a read-only tool.';
      const recent = ctx.security.readAuditTail(20, 0).entries.filter((e) => e.error_code === code);
      return ok({ error_code: code, suggestion: help, recent_occurrences: recent.length, context: args.context || null });
    },
  });

  registry.addAll(tools);
}