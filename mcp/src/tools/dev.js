// Universal PC MCP - project detection, dependencies, build, run
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import path from 'node:path';
import { S, P } from '../registry.js';
import { ok } from '../core/result.js';
import { err, readJsonSync, runProcess } from '../core/util.js';

const MARKERS = [
  ['package.json', 'node'],
  ['Cargo.toml', 'rust'],
  ['pyproject.toml', 'python'],
  ['requirements.txt', 'python'],
  ['setup.py', 'python'],
  ['go.mod', 'go'],
  ['CMakeLists.txt', 'cpp'],
  ['build.gradle', 'java-gradle'],
  ['pom.xml', 'java-maven'],
];

function detectType(dir) {
  for (const [file, type] of MARKERS) if (fs.existsSync(path.join(dir, file))) return type;
  const entries = fs.existsSync(dir) ? fs.readdirSync(dir) : [];
  if (entries.some((e) => e.endsWith('.csproj') || e.endsWith('.sln'))) return 'dotnet';
  return 'unknown';
}

function pkgManager(dir) {
  if (fs.existsSync(path.join(dir, 'pnpm-lock.yaml'))) return 'pnpm';
  if (fs.existsSync(path.join(dir, 'yarn.lock'))) return 'yarn';
  return 'npm';
}

const needsShell = (cmd) => ['npm', 'npx', 'pnpm', 'yarn'].includes(String(cmd).toLowerCase());

async function runTaskWait(ctx, { command, args, cwd, name, timeoutMs = 300000, encoding = 'utf8', shell = false }) {
  const t = await ctx.tasks.start({ command, args, cwd, name, kind: 'dev', shell: shell || needsShell(command) });
  const meta = await ctx.tasks.wait(t.id, timeoutMs);
  const limit = Number(ctx.config.maxOutputBytes) || 200000;
  const out = ctx.tasks.readOutput(t.id, 'stdout', 0, limit);
  const errOut = ctx.tasks.readOutput(t.id, 'stderr', 0, limit);
  return {
    task_id: t.id,
    status: meta.status,
    exit_code: meta.exit_code,
    duration_ms: meta.duration_ms,
    stdout: out.text,
    stderr: errOut.text,
    truncated: out.truncated || errOut.truncated,
    next_cursor: out.truncated ? out.next_cursor : null,
  };
}

export function register(registry, ctx) {
  const tools = [];
  const dirParam = { path: P.string('Project directory') };
  const readManifest=(dir,file)=>{
    const p=ctx.security.resolve(path.join(dir,file),{mustExist:true});
    const st=fs.statSync(p);
    if(!st.isFile()||st.size>1024*1024)throw err('MANIFEST_LIMIT','Manifest must be a regular file <=1 MiB');
    return fs.readFileSync(p,'utf8');
  };
  const pkgManifest=dir=>JSON.parse(readManifest(dir,'package.json').replace(/^\uFEFF/,''));


  tools.push({
    name: 'detect_project_type',
    group: 'dev',
    description: 'Detect project type by marker files (node, rust, python, go, dotnet, java, cpp).',
    annotations: { readOnlyHint: true },
    inputSchema: S({ ...dirParam }),
    handler: async (args) => {
      const dir = ctx.security.resolveDir(args.path || ctx.security.roots[0]);
      const type = detectType(dir);
      const info = { path: dir, type };
      if (type === 'node') info.package_manager = pkgManager(dir);
      return ok(info);
    },
  });

  tools.push({
    name: 'inspect_project',
    group: 'dev',
    description: 'Inspect a project: type, manifest, scripts, file counts, git state.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ ...dirParam, max_files: P.integer('Max files to count (default 20000)') }),
    handler: async (args) => {
      const dir = ctx.security.resolveDir(args.path || ctx.security.roots[0]);
      const type = detectType(dir);
      const result = { path: dir, type };
      if (type === 'node') {
        const pkg = pkgManifest(dir);
        result.name = pkg.name; result.version = pkg.version; result.scripts = Object.keys(pkg.scripts || {});
        result.dependencies = Object.keys(pkg.dependencies || {}).length;
        result.dev_dependencies = Object.keys(pkg.devDependencies || {}).length;
        result.package_manager = pkgManager(dir);
      } else if (type === 'rust') {
        const cargo = readManifest(dir,'Cargo.toml');
        result.package = /name\s*=\s*"([^"]+)"/.exec(cargo)?.[1] || null;
      } else if (type === 'python') {
        result.has_pyproject = fs.existsSync(path.join(dir, 'pyproject.toml'));
        result.has_requirements = fs.existsSync(path.join(dir, 'requirements.txt'));
      }
      const exts = {};
      let files = 0;
      const maxFiles = Math.min(Math.max(1,Number(args.max_files)||20000),200000);
      const stack = [dir];
      while (stack.length && files < maxFiles) {
        const cur = stack.pop();
        let entries = [];
        try { entries = await fsp.readdir(cur, { withFileTypes: true }); } catch { continue; }
        for (const e of entries) {
          if(files>=maxFiles)break;
          if (e.name === 'node_modules' || e.name === '.git' || e.name === 'target' || e.name === 'dist' || e.name === 'build') continue;
          const abs = path.join(cur,e.name);
          try{ctx.security.resolve(abs,{mustExist:true});if(e.isSymbolicLink())continue;}catch{continue;}
          if (e.isDirectory()) stack.push(abs);
          else {
            files++;
            const ext = path.extname(e.name).toLowerCase() || '(none)';
            exts[ext] = (exts[ext] || 0) + 1;
          }
        }
      }
      result.files = files;
      result.top_extensions = Object.entries(exts).sort((a, b) => b[1] - a[1]).slice(0, 10);
      try {
        const r = await runProcess('git', ['status', '--porcelain', '-b'], { cwd: dir, timeoutMs: 15000 });
        if (r.code === 0) {
          const lines = r.stdout.split(/\r?\n/).filter(Boolean);
          result.git = { branch: lines[0]?.replace(/^## /, ''), dirty_files: lines.length - 1 };
        }
      } catch { /* not a repo */ }
      return ok(result);
    },
  });

  tools.push({
    name: 'inspect_dependencies',
    group: 'dev',
    description: 'List declared dependencies for the detected project type.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ ...dirParam }),
    handler: async (args) => {
      const dir = ctx.security.resolveDir(args.path || ctx.security.roots[0]);
      const type = detectType(dir);
      if (type === 'node') {
        const pkg = pkgManifest(dir);
        return ok({ type, dependencies: pkg.dependencies || {}, dev_dependencies: pkg.devDependencies || {}, package_manager: pkgManager(dir) });
      }
      if (type === 'rust') {
        const cargo = readManifest(dir,'Cargo.toml');
        const deps = [];
        let section = null;
        for (const line of cargo.split(/\r?\n/)) {
          if (/^\[(.+)\]/.test(line)) { section = line.trim(); continue; }
          if (section && /dependencies/.test(section)) {
            const m = /^([A-Za-z0-9_-]+)\s*=/.exec(line.trim());
            if (m) deps.push(m[1]);
          }
        }
        return ok({ type, dependencies: deps });
      }
      if (type === 'python') {
        const req = path.join(dir, 'requirements.txt');
        const deps = fs.existsSync(req) ? readManifest(dir,'requirements.txt').split(/\r?\n/).filter((l) => l && !l.trim().startsWith('#')).map((l) => l.trim()) : [];
        return ok({ type, requirements: deps });
      }
      return ok({ type, note: 'No dependency manifest parser for this project type' });
    },
  });

  tools.push({
    name: 'install_dependencies',
    group: 'dev',
    description: 'Install project dependencies (npm/pnpm/yarn, pip, cargo, dotnet, go).',
    annotations: { readOnlyHint: false, destructiveHint: false, openWorldHint: true },
    inputSchema: S({ ...dirParam, timeout_ms: P.integer('Timeout (default 600000)') }),
    handler: async (args) => {
      const dir = ctx.security.resolveDir(args.path || ctx.security.roots[0]);
      const type = detectType(dir);
      const timeout = Math.min(Number(args.timeout_ms) || 600000, 1800000);
      let command, argv;
      if (type === 'node') {
        const pm = pkgManager(dir);
        command = pm; argv = pm === 'npm' ? ['install', '--no-fund', '--no-audit'] : ['install'];
      } else if (type === 'python') {
        const req = path.join(dir, 'requirements.txt');
        command = 'python'; argv = fs.existsSync(req) ? ['-m', 'pip', 'install', '-r', req] : ['-m', 'pip', 'install', '-e', '.'];
      } else if (type === 'rust') { command = 'cargo'; argv = ['fetch']; }
      else if (type === 'go') { command = 'go'; argv = ['mod', 'download']; }
      else if (type === 'dotnet') { command = 'dotnet'; argv = ['restore']; }
      else throw err('UNSUPPORTED_PROJECT', `Unknown project type in ${dir}`);
      const r = await runTaskWait(ctx, { command, args: argv, cwd: dir, name: `${command} install`, timeoutMs: timeout, shell: needsShell(command) });
      return ok({ type, ...r }, { task_id: r.task_id, stdout: r.stdout, stderr: r.stderr, exit_code: r.exit_code, truncated: r.truncated, next_cursor: r.next_cursor });
    },
  });

  tools.push({
    name: 'build_project',
    group: 'dev',
    description: 'Build the project with its native toolchain.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ ...dirParam, timeout_ms: P.integer('Timeout (default 600000)') }),
    handler: async (args) => {
      const dir = ctx.security.resolveDir(args.path || ctx.security.roots[0]);
      const type = detectType(dir);
      const timeout = Math.min(Number(args.timeout_ms) || 600000, 1800000);
      let command, argv;
      if (type === 'node') {
        const pkg = pkgManifest(dir);
        if (!pkg.scripts || !pkg.scripts.build) return ok({ type, skipped: true, reason: 'package.json has no build script', scripts: Object.keys(pkg.scripts || {}) });
        command = pkgManager(dir); argv = ['run', 'build'];
      } else if (type === 'rust') { command = 'cargo'; argv = ['build']; }
      else if (type === 'python') { command = 'python'; argv = ['-m', 'compileall', '-q', '.']; }
      else if (type === 'go') { command = 'go'; argv = ['build', './...']; }
      else if (type === 'dotnet') { command = 'dotnet'; argv = ['build']; }
      else throw err('UNSUPPORTED_PROJECT', `Unknown project type in ${dir}`);
      const r = await runTaskWait(ctx, { command, args: argv, cwd: dir, name: `${command} build`, timeoutMs: timeout, shell: needsShell(command) });
      return ok({ type, ...r }, { task_id: r.task_id, stdout: r.stdout, stderr: r.stderr, exit_code: r.exit_code, truncated: r.truncated, next_cursor: r.next_cursor });
    },
  });

  tools.push({
    name: 'run_project',
    group: 'dev',
    description: 'Run the project (background task by default so you can inspect output).',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ ...dirParam, script: P.string('npm script name (default dev/start)'), wait_ms: P.integer('Wait for startup output ms (default 5000)') }),
    handler: async (args) => {
      const dir = ctx.security.resolveDir(args.path || ctx.security.roots[0]);
      const type = detectType(dir);
      let command, argv;
      if (type === 'node') {
        const pkg = pkgManifest(dir);
        const scripts = pkg.scripts || {};
        const script = args.script || (scripts.dev ? 'dev' : scripts.start ? 'start' : null);
        if (!script) throw err('NO_RUN_SCRIPT', 'No dev/start script in package.json');
        command = pkgManager(dir); argv = ['run', script];
      } else if (type === 'rust') { command = 'cargo'; argv = ['run']; }
      else if (type === 'python') {
        const entry = ['main.py', 'app.py', 'manage.py'].map((f) => path.join(dir, f)).find((f) => fs.existsSync(f));
        if (!entry) throw err('NO_ENTRYPOINT', 'No main.py/app.py/manage.py found');
        command = 'python'; argv = [entry];
      } else if (type === 'go') { command = 'go'; argv = ['run', '.']; }
      else if (type === 'dotnet') { command = 'dotnet'; argv = ['run']; }
      else throw err('UNSUPPORTED_PROJECT', `Unknown project type in ${dir}`);
      const t = await ctx.tasks.start({ command, args: argv, cwd: dir, name: `${command} run`, kind: 'run', shell: needsShell(command) });
      await new Promise((r) => setTimeout(r, Math.min(Number(args.wait_ms) || 5000, 60000)));
      const meta = ctx.tasks.refresh(t.id);
      const out = ctx.tasks.readOutput(t.id, 'stdout', 0, Number(ctx.config.maxOutputBytes) || 200000);
      const errOut = ctx.tasks.readOutput(t.id, 'stderr', 0, Number(ctx.config.maxOutputBytes) || 200000);
      return ok({ task_id: t.id, status: meta.status, pid: meta.pid, stdout: out.text, stderr: errOut.text, command: `${command} ${argv.join(' ')}` }, { task_id: t.id, stdout: out.text, stderr: errOut.text, exit_code: meta.exit_code });
    },
  });

  tools.push({
    name: 'stop_project',
    group: 'dev',
    description: 'Stop a running project by task_id, pid or port.',
    annotations: { readOnlyHint: false, destructiveHint: true },
    inputSchema: S({ task_id: P.string('Task id from run_project'), pid: P.integer('Process id'), port: P.integer('Listening port') }),
    handler: async (args) => {
      if (args.task_id) return ok(await ctx.tasks.cancel(args.task_id));
      let pid = args.pid;
      if (!pid && args.port) {
        const { psRun } = await import('../core/util.js');
        const r = await psRun('proc.ps1', 'ports', { port: args.port });
        const hit = (r.ports || []).find((p) => p.local_port === Number(args.port) && p.pid);
        if (!hit) throw err('PORT_NOT_FOUND', `No listening process on port ${args.port}`);
        pid = hit.pid;
      }
      if (!pid) throw err('INVALID_PARAMS', 'Provide task_id, pid or port');
      const { psRun } = await import('../core/util.js');
      const r = await psRun('proc.ps1', 'stop', { pid, force: true });
      if (!r.ok) throw err('STOP_FAILED', r.error || `Failed to stop ${pid}`);
      return ok({ stopped_pid: pid, graceful: r.graceful });
    },
  });

  registry.addAll(tools);
}