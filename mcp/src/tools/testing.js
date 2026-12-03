// Universal PC MCP - testing engine
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import path from 'node:path';
import { S, P } from '../registry.js';
import { ok } from '../core/result.js';
import { err, readJsonSync, writeJsonAtomic, uid, nowIso, STATE_DIR, ensureDir } from '../core/util.js';

const REPORTS_DIR = path.join(STATE_DIR, 'reports');

function detectType(dir) {
  const markers = [['package.json', 'node'], ['Cargo.toml', 'rust'], ['pyproject.toml', 'python'], ['requirements.txt', 'python'], ['go.mod', 'go']];
  for (const [f, t] of markers) if (fs.existsSync(path.join(dir, f))) return t;
  if (fs.existsSync(dir) && fs.readdirSync(dir).some((e) => e.endsWith('.csproj'))) return 'dotnet';
  return 'unknown';
}

function pkgManager(dir) {
  if (fs.existsSync(path.join(dir, 'pnpm-lock.yaml'))) return 'pnpm';
  if (fs.existsSync(path.join(dir, 'yarn.lock'))) return 'yarn';
  return 'npm';
}

function parseSummary(type, text) {
  const s = { passed: null, failed: null, total: null };
  const patterns = [
    /Tests?:\s+(\d+)\s+passed(?:,\s+(\d+)\s+failed)?/i,
    /(\d+)\s+passed(?:,\s+(\d+)\s+failed)?/i,
    /test result:\s+\w+\.\s+(\d+)\s+passed;\s+(\d+)\s+failed/i,
    /(?:#|ℹ)\s*pass\s+(\d+)[\s\S]{0,200}?(?:#|ℹ)\s*fail\s+(\d+)/i,
    /(?:#|ℹ)\s*pass\s+(\d+)/i,
  ];
  for (const re of patterns) {
    const m = re.exec(text);
    if (m) {
      s.passed = Number(m[1]);
      s.failed = m[2] != null ? Number(m[2]) : 0;
      s.total = s.passed + s.failed;
      break;
    }
  }
  if (type === 'python') {
    const p = /(\d+) passed/.exec(text);
    const f = /(\d+) failed/.exec(text);
    if (p || f) {
      s.passed = p ? Number(p[1]) : 0;
      s.failed = f ? Number(f[1]) : 0;
      s.total = s.passed + s.failed;
    }
  }
  return s;
}

const needsShell = (cmd) => ['npm', 'npx', 'pnpm', 'yarn'].includes(String(cmd).toLowerCase());

function testCommand(dir, type, extraArgs = []) {
  if (type === 'node') {
    const pkg = readJsonSync(path.join(dir, 'package.json'), {});
    if (pkg.scripts && pkg.scripts.test) {
      const pm = pkgManager(dir);
      return { command: pm, args: ['test', ...(extraArgs.length ? ['--', ...extraArgs] : [])], shell: true };
    }
    if (fs.existsSync(path.join(dir, 'node_modules', '.bin', 'vitest'))) return { command: 'npx', args: ['vitest', 'run', ...extraArgs], shell: true };
    if (fs.existsSync(path.join(dir, 'node_modules', '.bin', 'jest'))) return { command: 'npx', args: ['jest', ...extraArgs], shell: true };
    throw err('NO_TEST_RUNNER', 'No test script or vitest/jest installed in node_modules');
  }
  if (type === 'python') return { command: 'python', args: ['-m', 'pytest', ...extraArgs], shell: false };
  if (type === 'rust') return { command: 'cargo', args: ['test', ...extraArgs], shell: false };
  if (type === 'go') return { command: 'go', args: ['test', './...', ...extraArgs], shell: false };
  if (type === 'dotnet') return { command: 'dotnet', args: ['test', ...extraArgs], shell: false };
  throw err('UNSUPPORTED_PROJECT', `Unknown project type in ${dir}`);
}

async function execute(ctx, dir, command, args, timeoutMs, name, shell = false) {
  const t = await ctx.tasks.start({ command, args, cwd: dir, name, kind: 'test', shell: shell || needsShell(command) });
  const meta = await ctx.tasks.wait(t.id, timeoutMs);
  const limit = Number(ctx.config.maxOutputBytes) || 200000;
  const out = ctx.tasks.readOutput(t.id, 'stdout', 0, limit);
  const errOut = ctx.tasks.readOutput(t.id, 'stderr', 0, limit);
  return {
    task_id: t.id, status: meta.status, exit_code: meta.exit_code, duration_ms: meta.duration_ms,
    stdout: out.text, stderr: errOut.text, truncated: out.truncated || errOut.truncated,
    next_cursor: out.truncated ? out.next_cursor : null,
    combined: `${out.text}\n${errOut.text}`,
  };
}

async function saveReport(dir, type, command, result, label) {
  await ensureDir(REPORTS_DIR);
  const id = uid('report');
  const summary = parseSummary(type, result.combined);
  const report = {
    id, label: label || null, ts: nowIso(), project: dir, type,
    command, task_id: result.task_id, exit_code: result.exit_code, status: result.status,
    duration_ms: result.duration_ms, summary,
    output_tail: result.combined.slice(-6000),
  };
  await writeJsonAtomic(path.join(REPORTS_DIR, `${id}.json`), report);
  return report;
}

export function register(registry, ctx) {
  const tools = [];
  const base = { path: P.string('Project directory'), args: P.array('Extra argument for the test runner'), timeout_ms: P.integer('Timeout (default 600000)'), background: P.boolean('Do not wait for completion') };

  const runSuite = (label, defaults = {}) => async (args) => {
    const dir = ctx.security.resolveDir(args.path || ctx.security.roots[0]);
    const type = detectType(dir);
    const { command, args: cmdArgs, shell } = testCommand(dir, type, [...(defaults.args || []), ...((args.args || []).map(String))]);
    const timeout = Math.min(Number(args.timeout_ms) || 600000, 1800000);
    if (args.background) {
      const t = await ctx.tasks.start({ command, args: cmdArgs, cwd: dir, name: `test:${label}`, kind: 'test', shell });
      return ok({ task_id: t.id, status: 'running', command: `${command} ${cmdArgs.join(' ')}`, hint: 'Use get_task_output / get_task_status' }, { task_id: t.id });
    }
    const result = await execute(ctx, dir, command, cmdArgs, timeout, `test:${label}`, shell);
    const report = await saveReport(dir, type, `${command} ${cmdArgs.join(' ')}`, result, label);
    return ok({ report_id: report.id, summary: report.summary, ...result }, { task_id: result.task_id, stdout: result.stdout, stderr: result.stderr, exit_code: result.exit_code, truncated: result.truncated, next_cursor: result.next_cursor });
  };

  tools.push({
    name: 'run_tests', group: 'testing', description: 'Detect and run the project test suite; returns parsed summary and stores a report.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S(base), handler: runSuite('tests'),
  });
  tools.push({ name: 'run_unit_tests', group: 'testing', description: 'Run unit tests (same detected runner, label=unit).', annotations: { readOnlyHint: false }, inputSchema: S(base), handler: runSuite('unit') });
  tools.push({ name: 'run_integration_tests', group: 'testing', description: 'Run integration tests (label=integration).', annotations: { readOnlyHint: false }, inputSchema: S(base), handler: runSuite('integration') });
  tools.push({ name: 'run_e2e_tests', group: 'testing', description: 'Run end-to-end tests (label=e2e).', annotations: { readOnlyHint: false }, inputSchema: S(base), handler: runSuite('e2e') });

  tools.push({
    name: 'run_linter', group: 'testing', description: 'Run the linter appropriate for the project.', annotations: { readOnlyHint: false },
    inputSchema: S({ ...base, timeout_ms: P.integer('Timeout (default 300000)') }),
    handler: async (args) => {
      const dir = ctx.security.resolveDir(args.path || ctx.security.roots[0]);
      const type = detectType(dir);
      let command, argv;
      if (type === 'node') {
        const pkg = readJsonSync(path.join(dir, 'package.json'), {});
        if (pkg.scripts && pkg.scripts.lint) { command = pkgManager(dir); argv = ['run', 'lint', ...(args.args || [])]; }
        else if (fs.existsSync(path.join(dir, 'node_modules', '.bin', 'eslint'))) { command = 'npx'; argv = ['eslint', '.', ...(args.args || [])]; }
        else throw err('NO_LINTER', 'No lint script or eslint installed');
      } else if (type === 'python') { command = 'ruff'; argv = ['check', '.', ...(args.args || [])]; }
      else if (type === 'rust') { command = 'cargo'; argv = ['clippy', '--', '-D', 'warnings']; }
      else if (type === 'go') { command = 'go'; argv = ['vet', './...']; }
      else throw err('UNSUPPORTED_PROJECT', `Unknown project type in ${dir}`);
      const r = await execute(ctx, dir, command, argv, Math.min(Number(args.timeout_ms) || 300000, 1200000), 'lint', needsShell(command));
      return ok({ command: `${command} ${argv.join(' ')}`, ...r }, { task_id: r.task_id, stdout: r.stdout, stderr: r.stderr, exit_code: r.exit_code, truncated: r.truncated });
    },
  });

  tools.push({
    name: 'run_typecheck', group: 'testing', description: 'Run a type checker (tsc --noEmit, mypy, cargo check).', annotations: { readOnlyHint: false },
    inputSchema: S({ ...base, timeout_ms: P.integer('Timeout (default 300000)') }),
    handler: async (args) => {
      const dir = ctx.security.resolveDir(args.path || ctx.security.roots[0]);
      const type = detectType(dir);
      let command, argv;
      if (type === 'node') {
        if (!fs.existsSync(path.join(dir, 'tsconfig.json'))) throw err('NO_TSCONFIG', 'No tsconfig.json in project');
        command = 'npx'; argv = ['tsc', '--noEmit'];
      } else if (type === 'python') { command = 'python'; argv = ['-m', 'mypy', '.']; }
      else if (type === 'rust') { command = 'cargo'; argv = ['check']; }
      else throw err('UNSUPPORTED_PROJECT', `Type checking is not supported for ${type}`);
      const r = await execute(ctx, dir, command, argv, Math.min(Number(args.timeout_ms) || 300000, 1200000), 'typecheck', needsShell(command));
      return ok({ command: `${command} ${argv.join(' ')}`, ...r }, { task_id: r.task_id, stdout: r.stdout, stderr: r.stderr, exit_code: r.exit_code, truncated: r.truncated });
    },
  });

  tools.push({
    name: 'run_benchmark', group: 'testing', description: 'Run a benchmark script (npm bench, cargo bench, pytest-benchmark).', annotations: { readOnlyHint: false },
    inputSchema: S({ ...base, timeout_ms: P.integer('Timeout (default 600000)') }),
    handler: async (args) => {
      const dir = ctx.security.resolveDir(args.path || ctx.security.roots[0]);
      const type = detectType(dir);
      let command, argv;
      if (type === 'node') {
        const pkg = readJsonSync(path.join(dir, 'package.json'), {});
        if (!pkg.scripts || !pkg.scripts.bench) throw err('NO_BENCHMARK', 'No bench script in package.json');
        command = pkgManager(dir); argv = ['run', 'bench'];
      } else if (type === 'rust') { command = 'cargo'; argv = ['bench']; }
      else if (type === 'python') { command = 'python'; argv = ['-m', 'pytest', '--benchmark-only']; }
      else throw err('NO_BENCHMARK', `No benchmark runner for ${type}`);
      const r = await execute(ctx, dir, command, argv, Math.min(Number(args.timeout_ms) || 600000, 1800000), 'bench', needsShell(command));
      return ok({ command: `${command} ${argv.join(' ')}`, ...r }, { task_id: r.task_id, stdout: r.stdout, stderr: r.stderr, exit_code: r.exit_code, truncated: r.truncated });
    },
  });

  tools.push({
    name: 'get_test_report', group: 'testing', description: 'Get a stored test report (by id, task id, or latest).', annotations: { readOnlyHint: true },
    inputSchema: S({ report_id: P.string('Report id'), task_id: P.string('Task id') }),
    handler: async (args) => {
      await ensureDir(REPORTS_DIR);
      const files = fs.readdirSync(REPORTS_DIR).filter((f) => f.endsWith('.json'));
      const reports = files.map((f) => readJsonSync(path.join(REPORTS_DIR, f), null)).filter(Boolean).sort((a, b) => (a.ts < b.ts ? 1 : -1));
      let rep = null;
      if (args.report_id) rep = reports.find((r) => r.id === args.report_id);
      else if (args.task_id) rep = reports.find((r) => r.task_id === args.task_id);
      else rep = reports[0];
      if (!rep) throw err('REPORT_NOT_FOUND', 'No matching report');
      return ok(rep);
    },
  });

  tools.push({
    name: 'compare_test_results', group: 'testing', description: 'Compare two test reports.', annotations: { readOnlyHint: true },
    inputSchema: S({ report_a: P.string('First report id'), report_b: P.string('Second report id (default latest)') }, ['report_a']),
    handler: async (args) => {
      const load = (id) => readJsonSync(path.join(REPORTS_DIR, `${path.basename(String(id))}.json`), null);
      const a = load(args.report_a);
      if (!a) throw err('REPORT_NOT_FOUND', `Report not found: ${args.report_a}`);
      let b;
      if (args.report_b) b = load(args.report_b);
      else {
        const files = fs.existsSync(REPORTS_DIR) ? fs.readdirSync(REPORTS_DIR).filter((f) => f.endsWith('.json')) : [];
        const all = files.map((f) => readJsonSync(path.join(REPORTS_DIR, f), null)).filter(Boolean).sort((x, y) => (x.ts < y.ts ? 1 : -1));
        b = all[0];
      }
      if (!b) throw err('REPORT_NOT_FOUND', 'No second report available');
      const delta = (k) => (b.summary?.[k] ?? 0) - (a.summary?.[k] ?? 0);
      return ok({
        a: { id: a.id, ts: a.ts, summary: a.summary, exit_code: a.exit_code },
        b: { id: b.id, ts: b.ts, summary: b.summary, exit_code: b.exit_code },
        delta: { passed: delta('passed'), failed: delta('failed'), total: delta('total') },
        regressions: (b.summary?.failed ?? 0) > (a.summary?.failed ?? 0),
      });
    },
  });

  tools.push({
    name: 'run_regression_tests', group: 'testing', description: 'Run tests twice and compare the results.', annotations: { readOnlyHint: false },
    inputSchema: S({ ...base, timeout_ms: P.integer('Timeout per run (default 600000)') }),
    handler: async (args) => {
      const dir = ctx.security.resolveDir(args.path || ctx.security.roots[0]);
      const type = detectType(dir);
      const { command, args: argv, shell } = testCommand(dir, type, (args.args || []).map(String));
      const timeout = Math.min(Number(args.timeout_ms) || 600000, 1800000);
      const r1 = await execute(ctx, dir, command, argv, timeout, 'regression:1', shell);
      const r2 = await execute(ctx, dir, command, argv, timeout, 'regression:2', shell);
      const rep1 = await saveReport(dir, type, `${command} ${argv.join(' ')}`, r1, 'regression-1');
      const rep2 = await saveReport(dir, type, `${command} ${argv.join(' ')}`, r2, 'regression-2');
      return ok({
        run1: { report_id: rep1.id, exit_code: r1.exit_code, summary: rep1.summary },
        run2: { report_id: rep2.id, exit_code: r2.exit_code, summary: rep2.summary },
        stable: r1.exit_code === r2.exit_code && rep1.summary.failed === rep2.summary.failed,
      });
    },
  });

  tools.push({
    name: 'collect_coverage', group: 'testing', description: 'Run tests with coverage flags and return coverage output/files.', annotations: { readOnlyHint: false },
    inputSchema: S({ ...base, timeout_ms: P.integer('Timeout (default 900000)') }),
    handler: async (args) => {
      const dir = ctx.security.resolveDir(args.path || ctx.security.roots[0]);
      const type = detectType(dir);
      let command, argv;
      if (type === 'node') {
        const pkg = readJsonSync(path.join(dir, 'package.json'), {});
        if (pkg.scripts && pkg.scripts.coverage) { command = pkgManager(dir); argv = ['run', 'coverage']; }
        else { command = pkgManager(dir); argv = ['test', '--', '--coverage']; }
      } else if (type === 'python') { command = 'python'; argv = ['-m', 'pytest', '--cov=.' ]; }
      else throw err('NO_COVERAGE', `Coverage collection is not configured for ${type}`);
      const r = await execute(ctx, dir, command, argv, Math.min(Number(args.timeout_ms) || 900000, 1800000), 'coverage', needsShell(command));
      let summaryFile = null;
      for (const rel of ['coverage/coverage-summary.json', 'coverage-summary.json']) {
        const p = path.join(dir, rel);
        if (fs.existsSync(p)) summaryFile = p;
      }
      const coverage = summaryFile ? readJsonSync(summaryFile, null) : null;
      return ok({ command: `${command} ${argv.join(' ')}`, coverage_summary: coverage, exit_code: r.exit_code, stdout: r.stdout.slice(-8000), stderr: r.stderr.slice(-4000) }, { task_id: r.task_id, exit_code: r.exit_code });
    },
  });

  tools.push({
    name: 'inspect_build_errors', group: 'testing', description: 'Run the build and extract structured error lines.', annotations: { readOnlyHint: false },
    inputSchema: S({ ...base, timeout_ms: P.integer('Timeout (default 600000)') }),
    handler: async (args) => {
      const dir = ctx.security.resolveDir(args.path || ctx.security.roots[0]);
      const type = detectType(dir);
      let command, argv;
      if (type === 'node') { command = pkgManager(dir); argv = ['run', 'build']; }
      else if (type === 'rust') { command = 'cargo'; argv = ['build']; }
      else if (type === 'python') { command = 'python'; argv = ['-m', 'compileall', '-q', '.']; }
      else if (type === 'go') { command = 'go'; argv = ['build', './...']; }
      else if (type === 'dotnet') { command = 'dotnet'; argv = ['build']; }
      else throw err('UNSUPPORTED_PROJECT', `Unknown project type in ${dir}`);
      const r = await execute(ctx, dir, command, argv, Math.min(Number(args.timeout_ms) || 600000, 1800000), 'build', needsShell(command));
      const errors = [];
      const lines = r.combined.split(/\r?\n/);
      for (const line of lines) {
        if (/error(\[E\d+\])?:/i.test(line) || /\((\d+),(\d+)\):\s+error\s+TS\d+/i.test(line) || /^error:/i.test(line)) {
          errors.push(line.trim().slice(0, 500));
          if (errors.length >= 100) break;
        }
      }
      return ok({ command: `${command} ${argv.join(' ')}`, exit_code: r.exit_code, error_count: errors.length, errors, output_tail: r.combined.slice(-8000) }, { task_id: r.task_id, stdout: r.stdout, stderr: r.stderr, exit_code: r.exit_code });
    },
  });

  tools.push({
    name: 'reproduce_bug', group: 'testing', description: 'Run a command repeatedly and report whether the failure reproduces.', annotations: { readOnlyHint: false },
    inputSchema: S({ command: P.string('Shell command to run'), cwd: P.string('Working directory'), runs: P.integer('Attempts (default 3)'), timeout_ms: P.integer('Timeout per run (default 120000)'), shell: P.string('powershell (default) or cmd') }, ['command']),
    handler: async (args) => {
      const cwd = args.cwd ? ctx.security.resolveDir(args.cwd) : ctx.security.roots[0];
      const runs = Math.min(Math.max(Number(args.runs) || 3, 1), 20);
      const results = [];
      for (let i = 1; i <= runs; i++) {
        const isCmd = String(args.shell || '').toLowerCase() === 'cmd';
        const t = await ctx.tasks.start({
          command: isCmd ? 'cmd.exe' : 'pwsh',
          args: isCmd ? ['/d', '/s', '/c', String(args.command)] : ['-NoLogo', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-Command', String(args.command)],
          cwd, name: `repro:${i}`, kind: 'repro',
        });
        const meta = await ctx.tasks.wait(t.id, Math.min(Number(args.timeout_ms) || 120000, 600000));
        const out = ctx.tasks.readOutput(t.id, 'stdout', 0, 20000);
        const errOut = ctx.tasks.readOutput(t.id, 'stderr', 0, 20000);
        results.push({ run: i, task_id: t.id, status: meta.status, exit_code: meta.exit_code, output_tail: (out.text + '\n' + errOut.text).slice(-2000) });
      }
      const failed = results.filter((r) => r.exit_code !== 0).length;
      return ok({ runs, failures: failed, reproduced: failed > 0, results });
    },
  });

  tools.push({
    name: 'collect_debug_artifacts', group: 'testing', description: 'Collect logs/screenshots/files for a task into the artifact store.', annotations: { readOnlyHint: false },
    inputSchema: S({ task_id: P.string('Task id'), paths: P.array('Additional file paths to collect') }),
    handler: async (args) => {
      const collected = [];
      if (args.task_id) {
        const meta = ctx.tasks.refresh(args.task_id);
        if (!meta) throw err('TASK_NOT_FOUND', `Unknown task: ${args.task_id}`);
        const dir = path.join(STATE_DIR, 'tasks', args.task_id);
        for (const [stream, file] of [['stdout', 'stdout.log'], ['stderr', 'stderr.log']]) {
          const p = path.join(dir, file);
          if (fs.existsSync(p)) collected.push(await ctx.artifacts.saveFile(p, { prefix: `task_${stream}` }));
        }
        for (const a of meta.artifacts || []) collected.push(a);
      }
      for (const p of args.paths || []) {
        const abs = ctx.security.resolve(p, { mustExist: true });
        collected.push(await ctx.artifacts.saveFile(abs, { prefix: 'debug' }));
      }
      return ok({ count: collected.length, artifacts: collected });
    },
  });

  registry.addAll(tools);
}