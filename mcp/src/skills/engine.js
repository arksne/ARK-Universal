// Universal PC MCP - native skill engine (SKILL.md discovery, index, safe loading)
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import {
  STATE_DIR, ensureDir, ensureDirSync, err, readJson, writeJsonAtomic, nowIso, truncateUtf8,
} from '../core/util.js';

const MAX_SKILL_BYTES = 512 * 1024;
const MAX_RESOURCE_BYTES = 2 * 1024 * 1024;
const INDEX_FILE = path.join(STATE_DIR, 'skills-index.json');

function parseScalar(raw) {
  const v = raw.trim();
  if ((v.startsWith('"') && v.endsWith('"')) || (v.startsWith("'") && v.endsWith("'"))) return v.slice(1, -1);
  if (v.startsWith('[') && v.endsWith(']')) {
    return v.slice(1, -1).split(',').map((s) => s.trim().replace(/^['"]|['"]$/g, '')).filter(Boolean);
  }
  if (v === 'true') return true;
  if (v === 'false') return false;
  if (/^-?\d+(?:\.\d+)?$/.test(v)) return Number(v);
  return v;
}

/** Minimal YAML subset parser (mappings, nested blocks, inline arrays, scalars). */
export function parseYamlSubset(text) {
  const root = {};
  const stack = [{ indent: -1, obj: root }];
  for (const line of String(text).split(/\r?\n/)) {
    if (!line.trim() || line.trim().startsWith('#')) continue;
    const m = /^(\s*)([A-Za-z0-9_.-]+)\s*:\s*(.*)$/.exec(line);
    if (!m) continue;
    const indent = m[1].length;
    const key = m[2];
    const raw = m[3].trim();
    while (stack.length > 1 && indent <= stack[stack.length - 1].indent) stack.pop();
    const parent = stack[stack.length - 1].obj;
    if (raw === '') {
      const child = {};
      parent[key] = child;
      stack.push({ indent, obj: child });
    } else {
      parent[key] = parseScalar(raw);
    }
  }
  return root;
}

export function parseSkillFile(text) {
  const m = /^---\r?\n([\s\S]*?)\r?\n---\r?\n?/.exec(text);
  if (!m) return { frontmatter: {}, body: text };
  return { frontmatter: parseYamlSubset(m[1]), body: text.slice(m[0].length) };
}

function isSubPath(child, parent) {
  const rel = path.relative(parent, child);
  return rel === '' || (!rel.startsWith('..') && !path.isAbsolute(rel));
}

function realOrResolved(p) {
  try { return fs.realpathSync.native(p); } catch { return path.resolve(p); }
}

async function listResources(skillDir) {
  const out = [];
  for (const sub of ['scripts', 'references']) {
    const dir = path.join(skillDir, sub);
    let entries = [];
    try { entries = await fsp.readdir(dir, { withFileTypes: true }); } catch { continue; }
    const walk = async (d, relBase) => {
      let items = [];
      try { items = await fsp.readdir(d, { withFileTypes: true }); } catch { return; }
      for (const it of items) {
        const abs = path.join(d, it.name);
        const rel = path.join(relBase, it.name).replace(/\\/g, '/');
        if (it.isDirectory()) await walk(abs, rel);
        else {
          let st = null;
          try { st = await fsp.stat(abs); } catch { continue; }
          out.push({ path: rel, kind: sub, size: st.size });
        }
      }
    };
    await walk(dir, sub);
  }
  return out;
}

function categoryFor(name) {
  const n = name.toLowerCase();
  if (n.includes('asset-qa')) return 'qa';
  if (n.includes('rigging') || n.includes('facial')) return 'rigging';
  if (n.includes('animation') || n.includes('simulation')) return 'animation';
  if (n.includes('material') || n.includes('textur') || n.includes('shader')) return 'materials';
  if (n.includes('export')) return 'export';
  if (n.includes('environment') || n.includes('weather') || n.includes('time-of-day') || n.includes('lighting')) return 'environment';
  if (n.includes('sculpt') || n.includes('retopology') || n.includes('hardsurface') || n.includes('clothing') || n.includes('hair')) return 'modeling';
  if (n.includes('geometry-nodes') || n.includes('pipeline') || n.includes('addon')) return 'pipeline';
  if (n.includes('render') || n.includes('video')) return 'rendering';
  if (n.includes('core') || n.includes('scene') || n.includes('optimization') || n.includes('stylized') || n.includes('workflow')) return 'foundation';
  if (n.includes('quality-gate')) return 'qa';
  return 'general';
}

export class SkillEngine {
  constructor({ config, security = null }) {
    this.config = config || {};
    this.security = security;
    const cfg = this.config.skills || {};
    this.roots = (cfg.roots || [path.resolve(import.meta.dirname, "../../../plugin/skills")]).map((r) => path.resolve(r));
    this.maxSkillBytes = Number(cfg.max_skill_bytes) || MAX_SKILL_BYTES;
    this.maxResourceBytes = Number(cfg.max_resource_bytes) || MAX_RESOURCE_BYTES;
    this.entries = new Map();
    this.version = null;
    this.generatedAt = null;
    this._signature = null;
  }

  async _scan() {
    const found = [];
    const seenNames = new Map();
    for (const root of this.roots) {
      let rootReal;
      try { rootReal = realOrResolved(root); } catch { continue; }
      if (!fs.existsSync(rootReal)) continue;
      const stack = [{ dir: rootReal, depth: 0 }];
      while (stack.length) {
        const { dir, depth } = stack.pop();
        let items = [];
        try { items = await fsp.readdir(dir, { withFileTypes: true }); } catch { continue; }
        for (const it of items) {
          if (it.name.startsWith('.')) continue;
          const abs = path.join(dir, it.name);
          if (it.isDirectory()) {
            if (depth < 4) stack.push({ dir: abs, depth: depth + 1 });
            continue;
          }
          if (it.name !== 'SKILL.md') continue;
          let text;
          try {
            const st = await fsp.stat(abs);
            if (st.size > this.maxSkillBytes) continue;
            text = await fsp.readFile(abs, 'utf8');
          } catch { continue; }
          const { frontmatter, body } = parseSkillFile(text);
          const skillDirReal = realOrResolved(dir);
          if (!isSubPath(skillDirReal, rootReal)) continue; // symlink escape
          const name = String(frontmatter.name || path.basename(dir));
          if (!/^[a-zA-Z0-9._-]+$/.test(name)) continue;
          if (seenNames.has(name)) {
            const prev = seenNames.get(name);
            if (prev.source !== root) continue; // first root wins
          }
          let st = null;
          try { st = await fsp.stat(abs); } catch { continue; }
          const entry = {
            name,
            description: String(frontmatter.description || '').trim(),
            version: frontmatter.metadata && frontmatter.metadata.version ? String(frontmatter.metadata.version) : null,
            license: frontmatter.license || null,
            compatibility: frontmatter.compatibility || null,
            frontmatter,
            dir: skillDirReal,
            path: abs,
            root: rootReal,
            source: root,
            category: categoryFor(name),
            resources: await listResources(skillDirReal),
            body_bytes: Buffer.byteLength(body),
            mtime_ms: st ? st.mtimeMs : 0,
            size: st ? st.size : 0,
          };
          seenNames.set(name, entry);
          found.push(entry);
        }
      }
    }
    found.sort((a, b) => a.name.localeCompare(b.name));
    this.entries = new Map(found.map((e) => [e.name, e]));
    const sig = crypto.createHash('sha1')
      .update(found.map((e) => `${e.name}:${e.mtime_ms}:${e.size}`).join('|'))
      .digest('hex');
    this._signature = sig;
    this.version = sig.slice(0, 12);
    this.generatedAt = nowIso();
    ensureDirSync(STATE_DIR);
    await writeJsonAtomic(INDEX_FILE, {
      version: this.version,
      generated_at: this.generatedAt,
      roots: this.roots,
      count: found.length,
      skills: found.map((e) => ({
        name: e.name, description: e.description, version: e.version, category: e.category,
        path: e.path, dir: e.dir, source: e.source, resources: e.resources,
        body_bytes: e.body_bytes, mtime_ms: e.mtime_ms,
      })),
    });
    return found.length;
  }

  async ensureIndex({ force = false } = {}) {
    if (!force && this.entries.size && this._signature) return { count: this.entries.size, version: this.version, cached: true };
    const count = await this._scan();
    return { count, version: this.version, cached: false };
  }

  list() {
    return [...this.entries.values()].sort((a, b) => a.name.localeCompare(b.name));
  }

  has(name) { return this.entries.has(String(name)); }

  get(name) {
    const e = this.entries.get(String(name));
    if (!e) throw err('SKILL_NOT_FOUND', `Unknown skill: ${name}. Call skill_list.`);
    return e;
  }

  async load(name) {
    await this.ensureIndex();
    const e = this.get(name);
    const text = await fsp.readFile(e.path, 'utf8');
    const { frontmatter, body } = parseSkillFile(text);
    return {
      name: e.name,
      description: e.description,
      version: e.version,
      category: e.category,
      license: e.license,
      compatibility: e.compatibility,
      frontmatter,
      content: body,
      bytes: Buffer.byteLength(text),
      resources: e.resources,
      path: e.path,
    };
  }

  async loadMany(names, { maxBytes = 400000 } = {}) {
    const out = [];
    let used = 0;
    for (const name of names) {
      const s = await this.load(name);
      if (used + s.bytes > maxBytes && out.length > 0) {
        out.push({ name, skipped: true, reason: 'preflight byte budget reached; call skill_load', bytes: s.bytes });
        continue;
      }
      used += s.bytes;
      out.push(s);
    }
    return out;
  }

  async resource(name, relPath, { base64 = false } = {}) {
    await this.ensureIndex();
    const e = this.get(name);
    if (typeof relPath !== 'string' || !relPath.trim()) throw err('INVALID_PARAMS', 'path is required');
    const rel = relPath.replace(/\\/g, '/');
    if (rel.includes('\0') || path.isAbsolute(rel) || rel.split('/').some((p) => p === '..')) {
      throw err('PATH_DENIED', 'Resource path must be relative and must not contain ".."');
    }
    const target = path.resolve(e.dir, rel);
    const real = realOrResolved(target);
    if (!isSubPath(real, e.dir)) throw err('PATH_DENIED', 'Resource escapes the skill directory');
    let st;
    try { st = await fsp.stat(real); } catch { throw err('NOT_FOUND', `Resource not found: ${relPath}`); }
    if (!st.isFile()) throw err('INVALID_PATH', 'Resource is not a file');
    if (st.size > this.maxResourceBytes) throw err('FILE_TOO_LARGE', `Resource exceeds ${this.maxResourceBytes} bytes`);
    const declared = e.resources.find((r) => r.path === rel);
    const buf = await fsp.readFile(real);
    if (base64) return { name: e.name, path: rel, declared: !!declared, bytes: buf.length, base64: buf.toString('base64') };
    const text = buf.toString('utf8');
    return { name: e.name, path: rel, declared: !!declared, bytes: buf.length, content: truncateUtf8(text, this.maxResourceBytes).text };
  }

  compact(limit = 100) {
    return this.list().slice(0, Math.max(1, Number(limit) || 100)).map((e) => ({
      name: e.name,
      description: e.description.length > 220 ? e.description.slice(0, 217) + '...' : e.description,
      version: e.version,
      category: e.category,
      resources: e.resources.length,
    }));
  }
}