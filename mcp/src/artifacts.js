// Universal PC MCP - artifact store (screenshots, logs, reports, downloads)
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import path from 'node:path';
import {
  STATE_DIR, ensureDir, ensureDirSync, uid, nowIso, readJsonSync, writeJsonAtomic, err, hashFile,
} from './core/util.js';

export class ArtifactManager {
  constructor() {
    this.dir = path.join(STATE_DIR, 'artifacts');
    ensureDirSync(this.dir);
  }

  async _write(record, buf) {
    const file = path.join(this.dir, `${record.id}.${record.ext}`);
    await fsp.writeFile(file, buf);
    record.path = file;
    record.bytes = buf.length;
    record.created_at = nowIso();
    await writeJsonAtomic(path.join(this.dir, `${record.id}.json`), record);
    return record;
  }

  async saveBase64(b64, { ext = 'png', prefix = 'artifact', kind = 'image', meta = null } = {}) {
    const id = uid(prefix);
    const record = { id, ext, kind, mime: mimeFor(ext), meta };
    return this._write(record, Buffer.from(String(b64), 'base64'));
  }

  async saveBuffer(buf, { ext = 'bin', prefix = 'artifact', kind = 'file', meta = null } = {}) {
    const id = uid(prefix);
    return this._write({ id, ext, kind, mime: mimeFor(ext), meta }, buf);
  }

  async saveFile(sourcePath, { prefix = 'file', kind = 'file', copy = true } = {}) {
    const st = await fsp.stat(sourcePath);
    const ext = path.extname(sourcePath).replace('.', '') || 'bin';
    const id = uid(prefix);
    const file = path.join(this.dir, `${id}.${ext}`);
    if (copy) await fsp.copyFile(sourcePath, file);
    const record = {
      id, ext, kind, mime: mimeFor(ext), path: file, bytes: st.size,
      sha256: await hashFile(sourcePath), source: sourcePath, created_at: nowIso(),
    };
    await writeJsonAtomic(path.join(this.dir, `${id}.json`), record);
    return record;
  }

  list(limit = 100) {
    const out = [];
    for (const f of fs.readdirSync(this.dir)) {
      if (!f.endsWith('.json')) continue;
      const rec = readJsonSync(path.join(this.dir, f), null);
      if (rec) out.push(rec);
    }
    return out.sort((a, b) => (a.created_at < b.created_at ? 1 : -1)).slice(0, Math.max(1, Number(limit) || 100));
  }

  get(id) {
    const rec = readJsonSync(path.join(this.dir, `${path.basename(String(id))}.json`), null);
    if (!rec) throw err('ARTIFACT_NOT_FOUND', `Artifact not found: ${id}`);
    return rec;
  }

  async read(id, { base64 = false } = {}) {
    const rec = this.get(id);
    const buf = await fsp.readFile(rec.path);
    return { artifact: rec, base64: base64 ? buf.toString('base64') : null, text: base64 ? null : buf.toString('utf8') };
  }

  async validate(idOrPath) {
    let file;
    let rec = null;
    try {
      rec = this.get(idOrPath);
      file = rec.path;
    } catch {
      file = idOrPath;
    }
    const st = await fsp.stat(file);
    const buf = Buffer.alloc(Math.min(st.size, 65536));
    const fh = await fsp.open(file, 'r');
    await fh.read(buf, 0, buf.length, 0);
    await fh.close();
    const checks = { exists: true, non_empty: st.size > 0, size: st.size, sha256: await hashFile(file) };
    const lower = file.toLowerCase();
    if (lower.endsWith('.json')) {
      try { JSON.parse(await fsp.readFile(file, 'utf8')); checks.json_valid = true; } catch { checks.json_valid = false; }
    }
    if (lower.endsWith('.png')) checks.png_valid = buf.length >= 8 && buf[0] === 0x89 && buf[1] === 0x50 && buf[2] === 0x4e && buf[3] === 0x47;
    if (lower.endsWith('.zip')) checks.zip_valid = buf.length >= 4 && buf[0] === 0x50 && buf[1] === 0x4b;
    checks.ok = checks.exists && checks.non_empty && checks.json_valid !== false && checks.png_valid !== false && checks.zip_valid !== false;
    return { path: file, artifact: rec, checks };
  }
}

function mimeFor(ext) {
  const map = { png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', gif: 'image/gif', webp: 'image/webp', json: 'application/json', txt: 'text/plain', log: 'text/plain', html: 'text/html', pdf: 'application/pdf', zip: 'application/zip' };
  return map[String(ext).toLowerCase()] || 'application/octet-stream';
}