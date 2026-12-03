// Universal PC MCP - Blender task context store (preflight, gates, operations, artifacts)
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import { STATE_DIR, ensureDir, ensureDirSync, nowIso, readJsonSync, writeJsonAtomic, err } from '../core/util.js';

const DIR = path.join(STATE_DIR, 'blender-tasks');
const ID_RE = /^bt_[a-z0-9]+_[a-f0-9]{8}$/;

export class BlenderTaskStore {
  constructor(config = {}) {
    this.config = config;
    this.dir = DIR;
    this.cfg = config.blender || {};
    this.ttlHours = Number(this.cfg.task_ttl_hours) || 24;
    this.maxIterations = Number(this.cfg.max_iterations) || 8;
    this.maxOperations = Number(this.cfg.max_operations) || 500;
    ensureDirSync(DIR);
  }

  newId() {
    return `bt_${Date.now().toString(36)}_${crypto.randomBytes(4).toString('hex')}`;
  }

  _file(id) {
    if (!ID_RE.test(String(id))) throw err('INVALID_PARAMS', `Invalid task id: ${id}`);
    return path.join(this.dir, `${id}.json`);
  }

  async create(data) {
    const id = data.task_id || this.newId();
    const now = nowIso();
    const task = {
      id,
      created_at: now,
      updated_at: now,
      status: 'preflight',
      request: data.request || '',
      goal: data.goal || null,
      target: data.target || 'generic',
      asset_type: data.asset_type || 'other',
      mode: data.mode || 'live',
      budget: data.budget || {},
      skills: data.skills || { mandatory: [], selected: [], loaded: [], bytes: 0 },
      route: data.route || null,
      plan: data.plan || [],
      blender: data.blender || null,
      gates: data.gates || [],
      operations: [],
      defects: [],
      corrections: [],
      artifacts: [],
      visual: { approved: false, notes: null, renders: [], approved_at: null },
      iterations: { count: 0, max: this.maxIterations },
      finish: null,
    };
    await writeJsonAtomic(this._file(id), task);
    return task;
  }

  get(id) {
    const file = this._file(id);
    const task = readJsonSync(file, null);
    if (!task) throw err('TASK_NOT_FOUND', `Blender task not found: ${id}. Call blender_preflight first.`);
    const ageMs = Date.now() - new Date(task.created_at).getTime();
    if (ageMs > this.ttlHours * 3600 * 1000) {
      task.expired = true;
    }
    return task;
  }

  async update(id, patch) {
    const task = this.get(id);
    const next = typeof patch === 'function' ? patch(task) : { ...task, ...patch };
    next.updated_at = nowIso();
    await writeJsonAtomic(this._file(id), next);
    return next;
  }

  list(limit = 50) {
    let files = [];
    try { files = fs.readdirSync(this.dir).filter((f) => f.endsWith('.json')); } catch { return []; }
    const out = [];
    for (const f of files) {
      const t = readJsonSync(path.join(this.dir, f), null);
      if (t) out.push(t);
    }
    return out.sort((a, b) => (a.created_at < b.created_at ? 1 : -1)).slice(0, Math.max(1, Number(limit) || 50)).map((t) => this.summary(t));
  }

  summary(task) {
    return {
      task_id: task.id,
      status: task.status,
      request: task.request,
      target: task.target,
      asset_type: task.asset_type,
      created_at: task.created_at,
      updated_at: task.updated_at,
      skills: (task.skills?.selected || []).slice(0, 12),
      operations: task.operations?.length || 0,
      gates: (task.gates || []).map((g) => ({ id: g.id, required: g.required, status: g.status })),
      visual_approved: !!task.visual?.approved,
      artifacts: task.artifacts?.length || 0,
    };
  }

  async recordOperation(id, op) {
    return this.update(id, (task) => {
      if (task.status === 'preflight') task.status = 'in_progress';
      task.operations.push(op);
      if (task.operations.length > this.maxOperations) task.operations = task.operations.slice(-this.maxOperations);
      task.iterations.count = task.operations.length;
      return task;
    });
  }

  async recordGate(id, gate) {
    return this.update(id, (task) => {
      const idx = task.gates.findIndex((g) => g.id === gate.id);
      if (idx >= 0) task.gates[idx] = { ...task.gates[idx], ...gate, checked_at: nowIso() };
      else task.gates.push({ ...gate, checked_at: nowIso() });
      const failing = task.gates.some((g) => g.required && ['fail', 'blocked'].includes(g.status));
      if (failing) task.status = 'review';
      return task;
    });
  }

  async addArtifact(id, artifact) {
    return this.update(id, (task) => {
      task.artifacts.push({ ...artifact, created_at: nowIso() });
      return task;
    });
  }

  async addDefect(id, defect) {
    return this.update(id, (task) => {
      task.defects.push({ ...defect, at: nowIso(), resolved: false });
      return task;
    });
  }

  async addCorrection(id, correction) {
    return this.update(id, (task) => {
      task.corrections.push({ ...correction, at: nowIso() });
      return task;
    });
  }

  async setVisual(id, { approved, notes, render }) {
    return this.update(id, (task) => {
      if (render) task.visual.renders.push(render);
      if (approved === true) {
        task.visual.approved = true;
        task.visual.approved_at = nowIso();
      }
      if (notes != null) task.visual.notes = String(notes);
      return task;
    });
  }

  requireValid(taskId) {
    if (!taskId) {
      throw err('PREFLIGHT_REQUIRED', 'Blender modifications require a preflight. Call blender_preflight {request:"..."} first, then pass its task_id to this tool.', { required_tool: 'blender_preflight' });
    }
    const task = this.get(taskId);
    if (task.expired) throw err('PREFLIGHT_EXPIRED', `Blender task ${taskId} expired (> ${this.ttlHours}h). Run blender_preflight again.`);
    if (['done', 'failed', 'cancelled'].includes(task.status)) throw err('TASK_CLOSED', `Blender task ${taskId} is ${task.status}. Start a new preflight.`);
    if (!task.skills || !task.skills.mandatory || task.skills.mandatory.length === 0) {
      throw err('PREFLIGHT_INVALID', 'Task has no mandatory skills loaded; rerun blender_preflight.');
    }
    return task;
  }

  requiredGateIds(task) {
    return (task.gates || []).filter((g) => g.required).map((g) => g.id);
  }

  unfinishedGates(task) {
    const out = [];
    for (const g of task.gates || []) {
      if (!g.required) continue;
      if (g.status !== 'pass') out.push({ id: g.id, status: g.status || 'not_run', message: g.message || null });
    }
    if (task.visual?.required !== false && !task.visual?.approved) out.push({ id: 'visual', status: 'not_approved', message: 'Call blender_review, look at the images, then approve with notes.' });
    return out;
  }
}

export function deriveGates({ route, target = 'generic', assetType = 'other', request = '' }) {
  const order = new Set(route?.order || []);
  const q = String(request).toLowerCase();
  const isCharacter = /персонаж|character|существо|creature|монстр|monster|волк|wolf|дракон|dragon|звер|beast/.test(q) || order.has('blender-character-rigging');
  const isAnimation = order.has('blender-animation') || /анимац|animation|walk|cycle|цикл/.test(q);
  const isMaterial = order.has('blender-pbr-materials') || order.has('blender-texturing') || isCharacter;
  const isExport = order.has('blender-export-pipelines') || ['roblox', 'unity', 'unreal', 'godot', 'game'].includes(String(target).toLowerCase());
  const gates = [
    { id: 'geometry', kind: 'geometry', title: 'Geometry QA (non-manifold, degenerate, normals, scale, budget)', required: true, status: 'pending' },
  ];
  if (isMaterial) gates.push({ id: 'materials', kind: 'materials', title: 'Materials/UV QA', required: true, status: 'pending' });
  if (isCharacter || isAnimation) gates.push({ id: 'rigging', kind: 'rigging', title: 'Rigging QA (hierarchy, weights, unweighted verts)', required: true, status: 'pending' });
  if (isAnimation) gates.push({ id: 'animation', kind: 'animation', title: 'Animation QA (loop, keys, contact, root motion)', required: true, status: 'pending' });
  if (isExport) gates.push({ id: 'export', kind: 'export', title: 'Export + reimport validation', required: true, status: 'pending' });
  gates.push({ id: 'visual', kind: 'visual', title: 'Visual inspection (client-approved renders)', required: true, status: 'pending' });
  return gates;
}