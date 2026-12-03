// Universal PC MCP - skill engine tools
import { S, P } from '../registry.js';
import { ok } from '../core/result.js';
import { err } from '../core/util.js';

export function register(registry, ctx) {
  const engine = () => ctx.skillsEngine;
  const router = () => ctx.skillRouter;

  registry.addAll([
    {
      name: 'skill_list',
      group: 'skills',
      description: 'Compact catalog of locally installed Blender/3D skills (progressive disclosure; not full texts).',
      annotations: { readOnlyHint: true },
      inputSchema: S({ filter: P.string('Substring filter on name/description'), limit: P.integer('Max entries (default 100)') }),
      handler: async (args) => {
        const meta = await engine().ensureIndex();
        let items = engine().compact(500);
        if (args.filter) {
          const f = String(args.filter).toLowerCase();
          items = items.filter((s) => s.name.toLowerCase().includes(f) || s.description.toLowerCase().includes(f));
        }
        const limit = Math.min(Number(args.limit) || 100, 500);
        return ok({ version: meta.version, count: meta.count, skills: items.slice(0, limit), truncated: items.length > limit });
      },
    },
    {
      name: 'skill_load',
      group: 'skills',
      description: 'Load the full SKILL.md content, frontmatter and resource list for one skill.',
      annotations: { readOnlyHint: true },
      inputSchema: S({ name: P.string('Skill name'), include_resources: P.boolean('Include resource files (default false; list only)') }, ['name']),
      handler: async (args) => {
        const skill = await engine().load(args.name);
        let resources = skill.resources;
        if (args.include_resources) {
          const loaded = [];
          for (const r of resources) {
            if (r.size > 512 * 1024) { loaded.push({ ...r, skipped: true, reason: 'too large' }); continue; }
            try { loaded.push({ ...r, content: (await engine().resource(args.name, r.path)).content }); } catch (e) { loaded.push({ ...r, error: e.message }); }
          }
          resources = loaded;
        }
        return ok({ ...skill, resources });
      },
    },
    {
      name: 'skill_route',
      group: 'skills',
      description: 'Route a natural-language ARK task (RU or EN) to mandatory + specialized skills with reasons.',
      annotations: { readOnlyHint: true },
      inputSchema: S({ query: P.string('Task description'), max_skills: P.integer('Max skills (default 10)',{minimum:1,maximum:110}), domain: P.string('Explicit domain',{enum:['3d','engineering','research','data','roblox','general']}) }, ['query']),
      handler: async (args) => {
        await engine().ensureIndex();
        return ok(router().route(args.query, { maxSkills: args.max_skills, domain: args.domain }));
      },
    },
    {
      name: 'skill_resource',
      group: 'skills',
      description: 'Read a script/reference file from a skill (path is confined to the skill directory).',
      annotations: { readOnlyHint: true },
      inputSchema: S({ name: P.string('Skill name'), path: P.string('Relative path, e.g. scripts/qa_check.py'), base64: P.boolean('Return base64 for binary files') }, ['name', 'path']),
      handler: async (args) => ok(await engine().resource(args.name, args.path, { base64: !!args.base64 })),
    },
    {
      name: 'skill_reload',
      group: 'skills',
      description: 'Force a rescan of skill directories and bump the index version.',
      annotations: { readOnlyHint: false, destructiveHint: false },
      inputSchema: S(),
      handler: async () => {
        const meta = await engine().ensureIndex({ force: true });
        return ok({ reloaded: true, ...meta, skills: engine().compact(500).map((s) => s.name) });
      },
    },
    {
      name: 'skill_categories',
      group: 'skills',
      description: 'List installed skills grouped by category with dependency hints.',
      annotations: { readOnlyHint: true },
      inputSchema: S(),
      handler: async () => {
        await engine().ensureIndex();
        const groups = {};
        for (const s of engine().list()) {
          groups[s.category] = groups[s.category] || [];
          groups[s.category].push({ name: s.name, version: s.version, resources: s.resources.length });
        }
        return ok({ categories: groups });
      },
    },
  ]);
}