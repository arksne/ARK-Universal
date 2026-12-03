// Generate MCP_TOOLS.md from the live tool registry
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { buildContext } from '../src/server.js';
import { VERSION } from '../src/core/util.js';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const { registry } = buildContext({ transport: 'docs' });
const all = [...registry.tools.values()];
const groups = new Map();
for (const t of all) {
  if (!groups.has(t.group)) groups.set(t.group, []);
  groups.get(t.group).push(t);
}

const lines = [];
lines.push('# Universal PC MCP — Tool Catalog');
lines.push('');
lines.push(`Version ${VERSION} · ${all.length} tools in ${groups.size} groups. Generated ${new Date().toISOString()}.`);
lines.push('');
lines.push('## Result envelope');
lines.push('');
lines.push('Every tool returns the same structured shape (also sent as `structuredContent`):');
lines.push('');
lines.push('```json');
lines.push(JSON.stringify({
  success: true, task_id: null, result: {}, stdout: '', stderr: '', exit_code: 0,
  duration_ms: 0, error_code: null, error_message: null, artifacts: [], truncated: false, next_cursor: null,
}, null, 2));
lines.push('```');
lines.push('');
lines.push('Pagination: tools that can return large data accept `offset`/`limit` (tasks) or `start_line`/`max_lines` (files) and return `truncated` + `next_cursor`.');
lines.push('');
lines.push('## Conventions');
lines.push('');
lines.push('- Paths must be absolute (or relative to the current working directory) and inside configured `roots`.');
lines.push('- Long operations accept `background=true` / return a `task_id`; poll `get_task_status` and `get_task_output`.');
lines.push('- Read-only tools carry `readOnlyHint: true`; destructive tools carry `destructiveHint: true` and are audited.');
lines.push('- Every mutating call is written to `state/audit.jsonl` (secrets redacted).');
lines.push('');

for (const [group, tools] of [...groups.entries()].sort((a, b) => a[0].localeCompare(b[0]))) {
  lines.push(`## ${group} (${tools.length})`);
  lines.push('');
  lines.push('| Tool | Description | Required parameters |');
  lines.push('|---|---|---|');
  for (const t of tools.sort((a, b) => a.name.localeCompare(b.name))) {
    const req = (t.inputSchema?.required || []).map((r) => `\`${r}\``).join(', ') || '—';
    const desc = String(t.description || '').replace(/\|/g, '\\|').replace(/\n/g, ' ');
    lines.push(`| \`${t.name}\` | ${desc} | ${req} |`);
  }
  lines.push('');
  lines.push('Full JSON Schema for each tool: call `describe_command {name}`.');
  lines.push('');
}

fs.writeFileSync(path.join(ROOT, 'MCP_TOOLS.md'), lines.join('\n'));
fs.writeFileSync(path.join(ROOT, 'state', 'tools-catalog.json'), JSON.stringify(registry.list(), null, 2));
console.log(`wrote MCP_TOOLS.md (${all.length} tools, ${groups.size} groups)`);