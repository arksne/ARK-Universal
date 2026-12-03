// Universal PC MCP - git tools
import path from 'node:path';
import fs from 'node:fs';
import { S, P } from '../registry.js';
import { ok, fail } from '../core/result.js';
import { runProcess, err } from '../core/util.js';

const SECRET_PATTERNS = [
  { name: 'AWS access key', re: /AKIA[0-9A-Z]{16}/ },
  { name: 'Private key block', re: /-----BEGIN (RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----/ },
  { name: 'OpenAI key', re: /sk-[A-Za-z0-9]{20,}/ },
  { name: 'GitHub token', re: /gh[pousr]_[A-Za-z0-9]{20,}/ },
  { name: 'Slack token', re: /xox[baprs]-[A-Za-z0-9-]{10,}/ },
  { name: 'Google API key', re: /AIza[0-9A-Za-z\-_]{35}/ },
  { name: 'Assigned secret', re: /(password|secret|api[_-]?key|token)\s*[:=]\s*['"][^'"\s]{8,}['"]/i },
];

function scanText(text) {
  const hits = [];
  for (const p of SECRET_PATTERNS) {
    const m = p.re.exec(text);
    if (m) hits.push({ type: p.name, sample: '[redacted]' });
  }
  return hits;
}

async function gitCmd(ctx, cwdArg, args, { timeoutMs = 60000 } = {}) {
  const dir = ctx.security.resolveDir(cwdArg || ctx.security.roots[0]);
  const probe=await runProcess('git',['rev-parse','--show-toplevel'],{cwd:dir,timeoutMs:10000,maxBuffer:8192});
  if(probe.code!==0)throw err('GIT_FAILED','Not a working tree');
  ctx.security.resolveDir(probe.stdout.trim());
  const r = await runProcess('git', args, {
    cwd: dir, timeoutMs,
    env: { GIT_TERMINAL_PROMPT: '0', GIT_PAGER: 'cat', GIT_ASKPASS: 'echo' },
    maxBuffer: 16 * 1024 * 1024,
  });
  return { dir, r };
}

function pack(dir, args, r, { mustSucceed = false } = {}) {
  const base = { cwd: dir, git_args: args, exit_code: r.code, stdout: r.stdout, stderr: r.stderr, duration_ms: r.durationMs };
  if (r.code !== 0) return fail('GIT_FAILED', (r.stderr || r.stdout || `git exited with ${r.code}`).trim(), base);
  return ok(base, { stdout: r.stdout, stderr: r.stderr, exit_code: r.code });
}

export function register(registry, ctx) {
  const cfg = ctx.config.git || {};
  const tools = [];
  function ref(value){if(typeof value!=='string'||!value||value.startsWith('-')||/[\x00-\x1f]/.test(value))throw err('INVALID_PARAMS','Invalid Git ref');return value;}
  const remoteAllowed=()=>{if(cfg.allowRemote!==true)throw err('REMOTE_DISABLED','Remote Git operations require explicit local configuration');};

  const cwdParam = { cwd: P.string('Repository directory (default first root)'), timeout_ms: P.integer('Timeout ms') };

  tools.push({
    name: 'git_status', group: 'git', description: 'Show git status (porcelain + branch).', annotations: { readOnlyHint: true },
    inputSchema: S({ ...cwdParam }),
    handler: async (args) => {
      const { dir, r } = await gitCmd(ctx, args.cwd, ['status', '--porcelain=v1', '-b'], { timeoutMs: args.timeout_ms });
      if(r.code!==0)return pack(dir,['status'],r);
      const lines = r.stdout.split(/\r?\n/).filter(Boolean);
      const branch = lines[0]?.replace(/^## /, '') || null;
      const files = lines.slice(1).map((l) => ({ status: l.slice(0, 2).trim(), path: l.slice(3) }));
      return ok({ cwd: dir, branch, files, raw: r.stdout, exit_code: r.code, stderr: r.stderr });
    },
  });

  tools.push({
    name: 'git_diff', group: 'git', description: 'Show working tree or staged diff.', annotations: { readOnlyHint: true },
    inputSchema: S({ ...cwdParam, staged: P.boolean('Show staged diff'), path: P.string('Limit to a path') }),
    handler: async (args) => {
      const gargs = ['diff', '--no-color'];
      if (args.staged) gargs.push('--cached');
      if (args.path) {ctx.security.resolve(path.resolve(ctx.security.resolveDir(args.cwd||ctx.security.roots[0]),args.path));gargs.push('--',args.path);}
      const { dir, r } = await gitCmd(ctx, args.cwd, gargs, { timeoutMs: args.timeout_ms });
      if(r.code!==0)return pack(dir,gargs,r);
      const limit = 200000;
      const out = r.stdout.length > limit ? r.stdout.slice(0, limit) + '\n... [truncated]' : r.stdout;
      return ok({ cwd: dir, staged: !!args.staged, diff: out, empty: !r.stdout.trim(), truncated: r.stdout.length > limit });
    },
  });

  tools.push({
    name: 'git_log', group: 'git', description: 'Show recent commits.', annotations: { readOnlyHint: true },
    inputSchema: S({ ...cwdParam, limit: P.integer('Commits (default 20)'), oneline: P.boolean('One line per commit (default true)') }),
    handler: async (args) => {
      const n = Math.min(Math.max(Number(args.limit) || 20, 1), 500);
      const gargs = ['log', `-n${n}`, '--decorate'];
      if (args.oneline !== false) gargs.push('--oneline');
      else gargs.push('--format=%H%n%an <%ae>%n%ad%n%s%n%b%n---');
      const { dir, r } = await gitCmd(ctx, args.cwd, gargs, { timeoutMs: args.timeout_ms });
      return pack(dir, gargs, r);
    },
  });

  tools.push({
    name: 'git_branch', group: 'git', description: 'List local and remote branches.', annotations: { readOnlyHint: true },
    inputSchema: S({ ...cwdParam }),
    handler: async (args) => {
      const gargs = ['branch', '-a', '-vv'];
      const { dir, r } = await gitCmd(ctx, args.cwd, gargs, { timeoutMs: args.timeout_ms });
      return pack(dir, gargs, r);
    },
  });

  tools.push({
    name: 'git_checkout', group: 'git', description: 'Checkout a branch or ref.', annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ ...cwdParam, ref: P.string('Branch or ref'), create: P.boolean('Create branch (-b)') }, ['ref']),
    handler: async (args) => {
      const gargs = ['checkout'];
      if (args.create) gargs.push('-b');
      gargs.push(ref(args.ref));
      const { dir, r } = await gitCmd(ctx, args.cwd, gargs);
      return pack(dir, gargs, r, { mustSucceed: true });
    },
  });

  tools.push({
    name: 'git_create_branch', group: 'git', description: 'Create and checkout a new branch.', annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ ...cwdParam, name: P.string('New branch name'), from: P.string('Starting ref') }, ['name']),
    handler: async (args) => {
      const gargs = ['checkout', '-b', ref(args.name)];
      if (args.from) gargs.push(ref(args.from));
      const { dir, r } = await gitCmd(ctx, args.cwd, gargs);
      return pack(dir, gargs, r, { mustSucceed: true });
    },
  });

  tools.push({
    name: 'git_commit', group: 'git', description: 'Stage changes and commit (scans staged diff for secrets first).', annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ ...cwdParam, message: P.string('Commit message'), add_all: P.boolean('Stage all changes first (default true)') }, ['message']),
    handler: async (args) => {
      if (args.add_all !== false) {
        const add = await gitCmd(ctx, args.cwd, ['add', '-A']);
        if (add.r.code !== 0) return pack(add.dir, ['add', '-A'], add.r, { mustSucceed: true });
      }
      if (cfg.secretScan !== false) {
        const d = await gitCmd(ctx, args.cwd, ['diff', '--cached', '--no-color']);
        if(d.r.code!==0)return pack(d.dir,['diff/log'],d.r);
        if(d.r.truncated)throw err('GIT_SCAN_INCOMPLETE','Secret scan output exceeded byte budget');
        const hits = scanText(d.r.stdout);
        if (hits.length) return fail('SECRETS_DETECTED', 'Staged diff contains possible secrets; commit refused.', { result: { hits } });
      }
      const gargs = ['commit', '-m', String(args.message)];
      const { dir, r } = await gitCmd(ctx, args.cwd, gargs);
      return pack(dir, gargs, r, { mustSucceed: true });
    },
  });

  tools.push({
    name: 'git_show', group: 'git', description: 'Show a commit or object.', annotations: { readOnlyHint: true },
    inputSchema: S({ ...cwdParam, ref: P.string('Commit/ref (default HEAD)'), stat_only: P.boolean('Only stats') }),
    handler: async (args) => {
      const gargs = ['show', '--no-color'];
      if (args.stat_only) gargs.push('--stat');
      gargs.push(ref(args.ref || 'HEAD'));
      const { dir, r } = await gitCmd(ctx, args.cwd, gargs);
      if(r.code!==0)return pack(dir,gargs,r);
      const out = r.stdout.length > 200000 ? r.stdout.slice(0, 200000) + '\n... [truncated]' : r.stdout;
      return ok({ cwd: dir, output: out, exit_code: r.code, truncated: r.stdout.length > 200000 });
    },
  });

  tools.push({
    name: 'git_fetch', group: 'git', description: 'Fetch from a remote.', annotations: { readOnlyHint: false, destructiveHint: false, openWorldHint: true },
    inputSchema: S({ ...cwdParam, remote: P.string('Remote (default origin)') }),
    handler: async (args) => {
      remoteAllowed();
      const gargs = ['fetch', ref(args.remote || 'origin')];
      const { dir, r } = await gitCmd(ctx, args.cwd, gargs, { timeoutMs: args.timeout_ms || 300000 });
      return pack(dir, gargs, r);
    },
  });

  tools.push({
    name: 'git_pull', group: 'git', description: 'Pull from a remote.', annotations: { readOnlyHint: false, destructiveHint: false, openWorldHint: true },
    inputSchema: S({ ...cwdParam, remote: P.string('Remote'), branch: P.string('Branch') }),
    handler: async (args) => {
      remoteAllowed();
      const gargs = ['pull'];
      if (args.remote) gargs.push(ref(args.remote));
      if (args.branch) gargs.push(ref(args.branch));
      const { dir, r } = await gitCmd(ctx, args.cwd, gargs, { timeoutMs: args.timeout_ms || 300000 });
      return pack(dir, gargs, r);
    },
  });

  tools.push({
    name: 'git_push', group: 'git', description: 'Push to a remote (checks for secrets in unpushed commits first).', annotations: { readOnlyHint: false, destructiveHint: false, openWorldHint: true },
    inputSchema: S({ ...cwdParam, remote: P.string('Remote (default origin)'), branch: P.string('Branch'), set_upstream: P.boolean('Set upstream (-u)'), force_with_lease: P.boolean('Use --force-with-lease') }),
    handler: async (args) => {
      if (cfg.allowPush !== true || cfg.allowRemote !== true) return fail('PUSH_DISABLED', 'git push is disabled in config.json (git.allowPush=false)');
      if (cfg.secretScan !== false) {
        const d = await gitCmd(ctx, args.cwd, ['log', '-1', '-p', '--no-color']);
        if(d.r.code!==0)return pack(d.dir,['diff/log'],d.r);
        if(d.r.truncated)throw err('GIT_SCAN_INCOMPLETE','Secret scan output exceeded byte budget');
        const hits = scanText(d.r.stdout);
        if (hits.length) return fail('SECRETS_DETECTED', 'Latest commit diff contains possible secrets; push refused.', { result: { hits } });
      }
      const gargs = ['push'];
      if (args.force_with_lease) gargs.push('--force-with-lease');
      if (args.set_upstream) gargs.push('-u');
      if (args.remote) gargs.push(ref(args.remote));
      if (args.branch) gargs.push(ref(args.branch));
      const { dir, r } = await gitCmd(ctx, args.cwd, gargs, { timeoutMs: args.timeout_ms || 300000 });
      return pack(dir, gargs, r);
    },
  });

  tools.push({
    name: 'git_merge', group: 'git', description: 'Merge a branch into the current branch.', annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ ...cwdParam, branch: P.string('Branch to merge'), no_ff: P.boolean('No fast-forward') }, ['branch']),
    handler: async (args) => {
      const gargs = ['merge', '--no-color'];
      if (args.no_ff) gargs.push('--no-ff');
      gargs.push(ref(args.branch));
      const { dir, r } = await gitCmd(ctx, args.cwd, gargs);
      return pack(dir, gargs, r);
    },
  });

  tools.push({
    name: 'git_stash', group: 'git', description: 'Manage stashes: list, push, pop, apply, drop.', annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ ...cwdParam, action: P.string('list | push | pop | apply | drop (default list)'), message: P.string('Stash message'), index: P.integer('Stash index (default 0)') }),
    handler: async (args) => {
      const action = String(args.action || 'list');
      const idx = String(Number(args.index) || 0);
      const map = {
        list: ['stash', 'list'],
        push: ['stash', 'push', ...(args.message ? ['-m', String(args.message)] : [])],
        pop: ['stash', 'pop', `stash@{${idx}}`],
        apply: ['stash', 'apply', `stash@{${idx}}`],
        drop: ['stash', 'drop', `stash@{${idx}}`],
      };
      if (!map[action]) throw err('INVALID_PARAMS', 'action must be list, push, pop, apply or drop');
      const { dir, r } = await gitCmd(ctx, args.cwd, map[action]);
      return pack(dir, map[action], r, { mustSucceed: action !== 'list' });
    },
  });

  tools.push({
    name: 'git_restore', group: 'git', description: 'Restore files from HEAD or the index (backs up touched files).', annotations: { readOnlyHint: false, destructiveHint: true },
    inputSchema: S({ ...cwdParam, paths: P.array('Paths to restore (omit with all=true)'), all: P.boolean('Restore all changes'), staged: P.boolean('Restore from index (--staged)') }),
    handler: async (args) => {
      const dir=ctx.security.resolveDir(args.cwd||ctx.security.roots[0]);
      if(args.all)throw err('INVALID_PARAMS','Restore requires explicit literal paths; bulk restore is not yet verified');
      if(!Array.isArray(args.paths)||!args.paths.length||args.paths.length>100)throw err('INVALID_PARAMS','Provide 1-100 literal paths');
      const targets=args.paths.map(p=>{
       if(typeof p!=='string'||!p||path.isAbsolute(p)||p.split(/[\\/]/).some(x=>x==='..'||x==='.git')||/[:*?\[\]]/.test(p))throw err('INVALID_PARAMS','Literal project-relative path required');
       const abs=ctx.security.resolve(path.resolve(dir,p),{write:true});
       if(fs.existsSync(abs)&&!fs.statSync(abs).isFile())throw err('INVALID_PARAMS','Explicit files only');
       return abs;
      });
      if(new Set(targets).size!==targets.length)throw err('INVALID_PARAMS','Duplicate paths');
      const backups=[];
      if(!args.staged)for(const abs of targets)if(fs.existsSync(abs))backups.push((await ctx.backups.create(abs,{label:path.basename(abs)})).id);
      const gargs=['--literal-pathspecs','restore',...(args.staged?['--staged']:[]),'--',...targets.map(p=>path.relative(dir,p))];
      const {r}=await gitCmd(ctx,dir,gargs);
      return pack(dir,gargs,{...r,stdout:r.stdout+(backups.length?'\n[backups] '+backups.join(', '):'')},{mustSucceed:true});
    },
  });

  tools.push({
    name: 'git_clone', group: 'git', description: 'Clone a repository.', annotations: { readOnlyHint: false, destructiveHint: false, openWorldHint: true },
    inputSchema: S({ url: P.string('Repository URL'), destination: P.string('Target directory'), branch: P.string('Branch'), depth: P.integer('Shallow depth') }, ['url', 'destination']),
    handler: async (args) => {
      remoteAllowed();
      const dest = ctx.security.resolve(args.destination, { write: true });
      if (fs.existsSync(dest) && fs.readdirSync(dest).length) throw err('DEST_NOT_EMPTY', `Destination is not empty: ${dest}`);
      const gargs = ['clone'];
      if (args.branch) gargs.push('--branch', ref(args.branch));
      if (args.depth) gargs.push('--depth', String(args.depth));
      gargs.push('--',String(args.url),dest);
      const r = await runProcess('git', gargs, { timeoutMs: 600000, env: { GIT_TERMINAL_PROMPT: '0' }, maxBuffer: 16 * 1024 * 1024 });
      return pack(path.dirname(dest), gargs, r, { mustSucceed: true });
    },
  });

  registry.addAll(tools);
}