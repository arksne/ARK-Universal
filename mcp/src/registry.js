import Ajv from 'ajv';
// Universal PC MCP - tool registry
import { normalizeHandlerResult, fail, envelope } from './core/result.js';
import { ToolError, nowIso, sanitizeForJson, err } from './core/util.js';

export function S(properties = {}, required = [], extra = {}) {
  return { type: 'object', properties, required, additionalProperties: false, ...extra };
}

export const P = {
  string: (description, extra = {}) => ({ type: 'string', description, ...extra }),
  number: (description, extra = {}) => ({ type: 'number', description, ...extra }),
  integer: (description, extra = {}) => ({ type: 'integer', description, ...extra }),
  boolean: (description, extra = {}) => ({ type: 'boolean', description, ...extra }),
  array: (description, items = { type: 'string' }, extra = {}) => ({ type: 'array', description, items, ...extra }),
  object: (description, extra = {}) => ({ type: 'object', description, additionalProperties: true, ...extra }),
};

export class Registry {
  constructor(ctx) {
    this.ctx = ctx;
    this.tools = new Map();
    this.ajv = new Ajv({strict:true, allErrors:true, coerceTypes:false, useDefaults:false, removeAdditional:false, ownProperties:true});
    this.metrics = new Map();
    this.startedAt = Date.now();
    this.callCount = 0;
    this.errorCount = 0;
  }

  add(tool) {
    if (!tool || !tool.name || typeof tool.handler !== 'function') throw new Error('Invalid tool definition');
    if (this.tools.has(tool.name)) throw new Error(`Duplicate tool: ${tool.name}`);
    if (!/^[a-zA-Z0-9_\-]+$/.test(tool.name)) throw new Error(`Invalid tool name: ${tool.name}`);
    const schema = tool.inputSchema || S();
    const validate = this.ajv.compile(schema);
    this.tools.set(tool.name, {
      name: tool.name,
      title: tool.title || tool.name,
      description: tool.description || '',
      inputSchema: schema,
      validate,
      annotations: tool.annotations || {},
      handler: tool.handler,
      group: tool.group || 'general',
      oauthSafe: tool.oauthSafe===true,
    });
    return this;
  }

  addAll(defs) { for (const d of defs) this.add(d); return this; }

  list() {
    return [...this.tools.values()].map((t) => ({
      name: t.name,
      title: t.title,
      description: t.description,
      inputSchema: t.inputSchema,
      annotations: t.annotations,
    }));
  }

  describe(name) {
    const t = this.tools.get(name);
    if (!t) throw err('TOOL_NOT_FOUND', `Unknown tool: ${name}`);
    return { name: t.name, title: t.title, description: t.description, inputSchema: t.inputSchema, annotations: t.annotations, group: t.group };
  }

  validateArgs(tool, args) {
    const obj = args === undefined ? {} : args;
    if (!tool.validate(obj)) {
      const detail = (tool.validate.errors || []).slice(0,8).map(e=>`${e.instancePath || '/'} ${e.message}`).join('; ');
      throw err('INVALID_PARAMS', detail || 'Invalid arguments');
    }
    return obj;
  }

  async call(name, rawArgs) {
    const started = Date.now();
    const tool = this.tools.get(name);
    const ts = nowIso();
    if (!tool) {
      const env = fail('TOOL_NOT_FOUND', `Unknown tool: ${name}`);
      env.duration_ms = Date.now() - started;
      return { envelope: env, images: [], tool: null };
    }
    let args;
    try {
      args = this.validateArgs(tool, rawArgs);
    } catch (e) {
      const env = fail(e.code || 'INVALID_PARAMS', e.message);
      env.duration_ms = Date.now() - started;
      this.record(name, env, ts);
      return { envelope: env, images: [], tool };
    }
    try {
      const raw = await tool.handler(args, this.ctx);
      const { envelope: env, images } = normalizeHandlerResult(raw);
      env.duration_ms = env.duration_ms || (Date.now() - started);
      const clean = sanitizeForJson(env);
      this.record(name, clean, ts);
      return { envelope: clean, images: images || [], tool };
    } catch (e) {
      const isTool = e instanceof ToolError;
      const env = fail(isTool ? e.code : 'INTERNAL_ERROR', e.message || String(e), isTool ? e.extra : {});
      env.duration_ms = Date.now() - started;
      env.stdout = env.stdout || '';
      env.stderr = env.stderr || (isTool ? '' : String(e.stack || ''));
      this.record(name, env, ts);
      return { envelope: sanitizeForJson(env), images: [], tool };
    }
  }

  record(name, env, ts) {
    this.callCount++;
    if (!env.success) this.errorCount++;
    const m = this.metrics.get(name) || { calls: 0, errors: 0, total_ms: 0, last_ms: 0, last_status: null, last_call: null };
    m.calls++;
    if (!env.success) m.errors++;
    m.total_ms += env.duration_ms || 0;
    m.last_ms = env.duration_ms || 0;
    m.last_status = env.success ? 'ok' : (env.error_code || 'error');
    m.last_call = ts;
    this.metrics.set(name, m);
  }

  metricsSnapshot() {
    const tools = [];
    for (const [name, m] of this.metrics.entries()) {
      tools.push({ name, ...m, avg_ms: m.calls ? Math.round(m.total_ms / m.calls) : 0 });
    }
    tools.sort((a, b) => b.calls - a.calls);
    return {
      uptime_sec: Math.round((Date.now() - this.startedAt) / 1000),
      calls_total: this.callCount,
      errors_total: this.errorCount,
      tools,
    };
  }

  has(name) { return this.tools.has(name); }
  isOAuthSafe(name){return this.tools.get(name)?.oauthSafe===true;}
}