// Universal PC MCP - backup and recovery
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import path from 'node:path';
import {
  STATE_DIR, ensureDir, ensureDirSync, nowIso, uid, hashFile, readJsonSync,
  writeJsonAtomic, err,
} from './util.js';

const BACKUP_DIR = path.join(STATE_DIR, 'backups');

export class Backups {
  constructor(security) {
    this.security = security;
    ensureDirSync(BACKUP_DIR);
  }

  destFor(sourcePath, label) {
    const safe = (label || path.basename(sourcePath) || 'item').replace(/[^\w.\-А-Яа-яЁё ]/g, '_').slice(0, 60);
    return path.join(BACKUP_DIR, `${Date.now()}_${uid('b')}_${safe}`);
  }

  /** Back up a file or directory and return a manifest record. */
  async create(sourcePath, { label = null } = {}) {
    const abs = this.security.resolve(sourcePath, { mustExist: true });
    const st = fs.statSync(abs);
    const dest = this.destFor(abs, label);
    let entries = 0;
    if (st.isDirectory()) {
      await fsp.cp(abs, dest, { recursive: true, force: true, errorOnExist: false });
      entries = await countEntries(dest);
    } else {
      await ensureDir(path.dirname(dest));
      await fsp.copyFile(abs, dest);
      entries = 1;
    }
    const manifest = {
      id: path.basename(dest),
      source: abs,
      dest,
      type: st.isDirectory() ? 'directory' : 'file',
      size: st.isDirectory() ? null : st.size,
      sha256: st.isDirectory() ? null : await hashFile(abs),
      entries,
      created_at: nowIso(),
      label,
    };
    await writeJsonAtomic(path.join(BACKUP_DIR, `${manifest.id}.json`), manifest);
    return manifest;
  }

  list() {
    const out = [];
    for (const f of fs.readdirSync(BACKUP_DIR)) {
      if (!f.endsWith('.json')) continue;
      const m = readJsonSync(path.join(BACKUP_DIR, f), null);
      if (m) out.push(m);
    }
    return out.sort((a, b) => (a.created_at < b.created_at ? 1 : -1));
  }

  async restore(backupId, { to = null } = {}) {
    const id = path.basename(String(backupId));
    const manifest = readJsonSync(path.join(BACKUP_DIR, `${id}.json`), null);
    if (!manifest) throw err('NOT_FOUND', `Backup not found: ${backupId}`);
    if (!fs.existsSync(manifest.dest)) throw err('NOT_FOUND', `Backup payload missing on disk: ${manifest.dest}`);
    const target = to ? this.security.resolve(to, { write: true }) : manifest.source;
    this.security.assertWritable(target);
    if (fs.existsSync(target)) {
      if (fs.statSync(target).isDirectory()) await fsp.rm(target, { recursive: true, force: true });
      else await fsp.unlink(target);
    }
    if (manifest.type === 'directory') await fsp.cp(manifest.dest, target, { recursive: true, force: true });
    else {
      await ensureDir(path.dirname(target));
      await fsp.copyFile(manifest.dest, target);
    }
    return { restored: target, from: manifest.dest, created_at: manifest.created_at };
  }
}

async function countEntries(dir) {
  let n = 0;
  const stack = [dir];
  while (stack.length) {
    const cur = stack.pop();
    let items;
    try { items = await fsp.readdir(cur, { withFileTypes: true }); } catch { continue; }
    for (const it of items) {
      n++;
      if (it.isDirectory()) stack.push(path.join(cur, it.name));
    }
  }
  return n;
}