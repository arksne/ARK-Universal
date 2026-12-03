// Universal PC MCP - Windows process, service, port and system tools
import net from 'node:net';
import { S, P } from '../registry.js';
import { ok } from '../core/result.js';
import { psRun, pwshPayload, err } from '../core/util.js';

export function register(registry, ctx) {
  const tools = [];

  tools.push({
    name: 'list_processes',
    group: 'process',
    description: 'List running processes with CPU, memory and window title.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ limit: P.integer('Max entries (default 200)') }),
    handler: async (args) => {
      const r = await psRun('proc.ps1', 'list', { limit: args.limit || 200 });
      if (!r.ok) throw err('PS_FAILED', r.error || 'list failed');
      return ok({ count: r.count, processes: r.processes });
    },
  });

  tools.push({
    name: 'process_info',
    group: 'process',
    description: 'Detailed information about one process.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ pid: P.integer('Process id') }, ['pid']),
    handler: async (args) => {
      const r = await psRun('proc.ps1', 'info', { pid: args.pid });
      if (!r.ok) throw err('PROCESS_NOT_FOUND', r.error || `Process ${args.pid} not found`);
      return ok(r);
    },
  });

  tools.push({
    name: 'start_process',
    group: 'process',
    description: 'Start an application or executable.',
    annotations: { readOnlyHint: false, destructiveHint: false, openWorldHint: true },
    inputSchema: S({ file: P.string('Executable or document path'), args: P.array('Arguments'), cwd: P.string('Working directory'), hidden: P.boolean('Start hidden') }, ['file']),
    handler: async (args) => {
      const r = await psRun('proc.ps1', 'start', { file: args.file, args: args.args || [], cwd: args.cwd || null, hidden: !!args.hidden });
      if (!r.ok) throw err('START_FAILED', r.error || 'Failed to start process');
      return ok(r);
    },
  });

  tools.push({
    name: 'stop_process',
    group: 'process',
    description: 'Stop a process (graceful window close first, then forced).',
    annotations: { readOnlyHint: false, destructiveHint: true },
    inputSchema: S({ pid: P.integer('Process id'), force: P.boolean('Force kill immediately') }, ['pid']),
    handler: async (args) => {
      const r = await psRun('proc.ps1', 'stop', { pid: args.pid, force: !!args.force });
      if (!r.ok) throw err('STOP_FAILED', r.error || `Failed to stop ${args.pid}`);
      return ok(r);
    },
  });

  tools.push({
    name: 'restart_process',
    group: 'process',
    description: 'Restart a process using its original command line (best effort).',
    annotations: { readOnlyHint: false, destructiveHint: true },
    inputSchema: S({ pid: P.integer('Process id') }, ['pid']),
    handler: async (args) => {
      const r = await psRun('proc.ps1', 'restart', { pid: args.pid });
      if (!r.ok) throw err('RESTART_FAILED', r.error || 'Restart failed');
      return ok(r);
    },
  });

  tools.push({
    name: 'process_resources',
    group: 'process',
    description: 'CPU percent, memory and uptime of a process (1s sample).',
    annotations: { readOnlyHint: true },
    inputSchema: S({ pid: P.integer('Process id') }, ['pid']),
    handler: async (args) => {
      const r = await psRun('proc.ps1', 'resources', { pid: args.pid }, { timeoutMs: 30000 });
      if (!r.ok) throw err('PROCESS_NOT_FOUND', r.error || `Process ${args.pid} not found`);
      return ok(r);
    },
  });

  tools.push({
    name: 'list_services',
    group: 'system',
    description: 'List Windows services (optionally filtered).',
    annotations: { readOnlyHint: true },
    inputSchema: S({ filter: P.string('Name/display-name substring') }),
    handler: async (args) => {
      const r = await psRun('proc.ps1', 'services', { filter: args.filter || null }, { timeoutMs: 60000 });
      if (!r.ok) throw err('PS_FAILED', r.error || 'services failed');
      return ok({ count: r.count, services: r.services });
    },
  });

  tools.push({
    name: 'service_status',
    group: 'system',
    description: 'Status of a single Windows service.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ name: P.string('Service name') }, ['name']),
    handler: async (args) => {
      const svc = await pwshPayload(
        'Get-Service -Name $p.name -ErrorAction Stop | Select-Object Name,DisplayName,Status,StartType | ConvertTo-Json -Compress',
        { name: args.name }, { timeoutMs: 30000 },
      );
      if (svc.error) throw err('SERVICE_NOT_FOUND', svc.error);
      return ok(svc);
    },
  });

  tools.push({
    name: 'list_ports',
    group: 'system',
    description: 'List TCP endpoints with owning process.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ port: P.integer('Filter by local port') }),
    handler: async (args) => {
      const r = await psRun('proc.ps1', 'ports', { port: args.port || null }, { timeoutMs: 60000 });
      if (!r.ok) throw err('PS_FAILED', r.error || 'ports failed');
      return ok({ count: r.count, ports: r.ports });
    },
  });

  tools.push({
    name: 'check_port',
    group: 'system',
    description: 'Check whether a TCP port is open on a host.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ port: P.integer('Port'), host: P.string('Host (default 127.0.0.1)'), timeout_ms: P.integer('Timeout (default 2000)') }, ['port']),
    handler: async (args) => {
      const host = args.host || '127.0.0.1';
      const port = Number(args.port);
      if (!Number.isInteger(port) || port < 1 || port > 65535) throw err('INVALID_PARAMS', 'port must be 1..65535');
      const started = Date.now();
      const open = await new Promise((resolve) => {
        const sock = net.connect({ host, port });
        const done = (v) => { try { sock.destroy(); } catch { /* ignore */ } resolve(v); };
        sock.setTimeout(Number(args.timeout_ms) || 2000);
        sock.once('connect', () => done(true));
        sock.once('timeout', () => done(false));
        sock.once('error', () => done(false));
      });
      return ok({ host, port, open, duration_ms: Date.now() - started });
    },
  });

  tools.push({
    name: 'system_resources',
    group: 'system',
    description: 'CPU, memory, top processes and drive usage.',
    annotations: { readOnlyHint: true },
    inputSchema: S(),
    handler: async () => {
      const r = await psRun('sys.ps1', 'resources', {}, { timeoutMs: 60000 });
      if (!r.ok) throw err('PS_FAILED', r.error || 'resources failed');
      return ok(r);
    },
  });

  tools.push({
    name: 'disk_usage',
    group: 'system',
    description: 'Disk usage for all drives, optionally for a specific path.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ path: P.string('Optional path') }),
    handler: async (args) => {
      const r = await psRun('sys.ps1', 'disks', { path: args.path || null }, { timeoutMs: 60000 });
      if (!r.ok) throw err('PS_FAILED', r.error || 'disk usage failed');
      return ok(r);
    },
  });

  tools.push({
    name: 'gpu_info',
    group: 'system',
    description: 'GPU controllers and nvidia-smi output when available.',
    annotations: { readOnlyHint: true },
    inputSchema: S(),
    handler: async () => {
      const r = await psRun('sys.ps1', 'gpu', {}, { timeoutMs: 60000 });
      if (!r.ok) throw err('PS_FAILED', r.error || 'gpu info failed');
      return ok(r);
    },
  });

  tools.push({
    name: 'hardware_info',
    group: 'system',
    description: 'Motherboard, BIOS, CPU, RAM modules and physical disks.',
    annotations: { readOnlyHint: true },
    inputSchema: S(),
    handler: async () => {
      const r = await psRun('sys.ps1', 'hardware', {}, { timeoutMs: 60000 });
      if (!r.ok) throw err('PS_FAILED', r.error || 'hardware info failed');
      return ok(r);
    },
  });

  tools.push({
    name: 'installed_programs',
    group: 'system',
    description: 'Installed programs from the Windows uninstall registry.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ filter: P.string('Name/publisher substring') }),
    handler: async (args) => {
      const r = await psRun('sys.ps1', 'installed_programs', { filter: args.filter || null }, { timeoutMs: 120000 });
      if (!r.ok) throw err('PS_FAILED', r.error || 'installed programs failed');
      return ok({ count: r.count, returned: r.returned, programs: r.programs });
    },
  });

  tools.push({
    name: 'installed_sdk_versions',
    group: 'system',
    description: 'Detect installed SDK/runtime versions (node, python, rust, git, dotnet, java, go, docker...).',
    annotations: { readOnlyHint: true },
    inputSchema: S(),
    handler: async () => {
      const r = await psRun('sys.ps1', 'sdk_versions', {}, { timeoutMs: 120000 });
      if (!r.ok) throw err('PS_FAILED', r.error || 'sdk versions failed');
      return ok({ tools: r.tools });
    },
  });

  tools.push({
    name: 'environment_info',
    group: 'system',
    description: 'Selected environment variables and PATH entries.',
    annotations: { readOnlyHint: true },
    inputSchema: S(),
    handler: async () => {
      const r = await psRun('sys.ps1', 'environment', {}, { timeoutMs: 30000 });
      if (!r.ok) throw err('PS_FAILED', r.error || 'environment info failed');
      return ok(r);
    },
  });

  registry.addAll(tools);
}