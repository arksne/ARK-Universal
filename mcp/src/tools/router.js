// Universal PC MCP - MCP router for other local MCP servers
import os from 'node:os';
import path from 'node:path';
import fs from 'node:fs';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';
import { StreamableHTTPClientTransport } from '@modelcontextprotocol/sdk/client/streamableHttp.js';
import { S, P } from '../registry.js';
import { ok } from '../core/result.js';
import { err, readJsonSync, redact, VERSION } from '../core/util.js';

class McpRouter {
  constructor(ctx) {
    this.ctx = ctx;
    this.servers = new Map();
  }

  discover() {
    const out = Object.create(null);
    if(this.ctx.config.externalMcpEnabled!==true)return out;
    const add = (defs, source) => {
      for (const [name, def] of Object.entries(defs || {})) {
        if (!def || typeof def !== 'object') continue;
        out[name] = { ...def, __source: source };
      }
    };
    if(this.ctx.config.discoverClaudeMcp===true)try {
      const claudeCfg = readJsonSync(path.join(os.homedir(), '.claude.json'), {});
      add(claudeCfg.mcpServers, '.claude.json');
    } catch { /* none */ }
    add(this.ctx.config.externalServers, 'config.json');
    return out;
  }

  describeServers() {
    const defs = this.discover();
    const list = [];
    for (const [name, def] of Object.entries(defs)) {
      const cached = this.servers.get(name);
      list.push({
        name,
        source: def.__source,
        transport: def.url ? (def.type || 'http') : 'stdio',
        command: def.command || null,
        args_count: Array.isArray(def.args)?def.args.length:0,
        url_origin: def.url?(()=>{try{return new URL(def.url).origin}catch{return null}})():null,
        env_keys: def.env ? Object.keys(def.env) : [],
        status: cached ? (cached.error ? 'error' : 'connected') : 'not_connected',
        tools_count: cached?.tools?.length ?? null,
        error: cached?.error || null,
      });
    }
    return list;
  }

  async connect(name) {
    if(this.ctx.config.externalMcpEnabled!==true)throw err('EXTERNAL_MCP_DISABLED','External MCP requires explicit local owner configuration');
    const defs = this.discover();
    const def = defs[name];
    if (!def) throw err('SERVER_NOT_FOUND', `Unknown MCP server: ${name}`);
    const cached = this.servers.get(name);
    if (cached && cached.client && !cached.error) return cached;

    const entry = { def, client: null, tools: null, error: null, connected_at: null };
    try {
      const client = new Client({ name: 'universal-pc-mcp', version: VERSION }, { capabilities: {} });
      let transport;
      if (def.command) {
        transport = new StdioClientTransport({
          command: def.command,
          args: def.args || [],
          env: { ...process.env, ...(def.env || {}) },
          stderr: 'pipe',
        });
      } else if (def.url) {
        transport = new StreamableHTTPClientTransport(new URL(def.url), {
          requestInit: def.headers ? { headers: def.headers } : undefined,
        });
      } else {
        throw err('SERVER_INVALID', `Server ${name} has neither command nor url`);
      }
      await client.connect(transport);
      const tools = await client.listTools();
      entry.client = client;
      entry.transport = transport;
      entry.tools = tools.tools || [];
      entry.connected_at = new Date().toISOString();
      this.servers.set(name, entry);
      return entry;
    } catch (e) {
      entry.error = String(e.message || e);
      this.servers.set(name, entry);
      throw err('SERVER_CONNECT_FAILED', `Could not connect to MCP server ${name}: ${entry.error}`);
    }
  }

  async listTools(name, { refresh = false } = {}) {
    if (refresh) this.close(name);
    const entry = await this.connect(name);
    return { server: name, tools: entry.tools.map((t) => ({ name: t.name, description: t.description, inputSchema: t.inputSchema, annotations: t.annotations })) };
  }

  async call(name, tool, args) {
    const entry = await this.connect(name);
    if (!entry.client) throw err('SERVER_NOT_CONNECTED', `Server ${name} is not connected`);
    const result = await entry.client.callTool({ name: tool, arguments: args || {} });
    return { server: name, tool, result };
  }

  async health(name) {
    const started = Date.now();
    try {
      const entry = await this.connect(name);
      const tools = await entry.client.listTools();
      return { server: name, ok: true, tools: tools.tools?.length ?? 0, latency_ms: Date.now() - started };
    } catch (e) {
      return { server: name, ok: false, error: String(e.message || e), latency_ms: Date.now() - started };
    }
  }

  close(name) {
    const entry = this.servers.get(name);
    if (!entry) return;
    try { entry.client?.close?.(); } catch { /* ignore */ }
    this.servers.delete(name);
  }

  closeAll() {
    for (const name of [...this.servers.keys()]) this.close(name);
  }
}

export function register(registry, ctx) {
  const router = new McpRouter(ctx);
  ctx.router = router;
  const tools = [];

  tools.push({
    name: 'list_mcp_servers', group: 'mcp', description: 'List configured external MCP servers and their connection status.',
    annotations: { readOnlyHint: true },
    inputSchema: S(),
    handler: async () => ok({ servers: router.describeServers() }),
  });

  tools.push({
    name: 'discover_mcp_servers', group: 'mcp', description: 'Discover explicitly enabled external MCP configuration without starting servers; Claude discovery requires separate opt-in.',
    annotations: { readOnlyHint: true },
    inputSchema: S(),
    handler: async () => {
      const servers = router.describeServers();
      const notes = [];
      const names = servers.map((s) => s.name.toLowerCase());
      for (const [key, label] of [['roblox', 'Roblox Studio MCP'], ['blender', 'Blender MCP']]) {
        if (!names.some((n) => n.includes(key))) notes.push(`${label} is not configured in .claude.json or config.json; add it under externalServers to route its tools.`);
      }
      return ok({ servers, notes });
    },
  });

  tools.push({
    name: 'list_server_tools', group: 'mcp', description: 'Connect to an external MCP server and list its tools.',
    annotations: { readOnlyHint: true, openWorldHint: true },
    inputSchema: S({ server: P.string('Server name'), refresh: P.boolean('Reconnect and refresh the tool list') }, ['server']),
    handler: async (args) => ok(await router.listTools(args.server, { refresh: !!args.refresh })),
  });

  tools.push({
    name: 'describe_server_tool', group: 'mcp', description: 'Describe one tool of an external MCP server.',
    annotations: { readOnlyHint: true, openWorldHint: true },
    inputSchema: S({ server: P.string('Server name'), tool: P.string('Tool name') }, ['server', 'tool']),
    handler: async (args) => {
      const r = await router.listTools(args.server);
      const t = r.tools.find((x) => x.name === args.tool);
      if (!t) throw err('TOOL_NOT_FOUND', `Tool ${args.tool} not found on ${args.server}`);
      return ok(t);
    },
  });

  tools.push({
    name: 'route_tool_call', group: 'mcp', description: 'Call a tool on another MCP server (e.g. Roblox Studio, Blender).',
    annotations: { readOnlyHint: false, destructiveHint: true, openWorldHint: true },
    inputSchema: S({ server: P.string('Server name'), tool: P.string('Tool name'), arguments: P.object('Tool arguments') }, ['server', 'tool']),
    handler: async (args) => {
      const r = await router.call(args.server, args.tool, args.arguments || {});
      return ok({ server: r.server, tool: r.tool, response: r.result });
    },
  });

  tools.push({
    name: 'check_server_health', group: 'mcp', description: 'Connect to an external server and verify it responds.',
    annotations: { readOnlyHint: true, openWorldHint: true },
    inputSchema: S({ server: P.string('Server name') }, ['server']),
    handler: async (args) => ok(await router.health(args.server)),
  });

  tools.push({
    name: 'refresh_tool_registry', group: 'mcp', description: 'Drop cached external-server connections (reconnect on next use).',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ server: P.string('Server name (omit for all)') }),
    handler: async (args) => {
      if (args.server) router.close(args.server);
      else router.closeAll();
      return ok({ refreshed: args.server || 'all' });
    },
  });

  registry.addAll(tools);
}