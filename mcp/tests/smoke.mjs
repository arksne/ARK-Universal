import fs from 'node:fs';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StreamableHTTPClientTransport } from '@modelcontextprotocol/sdk/client/streamableHttp.js';

const token = fs.readFileSync('secrets/token.txt', 'utf8').trim();
const transport = new StreamableHTTPClientTransport(new URL('http://127.0.0.1:7331/mcp'), {
  requestInit: { headers: { Authorization: `Bearer ${token}` } },
});
const client = new Client({ name: 'smoke', version: '1.0.0' }, { capabilities: {} });
await client.connect(transport);
const tools = await client.listTools();
console.log('tools:', tools.tools.length);
const names = new Set(tools.tools.map((t) => t.name));
for (const n of ['health_check', 'read_file', 'run_command', 'capture_screen', 'browser_open', 'run_tests', 'attach_debugger', 'route_tool_call', 'get_task_output', 'emergency_stop']) {
  console.log(n, names.has(n) ? 'OK' : 'MISSING');
}
const health = await client.callTool({ name: 'health_check', arguments: { quick: true } });
console.log('health:', JSON.stringify(health.structuredContent).slice(0, 700));
const drives = await client.callTool({ name: 'list_drives', arguments: {} });
console.log('drives:', JSON.stringify(drives.structuredContent).slice(0, 500));
const info = await client.callTool({ name: 'server_status', arguments: {} });
console.log('status:', JSON.stringify(info.structuredContent).slice(0, 500));
await client.close();
console.log('smoke OK');