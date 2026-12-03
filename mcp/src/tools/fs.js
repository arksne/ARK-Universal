// Universal PC MCP - filesystem tools
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import { S, P } from '../registry.js';
import { ok } from '../core/result.js';
import {
  err, ensureDir, hashFile, hashBuffer, paginateLines, truncateUtf8, isSubPath,
  readJson, writeJsonAtomic, runProcess, pwshPayload, uid, nowIso, STATE_DIR,
} from '../core/util.js';

const SKIP_DIRS = new Set(['node_modules', '.git', '.svn', '.hg', '__pycache__', '.venv', 'venv', 'dist', 'build', '.next', '.cache', '.gradle', '.idea', '.vs', 'target', 'obj', 'bin']);

function decodeText(buf, encoding = 'utf8') {
  if (!encoding || encoding === 'utf8') {
    let s = buf.toString('utf8');
    if (s.charCodeAt(0) === 0xfeff) s = s.slice(1);
    return s;
  }
  try { return new TextDecoder(encoding).decode(buf); } catch { return buf.toString('utf8'); }
}

function isBinary(buf) {
  const n = Math.min(buf.length, 8000);
  for (let i = 0; i < n; i++) if (buf[i] === 0) return true;
  return false;
}

async function statSafe(p) {
  try { return await fsp.lstat(p); } catch { return null; }
}

// Windows antivirus/indexers can hold a freshly written file for a few hundred ms.
async function writeWithRetry(file, data) {
  let lastError = null;
  for (let attempt = 0; attempt < 6; attempt++) {
    try {
      await fsp.writeFile(file, data);
      return;
    } catch (e) {
      lastError = e;
      if (!['EBUSY', 'EPERM', 'EACCES'].includes(e.code)) throw e;
      await new Promise((r) => setTimeout(r, 150 * (attempt + 1)));
    }
  }
  throw lastError;
}

async function walk(root, { recursive = true, maxDepth = 12, maxEntries = 5000, includeDirs = false } = {}) {
  const out = [];
  const stack = [{ dir: root, depth: 0 }];
  while (stack.length && out.length < maxEntries) {
    const { dir, depth } = stack.pop();
    let entries;
    try { entries = await fsp.readdir(dir, { withFileTypes: true }); } catch { continue; }
    for (const e of entries) {
      if (out.length >= maxEntries) break;
      const abs = path.join(dir, e.name);
      const isDir = e.isDirectory();
      if (isDir && SKIP_DIRS.has(e.name.toLowerCase())) continue;
      let st = null;
      try { st = await fsp.lstat(abs); } catch { /* unreadable */ }
      if (includeDirs || !isDir) {
        out.push({ path: abs, name: e.name, type: isDir ? 'directory' : (e.isSymbolicLink() ? 'symlink' : 'file'), size: st ? st.size : null, mtime: st ? st.mtime.toISOString() : null });
      }
      if (isDir && recursive && depth + 1 < maxDepth) stack.push({ dir: abs, depth: depth + 1 });
    }
  }
  return out;
}

function globToRegExp(glob) {
  const g = String(glob).replace(/\\/g, '/');
  let re = '^';
  for (let i = 0; i < g.length; i++) {
    const c = g[i];
    if (c === '*') {
      if (g[i + 1] === '*') { re += '.*'; i++; if (g[i + 1] === '/') i++; } else re += '[^/]*';
    } else if (c === '?') re += '[^/]';
    else if ('\\^$.|+()[]{}'.includes(c)) re += '\\' + c;
    else re += c;
  }
  return new RegExp(re + '$', 'i');
}

function backupIfEnabled(ctx, abs, args = {}) {
  if (ctx.config.autoBackup === false) return null;
  if (args.backup === false) return null;
  try {
    if (!fs.existsSync(abs)) return null;
    return ctx.backups.create(abs, { label: path.basename(abs) });
  } catch { return null; }
}

async function applyUnifiedDiff(rootDir, patchText, security) {
  const eol = patchText.includes('\r\n') ? '\r\n' : '\n';
  const lines = patchText.split(/\r?\n/);
  let i = 0;
  const results = [];
  const norm = (p) => p.replace(/^[ab]\//, '').trim();
  while (i < lines.length) {
    if (!lines[i].startsWith('--- ')) { i++; continue; }
    const oldName = norm(lines[i].slice(4));
    i++;
    if (i >= lines.length || !lines[i].startsWith('+++ ')) throw err('PATCH_INVALID', 'Unified diff is missing a +++ header');
    const newName = norm(lines[i].slice(4));
    i++;
    const isNew = oldName === '/dev/null';
    const isDelete = newName === '/dev/null';
    const rel = isNew ? newName : oldName;
    const abs = path.resolve(rootDir, rel);
    security.resolve(abs, { write: true });
    const existed = fs.existsSync(abs);
    const originalBuf = existed ? fs.readFileSync(abs) : Buffer.alloc(0);
    const originalText = decodeText(originalBuf);
    const hadTrailingNewline = originalText.endsWith('\n');
    const out = originalText.length ? originalText.split(/\r?\n/) : [];
    if (hadTrailingNewline && out.length && out[out.length - 1] === '') out.pop();
    const hunks = [];
    while (i < lines.length && lines[i].startsWith('@@')) {
      const m = /^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@/.exec(lines[i]);
      if (!m) throw err('PATCH_INVALID', `Bad hunk header: ${lines[i]}`);
      const oldStart = Math.max(0, parseInt(m[1], 10) - 1);
      i++;
      const hunk = [];
      while (i < lines.length && !lines[i].startsWith('@@') && !lines[i].startsWith('--- ')) {
        const h = lines[i];
        if (h.startsWith('\\ No newline')) { i++; continue; }
        const c = h[0] ?? ' ';
        hunk.push({ c, text: h.slice(1) });
        i++;
      }
      hunks.push({ oldStart, hunk });
    }
    if (!hunks.length) throw err('PATCH_INVALID', `No hunks for ${rel}`);
    for (const { oldStart, hunk } of hunks) {
      const oldBlock = hunk.filter((h) => h.c !== '+').map((h) => h.text);
      const replacement = hunk.filter((h) => h.c !== '-').map((h) => h.text);
      const matchAt = (start) => {
        if (start < 0 || start + oldBlock.length > out.length) return false;
        for (let k = 0; k < oldBlock.length; k++) if (out[start + k] !== oldBlock[k]) return false;
        return true;
      };
      let start = oldStart;
      if (!matchAt(start)) {
        let found = -1;
        for (let s = 0; s <= out.length - oldBlock.length; s++) if (matchAt(s)) { found = s; break; }
        if (found < 0) throw err('PATCH_CONFLICT', `Hunk does not apply to ${rel} (context not found near line ${oldStart + 1})`);
        start = found;
      }
      out.splice(start, oldBlock.length, ...replacement);
    }
    if (isDelete) {
      if (existed) fs.rmSync(abs, { force: true });
      results.push({ path: abs, action: 'deleted' });
      continue;
    }
    await ensureDir(path.dirname(abs));
    const text = out.join(eol);
    fs.writeFileSync(abs, text, 'utf8');
    results.push({ path: abs, action: isNew ? 'created' : 'modified', lines: out.length });
  }
  if (!results.length) throw err('PATCH_INVALID', 'No file sections found in patch');
  return results;
}

export function register(registry, ctx) {
  const sec = ctx.security;
  const maxRead = () => Number(ctx.config.maxReadBytes) || 2000000;

  const tools = [];

  tools.push({
    name: 'list_drives',
    group: 'filesystem',
    description: 'List filesystem drives and their free/total space.',
    annotations: { readOnlyHint: true },
    inputSchema: S(),
    handler: async () => {
      const { psRun } = await import('../core/util.js');
      const r = await psRun('sys.ps1', 'disks', {});
      return ok({ drives: r.drives || [] });
    },
  });

  tools.push({
    name: 'list_directory',
    group: 'filesystem',
    description: 'List entries of a directory (type, size, mtime).',
    annotations: { readOnlyHint: true },
    inputSchema: S({ path: P.string('Absolute directory path'), limit: P.integer('Max entries (default 1000)') }, ['path']),
    handler: async (args) => {
      const abs = sec.resolveDir(args.path);
      const limit = Math.max(1, Math.min(Number(args.limit) || 1000, 5000));
      const entries = await fsp.readdir(abs, { withFileTypes: true });
      const out = [];
      for (const e of entries.slice(0, limit)) {
        const p = path.join(abs, e.name);
        const st = await statSafe(p);
        out.push({ name: e.name, path: p, type: e.isDirectory() ? 'directory' : (e.isSymbolicLink() ? 'symlink' : 'file'), size: st?.size ?? null, mtime: st?.mtime.toISOString() ?? null });
      }
      return ok({ path: abs, count: out.length, entries: out, truncated: entries.length > out.length });
    },
  });

  tools.push({
    name: 'list_files',
    group: 'filesystem',
    description: 'Recursively list files (optionally filtered by glob).',
    annotations: { readOnlyHint: true },
    inputSchema: S({
      path: P.string('Root directory'), pattern: P.string('Glob filter, e.g. *.js or **/*.ts'),
      recursive: P.boolean('Recurse into subfolders (default true)'), limit: P.integer('Max results (default 1000)'),
    }, ['path']),
    handler: async (args) => {
      const abs = sec.resolveDir(args.path);
      const items = await walk(abs, { recursive: args.recursive !== false, maxEntries: Math.min(Number(args.limit) || 1000, 10000) * 3 });
      let files = items.filter((x) => x.type !== 'directory');
      if (args.pattern) {
        const re = globToRegExp(args.pattern);
        files = files.filter((f) => re.test(f.path.replace(/\\/g, '/').replace(abs.replace(/\\/g, '/') + '/', '')) || re.test(f.name));
      }
      const limit = Math.min(Number(args.limit) || 1000, 10000);
      return ok({ root: abs, count: Math.min(files.length, limit), files: files.slice(0, limit), truncated: files.length > limit });
    },
  });

  tools.push({
    name: 'read_file',
    group: 'filesystem',
    description: 'Read a text file with line pagination; binary files are returned as base64.',
    annotations: { readOnlyHint: true },
    inputSchema: S({
      path: P.string('File path'), start_line: P.integer('1-based start line (default 1)'),
      max_lines: P.integer('Max lines per page (default 2000)'),
      encoding: P.string('Text encoding: utf8 (default), utf16le, cp866, cp1251'),
      max_bytes: P.integer('Max bytes to read'),
    }, ['path']),
    handler: async (args) => {
      const abs = sec.resolve(args.path, { mustExist: true });
      const st = await fsp.stat(abs);
      if (st.isDirectory()) throw err('IS_DIRECTORY', `Path is a directory: ${abs}`);
      const limit = Math.min(Number(args.max_bytes) || maxRead(), 50 * 1024 * 1024);
      const fh = await fsp.open(abs, 'r');
      const buf = Buffer.alloc(Math.min(st.size, limit));
      await fh.read(buf, 0, buf.length, 0);
      await fh.close();
      if (isBinary(buf)) {
        return ok({ path: abs, size: st.size, binary: true, base64: buf.toString('base64'), truncated: st.size > buf.length, next_cursor: st.size > buf.length ? String(buf.length) : null });
      }
      const text = decodeText(buf, args.encoding);
      const page = paginateLines(text, args.start_line || 1, args.max_lines || 2000);
      return ok({ path: abs, size: st.size, binary: false, content: page.text, total_lines: page.total_lines, start_line: page.start_line, end_line: page.end_line }, { truncated: page.truncated || st.size > buf.length, next_cursor: page.next_cursor });
    },
  });

  tools.push({
    name: 'read_file_range',
    group: 'filesystem',
    description: 'Read a byte range of a file. Returns text or base64.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ path: P.string('File path'), offset: P.integer('Byte offset'), length: P.integer('Bytes to read (default 65536, max 10MB)'), encoding: P.string('utf8 (default) or base64') }, ['path']),
    handler: async (args) => {
      const abs = sec.resolve(args.path, { mustExist: true });
      const st = await fsp.stat(abs);
      const offset = Math.max(0, Number(args.offset) || 0);
      const length = Math.max(1, Math.min(Number(args.length) || 65536, 10 * 1024 * 1024));
      const fh = await fsp.open(abs, 'r');
      const buf = Buffer.alloc(Math.min(length, Math.max(0, st.size - offset)));
      await fh.read(buf, 0, buf.length, offset);
      await fh.close();
      const enc = args.encoding || 'utf8';
      const data = enc === 'base64' ? buf.toString('base64') : decodeText(buf, enc);
      return ok({ path: abs, size: st.size, offset, bytes_read: buf.length, encoding: enc, data, next_cursor: offset + buf.length < st.size ? String(offset + buf.length) : null }, { truncated: offset + buf.length < st.size });
    },
  });

  tools.push({
    name: 'read_multiple_files',
    group: 'filesystem',
    description: 'Read several files in one call (per-file errors are reported individually).',
    annotations: { readOnlyHint: true },
    inputSchema: S({ paths: P.array('Array of file paths'), max_bytes_each: P.integer('Max bytes per file (default 256KB)') }, ['paths']),
    handler: async (args) => {
      const out = [];
      const limit = Math.min(Number(args.max_bytes_each) || 262144, 5 * 1024 * 1024);
      for (const p of args.paths || []) {
        try {
          const abs = sec.resolve(p, { mustExist: true });
          const st = await fsp.stat(abs);
          const fh = await fsp.open(abs, 'r');
          const buf = Buffer.alloc(Math.min(st.size, limit));
          await fh.read(buf, 0, buf.length, 0);
          await fh.close();
          out.push({ path: abs, size: st.size, binary: isBinary(buf), content: isBinary(buf) ? buf.toString('base64') : decodeText(buf), truncated: st.size > buf.length });
        } catch (e) {
          out.push({ path: p, error: String(e.message || e), error_code: e.code || 'READ_FAILED' });
        }
      }
      return ok({ files: out, count: out.length });
    },
  });

  tools.push({
    name: 'write_file',
    group: 'filesystem',
    description: 'Write text or base64 content to a file, creating parent directories. Backs up existing files.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({
      path: P.string('File path'), content: P.string('Text content (ignored when base64 is set)'),
      base64: P.string('Base64-encoded binary content'), encoding: P.string('Text encoding: utf8 (default) or utf16le'),
      create_dirs: P.boolean('Create parent directories (default true)'), backup: P.boolean('Backup existing file (default true)'),
    }, ['path']),
    handler: async (args) => {
      const abs = sec.resolve(args.path, { write: true });
      const st = await statSafe(abs);
      if (st && st.isDirectory()) throw err('IS_DIRECTORY', `Path is a directory: ${abs}`);
      let backup = null;
      if (st && args.backup !== false) backup = backupIfEnabled(ctx, abs, args);
      if (args.create_dirs !== false) await ensureDir(path.dirname(abs));
      let buf;
      if (args.base64 != null) buf = Buffer.from(String(args.base64), 'base64');
      else if ((args.encoding || 'utf8').toLowerCase() === 'utf16le') buf = Buffer.from(String(args.content ?? ''), 'utf16le');
      else buf = Buffer.from(String(args.content ?? ''), 'utf8');
      await writeWithRetry(abs, buf);
      return ok({ path: abs, bytes: buf.length, created: !st, backup_id: backup?.id ?? null });
    },
  });

  tools.push({
    name: 'create_file',
    group: 'filesystem',
    description: 'Create a new file. Fails if it already exists unless overwrite=true.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ path: P.string('File path'), content: P.string('Text content'), overwrite: P.boolean('Overwrite if exists (default false)') }, ['path']),
    handler: async (args) => {
      const abs = sec.resolve(args.path, { write: true });
      if (fs.existsSync(abs) && args.overwrite !== true) throw err('FILE_EXISTS', `File already exists: ${abs}`);
      await ensureDir(path.dirname(abs));
      await writeWithRetry(abs, String(args.content ?? ''));
      return ok({ path: abs, created: true });
    },
  });

  tools.push({
    name: 'edit_file',
    group: 'filesystem',
    description: 'Replace old_string with new_string in a text file (exact match). Backs up before editing.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({
      path: P.string('File path'), old_string: P.string('Exact text to find'), new_string: P.string('Replacement text'),
      replace_all: P.boolean('Replace all occurrences (default false)'),
    }, ['path', 'old_string', 'new_string']),
    handler: async (args) => {
      const abs = sec.resolve(args.path, { write: true, mustExist: true });
      const buf = await fsp.readFile(abs);
      const text = decodeText(buf);
      const oldStr = String(args.old_string);
      if (!oldStr.length) throw err('INVALID_PARAMS', 'old_string must not be empty');
      const count = text.split(oldStr).length - 1;
      if (count === 0) throw err('OLD_STRING_NOT_FOUND', 'old_string was not found in the file');
      if (count > 1 && !args.replace_all) throw err('AMBIGUOUS_MATCH', `old_string occurs ${count} times; pass replace_all=true or a longer unique string`);
      const backup = backupIfEnabled(ctx, abs, args);
      const updated = args.replace_all ? text.split(oldStr).join(String(args.new_string)) : text.replace(oldStr, String(args.new_string));
      await writeWithRetry(abs, updated);
      return ok({ path: abs, replacements: args.replace_all ? count : 1, backup_id: backup?.id ?? null, bytes: Buffer.byteLength(updated) });
    },
  });

  tools.push({
    name: 'apply_patch',
    group: 'filesystem',
    description: 'Apply a unified diff patch. Tries git apply first, then a built-in applier. Backs up touched files.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ patch: P.string('Unified diff text'), cwd: P.string('Base directory for relative paths (default first root)'), base64: P.boolean('Patch is base64-encoded') }, ['patch']),
    handler: async (args) => {
      const root = args.cwd ? sec.resolveDir(args.cwd) : sec.roots[0];
      const patchText = args.base64 ? Buffer.from(String(args.patch), 'base64').toString('utf8') : String(args.patch);
      if (!patchText.trim()) throw err('INVALID_PARAMS', 'patch is empty');
      const tmpDir = path.join(STATE_DIR, 'tmp');
      await ensureDir(tmpDir);
      const patchFile = path.join(tmpDir, `${uid('patch')}.diff`);
      await fsp.writeFile(patchFile, patchText, 'utf8');
      // validate every target path upfront
      for (const line of patchText.split(/\r?\n/)) {
        const m = /^\+\+\+ (?:b\/)?(.+)$/.exec(line);
        if (m && m[1].trim() !== '/dev/null') sec.resolve(path.resolve(root, m[1].trim()), { write: true });
      }
      const touched = new Set();
      for (const line of patchText.split(/\r?\n/)) {
        const m = /^\+\+\+ (?:b\/)?(.+)$/.exec(line);
        if (m && m[1].trim() !== '/dev/null') touched.add(path.resolve(root, m[1].trim()));
      }
      for (const f of touched) backupIfEnabled(ctx, f, args);
      let applied = null;
      try {
        const r = await runProcess('git', ['apply', '--whitespace=nowarn', '--unsafe-paths', patchFile], { cwd: root, timeoutMs: 60000 });
        if (r.code === 0) applied = { method: 'git apply', files: [...touched] };
      } catch { /* fall through */ }
      if (!applied) {
        const results = await applyUnifiedDiff(root, patchText, sec);
        applied = { method: 'built-in', files: results.map((r) => r.path), details: results };
      }
      return ok(applied);
    },
  });

  tools.push({
    name: 'create_directory',
    group: 'filesystem',
    description: 'Create a directory and any missing parents.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ path: P.string('Directory path') }, ['path']),
    handler: async (args) => {
      const abs = sec.resolve(args.path, { write: true });
      await ensureDir(abs);
      return ok({ path: abs, created: true });
    },
  });

  tools.push({
    name: 'copy_file',
    group: 'filesystem',
    description: 'Copy a file or directory.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ source: P.string('Source path'), destination: P.string('Destination path'), overwrite: P.boolean('Overwrite destination (default false)'), recursive: P.boolean('Copy directories recursively (default true)') }, ['source', 'destination']),
    handler: async (args) => {
      const src = sec.resolve(args.source, { mustExist: true });
      const dst = sec.resolve(args.destination, { write: true });
      const st = await fsp.stat(src);
      if (fs.existsSync(dst)) {
        if (args.overwrite !== true) throw err('DEST_EXISTS', `Destination exists: ${dst}`);
        backupIfEnabled(ctx, dst, args);
        if (fs.statSync(dst).isDirectory()) await fsp.rm(dst, { recursive: true, force: true });
        else await fsp.rm(dst, { force: true });
      }
      if (st.isDirectory()) {
        if (args.recursive === false) throw err('IS_DIRECTORY', 'Use recursive=true to copy a directory');
        await fsp.cp(src, dst, { recursive: true, force: true });
      } else {
        await ensureDir(path.dirname(dst));
        await fsp.copyFile(src, dst);
      }
      return ok({ source: src, destination: dst, type: st.isDirectory() ? 'directory' : 'file' });
    },
  });

  const moveTool = (name, desc) => ({
    name, group: 'filesystem', description: desc,
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ source: P.string('Source path'), destination: P.string('Destination path'), overwrite: P.boolean('Overwrite destination (default false)') }, ['source', 'destination']),
    handler: async (args) => {
      const src = sec.resolve(args.source, { mustExist: true });
      const dst = sec.resolve(args.destination, { write: true });
      if (fs.existsSync(dst)) {
        if (args.overwrite !== true) throw err('DEST_EXISTS', `Destination exists: ${dst}`);
        backupIfEnabled(ctx, dst, args);
        if (fs.statSync(dst).isDirectory()) await fsp.rm(dst, { recursive: true, force: true });
        else await fsp.rm(dst, { force: true });
      }
      await ensureDir(path.dirname(dst));
      try { await fsp.rename(src, dst); } catch {
        await fsp.cp(src, dst, { recursive: true, force: true });
        await fsp.rm(src, { recursive: true, force: true });
      }
      return ok({ source: src, destination: dst });
    },
  });
  tools.push(moveTool('move_file', 'Move a file or directory to a new location.'));
  tools.push(moveTool('rename_file', 'Rename a file or directory (move within the same folder).'));

  tools.push({
    name: 'delete_file',
    group: 'filesystem',
    description: 'Delete a file or directory (backed up first unless skip_backup=true).',
    annotations: { readOnlyHint: false, destructiveHint: true },
    inputSchema: S({ path: P.string('Path to delete'), recursive: P.boolean('Allow deleting directories recursively'), skip_backup: P.boolean('Do not create a backup (default false)') }, ['path']),
    handler: async (args) => {
      const abs = sec.resolve(args.path, { write: true, mustExist: true });
      const st = await fsp.lstat(abs);
      let backup = null;
      if (!args.skip_backup) backup = backupIfEnabled(ctx, abs, {});
      if (st.isDirectory()) {
        if (args.recursive !== true) throw err('IS_DIRECTORY', 'Pass recursive=true to delete a directory');
        await fsp.rm(abs, { recursive: true, force: true });
      } else {
        await fsp.rm(abs, { force: true });
      }
      return ok({ path: abs, deleted: true, type: st.isDirectory() ? 'directory' : 'file', backup_id: backup?.id ?? null });
    },
  });

  tools.push({
    name: 'search_files',
    group: 'filesystem',
    description: 'Find files by glob pattern under a root directory.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ path: P.string('Root directory'), pattern: P.string('Glob pattern (e.g. *.log)'), recursive: P.boolean('Recurse (default true)'), limit: P.integer('Max results (default 200)') }, ['path', 'pattern']),
    handler: async (args) => {
      const abs = sec.resolveDir(args.path);
      const re = globToRegExp(args.pattern);
      const limit = Math.min(Number(args.limit) || 200, 5000);
      const items = await walk(abs, { recursive: args.recursive !== false, maxEntries: limit * 20 });
      const found = items.filter((f) => f.type !== 'directory' && (re.test(f.name) || re.test(f.path.replace(/\\/g, '/'))));
      return ok({ root: abs, pattern: args.pattern, count: Math.min(found.length, limit), results: found.slice(0, limit), truncated: found.length > limit });
    },
  });

  tools.push({
    name: 'search_content',
    group: 'filesystem',
    description: 'Search file contents by regular expression.',
    annotations: { readOnlyHint: true },
    inputSchema: S({
      path: P.string('Root directory'), query: P.string('Regular expression'),
      include: P.string('Only files matching this glob (e.g. *.js)'), case_sensitive: P.boolean('Case sensitive (default false)'),
      max_results: P.integer('Max matches (default 100)'), context_lines: P.integer('Context lines around each match (default 0)'),
      max_file_bytes: P.integer('Skip files larger than this (default 2MB)'),
    }, ['path', 'query']),
    handler: async (args) => {
      const abs = sec.resolveDir(args.path);
      let re;
      try { re = new RegExp(String(args.query), args.case_sensitive ? 'g' : 'gi'); } catch (e) { throw err('INVALID_REGEX', String(e.message || e)); }
      const includeRe = args.include ? globToRegExp(args.include) : null;
      const maxResults = Math.min(Number(args.max_results) || 100, 2000);
      const contextLines = Math.max(0, Math.min(Number(args.context_lines) || 0, 10));
      const maxFile = Math.min(Number(args.max_file_bytes) || 2 * 1024 * 1024, 20 * 1024 * 1024);
      const items = await walk(abs, { maxEntries: 200000, maxDepth: 20 });
      const matches = [];
      let scanned = 0;
      for (const f of items) {
        if (matches.length >= maxResults) break;
        if (f.type !== 'file' || !f.size || f.size > maxFile) continue;
        if (includeRe && !(includeRe.test(f.name) || includeRe.test(f.path.replace(/\\/g, '/')))) continue;
        let buf;
        try { buf = await fsp.readFile(f.path); } catch { continue; }
        if (isBinary(buf)) continue;
        scanned++;
        const content = decodeText(buf);
        const lines = content.split(/\r?\n/);
        for (let li = 0; li < lines.length && matches.length < maxResults; li++) {
          re.lastIndex = 0;
          if (re.test(lines[li])) {
            const m = { path: f.path, line: li + 1, text: truncateUtf8(lines[li], 500).text };
            if (contextLines > 0) {
              m.context_before = lines.slice(Math.max(0, li - contextLines), li);
              m.context_after = lines.slice(li + 1, li + 1 + contextLines);
            }
            matches.push(m);
          }
        }
      }
      return ok({ root: abs, query: args.query, files_scanned: scanned, count: matches.length, matches, truncated: matches.length >= maxResults });
    },
  });

  tools.push({
    name: 'file_info',
    group: 'filesystem',
    description: 'File metadata: size, timestamps, attributes, hash.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ path: P.string('File path'), hash: P.boolean('Include sha256 hash (default true)') }, ['path']),
    handler: async (args) => {
      const abs = sec.resolve(args.path, { mustExist: true });
      const st = await fsp.stat(abs);
      const info = {
        path: abs, name: path.basename(abs), type: st.isDirectory() ? 'directory' : 'file',
        size: st.size, created: st.birthtime.toISOString(), modified: st.mtime.toISOString(), accessed: st.atime.toISOString(),
        readonly: !(st.mode & 0o200),
      };
      if (args.hash !== false && st.isFile()) info.sha256 = await hashFile(abs);
      return ok(info);
    },
  });

  tools.push({
    name: 'file_hash',
    group: 'filesystem',
    description: 'Compute a file hash (sha256, sha1, md5).',
    annotations: { readOnlyHint: true },
    inputSchema: S({ path: P.string('File path'), algorithm: P.string('sha256 (default), sha1 or md5') }, ['path']),
    handler: async (args) => {
      const abs = sec.resolve(args.path, { mustExist: true });
      const algo = ['sha256', 'sha1', 'md5'].includes(String(args.algorithm || 'sha256').toLowerCase()) ? String(args.algorithm || 'sha256').toLowerCase() : 'sha256';
      const hash = await hashFile(abs, algo);
      return ok({ path: abs, algorithm: algo, hash });
    },
  });

  tools.push({
    name: 'compare_files',
    group: 'filesystem',
    description: 'Compare two files: hashes plus textual diff when possible.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ path_a: P.string('First file'), path_b: P.string('Second file'), max_diff_bytes: P.integer('Max diff output bytes (default 100KB)') }, ['path_a', 'path_b']),
    handler: async (args) => {
      const a = sec.resolve(args.path_a, { mustExist: true });
      const b = sec.resolve(args.path_b, { mustExist: true });
      const [ha, hb] = await Promise.all([hashFile(a), hashFile(b)]);
      const result = { path_a: a, path_b: b, sha256_a: ha, sha256_b: hb, same: ha === hb };
      if (!result.same) {
        const r = await runProcess('git', ['diff', '--no-index', '--unified=3', '--', a, b], { timeoutMs: 30000 });
        result.diff = truncateUtf8(r.stdout + r.stderr, Math.min(Number(args.max_diff_bytes) || 100000, 1000000)).text;
      }
      return ok(result);
    },
  });

  tools.push({
    name: 'create_backup',
    group: 'recovery',
    description: 'Create a backup of a file or directory.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ path: P.string('Path to back up'), label: P.string('Optional label') }, ['path']),
    handler: async (args) => ok(await ctx.backups.create(args.path, { label: args.label || null })),
  });

  tools.push({
    name: 'restore_backup',
    group: 'recovery',
    description: 'Restore a backup by id (optionally to another path).',
    annotations: { readOnlyHint: false, destructiveHint: true },
    inputSchema: S({ backup_id: P.string('Backup id'), to: P.string('Optional restore target path') }, ['backup_id']),
    handler: async (args) => ok(await ctx.backups.restore(args.backup_id, { to: args.to || null })),
  });

  tools.push({
    name: 'list_backups',
    group: 'recovery',
    description: 'List available backups.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ limit: P.integer('Max entries (default 100)') }),
    handler: async (args) => {
      const all = ctx.backups.list();
      const limit = Math.min(Number(args.limit) || 100, 1000);
      return ok({ count: all.length, backups: all.slice(0, limit) });
    },
  });

  tools.push({
    name: 'watch_directory',
    group: 'filesystem',
    description: 'Detect changes since the previous call (snapshot diff). Optionally watch for duration_ms.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ path: P.string('Directory'), recursive: P.boolean('Recurse (default true)'), duration_ms: P.integer('Watch duration in ms (0 = single diff, max 60000)') }, ['path']),
    handler: async (args) => {
      const abs = sec.resolveDir(args.path);
      const recursive = args.recursive !== false;
      const stateDir = path.join(STATE_DIR, 'watch');
      await ensureDir(stateDir);
      const id = crypto.createHash('sha1').update(abs + (recursive ? ':r' : ':n')).digest('hex').slice(0, 16);
      const snapFile = path.join(stateDir, `${id}.json`);
      const takeSnapshot = async () => {
        const items = await walk(abs, { recursive, maxEntries: 20000, maxDepth: 20, includeDirs: true });
        const map = {};
        for (const it of items) map[path.relative(abs, it.path)] = { size: it.size, mtime: it.mtime, type: it.type };
        return map;
      };
      const prev = (await readJson(snapFile, null))?.entries || null;
      let cur = await takeSnapshot();
      const diff = (a, b) => {
        const added = [], modified = [], removed = [];
        if (!a) return { added: Object.keys(b), modified, removed };
        for (const k of Object.keys(b)) {
          if (!(k in a)) added.push(k);
          else if (a[k].size !== b[k].size || a[k].mtime !== b[k].mtime) modified.push(k);
        }
        for (const k of Object.keys(a)) if (!(k in b)) removed.push(k);
        return { added, modified, removed };
      };
      let d = diff(prev, cur);
      const duration = Math.min(Math.max(Number(args.duration_ms) || 0, 0), 60000);
      if (duration > 0) {
        const deadline = Date.now() + duration;
        const all = { added: new Set(d.added), modified: new Set(d.modified), removed: new Set(d.removed) };
        while (Date.now() < deadline) {
          await new Promise((r) => setTimeout(r, 500));
          const next = await takeSnapshot();
          const nd = diff(cur, next);
          nd.added.forEach((x) => all.added.add(x));
          nd.modified.forEach((x) => all.modified.add(x));
          nd.removed.forEach((x) => all.removed.add(x));
          cur = next;
        }
        d = { added: [...all.added], modified: [...all.modified], removed: [...all.removed] };
      }
      await writeJsonAtomic(snapFile, { path: abs, updated_at: nowIso(), entries: cur });
      return ok({ path: abs, snapshot_id: id, baseline: prev === null, changes: d, counts: { added: d.added.length, modified: d.modified.length, removed: d.removed.length } });
    },
  });

  tools.push({
    name: 'get_directory_tree',
    group: 'filesystem',
    description: 'Return a hierarchical directory tree.',
    annotations: { readOnlyHint: true },
    inputSchema: S({ path: P.string('Root directory'), max_depth: P.integer('Max depth (default 3)'), max_entries: P.integer('Max nodes (default 500)'), include_hidden: P.boolean('Include dotfiles (default true)') }, ['path']),
    handler: async (args) => {
      const abs = sec.resolveDir(args.path);
      const maxDepth = Math.min(Math.max(Number(args.max_depth) || 3, 1), 12);
      const maxEntries = Math.min(Number(args.max_entries) || 500, 5000);
      let count = 0;
      const build = async (dir, depth) => {
        const node = { name: path.basename(dir), path: dir, type: 'directory', children: [] };
        if (depth >= maxDepth || count >= maxEntries) return node;
        let entries = [];
        try { entries = await fsp.readdir(dir, { withFileTypes: true }); } catch { return node; }
        entries.sort((a, b) => (a.isDirectory() === b.isDirectory() ? a.name.localeCompare(b.name) : a.isDirectory() ? -1 : 1));
        for (const e of entries) {
          if (count >= maxEntries) break;
          if (args.include_hidden === false && e.name.startsWith('.')) continue;
          if (SKIP_DIRS.has(e.name.toLowerCase())) continue;
          count++;
          const child = path.join(dir, e.name);
          if (e.isDirectory()) node.children.push(await build(child, depth + 1));
          else node.children.push({ name: e.name, path: child, type: 'file' });
        }
        return node;
      };
      const tree = await build(abs, 0);
      return ok({ path: abs, nodes: count, tree, truncated: count >= maxEntries });
    },
  });

  tools.push({
    name: 'archive_files',
    group: 'filesystem',
    description: 'Create a zip or tar archive from files/directories.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ sources: P.array('Paths to include'), destination: P.string('Archive path (.zip or .tar.gz)'), format: P.string('zip (default) or tar.gz') }, ['sources', 'destination']),
    handler: async (args) => {
      const dest = sec.resolve(args.destination, { write: true });
      const sources = (args.sources || []).map((s) => sec.resolve(s, { mustExist: true }));
      if (!sources.length) throw err('INVALID_PARAMS', 'sources must not be empty');
      await ensureDir(path.dirname(dest));
      if (fs.existsSync(dest)) backupIfEnabled(ctx, dest, args);
      const format = (args.format || (dest.toLowerCase().endsWith('.zip') ? 'zip' : 'tar.gz')).toLowerCase();
      if (format === 'zip') {
        const r = await pwshPayload(
          '$paths=@($p.sources); Compress-Archive -Path $paths -DestinationPath $p.destination -Force; @{ ok=$true; destination=$p.destination } | ConvertTo-Json -Depth 4 -Compress',
          { sources, destination: dest }, { timeoutMs: 300000 },
        );
        if (!r.ok) throw err('ARCHIVE_FAILED', r.error || 'Compress-Archive failed');
      } else {
        const base = path.dirname(sources[0]);
        const names = sources.map((s) => path.relative(base, s));
        const r = await runProcess('tar', ['-czf', dest, '-C', base, ...names], { timeoutMs: 300000 });
        if (r.code !== 0) throw err('ARCHIVE_FAILED', (r.stderr || r.stdout || 'tar failed').trim());
      }
      const st = await fsp.stat(dest);
      return ok({ destination: dest, format, bytes: st.size, sources });
    },
  });

  tools.push({
    name: 'extract_archive',
    group: 'filesystem',
    description: 'Extract a zip or tar archive into a directory.',
    annotations: { readOnlyHint: false, destructiveHint: false },
    inputSchema: S({ archive: P.string('Archive path'), destination: P.string('Destination directory') }, ['archive', 'destination']),
    handler: async (args) => {
      const arc = sec.resolve(args.archive, { mustExist: true });
      const dest = sec.resolve(args.destination, { write: true });
      await ensureDir(dest);
      const lower = arc.toLowerCase();
      if (lower.endsWith('.zip')) {
        const r = await pwshPayload('Expand-Archive -Path $p.archive -DestinationPath $p.destination -Force; @{ ok=$true; destination=$p.destination } | ConvertTo-Json -Depth 4 -Compress', { archive: arc, destination: dest }, { timeoutMs: 300000 });
        if (!r.ok) throw err('EXTRACT_FAILED', r.error || 'Expand-Archive failed');
      } else {
        const r = await runProcess('tar', ['-xf', arc, '-C', dest], { timeoutMs: 300000 });
        if (r.code !== 0) throw err('EXTRACT_FAILED', (r.stderr || r.stdout || 'tar failed').trim());
      }
      return ok({ archive: arc, destination: dest });
    },
  });

  registry.addAll(tools);
}