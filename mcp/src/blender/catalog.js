// Universal PC MCP - Blender MCP Pro tool catalog (159 real schemas)
import fs from 'node:fs';
import path from 'node:path';
import { PKG_ROOT, STATE_DIR, readJsonSync, writeJsonAtomic, nowIso, err, runProcess, truncateUtf8 } from '../core/util.js';

const BUNDLED = path.join(PKG_ROOT, 'src', 'blender', 'catalog.json');
const CACHED = path.join(STATE_DIR, 'blender-tools.json');
const DUMP_SCRIPT = path.join(PKG_ROOT, 'scripts', 'dump-blender-tools.py');

export class BlenderCatalog {
  constructor(config = {}) {
    this.config = config;
    this.cfg = config.blender || {};
    this.data = null;
    this.source = null;
    this.load();
  }

  load() {
    const cached = readJsonSync(CACHED, null);
    const bundled = readJsonSync(BUNDLED, null);
    const pick = cached && Array.isArray(cached.tools) ? cached : bundled;
    if (pick && Array.isArray(pick.tools)) {
      this.data = pick;
      this.source = pick === cached ? 'state-cache' : 'bundled';
      return this.data;
    }
    this.data = { count: 0, tools: [], generated_at: null, source_root: null };
    this.source = 'empty';
    return this.data;
  }

  list() { return this.data.tools || []; }

  get(name) {
    const t = this.list().find((x) => x.name === name);
    if (!t) throw err('BLENDER_TOOL_NOT_FOUND', `Unknown Blender MCP Pro tool: ${name}. Call blender_tools to list valid names.`);
    return t;
  }

  isReadOnly(name) {
    const t = this.get(name);
    const a = t.annotations || {};
    return a.read_only_hint === true || a.readOnlyHint === true;
  }

  isMutating(name) { return !this.isReadOnly(name); }

  compact({ filter = null, limit = 200, includeParams = true } = {}) {
    let list = this.list();
    if (filter) {
      const f = String(filter).toLowerCase();
      list = list.filter((t) => t.name.toLowerCase().includes(f) || (t.description || '').toLowerCase().includes(f));
    }
    const max = Math.max(1, Math.min(Number(limit) || 200, 159));
    return list.slice(0, max).map((t) => {
      const schema = t.input_schema || {};
      const required = new Set(schema.required || []);
      const params = Object.entries(schema.properties || {}).map(([name, p]) => ({
        name,
        type: p.type || (p.anyOf ? 'any' : 'any'),
        required: required.has(name),
        description: truncateUtf8(String(p.description || ''), 140).text,
        enum: p.enum || undefined,
      }));
      const a = t.annotations || {};
      return {
        name: t.name,
        description: truncateUtf8(String(t.description || '').split('\n')[0], 220).text,
        read_only: a.read_only_hint === true,
        destructive: a.destructive_hint === true,
        open_world: a.open_world_hint === true,
        ...(includeParams ? { params } : {}),
      };
    });
  }

  async refresh() {
    const python = this.cfg.venv_python;
    const root = this.cfg.mcp_pro_root;
    if (!python || !fs.existsSync(python)) throw err('BLENDER_CATALOG_REFRESH_FAILED', `venv python not found: ${python}`);
    if (!root || !fs.existsSync(root)) throw err('BLENDER_CATALOG_REFRESH_FAILED', `blender-mcp-pro root not found: ${root}`);
    const tmp = path.join(STATE_DIR, `blender-tools-${Date.now()}.json`);
    const r = await runProcess(python, [DUMP_SCRIPT, tmp], { cwd: root, timeoutMs: 120000, encoding: 'utf8' });
    if (r.code !== 0) throw err('BLENDER_CATALOG_REFRESH_FAILED', (r.stderr || r.stdout || 'dump failed').trim());
    const fresh = readJsonSync(tmp, null);
    if (!fresh || !Array.isArray(fresh.tools) || fresh.tools.length < 50) throw err('BLENDER_CATALOG_REFRESH_FAILED', 'dump returned an invalid catalog');
    fresh.generated_at = fresh.generated_at || nowIso();
    await writeJsonAtomic(CACHED, fresh);
    try { fs.unlinkSync(tmp); } catch { /* ignore */ }
    this.data = fresh;
    this.source = 'refreshed';
    return { count: fresh.tools.length, generated_at: fresh.generated_at, source_root: fresh.source_root };
  }

  meta() {
    return { count: this.data.tools?.length || 0, generated_at: this.data.generated_at || null, source: this.source, source_root: this.data.source_root || null };
  }
}