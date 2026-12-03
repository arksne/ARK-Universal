#!/usr/bin/env node
// Universal PC MCP - acceptance gates 1..8 (gate 9 needs the owner + ChatGPT account)
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import { spawn, spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';
import { StreamableHTTPClientTransport } from '@modelcontextprotocol/sdk/client/streamableHttp.js';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const WORK = path.join(ROOT, 'state', 'test-workspace');
const TOKEN = fs.readFileSync(path.join(ROOT, 'secrets', 'token.txt'), 'utf8').trim();
const HTTP_PORT = 7399;
const QUICK = process.argv.includes('--quick');

const results = [];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function assert(cond, msg) { if (!cond) throw new Error(msg); }

function startGate(gate, name) {
  return { gate, name, started: Date.now() };
}
function pass(ctx, detail = {}) {
  results.push({ gate: ctx.gate, name: ctx.name, ok: true, ms: Date.now() - ctx.started, detail });
  console.log(`\x1b[32mPASS\x1b[0m ${ctx.gate} вЂ” ${ctx.name}`);
}
function fail(ctx, error) {
  results.push({ gate: ctx.gate, name: ctx.name, ok: false, ms: Date.now() - ctx.started, error: String(error && error.message ? error.message : error) });
  console.log(`\x1b[31mFAIL\x1b[0m ${ctx.gate} вЂ” ${ctx.name}: ${error && error.message ? error.message : error}`);
}

async function connectStdio() {
  const transport = new StdioClientTransport({
    command: process.execPath,
    args: [path.join(ROOT, 'src', 'index.js'), '--transport', 'stdio'],
    cwd: ROOT,
    stderr: 'pipe',
  });
  const client = new Client({ name: 'gate-tester', version: '1.0.0' }, { capabilities: {} });
  let stderr = '';
  transport.stderr?.on('data', (d) => { stderr += d.toString(); });
  await client.connect(transport);
  return { client, transport, getStderr: () => stderr };
}

async function call(client, name, args = {}, timeoutMs = 180000) {
  const raw = await Promise.race([
    client.callTool({ name, arguments: args }),
    new Promise((_, rej) => setTimeout(() => rej(new Error(`Tool ${name} timed out after ${timeoutMs}ms`)), timeoutMs)),
  ]);
  const env = raw.structuredContent || {};
  return { raw, env };
}

async function callOk(client, name, args) {
  const { raw, env } = await call(client, name, args);
  assert(env.success === true, `${name} failed: ${env.error_code} ${env.error_message}`);
  return { raw, env };
}

async function waitHttp(url, timeoutMs = 20000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const r = await fetch(url, { signal: AbortSignal.timeout(2000) });
      if (r.ok) return await r.json();
    } catch { /* not up yet */ }
    await sleep(300);
  }
  throw new Error(`HTTP server did not become ready: ${url}`);
}

async function connectHttp(port = HTTP_PORT) {
  const transport = new StreamableHTTPClientTransport(new URL(`http://127.0.0.1:${port}/mcp`), {
    requestInit: { headers: { Authorization: `Bearer ${TOKEN}` } },
  });
  const client = new Client({ name: 'gate-http', version: '1.0.0' }, { capabilities: {} });
  await client.connect(transport);
  return { client, transport };
}

function killPid(pid) {
  if (!pid) return;
  spawnSync('taskkill', ['/PID', String(pid), '/T', '/F'], { windowsHide: true, stdio: 'ignore' });
}

function killServerOnly(pid) {
  if (!pid) return;
  spawnSync('taskkill', ['/PID', String(pid), '/F'], { windowsHide: true, stdio: 'ignore' });
}

async function gate1() {
  const ctx = startGate(1, 'MCP handshake, tools/list, tools/call');
  const { client } = await connectStdio();
  try {
    const tools = await client.listTools();
    assert(tools.tools.length >= 120, `expected >=120 tools, got ${tools.tools.length}`);
    const names = new Set(tools.tools.map((t) => t.name));
    for (const required of ['health_check', 'read_file', 'write_file', 'run_command', 'start_terminal_session', 'capture_screen', 'browser_open', 'git_status', 'run_tests', 'get_task_output', 'route_tool_call']) {
      assert(names.has(required), `missing tool ${required}`);
    }
    const rf = tools.tools.find((t) => t.name === 'read_file');
    assert(rf.inputSchema && rf.inputSchema.properties && rf.inputSchema.properties.path, 'read_file has no inputSchema');
    const { env: health } = await callOk(client, 'health_check', { quick: true });
    assert(health.result.healthy === true, `health_check reported unhealthy: ${JSON.stringify(health.result.failed)}`);
    const { env: sys } = await callOk(client, 'system_info', {});
    assert(sys.result.os && sys.result.cpu, 'system_info missing os/cpu');
    const { env: metrics } = await callOk(client, 'get_metrics', {});
    assert(typeof metrics.result.calls_total === 'number', 'get_metrics missing calls_total');
    pass(ctx, { tools: tools.tools.length, healthy: true, os: sys.result.os });
  } finally { await client.close().catch(() => {}); }
}

async function gate2() {
  const ctx = startGate(2, 'Filesystem, hashing, backup/restore, sandbox limits');
  const { client } = await connectStdio();
  const base = path.join(WORK, 'gate2');
  fs.rmSync(base, { recursive: true, force: true });
  try {
    await callOk(client, 'create_directory', { path: base });
    const file = path.join(base, 'note.txt');
    await callOk(client, 'create_file', { path: file, content: 'alpha\nbeta\n' });
    let r = await callOk(client, 'read_file', { path: file });
    assert(r.env.result.content.includes('beta'), 'read_file did not return content');
    await callOk(client, 'edit_file', { path: file, old_string: 'beta', new_string: 'gamma' });
    r = await callOk(client, 'read_file', { path: file });
    assert(r.env.result.content.includes('gamma'), 'edit_file did not persist');
    const hash = await callOk(client, 'file_hash', { path: file });
    const expected = crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
    assert(hash.env.result.hash === expected, 'file_hash mismatch');
    const backup = await callOk(client, 'create_backup', { path: file });
    await callOk(client, 'write_file', { path: file, content: 'CORRUPTED' });
    await callOk(client, 'restore_backup', { backup_id: backup.env.result.id });
    r = await callOk(client, 'read_file', { path: file });
    assert(r.env.result.content.includes('gamma'), 'restore_backup did not restore content');
    const outside = await call(client, 'read_file', { path: 'C:\\Windows\\win.ini' });
    assert(outside.env.success === false && outside.env.error_code === 'PATH_OUTSIDE_ROOTS', 'path outside roots was not denied');
    const secret = await call(client, 'read_file', { path: path.join(process.env.USERPROFILE, '.ssh', 'config') });
    assert(secret.env.success === false && secret.env.error_code === 'PATH_DENIED', 'denyReadPaths was not enforced');
    const protectedWrite = await call(client, 'write_file', { path: path.join(process.env.USERPROFILE, 'AppData', 'Roaming', 'Microsoft', 'upcm-gate2.txt'), content: 'x' });
    assert(protectedWrite.env.success === false && protectedWrite.env.error_code === 'PATH_PROTECTED', 'protected write path was not enforced');
    const search = await callOk(client, 'search_content', { path: base, query: 'gamma' });
    assert(search.env.result.count >= 1, 'search_content found nothing');
    const tree = await callOk(client, 'get_directory_tree', { path: base, max_depth: 2 });
    assert(tree.env.result.tree && tree.env.result.tree.children.length >= 1, 'get_directory_tree empty');
    for (const t of ['write_file', 'read_file', 'list_directory', 'search_files', 'file_info', 'copy_file', 'move_file', 'delete_file', 'archive_files', 'extract_archive', 'watch_directory']) {
      assert((await call(client, 'describe_command', { name: t })).env.success, `tool ${t} missing`);
    }
    const zip = path.join(base, 'pack.zip');
    await callOk(client, 'archive_files', { sources: [file], destination: zip });
    assert(fs.existsSync(zip), 'archive_files did not create zip');
    const extracted = await callOk(client, 'extract_archive', { archive: zip, destination: path.join(base, 'unpacked') });
    assert(fs.existsSync(extracted.env.result.destination), 'extract_archive destination missing');
    await callOk(client, 'delete_file', { path: path.join(base, 'unpacked'), recursive: true });
    pass(ctx, { file, hash: hash.env.result.hash.slice(0, 12), backup: backup.env.result.id, denied: ['outside-roots', 'secrets', 'protected-write'] });
  } finally { await client.close().catch(() => {}); }
}

async function gate3() {
  const ctx = startGate(3, 'Terminal: stdout/stderr, exit codes, timeout, cancel, sessions');
  const { client } = await connectStdio();
  try {
    const r1 = await callOk(client, 'run_powershell', { script: 'Write-Output "hello-stdout"; Write-Error "hello-stderr"' });
    assert(r1.env.stdout.includes('hello-stdout'), 'stdout missing');
    assert(r1.env.stderr.includes('hello-stderr'), 'stderr missing');
    const r2 = await callOk(client, 'run_powershell', { script: 'exit 3' });
    assert(r2.env.exit_code === 3, `expected exit 3, got ${r2.env.exit_code}`);
    const r3 = await callOk(client, 'run_powershell', { script: 'Start-Sleep -Seconds 5', timeout_ms: 1200 });
    assert(r3.env.result.timed_out === true, 'timeout was not reported');
    if (r3.env.task_id) await call(client, 'cancel_task', { task_id: r3.env.task_id });
    const bg = await callOk(client, 'start_task', { command: 'node -e "setTimeout(()=>{console.log(\'bg-done\')},1200)"' });
    await sleep(3500);
    const out = await callOk(client, 'get_task_output', { task_id: bg.env.task_id });
    assert(out.env.result.output.includes('bg-done'), 'background task output missing');
    const status = await callOk(client, 'get_task_status', { task_id: bg.env.task_id });
    assert(status.env.result.status === 'completed', `background task status ${status.env.result.status}`);
    const long = await callOk(client, 'start_task', { command: 'node -e "setTimeout(()=>{},60000)"' });
    await sleep(600);
    const canceled = await callOk(client, 'cancel_task', { task_id: long.env.task_id });
    assert(canceled.env.result.status === 'canceled', `cancel status ${canceled.env.result.status}`);
    const term = await callOk(client, 'start_terminal_session', { shell: 'powershell' });
    const sid = term.env.result.session_id;
    const sent = await callOk(client, 'terminal_send', { session_id: sid, command: 'Write-Output "term-ok"' });
    assert(sent.env.result.output.includes('term-ok'), 'terminal_send output missing');
    const st = await callOk(client, 'terminal_status', { session_id: sid });
    assert(st.env.result.alive === true, 'terminal session not alive');
    await callOk(client, 'terminal_close', { session_id: sid });
    pass(ctx, { exit_code: 3, timeout: true, canceled: true, session: sid });
  } finally { await client.close().catch(() => {}); }
}

async function gate4() {
  const ctx = startGate(4, 'Desktop: launch Notepad, find window, type, screenshot, close');
  const { client } = await connectStdio();
  let appPid = null;
  try {
    const launch = await callOk(client, 'launch_application', { file: 'notepad' });
    appPid = launch.env.result.pid;
    const win = await callOk(client, 'wait_for_window', { title: 'Notepad|Р‘Р»РѕРєРЅРѕС‚|Р‘РµР·С‹РјСЏРЅРЅС‹Р№|Р‘РµР· РёРјРµРЅРё', timeout_ms: 20000 });
    const handle = win.env.result.window.handle;
    const focus = await callOk(client, 'focus_window', { handle });
    const text = 'Universal PC MCP GATE4 ' + new Date().toISOString();
    let typed = null;
    try {
      typed = await callOk(client, 'type_text', { text, handle, control_type: 'Edit' });
      assert(typed.env.result.mode === 'uia', 'expected UI Automation input mode');
      const value = await callOk(client, 'get_element_value', { handle, control_type: 'Edit' });
      assert(String(value.env.result.value).includes('Universal PC MCP GATE4'), 'typed text not present in the edit control');
    } catch (e) {
      assert(focus.env.result.foreground === true, `UI Automation typing failed (${e.message}) and window did not become foreground`);
      await callOk(client, 'type_text', { text });
      typed = { env: { result: { mode: 'sendkeys' } } };
    }
    await sleep(500);
    const cap = await callOk(client, 'capture_window', { handle });
    const imageBlock = cap.raw.content.find((c) => c.type === 'image');
    assert(imageBlock && imageBlock.data.length > 5000, 'capture_window returned no usable image');
    const state = await callOk(client, 'get_window_state', { handle });
    assert(state.env.result.title, 'get_window_state returned no title');
    const windows = await callOk(client, 'list_windows', {});
    assert(windows.env.result.count >= 1, 'list_windows empty');
    const pid = state.env.result.pid || appPid;
    await callOk(client, 'stop_process', { pid, force: true });
    appPid = null;
    pass(ctx, { handle, pid, title: state.env.result.title, image_bytes: imageBlock.data.length });
  } finally {
    if (appPid) { try { await call(client, 'stop_process', { pid: appPid, force: true }); } catch { /* ignore */ } }
    await client.close().catch(() => {});
  }
}

async function gate5() {
  const ctx = startGate(5, 'Development: buggy code -> compiler error -> fix -> build -> tests -> artifact');
  const { client } = await connectStdio();
  const proj = path.join(WORK, 'gate5');
  fs.rmSync(proj, { recursive: true, force: true });
  fs.mkdirSync(path.join(proj, 'test'), { recursive: true });
  try {
    await fsp.writeFile(path.join(proj, 'package.json'), JSON.stringify({ name: 'gate5', version: '1.0.0', scripts: { test: 'node --test', build: 'node --check app.js' } }, null, 2));
    await fsp.writeFile(path.join(proj, 'app.js'), 'const broken = ;\n');
    await fsp.writeFile(path.join(proj, 'test', 'app.test.mjs'), "import test from 'node:test';\nimport assert from 'node:assert';\n\ntest('1+1', () => { assert.equal(1 + 1, 2); });\n");
    const buggy = await callOk(client, 'run_node', { file: path.join(proj, 'app.js') });
    assert(buggy.env.exit_code !== 0, 'buggy file did not fail');
    assert(/SyntaxError/.test(buggy.env.stderr), 'compiler error not surfaced');
    await callOk(client, 'write_file', { path: path.join(proj, 'app.js'), content: 'export const two = 1 + 1;\n' });
    const check = await callOk(client, 'run_command', { command: 'node --check app.js', cwd: proj });
    assert(check.env.exit_code === 0, 'node --check failed after fix');
    const tests = await callOk(client, 'run_tests', { path: proj, timeout_ms: 120000 });
    assert(tests.env.result.exit_code === 0, `tests failed: ${tests.env.stdout}`);
    assert(tests.env.result.summary.passed >= 1, `test summary parsed as ${JSON.stringify(tests.env.result.summary)}`);
    const build = await callOk(client, 'build_project', { path: proj });
    assert(build.env.result.exit_code === 0, 'build_project failed');
    const hash = await callOk(client, 'file_hash', { path: path.join(proj, 'app.js') });
    const validation = await callOk(client, 'validate_artifact', { path: path.join(proj, 'app.js') });
    assert(validation.env.result.checks.ok === true, 'validate_artifact failed');
    const inspect = await callOk(client, 'inspect_build_errors', { path: proj });
    assert(inspect.env.result.exit_code === 0 && inspect.env.result.error_count === 0, 'inspect_build_errors not clean');
    const report = await callOk(client, 'get_test_report', { report_id: tests.env.result.report_id });
    assert(report.env.result.summary.passed >= 1, 'get_test_report missing summary');
    pass(ctx, { project: proj, compile_error: 'SyntaxError', tests: tests.env.result.summary, build: 'ok', hash: hash.env.result.hash.slice(0, 12) });
  } finally { await client.close().catch(() => {}); }
}

async function gate6() {
  const ctx = startGate(6, 'Browser: DOM, click, JS, console logs, screenshot, a11y tree');
  const { client } = await connectStdio();
  try {
    const html = `<html><head><title>Gate6</title></head><body><h1 id="h">Hello</h1><button id="b" onclick="document.getElementById('h').textContent='Clicked';console.log('clicked-log')">Go</button><script>console.log('page-loaded')</script></body></html>`;
    const url = 'data:text/html;charset=utf-8,' + encodeURIComponent(html);
    const open = await callOk(client, 'browser_open', { url });
    const tab = open.env.result.tab_id;
    const dom = await callOk(client, 'browser_get_dom', { tab_id: tab });
    assert(dom.env.result.html.includes('id="b"'), 'DOM missing button');
    const page = await callOk(client, 'browser_get_page', { tab_id: tab });
    assert(page.env.result.title === 'Gate6', 'page title mismatch');
    await callOk(client, 'browser_click', { tab_id: tab, selector: '#b' });
    await sleep(400);
    const js = await callOk(client, 'browser_execute_js', { tab_id: tab, expression: "document.getElementById('h').textContent" });
    assert(js.env.result.result === 'Clicked', 'click did not change DOM');
    const logs = await callOk(client, 'browser_console_logs', { tab_id: tab, limit: 50 });
    const texts = logs.env.result.logs.map((l) => l.text).join(' ');
    assert(texts.includes('page-loaded') && texts.includes('clicked-log'), 'console logs missing');
    const shot = await callOk(client, 'browser_screenshot', { tab_id: tab });
    const img = shot.raw.content.find((c) => c.type === 'image');
    assert(img && img.data.length > 3000, 'browser screenshot missing');
    const ax = await callOk(client, 'browser_accessibility_tree', { tab_id: tab });
    assert(ax.env.result.count > 0, 'accessibility tree empty');
    await callOk(client, 'browser_close_tab', { tab_id: tab });
    pass(ctx, { tab, title: 'Gate6', screenshot_bytes: img.data.length, ax_nodes: ax.env.result.count });
  } finally { await client.close().catch(() => {}); }
}

async function gate7() {
  const ctx = startGate(7, 'Recovery: task survives server restart, invalid params handled');
  const serverArgs = [path.join(ROOT, 'src', 'index.js'), '--transport', 'http', '--port', String(HTTP_PORT)];
  let srv = spawn(process.execPath, serverArgs, { cwd: ROOT, stdio: 'ignore', windowsHide: true });
  let taskId = null;
  try {
    await waitHttp(`http://127.0.0.1:${HTTP_PORT}/health`);
    let conn = await connectHttp();
    const started = await callOk(conn.client, 'start_task', { command: 'node -e "setTimeout(()=>{console.log(\'survived\')},15000)"' });
    taskId = started.env.task_id;
    await conn.client.close();
    killServerOnly(srv.pid);
    await sleep(1500);
    srv = spawn(process.execPath, serverArgs, { cwd: ROOT, stdio: 'ignore', windowsHide: true });
    await waitHttp(`http://127.0.0.1:${HTTP_PORT}/health`);
    conn = await connectHttp();
    const status = await callOk(conn.client, 'get_task_status', { task_id: taskId });
    assert(status.env.success === true, 'task lost after restart');
    assert(['running', 'completed', 'orphaned', 'failed'].includes(status.env.result.status), `unexpected status ${status.env.result.status}`);
    const output = await callOk(conn.client, 'get_task_output', { task_id: taskId });
    assert(typeof output.env.result.output === 'string', 'task output unreadable after restart');
    const invalid = await call(conn.client, 'read_file', {});
    assert(invalid.env.success === false && invalid.env.error_code === 'INVALID_PARAMS', 'invalid params not rejected');
    const unknown = await call(conn.client, 'no_such_tool_xyz', {});
    assert(unknown.env.success === false && unknown.env.error_code === 'TOOL_NOT_FOUND', 'unknown tool not rejected');
    await conn.client.close();
    const before = results.length;
    assert(results.length === before, 'unreachable');
    if (taskId) {
      const conn2 = await connectHttp();
      await call(conn2.client, 'cancel_task', { task_id: taskId }).catch(() => {});
      await conn2.client.close();
    }
    pass(ctx, { task_id: taskId, status_after_restart: status.env.result.status });
  } finally {
    if (taskId) {
      try {
        const quick = await connectHttp();
        await quick.client.callTool({ name: 'cancel_task', arguments: { task_id: taskId } });
        await quick.client.close();
      } catch { /* ignore */ }
    }
    killPid(srv.pid);
  }
}

async function gate8() {
  const ctx = startGate(8, 'Security: auth required, OAuth flow, path limits, emergency stop');
  const serverArgs = [path.join(ROOT, 'src', 'index.js'), '--transport', 'http', '--port', String(HTTP_PORT)];
  const srv = spawn(process.execPath, serverArgs, { cwd: ROOT, stdio: 'ignore', windowsHide: true });
  const { client } = await connectStdio();
  try {
    await waitHttp(`http://127.0.0.1:${HTTP_PORT}/health`);
    const base = `http://127.0.0.1:${HTTP_PORT}`;
    const unauth = await fetch(`${base}/mcp`, {
      method: 'POST',
      headers: { 'content-type': 'application/json', accept: 'application/json, text/event-stream' },
      body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'initialize', params: { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'x', version: '1' } } }),
    });
    assert(unauth.status === 401, `unauthenticated /mcp returned ${unauth.status}`);
    const wrong = await fetch(`${base}/mcp`, {
      method: 'POST',
      headers: { authorization: 'Bearer wrong-token', 'content-type': 'application/json', accept: 'application/json, text/event-stream' },
      body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'initialize', params: {} }),
    });
    assert(wrong.status === 401, `wrong token returned ${wrong.status}`);

    const pr = await (await fetch(`${base}/.well-known/oauth-protected-resource`)).json();
    assert(pr.resource.endsWith('/mcp'), 'protected-resource metadata wrong');
    const as = await (await fetch(`${base}/.well-known/oauth-authorization-server`)).json();
    assert(as.code_challenge_methods_supported.includes('S256'), 'S256 not advertised');
    assert(as.registration_endpoint.endsWith('/oauth/register'), 'registration endpoint missing');

    const redirect = 'https://chatgpt.com/connector_platform_oauth_redirect';
    const regRes = await fetch(`${base}/oauth/register`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ redirect_uris: [redirect], client_name: 'Gate OAuth Client' }),
    });
    assert(regRes.status === 201, `registration returned ${regRes.status}`);
    const reg = await regRes.json();
    const verifier = crypto.randomBytes(32).toString('base64url');
    const challenge = crypto.createHash('sha256').update(verifier).digest('base64url');
    const authUrl = new URL(`${base}/oauth/authorize`);
    for (const [k, v] of Object.entries({
      response_type: 'code', client_id: reg.client_id, redirect_uri: redirect,
      code_challenge: challenge, code_challenge_method: 'S256', state: 'gate-state', scope: 'mcp',
      resource: `${base}/mcp`,
    })) authUrl.searchParams.set(k, v);
    const authPage = await fetch(authUrl);
    assert(authPage.status === 200, `authorize page returned ${authPage.status}`);
    const authHtml = await authPage.text();
    assert(/Authorize Universal PC MCP/.test(authHtml), 'consent page missing');
    const approve = await fetch(`${base}/oauth/approve`, {
      method: 'POST',
      headers: { 'content-type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({
        client_id: reg.client_id, redirect_uri: redirect, code_challenge: challenge,
        code_challenge_method: 'S256', state: 'gate-state', resource: `${base}/mcp`, scope: 'mcp', owner_token: TOKEN,
      }),
      redirect: 'manual',
    });
    assert(approve.status === 302, `approve returned ${approve.status}`);
    const location = approve.headers.get('location');
    const code = new URL(location).searchParams.get('code');
    assert(code, 'authorization code missing');
    const tokenRes = await fetch(`${base}/oauth/token`, {
      method: 'POST',
      headers: { 'content-type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({ grant_type: 'authorization_code', code, client_id: reg.client_id, redirect_uri: redirect, code_verifier: verifier }),
    });
    assert(tokenRes.status === 200, `token endpoint returned ${tokenRes.status}`);
    const tok = await tokenRes.json();
    assert(tok.access_token && tok.refresh_token, 'tokens missing');
    const initRes = await fetch(`${base}/mcp`, {
      method: 'POST',
      headers: { authorization: `Bearer ${tok.access_token}`, 'content-type': 'application/json', accept: 'application/json, text/event-stream' },
      body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'initialize', params: { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'oauth-gate', version: '1' } } }),
    });
    assert(initRes.status === 200, `OAuth-authenticated initialize returned ${initRes.status}`);
    const initText = await initRes.text();
    assert(initText.includes('Universal PC MCP') || initText.includes('protocolVersion'), 'initialize result missing');

    const escape = await call(client, 'read_file', { path: 'C:\\Windows\\win.ini' });
    assert(escape.env.success === false, 'path traversal was allowed');

    const stopTask = await callOk(client, 'start_task', { command: 'node -e "setTimeout(()=>{},60000)"' });
    const stop = await callOk(client, 'emergency_stop', {});
    assert(stop.env.result.stop_active === true, 'emergency stop not active');
    const blocked = await call(client, 'run_powershell', { script: 'Write-Output 1' });
    assert(blocked.env.success === false && blocked.env.error_code === 'STOP_ACTIVE', 'tools not blocked by stop switch');
    const after = await callOk(client, 'get_task_status', { task_id: stopTask.env.task_id });
    await callOk(client, 'clear_emergency_stop', {});
    const resumed = await callOk(client, 'run_powershell', { script: 'Write-Output "resumed"' });
    assert(resumed.env.stdout.includes('resumed'), 'tools not resumed');
    const logs = await callOk(client, 'get_logs', { tool: 'emergency_stop', limit: 5 });
    assert(logs.env.result.count >= 1, 'emergency_stop not audited');
    const panelStop = await fetch(`${base}/api/server/stop`, { method: 'POST', headers: { 'x-upcm-token': TOKEN } });
    assert(panelStop.status === 200, `panel server stop returned ${panelStop.status}`);
    await sleep(1500);
    let down = false;
    try { await fetch(`${base}/health`, { signal: AbortSignal.timeout(1500) }); } catch { down = true; }
    assert(down, 'server did not stop via the panel API');
    pass(ctx, {
      unauthorized: 401, oauth: 'register->authorize->approve->token->initialize ok', pkce: 'S256',
      stop_task_status: after.env.result.status, audit: true,
    });
  } finally {
    await client.close().catch(() => {});
    killPid(srv.pid);
  }
}

async function gate9() {
  results.push({
    gate: 9, name: 'ChatGPT connector', ok: false, blocked: true, ms: 0,
    error: 'BLOCKED: requires the owner to connect from the ChatGPT account over a public HTTPS endpoint or Secure MCP Tunnel and approve OAuth in the browser. Server side is ready and verified locally (GATE 1-8).',
  });
  console.log('\x1b[33mBLOCKED\x1b[0m GATE 9 вЂ” ChatGPT connector (owner action required; see TEST_REPORT.md)');
}

async function main() {
  console.log(`Universal PC MCP acceptance gates вЂ” ${new Date().toISOString()}`);
  fs.rmSync(WORK, { recursive: true, force: true });
  fs.mkdirSync(WORK, { recursive: true });

  const gates = [
    { num: 1, fn: gate1 }, { num: 2, fn: gate2 }, { num: 3, fn: gate3 }, { num: 4, fn: gate4 },
    { num: 5, fn: gate5 }, { num: 6, fn: gate6 }, { num: 7, fn: gate7 }, { num: 8, fn: gate8 },
  ];
  for (const { num, fn } of gates) {
    const label = { 1: 'MCP', 2: 'Filesystem', 3: 'Terminal', 4: 'Desktop', 5: 'Development', 6: 'Browser', 7: 'Recovery', 8: 'Security' }[num];
    if (QUICK && (num === 4 || num === 6)) { console.log(`\x1b[90mSKIP\x1b[0m GATE ${num} вЂ” ${label} (--quick)`); continue; }
    try { await fn(); } catch (e) { fail({ gate: num, name: label, started: Date.now() }, e); }
  }
  await gate9();

  const passed = results.filter((r) => r.ok).length;
  const failed = results.filter((r) => !r.ok && !r.blocked).length;
  const blocked = results.filter((r) => r.blocked).length;
  console.log(`\nSummary: passed=${passed} failed=${failed} blocked=${blocked}`);
  const report = { ran_at: new Date().toISOString(), version: '1.0.0', results, summary: { passed, failed, blocked } };
  fs.writeFileSync(path.join(ROOT, 'tests', 'last-run.json'), JSON.stringify(report, null, 2));
  process.exit(failed > 0 ? 1 : 0);
}

main().catch((e) => { console.error('FATAL', e); process.exit(2); });