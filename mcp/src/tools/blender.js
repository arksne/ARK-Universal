// Universal PC MCP - Blender integration tools (preflight, calls, QA, review, export)
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import path from 'node:path';
import {
  S, P,
} from '../registry.js';
import { ok, fail } from '../core/result.js';
import {
  PKG_ROOT, STATE_DIR, err, runProcess, ensureDir, truncateUtf8, hashFile, nowIso, uid,
} from '../core/util.js';
import { deriveGates } from '../blender/tasks.js';

const PY_DIR = path.join(PKG_ROOT, 'src', 'blender', 'py');
const HEADLESS_DIR = path.join(STATE_DIR, 'blender-headless');
const RENDER_ROOT = path.join(STATE_DIR, 'blender-renders');
const LONG_TOOLS = new Set(['render_image', 'render_animation', 'quick_product_render', 'bake_texture', 'export_file', 'export_for_game', 'execute_code', 'turntable_animation', 'save_blend', 'open_blend', 'import_file', 'polyhaven_download', 'sketchfab_download', 'setup_studio_scene']);

function bs(ctx) { return ctx.blenderCfg || {}; }

async function blenderState(ctx, mode = 'live') {
  if (mode === 'headless') {
    const exe = bs(ctx).exe;
    if (!exe || !fs.existsSync(exe)) return { mode, available: false, error: `Blender executable not found: ${exe}` };
    const r = await runProcess(exe, ['--version'], { timeoutMs: 30000, encoding: 'utf8' });
    return { mode, available: r.code === 0, exe, version: (r.stdout || r.stderr || '').split(/\r?\n/)[0] || null };
  }
  const state = await ctx.blenderClient.status();
  return { mode, ...state };
}

function timeouts(ctx, tool) {
  const cfg = bs(ctx);
  const base = Number(cfg.timeout_ms) || 120000;
  const long = Number(cfg.long_timeout_ms) || 600000;
  return LONG_TOOLS.has(tool) ? long : base;
}

async function runHeadless(ctx, { scriptPath, args = {}, blendPath = null, timeoutMs = 300000, factoryStartup = false }) {
  const exe = bs(ctx).exe;
  if (!exe || !fs.existsSync(exe)) throw err('BLENDER_UNAVAILABLE', `Blender executable not found: ${exe}`);
  await ensureDir(HEADLESS_DIR);
  const resultFile = path.join(HEADLESS_DIR, `${uid('res')}.json`);
  const env = {
    UPCM_ARGS_JSON: JSON.stringify(args),
    UPCM_RESULT_FILE: resultFile,
    PYTHONIOENCODING: 'utf-8',
  };
  const cmdArgs = ['-b'];
  if (blendPath) cmdArgs.push(blendPath);
  else if (factoryStartup) cmdArgs.push('--factory-startup');
  cmdArgs.push('--python', scriptPath);
  const r = await runProcess(exe, cmdArgs, { timeoutMs, env, encoding: 'utf8', maxBuffer: 32 * 1024 * 1024 });
  let result = null;
  try { result = JSON.parse(await fsp.readFile(resultFile, 'utf8')); } catch { result = null; }
  try { fs.unlinkSync(resultFile); } catch { /* ignore */ }
  if (!result && r.code !== 0) {
    throw err('BLENDER_HEADLESS_FAILED', (r.stderr || r.stdout || `Blender exited ${r.code}`).trim().slice(0, 4000), { stdout: r.stdout.slice(-8000), stderr: r.stderr.slice(-8000), exit_code: r.code });
  }
  if (result && result.ok === false) {
    throw err('BLENDER_HEADLESS_FAILED', String(result.error || 'headless script failed'), { stdout: r.stdout.slice(-8000), stderr: r.stderr.slice(-8000) });
  }
  return {
    exit_code: r.code,
    stdout: truncateUtf8(r.stdout, 20000).text,
    stderr: truncateUtf8(r.stderr, 20000).text,
    result,
    duration_ms: r.durationMs,
  };
}

async function runPyFileLive(ctx, scriptName, args, { returnVar = '__result', timeoutMs = 300000 } = {}) {
  const file = path.join(PY_DIR, scriptName);
  const source = await fsp.readFile(file, 'utf8');
  const b64 = Buffer.from(JSON.stringify(args || {}), 'utf8').toString('base64');
  const code = `import base64, json\nARGS = json.loads(base64.b64decode(${JSON.stringify(b64)}).decode('utf-8'))\n${source}\n${returnVar} = run(ARGS)\n`;
  return ctx.blenderClient.call('execute_code', { code, return_var: returnVar }, timeoutMs);
}

async function runPyFileHeadless(ctx, scriptName, args, { blendPath = null, timeoutMs = 300000, factoryStartup = false } = {}) {
  const scriptPath = path.join(PY_DIR, scriptName);
  return runHeadless(ctx, { scriptPath, args, blendPath, timeoutMs, factoryStartup });
}

async function splitImages(ctx, result, prefix = 'blender') {
  const images = [];
  const artifacts = [];
  if (!result || typeof result !== 'object') return { images, artifacts };
  if (typeof result.image_base64 === 'string' && result.image_base64.length > 0) {
    const data = result.image_base64;
    const mime = result.mime || 'image/png';
    delete result.image_base64;
    delete result.mime;
    const a = await ctx.artifacts.saveBase64(data, { ext: mime.includes('jpeg') ? 'jpg' : 'png', prefix, kind: 'image' });
    images.push({ mimeType: mime, data });
    artifacts.push({ id: a.id, path: a.path, kind: 'image', bytes: a.bytes });
  }
  if (typeof result.path === 'string' && /\.(png|jpe?g)$/i.test(result.path) && images.length === 0 && fs.existsSync(result.path)) {
    const resolved=ctx.security.resolve(result.path,{mustExist:true});
    const st=fs.statSync(resolved);
    if (st.size > 0 && st.size < 8 * 1024 * 1024) {
      const buf = await fsp.readFile(resolved);
      const a = await ctx.artifacts.saveFile(resolved, { prefix, kind: 'image' });
      images.push({ mimeType: result.path.toLowerCase().endsWith('.png') ? 'image/png' : 'image/jpeg', data: buf.toString('base64') });
      artifacts.push({ id: a.id, path: a.path, kind: 'image', bytes: a.bytes });
    }
  }
  return { images, artifacts };
}

function summarizeParams(params) {
  try {
    const s = JSON.stringify(params || {});
    return s.length > 2000 ? s.slice(0, 2000) + '...[truncated]' : s;
  } catch { return '[unserializable]'; }
}

function summarizeResult(result) {
  if (result == null) return null;
  try {
    const clone = JSON.parse(JSON.stringify(result, (k, v) => (k === 'image_base64' ? '[image]' : v)));
    const s = JSON.stringify(clone);
    return s.length > 1500 ? s.slice(0, 1500) + '...[truncated]' : s;
  } catch { return '[result]'; }
}

async function recordCall(ctx, taskId, tool, params, startedAt, { ok: success, error, result }) {
  if (!taskId) return;
  try {
    await ctx.blenderTasks.recordOperation(taskId, {
      tool,
      params: summarizeParams(params),
      ok: success,
      error_code: error ? (error.code || 'ERROR') : null,
      error_message: error ? String(error.message || error).slice(0, 2000) : null,
      duration_ms: Date.now() - startedAt,
      at: nowIso(),
      result_summary: summarizeResult(result),
    });
  } catch { /* task may be closed */ }
}

function requireTask(ctx, taskId, tool = null) {
  return ctx.blenderTasks.requireValid(taskId);
}

function toolReadOnly(ctx, tool) {
  try { return ctx.blenderCatalog.isReadOnly(tool); } catch { return false; }
}

async function artifactForFile(ctx, filePath, kind, extra = {}) {
  const st = await fsp.stat(filePath);
  return {
    path: filePath, kind, bytes: st.size,
    sha256: st.size < 128 * 1024 * 1024 ? await hashFile(filePath) : null,
    ...extra,
  };
}

export function register(registry, ctx) {
  const tools = [];

  tools.push({
    name: 'blender_preflight',
    group: 'blender',
    description: 'MANDATORY before any Blender modification: routes skills, loads required SKILL.md content, checks Blender, creates a task_id with gates and budget.',
    annotations: { readOnlyHint: false, destructiveHint: false, openWorldHint: false },
    inputSchema: S({
      request: P.string('Natural-language task description (RU/EN)'),
      goal: P.string('Optional explicit goal / acceptance criteria'),
      target: P.string('roblox | game | unity | unreal | godot | render | generic'),
      asset_type: P.string('character | creature | prop | environment | animation | other'),
      mode: P.string('live (default) or headless'),
      budget: P.object('Budget overrides: max_tris, max_materials, max_bones'),
      max_skills: P.integer('Max routed skills (default 10)'),
      skills_mode: P.string('full (default) or mandatory'),
    }, ['request']),
    handler: async (args) => {
      const mode = String(args.mode || 'live').toLowerCase() === 'headless' ? 'headless' : 'live';
      if(mode !== 'live') throw err('INVALID_PARAMS','Use ark_runtime_run for headless jobs');
      const routeText = [args.request, args.goal, args.target, args.asset_type].filter(Boolean).join(' | ');
      await ctx.skillsEngine.ensureIndex();
      const route = ctx.skillRouter.route(routeText, { maxSkills: args.max_skills, domain: '3d' });
      const names = args.skills_mode === 'mandatory'
        ? route.mandatory.map((m) => m.name)
        : route.order;
      const maxBytes = Number(ctx.config.skills?.preflight_max_bytes) || 400000;
      const loaded = await ctx.skillsEngine.loadMany(names, { maxBytes });
      const mandatoryLoaded = route.mandatory.every((m) => loaded.some((s) => s.name === m.name && !s.skipped));
      if (route.missing.length || !mandatoryLoaded) {
        throw err('PREFLIGHT_FAILED', 'Mandatory skill texts did not fit the preflight byte budget. Raise config.skills.preflight_max_bytes.');
      }
      const budget = {
        ...(String(args.target || '').toLowerCase() === 'roblox' ? (ctx.config.blender?.roblox || {}) : {}),
        ...(args.budget || {}),
      };
      const gates = deriveGates({ route, target: args.target || 'generic', assetType: args.asset_type || 'other', request: args.request });
      const blender = await blenderState(ctx, mode);
      if (!(blender.connected || blender.available)) throw err('BLENDER_UNAVAILABLE',blender.error || 'Blender not available');
      const task = await ctx.blenderTasks.create({
        request: args.request,
        goal: args.goal || null,
        target: args.target || 'generic',
        asset_type: args.asset_type || 'other',
        mode,
        budget,
        skills: {
          mandatory: route.mandatory.map((m) => m.name),
          selected: route.selected.map((s) => s.name),
          loaded: loaded.filter((s) => !s.skipped).map((s) => s.name),
          bytes: loaded.reduce((n, s) => n + (s.bytes || 0), 0),
        },
        route,
        plan: route.plan,
        blender,
        gates,
      });
      return ok({
        task_id: task.id,
        route,
        skills: loaded,
        blender,
        budget,
        gates,
        plan: route.plan,
        mandatory_skills: route.mandatory,
        preflight_note: 'Pass this task_id to every modifying blender_* tool. Read the skill content above before acting. Evidence and gates are stored on the server.',
      });
    },
  });

  tools.push({
    name: 'blender_tools',
    group: 'blender',
    description: 'Catalog of the 159 Blender MCP Pro tools with real parameter schemas (compact by default, full=true for JSON Schema).',
    annotations: { readOnlyHint: true },
    inputSchema: S({
      filter: P.string('Name/description substring'), full: P.boolean('Return full JSON Schema'), limit: P.integer('Max tools (default 200)'),
      refresh: P.boolean('Re-dump catalog from the installed Blender MCP Pro'),
    }),
    handler: async (args) => {
      let meta = ctx.blenderCatalog.meta();
      if (args.refresh) meta = { ...await ctx.blenderCatalog.refresh(), source: 'refreshed' };
      if (args.full) {
        let list = ctx.blenderCatalog.list();
        if (args.filter) {
          const f = String(args.filter).toLowerCase();
          list = list.filter((t) => t.name.toLowerCase().includes(f) || (t.description || '').toLowerCase().includes(f));
        }
        return ok({ ...meta, count: list.length, tools: list.slice(0, Math.min(Number(args.limit) || 200, 159)) });
      }
      const list = ctx.blenderCatalog.compact({ filter: args.filter || null, limit: args.limit || 200 });
      return ok({ ...meta, count: list.length, tools: list });
    },
  });

  tools.push({
    name: 'blender_call',
    group: 'blender',
    description: 'Call one Blender MCP Pro tool over the local TCP bridge. Read-only tools work without preflight; modifiers require a valid task_id.',
    annotations: { readOnlyHint: false, destructiveHint: true },
    inputSchema: S({
      tool: P.string('Blender MCP Pro tool name'), params: P.object('Tool parameters'), task_id: P.string('Preflight task id (required for mutating tools)'),
      timeout_ms: P.integer('Timeout override'),
    }, ['tool']),
    handler: async (args) => {
      const tool = String(args.tool);
      ctx.blenderCatalog.get(tool);
      const readOnly = ctx.blenderCatalog.isReadOnly(tool);
      let task = null;
      if (!readOnly) task = requireTask(ctx, args.task_id, tool);
      else if (args.task_id) task = ctx.blenderTasks.get(args.task_id);
      const started = Date.now();
      try {
        const result = await ctx.blenderClient.call(tool, args.params || {}, Number(args.timeout_ms) || timeouts(ctx, tool));
        const { images, artifacts } = await splitImages(ctx, result, `blender-${tool}`);
        if (task) {
          await recordCall(ctx, task.id, tool, args.params, started, { ok: true, result });
          for (const a of artifacts) await ctx.blenderTasks.addArtifact(task.id, a);
        }
        return { envelope: ok({ tool, read_only: readOnly, task_id: task?.id || null, result, artifacts }), images };
      } catch (e) {
        if (task) await recordCall(ctx, task.id, tool, args.params, started, { ok: false, error: e, result: null });
        throw e;
      }
    },
  });

  tools.push({
    name: 'blender_execute',
    group: 'blender',
    description: 'Execute Blender Python (live via MCP Pro execute_code, or isolated headless Blender). Requires a preflight task.',
    annotations: { readOnlyHint: false, destructiveHint: true },
    inputSchema: S({
      task_id: P.string('Preflight task id'), code: P.string('Python source executed inside Blender'),
      return_var: P.string('Variable to return (default: result)'), mode: P.string('live | headless'),
      script_path: P.string('Optional .py script inside allowed roots (headless only)'), args: P.object('Args passed as UPCM_ARGS_JSON'),
      timeout_ms: P.integer('Timeout override'), blend_path: P.string('Headless: .blend file to open'),
    }, ['task_id']),
    handler: async (args) => {
      const task = requireTask(ctx, args.task_id);
      const mode = String(args.mode || task.mode || 'live').toLowerCase() === 'headless' ? 'headless' : 'live';
      const timeout = Number(args.timeout_ms) || Number(ctx.config.blender?.long_timeout_ms) || 600000;
      const started = Date.now();
      try {
        let result;
        if (mode === 'headless') {
          if (args.script_path) {
            const script = ctx.security.resolve(args.script_path, { mustExist: true });
            result = await runHeadless(ctx, { scriptPath: script, args: args.args || {}, blendPath: args.blend_path || null, timeoutMs: timeout });
          } else {
            if (!args.code) throw err('INVALID_PARAMS', 'Provide code or script_path');
            result = await runHeadlessCode(ctx, args.code, args.return_var || 'result', args.args || {}, { blendPath: args.blend_path || null, timeoutMs: timeout });
          }
        } else {
          if (!args.code) throw err('INVALID_PARAMS', 'Provide code (or use mode=headless with script_path)');
          const r = await ctx.blenderClient.call('execute_code', { code: args.code, return_var: args.return_var || 'result' }, timeout);
          result = { mode: 'live', ...r };
        }
        await recordCall(ctx, task.id, 'execute_code', { mode, return_var: args.return_var }, started, { ok: true, result });
        return ok({ task_id: task.id, mode, ...result });
      } catch (e) {
        await recordCall(ctx, task.id, 'execute_code', { mode }, started, { ok: false, error: e, result: null });
        throw e;
      }
    },
  });

  tools.push({
    name: 'blender_batch',
    group: 'blender',
    description: 'Run a sequence of Blender MCP Pro operations with one task context; stop_on_error prevents cascading damage.',
    annotations: { readOnlyHint: false, destructiveHint: true },
    inputSchema: S({
      task_id: P.string('Preflight task id'),
      operations: { type: 'array', description: 'Array of {tool, params, timeout_ms}', items: { type: 'object' } },
      stop_on_error: P.boolean('Stop at first failure (default true)'),
    }, ['task_id', 'operations']),
    handler: async (args) => {
      const task = requireTask(ctx, args.task_id);
      const ops = Array.isArray(args.operations) ? args.operations : [];
      if (!ops.length) throw err('INVALID_PARAMS', 'operations must be a non-empty array');
      const stop = args.stop_on_error !== false;
      const results = [];
      for (let i = 0; i < ops.length; i++) {
        const op = ops[i] || {};
        const started = Date.now();
        try {
          ctx.blenderCatalog.get(op.tool);
          const readOnly = ctx.blenderCatalog.isReadOnly(op.tool);
          if (!readOnly) requireTask(ctx, task.id);
          const result = await ctx.blenderClient.call(op.tool, op.params || {}, Number(op.timeout_ms) || timeouts(ctx, op.tool));
          const { images, artifacts } = await splitImages(ctx, result, `batch-${op.tool}`);
          await recordCall(ctx, task.id, op.tool, op.params, started, { ok: true, result });
          for (const a of artifacts) await ctx.blenderTasks.addArtifact(task.id, a);
          results.push({ index: i, tool: op.tool, ok: true, result, images: images.length, artifacts });
        } catch (e) {
          await recordCall(ctx, task.id, op.tool || 'unknown', op.params, started, { ok: false, error: e, result: null });
          results.push({ index: i, tool: op.tool || null, ok: false, error_code: e.code || 'ERROR', error_message: String(e.message || e) });
          if (stop) break;
        }
      }
      return ok({ task_id: task.id, executed: results.length, failed: results.filter((r) => !r.ok).length, results });
    },
  });

  tools.push({
    name: 'blender_review',
    group: 'blender',
    description: 'Render real front/side/back/three-quarter views (and optional animation frames), return them as MCP images, and record visual approval.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({
      task_id: P.string('Preflight task id'), objects: P.array('Object names (default: all meshes)'),
      blend_path: P.string('Headless: .blend to review'), views: P.array('Views: front, side, back, three_quarter, closeup'),
      frames: P.array('Animation frames to capture (numbers)'), resolution: P.integer('Render resolution (default 640)'),
      samples: P.integer('Samples (default 32)'), approve: P.boolean('Record visual approval AFTER inspecting the returned images'),
      notes: P.string('What you saw / defects found'), mode: P.string('live | headless'),
    }, ['task_id']),
    handler: async (args) => {
      const task = requireTask(ctx, args.task_id);
      const mode = String(args.mode || (args.blend_path ? 'headless' : task.mode) || 'live').toLowerCase();
      const outDir = path.join(RENDER_ROOT, task.id, uid('review'));
      await ensureDir(outDir);
      const pyArgs = {
        blend_path: args.blend_path || null,
        out_dir: outDir,
        objects: args.objects || [],
        views: args.views || ['front', 'side', 'back', 'three_quarter'],
        frames: args.frames || [],
        resolution: Number(args.resolution) || 640,
        samples: Number(args.samples) || 32,
      };
      let manifest;
      if (mode === 'headless') {
        if (!args.blend_path) throw err('INVALID_PARAMS', 'Headless review requires blend_path');
        const r = await runPyFileHeadless(ctx, 'review.py', pyArgs, { blendPath: args.blend_path, timeoutMs: 900000 });
        manifest = r.result;
      } else {
        manifest = await runPyFileLive(ctx, 'review.py', pyArgs, { timeoutMs: 900000 });
      }
      const images = [];
      const artifacts = [];
      for (const render of manifest?.renders || []) {
        if (!render.path || !fs.existsSync(render.path)) continue;
        const buf = await fsp.readFile(render.path);
        const a = await ctx.artifacts.saveFile(render.path, { prefix: 'blender-review', kind: 'image' });
        images.push({ mimeType: 'image/png', data: buf.toString('base64') });
        artifacts.push({ id: a.id, path: a.path, kind: 'image', view: render.view, frame: render.frame ?? null, bytes: a.bytes });
        await ctx.blenderTasks.setVisual(task.id, { render: { view: render.view, frame: render.frame ?? null, path: a.path, artifact_id: a.id } });
      }
      if (!images.length) throw err('REVIEW_FAILED', 'Render produced no images');
      if (args.approve === true) {
        if (!String(args.notes || '').trim()) throw err('VISUAL_NOTES_REQUIRED', 'Before approving visuals, pass notes describing what you actually saw.');
        await ctx.blenderTasks.setVisual(task.id, { approved: true, notes: args.notes });
        await ctx.blenderTasks.recordGate(task.id, { id: 'visual', kind: 'visual', required: true, status: 'pass', message: 'Client approved after inspecting renders', notes: args.notes });
      } else {
        await ctx.blenderTasks.recordGate(task.id, { id: 'visual', kind: 'visual', required: true, status: 'pending', message: 'Renders returned; inspect them and call blender_review with approve=true + notes.' });
      }
      for (const a of artifacts) await ctx.blenderTasks.addArtifact(task.id, a);
      return {
        envelope: ok({ task_id: task.id, mode, manifest, approved: args.approve === true, artifacts }),
        images,
      };
    },
  });

  tools.push({
    name: 'blender_quality_gate',
    group: 'blender',
    description: 'Run real geometry/materials/rigging/animation QA and store pass/fail evidence on the task.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({
      task_id: P.string('Preflight task id'), kind: P.string('geometry | materials | rigging | animation | all (default all)'),
      objects: P.array('Mesh/armature names (default: all)'), blend_path: P.string('Headless: .blend to inspect'),
      profile: P.string('game | roblox | render | print'), mode: P.string('live | headless'),
    }, ['task_id']),
    handler: async (args) => {
      const task = requireTask(ctx, args.task_id);
      const mode = String(args.mode || (args.blend_path ? 'headless' : task.mode) || 'live').toLowerCase();
      const profile = String(args.profile || (String(task.target).toLowerCase() === 'roblox' ? 'roblox' : 'game'));
      const pyArgs = {
        objects: args.objects || [],
        profile,
        roblox: ctx.config.blender?.roblox || {},
        require: (task.gates || []).filter((g) => g.required).map((g) => g.id),
      };
      let qa;
      if (mode === 'headless') {
        if (!args.blend_path) throw err('INVALID_PARAMS', 'Headless QA requires blend_path');
        const r = await runPyFileHeadless(ctx, 'qa.py', pyArgs, { blendPath: args.blend_path, timeoutMs: 600000 });
        qa = r.result;
      } else {
        qa = await runPyFileLive(ctx, 'qa.py', pyArgs, { timeoutMs: 600000 });
      }
      if (!qa || !qa.sections) throw err('QA_FAILED', 'QA script returned no sections');
      const gates = [];
      const want = String(args.kind || 'all').toLowerCase();
      for (const [id, section] of Object.entries(qa.sections)) {
        if (want !== 'all' && want !== id) continue;
        const gate = (task.gates || []).find((g) => g.id === id);
        if (!gate) continue;
        const status = section.pass ? 'pass' : 'fail';
        await ctx.blenderTasks.recordGate(task.id, { id, kind: id, required: gate.required, status, message: section.message || null, metrics: section.metrics || null, errors: section.errors || [], warnings: section.warnings || [] });
        for (const e of (section.errors || []).slice(0, 30)) await ctx.blenderTasks.addDefect(task.id, { gate: id, severity: 'error', ...e });
        gates.push({ id, status, errors: (section.errors || []).length, warnings: (section.warnings || []).length });
      }
      return ok({ task_id: task.id, mode, profile, gates, qa });
    },
  });

  tools.push({
    name: 'blender_export',
    group: 'blender',
    description: 'Export FBX/GLB/glTF (live or from a saved .blend) and validate by reimporting into a clean Blender scene.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({
      task_id: P.string('Preflight task id'), path: P.string('Destination path'), format: P.string('fbx | glb | gltf | obj | usd'),
      objects: P.array('Objects to export'), preset: P.string('roblox | unity | unreal | web (export_for_game)'),
      blend_path: P.string('Headless: source .blend'), validate_reimport: P.boolean('Reimport and verify (default true)'),
      mode: P.string('live | headless'),
    }, ['task_id', 'path']),
    handler: async (args) => {
      const task = requireTask(ctx, args.task_id);
      const dest = ctx.security.resolve(args.path, { write: true });
      await ensureDir(path.dirname(dest));
      const mode = String(args.mode || (args.blend_path ? 'headless' : task.mode) || 'live').toLowerCase();
      const format = String(args.format || path.extname(dest).replace('.', '') || 'fbx').toLowerCase();
      const started = Date.now();
      let exportResult;
      if (mode === 'headless') {
        if (!args.blend_path) throw err('INVALID_PARAMS', 'Headless export requires blend_path');
        const r = await runPyFileHeadless(ctx, 'export_blend.py', {
          blend_path: args.blend_path, path: dest, format, objects: args.objects || [], preset: args.preset || null,
        }, { blendPath: args.blend_path, timeoutMs: 900000 });
        exportResult = r.result;
      } else if (args.preset && ['roblox', 'unity', 'unreal', 'web'].includes(String(args.preset))) {
        exportResult = await ctx.blenderClient.call('export_for_game', {
          objects: args.objects || { selected: true }, path: dest,
          format: format === 'glb' ? 'GLB' : 'FBX',
        }, timeouts(ctx, 'export_for_game'));
      } else {
        exportResult = await ctx.blenderClient.call('export_file', {
          path: dest, format, objects: args.objects || null,
        }, timeouts(ctx, 'export_file'));
      }
      await recordCall(ctx, task.id, 'export', args, started, { ok: true, result: exportResult });
      if (!fs.existsSync(dest)) throw err('EXPORT_FAILED', `Exporter reported success but file is missing: ${dest}`);
      const st = await fsp.stat(dest);
      if (st.size < 32) throw err('EXPORT_FAILED', `Export file is suspiciously small: ${st.size} bytes`);
      let validation = null;
      if (args.validate_reimport !== false && ['fbx', 'glb', 'gltf'].includes(format)) {
        const r = await runPyFileHeadless(ctx, 'reimport.py', { path: dest, format }, { factoryStartup: true, timeoutMs: 600000 });
        validation = r.result;
      }
      const artifact = await artifactForFile(ctx, dest, 'export', { format, validation });
      await ctx.blenderTasks.addArtifact(task.id, artifact);
      const gatePass = !!validation && validation.ok === true && (validation.meshes || 0) > 0;
      if (args.validate_reimport !== false) {
        await ctx.blenderTasks.recordGate(task.id, {
          id: 'export', kind: 'export', required: true,
          status: gatePass ? 'pass' : 'fail',
          message: gatePass ? 'Reimport validation passed' : 'Export exists but reimport validation failed',
          metrics: validation,
        });
      }
      return ok({ task_id: task.id, mode, path: dest, bytes: st.size, format, export_result: exportResult, validation, artifact });
    },
  });

  tools.push({
    name: 'blender_task_status',
    group: 'blender',
    description: 'Actual task state: gates, defects, operations, visual approval, artifacts and remaining checks.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ task_id: P.string('Blender task id') }, ['task_id']),
    handler: async (args) => {
      const task = ctx.blenderTasks.get(args.task_id);
      return ok({
        ...ctx.blenderTasks.summary(task),
        goal: task.goal,
        plan: task.plan,
        skills: task.skills,
        gates: task.gates,
        defects: task.defects,
        corrections: task.corrections,
        visual: task.visual,
        artifacts: task.artifacts,
        last_operations: (task.operations || []).slice(-30),
        unfinished: ctx.blenderTasks.unfinishedGates(task),
      });
    },
  });

  tools.push({
    name: 'blender_finish',
    group: 'blender',
    description: 'Finish a task ONLY when all required gates and visual approval pass; otherwise returns the exact unmet checks.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ task_id: P.string('Blender task id'), summary: P.string('Delivery summary (files, decisions)') }, ['task_id']),
    handler: async (args) => {
      const task = ctx.blenderTasks.get(args.task_id);
      if (['done', 'failed', 'cancelled'].includes(task.status)) throw err('TASK_CLOSED', `Task is already ${task.status}`);
      const unmet = ctx.blenderTasks.unfinishedGates(task);
      if (unmet.length) {
        return fail('GATES_FAILED', 'Task is not ready to finish: required checks are unmet.', {
          result: { task_id: task.id, unmet, hint: 'Fix defects, rerun blender_quality_gate / blender_review, then call blender_finish again.' },
          task_id: task.id,
        });
      }
      const finished = await ctx.blenderTasks.update(task.id, (t) => {
        t.status = 'done';
        t.finish = { at: nowIso(), summary: args.summary || null, gates: t.gates, artifacts: t.artifacts, visual: t.visual };
        return t;
      });
      return ok({
        task_id: finished.id,
        status: finished.status,
        gates: finished.gates,
        artifacts: finished.artifacts,
        visual: finished.visual,
        summary: args.summary || null,
      });
    },
  });

  // Only routes with an implemented backend in the bundled source are enabled.
  const supported = new Set(['blender_tools','blender_preflight','blender_call','blender_task_status']);
  registry.addAll(tools.filter(t=>supported.has(t.name)));
}

// Headless execution of arbitrary code: wraps code, returns JSON-serializable result.
async function runHeadlessCode(ctx, code, returnVar, args, { blendPath = null, timeoutMs = 300000 } = {}) {
  const exe = bs(ctx).exe;
  if (!exe || !fs.existsSync(exe)) throw err('BLENDER_UNAVAILABLE', `Blender executable not found: ${exe}`);
  await ensureDir(HEADLESS_DIR);
  const scriptFile = path.join(HEADLESS_DIR, `${uid('code')}.py`);
  const resultFile = path.join(HEADLESS_DIR, `${uid('res')}.json`);
  const b64 = Buffer.from(JSON.stringify(args || {}), 'utf8').toString('base64');
  const wrapper = `import base64, json, os, traceback, io, contextlib
ARGS = json.loads(base64.b64decode(${JSON.stringify(b64)}).decode('utf-8'))
_ns = {'__name__': '__upcm__'}
_stdout = io.StringIO()
_payload = {'ok': True, 'stdout': '', 'result': None}
try:
    with contextlib.redirect_stdout(_stdout):
        exec(compile(${JSON.stringify(code)}, '<upcm>', 'exec'), _ns)
    _value = _ns.get(${JSON.stringify(returnVar)}, _ns.get('result'))
    try:
        _payload['result'] = json.loads(json.dumps(_value, default=str))
    except Exception as _e:
        _payload['result'] = str(_value)
except Exception:
    _payload['ok'] = False
    _payload['error'] = traceback.format_exc()
_payload['stdout'] = _stdout.getvalue()[-20000:]
with open(os.environ['UPCM_RESULT_FILE'], 'w', encoding='utf-8') as _fh:
    json.dump(_payload, _fh, default=str)
`;
  await fsp.writeFile(scriptFile, wrapper, 'utf8');
  try {
    return await runHeadless(ctx, { scriptPath: scriptFile, args: args || {}, blendPath, timeoutMs });
  } finally {
    try { fs.unlinkSync(scriptFile); } catch { /* ignore */ }
  }
}