import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const transport = new StdioClientTransport({ command: process.execPath, args: [path.join(ROOT, 'src', 'index.js'), '--transport', 'stdio'], cwd: ROOT, stderr: 'pipe' });
const client = new Client({ name: 'diag', version: '1.0.0' }, { capabilities: {} });
await client.connect(transport);
const r = await client.callTool({ name: 'run_powershell', arguments: { script: 'Write-Output "PATHDIAG"; $env:PATH' } });
console.log('PATH:', r.structuredContent.stdout.slice(0, 1200));
const r2 = await client.callTool({ name: 'run_powershell', arguments: { script: 'Get-Command node -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source' } });
console.log('GETCMD:', JSON.stringify(r2.structuredContent.stdout));
console.log('ERR:', r2.structuredContent.stderr);
const r3 = await client.callTool({ name: 'run_node', arguments: { code: 'console.log("direct-node-ok", process.env.PATH.slice(0,120))' } });
console.log('NODE:', r3.structuredContent.stdout, r3.structuredContent.stderr);
await client.close();