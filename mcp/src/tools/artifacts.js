// Universal PC MCP - artifact tools
import path from 'node:path';
import { S, P } from '../registry.js';
import { ok } from '../core/result.js';
import { err } from '../core/util.js';

export function register(registry, ctx) {
  const tools = [];

  tools.push({
    name: 'list_artifacts',
    group: 'artifacts',
    description: 'List stored artifacts (screenshots, logs, reports, downloads).',
    annotations: { readOnlyHint: true },
    inputSchema: S({ limit: P.integer('Max entries (default 100)') }),
    handler: async (args) => {
      const items = ctx.artifacts.list(args.limit || 100);
      return ok({ count: items.length, artifacts: items });
    },
  });

  tools.push({
    name: 'save_artifact',
    group: 'artifacts',
    description: 'Store a file or base64 payload as an artifact.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ path: P.string('Source file path'), base64: P.string('Base64 content'), name: P.string('Optional label'), ext: P.string('Extension when using base64') }),
    handler: async (args) => {
      if (args.path) {
        const abs = ctx.security.resolve(args.path, { mustExist: true });
        return ok(await ctx.artifacts.saveFile(abs, { prefix: 'saved' }));
      }
      if (args.base64) {
        return ok(await ctx.artifacts.saveBase64(args.base64, { ext: (args.ext || 'bin').replace(/^\./, ''), prefix: 'saved', meta: { label: args.name || null } }));
      }
      throw err('INVALID_PARAMS', 'Provide path or base64');
    },
  });

  tools.push({
    name: 'read_artifact',
    group: 'artifacts',
    description: 'Read an artifact by id (text or base64).',
    annotations: { readOnlyHint: true },
    inputSchema: S({ artifact_id: P.string('Artifact id'), base64: P.boolean('Return base64 instead of text') }, ['artifact_id']),
    handler: async (args) => {
      const r = await ctx.artifacts.read(args.artifact_id, { base64: !!args.base64 });
      return ok({ artifact: r.artifact, content: r.text, base64: r.base64 });
    },
  });

  tools.push({
    name: 'validate_artifact',
    group: 'artifacts',
    description: 'Validate an artifact or file: exists, non-empty, hash, JSON/PNG/ZIP sanity checks.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ artifact_id: P.string('Artifact id'), path: P.string('File path') }),
    handler: async (args) => {
      const target = args.artifact_id || args.path;
      if (!!args.artifact_id===!!args.path) throw err('INVALID_PARAMS', 'Provide artifact_id or path');
      let resolved = target;
      if (args.path) resolved = ctx.security.resolve(args.path, { mustExist: true });
      return ok(await ctx.artifacts.validate(resolved,{explicitPath:!!args.path}));
    },
  });

  tools.push({
    name: 'get_task_artifacts',
    group: 'artifacts',
    description: 'List artifacts recorded for a task.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ task_id: P.string('Task id') }, ['task_id']),
    handler: async (args) => {
      const meta = ctx.tasks.refresh(args.task_id);
      if (!meta) throw err('TASK_NOT_FOUND', `Unknown task: ${args.task_id}`);
      return ok({ task_id: meta.id, artifacts: meta.artifacts || [] });
    },
  });

  registry.addAll(tools);
}