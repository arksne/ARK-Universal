// Universal PC MCP - server assembly
import { Server } from '@modelcontextprotocol/sdk/server/index.js';
import { ListToolsRequestSchema, CallToolRequestSchema } from '@modelcontextprotocol/sdk/types.js';
import { Registry } from './registry.js';
import { Security } from './core/security.js';
import { TaskManager } from './core/tasks.js';
import { TerminalManager } from './core/terminals.js';
import { Backups } from './core/backup.js';
import { ArtifactManager } from './artifacts.js';
import { VERSION } from './core/util.js';
import { fail } from './core/result.js';

import * as fsTools from './tools/fs.js';
import * as terminalTools from './tools/terminal.js';
import * as processTools from './tools/process_tools.js';
import * as desktopTools from './tools/desktop.js';
import * as browserTools from './tools/browser.js';
import * as gitTools from './tools/git.js';
import * as devTools from './tools/dev.js';
import * as testingTools from './tools/testing.js';
import * as debugTools from './tools/debug.js';
import * as taskTools from './tools/tasks_tools.js';
import * as routerTools from './tools/router.js';
import * as artifactTools from './tools/artifacts.js';
import * as discoveryTools from './tools/discovery.js';
import * as skillTools from './tools/skills.js';
import * as arkTools from './tools/ark.js';
import * as blenderTools from './tools/blender.js';
import {BlenderClient} from './blender/client.js';
import {BlenderCatalog} from './blender/catalog.js';
import {BlenderTaskStore} from './blender/tasks.js';
import { SkillEngine } from './skills/engine.js';
import { SkillRouter } from './skills/router.js';

const INSTRUCTIONS = [
  'Universal PC MCP controls a Windows workstation: files, terminal, GUI automation, browser, git, builds, tests, debugging and background tasks.',
  'ARK runtime: call ark_runtime_capabilities first, then ark_runtime_run with a reviewed local job. Technical success is not visual acceptance.',
  'Workflow: inspect with read-only tools first, then change files, build, run, capture screenshots, read logs, fix, retest. Avoid asking the user to paste file contents.',
  'All paths must be inside configured roots. Long commands: pass background=true and poll get_task_status/get_task_output. Screenshots are returned as images.',
  'Mutating and destructive calls are audited; emergency_stop is the kill switch. Use list_commands and describe_command to discover every tool and its schema.',
].join(' ');

const STOP_ALLOWED = new Set(['health_check', 'server_status', 'list_capabilities', 'get_logs', 'diagnose_error', 'emergency_stop', 'clear_emergency_stop', 'get_task_status', 'get_task_output', 'get_task_result', 'list_tasks']);

export function buildContext({ transport = 'http' } = {}) {
  const security = new Security();
  const config = security.config;
  const tasks = new TaskManager({ security, maxOutputBytes: Number(config.maxOutputBytes) || 200000,maxLogBytes:config.maxTaskLogBytes??8*1024*1024,maxRuntimeMs:config.maxTaskRuntimeMs??30*60*1000,maxActiveTasks:config.maxActiveTasks??4,maxJobMemoryBytes:config.maxJobMemoryBytes??4*1024**3,maxJobProcesses:config.maxJobProcesses??32,maxJobCpuRate:config.maxJobCpuRate??7500 });
  const terminals = new TerminalManager({ security });
  const backups = new Backups(security);
  const artifacts = new ArtifactManager();
  const ctx = {
    security, config, tasks, terminals, backups, artifacts,
    transport, version: VERSION,
    oauthEnabled: false,
    browser: null,
    router: null,
    stopAll: null,
  };
  ctx.stopAll = async () => {
    security.setStop(true);
    const killedTasks = await tasks.killAll();
    const terminalResult = terminals.closeAll();
    let browser = null;
    if (ctx.browser) { try { browser = await ctx.browser.close(); } catch { browser = { closed: false }; } }
    let router = null;
    if (ctx.router) { try { ctx.router.closeAll(); router = { closed: true }; } catch { router = { closed: false }; } }
    return { stop_active: true, killed_tasks: killedTasks, terminals: terminalResult, browser, router, all_processes_confirmed_stopped:false, scope:'Managed Windows jobs drain their process groups; orphaned tasks, other backends and external processes are not globally confirmed stopped' };
  };
  ctx.skillsEngine = new SkillEngine({ config, security });
  ctx.skillRouter = new SkillRouter(ctx.skillsEngine, config);
  const registry = new Registry(ctx);
  const modules = [discoveryTools, fsTools, terminalTools, processTools, desktopTools, browserTools, gitTools, devTools, testingTools, debugTools, taskTools, routerTools, artifactTools, skillTools, arkTools];
  for (const mod of modules) mod.register(registry, ctx);
  if (config.blender?.enabled === true) {
    if ((config.blender.host || '127.0.0.1') !== '127.0.0.1') throw new Error('Blender bridge must be loopback');
    ctx.blenderCfg = config.blender;
    ctx.blenderClient = new BlenderClient({host:'127.0.0.1',port:config.blender.port || 19877});
    ctx.blenderCatalog = new BlenderCatalog(config);
    ctx.blenderTasks = new BlenderTaskStore(config);
    blenderTools.register(registry, ctx);
  }
  return { ctx, registry };
}

export function createMcpServer(registry, ctx,{allowedTools=null}={}) {
  const server = new Server(
    { name: 'Universal PC MCP', version: VERSION },
    { capabilities: { tools: {} }, instructions: INSTRUCTIONS },
  );

  server.setRequestHandler(ListToolsRequestSchema, async () => ({ tools: registry.list().filter(t=>!allowedTools||allowedTools.has(t.name)) }));

  server.setRequestHandler(CallToolRequestSchema, async (request) => {
    const { name, arguments: args } = request.params || {};
    if(allowedTools&&!allowedTools.has(name)){
      const env=fail('TOOL_FORBIDDEN','Tool is not allowed by the OAuth profile');
      return {content:[{type:'text',text:JSON.stringify(env)}],structuredContent:env,isError:true};
    }
    if (ctx.security.stopped() && !STOP_ALLOWED.has(name)) {
      const env = fail('STOP_ACTIVE', 'Emergency stop is active. Call clear_emergency_stop to resume.');
      return {
        content: [{ type: 'text', text: JSON.stringify(env, null, 2) }],
        structuredContent: env,
        isError: true,
      };
    }
    const { envelope, images, tool } = await registry.call(name, args);
    const readOnly = tool?.annotations?.readOnlyHint === true;
    if (!readOnly || !envelope.success) {
      ctx.security.audit({
        tool: name,
        args,
        ok: envelope.success,
        error_code: envelope.error_code,
        duration_ms: envelope.duration_ms,
      });
    }
    const content = [{ type: 'text', text: JSON.stringify(envelope, null, 2) }];
    for (const img of images) content.push({ type: 'image', data: img.data, mimeType: img.mimeType || 'image/png' });
    return { content, structuredContent: envelope, isError: !envelope.success };
  });

  return server;
}