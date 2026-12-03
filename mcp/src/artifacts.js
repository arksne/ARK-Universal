// Universal PC MCP - artifact store (screenshots, logs, reports, downloads)
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import {
  STATE_DIR, ensureDir, ensureDirSync, uid, nowIso, readJsonSync, writeJsonAtomic, err, hashFile,
} from './core/util.js';

export class ArtifactManager {
  constructor({dir=path.join(STATE_DIR,'artifacts')}={}) {
    this.dir=path.resolve(dir);
    ensureDirSync(this.dir);
  }

  _identity(id,ext){
    if(typeof id!=='string'||!/^[a-zA-Z0-9_-]{1,128}$/.test(id)||typeof ext!=='string'||!/^[a-zA-Z0-9]{1,12}$/.test(ext))throw err('INVALID_ARTIFACT','Invalid artifact identity or extension');
    return path.join(this.dir,id+'.payload.'+ext);
  }
  async _write(record, buf) {
    if(!Buffer.isBuffer(buf)||buf.length>32*1024*1024)throw err('ARTIFACT_LIMIT','Artifact exceeds 32 MiB');
    const file=this._identity(record.id,record.ext);
    await fsp.writeFile(file,buf,{flag:"wx"});
    record.sha256=await hashFile(file);
    record.path = file;
    record.bytes = buf.length;
    record.created_at = nowIso();
    await writeJsonAtomic(path.join(this.dir, `${record.id}.json`), record);
    return record;
  }

  async saveBase64(b64, { ext = 'png', prefix = 'artifact', kind = 'image', meta = null } = {}) {
    const id = uid(prefix);
    const record = { id, ext, kind, mime: mimeFor(ext), meta };
    if(typeof b64!=='string'||b64.length>45*1024*1024)throw err('ARTIFACT_LIMIT','Base64 exceeds budget');
    return this._write(record, Buffer.from(b64, 'base64'));
  }

  async saveBuffer(buf, { ext = 'bin', prefix = 'artifact', kind = 'file', meta = null } = {}) {
    const id = uid(prefix);
    return this._write({ id, ext, kind, mime: mimeFor(ext), meta }, buf);
  }

  async saveFile(sourcePath, { prefix = 'file', kind = 'file', copy = true } = {}) {
    const st = await fsp.stat(sourcePath);
    if(!st.isFile()||st.size>32*1024*1024)throw err('ARTIFACT_LIMIT','Bounded regular file required');
    if(!copy)throw err('INVALID_ARTIFACT','Artifact must copy its payload');
    const ext = path.extname(sourcePath).replace('.', '') || 'bin';
    const id = uid(prefix);
    const file=this._identity(id,ext);
    await fsp.copyFile(sourcePath,file,fs.constants.COPYFILE_EXCL);
    const copied=await fsp.stat(file);if(copied.size!==st.size||copied.size>32*1024*1024){await fsp.unlink(file);throw err('ARTIFACT_INTEGRITY','Source changed during copy');}
    const record = {
      id, ext, kind, mime: mimeFor(ext), path: file, bytes: st.size,
      sha256: await hashFile(file), source: sourcePath, created_at: nowIso(),
    };
    await writeJsonAtomic(path.join(this.dir, `${id}.json`), record);
    return record;
  }

  list(limit = 100) {
    const out = [];
    for (const f of fs.readdirSync(this.dir)) {
      if (!f.endsWith('.json')||f.includes('.payload.')) continue;
      const rec = readJsonSync(path.join(this.dir, f), null);
      if (rec) out.push(rec);
    }
    return out.sort((a, b) => (a.created_at < b.created_at ? 1 : -1)).slice(0, Math.max(1, Number(limit) || 100));
  }

  get(id) {
    this._identity(id,'json');
    const rec=readJsonSync(path.join(this.dir,id+'.json'),null);
    if(!rec||rec.id!==id)throw err('ARTIFACT_NOT_FOUND','Unknown artifact');
    const file=this._identity(id,rec.ext);
    if(rec.path!==file)throw err('INVALID_ARTIFACT','Artifact path mismatch');
    const st=fs.lstatSync(file);
    if(!st.isFile()||st.isSymbolicLink()||st.nlink!==1||st.size>32*1024*1024)throw err('INVALID_ARTIFACT','Invalid artifact payload');
    return rec;
  }
  async read(id,{base64=false}={}){
    const rec=this.get(id),buf=await fsp.readFile(rec.path);
    if(buf.length!==rec.bytes||crypto.createHash('sha256').update(buf).digest('hex')!==rec.sha256)throw err('ARTIFACT_INTEGRITY','Payload does not match receipt');
    return {artifact:rec,base64:base64?buf.toString('base64'):null,text:base64?null:buf.toString('utf8')};
  }
  async validate(idOrPath,{explicitPath=false}={}){
    const rec=explicitPath?null:this.get(idOrPath);
    const file=rec?rec.path:idOrPath;
    const st = await fsp.stat(file);
    if(!st.isFile()||st.size>32*1024*1024)throw err("ARTIFACT_LIMIT","Bounded regular file required");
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
    checks.receipt_valid=rec?rec.sha256===checks.sha256&&rec.bytes===st.size:null;
    checks.ok = checks.receipt_valid!==false && checks.exists && checks.non_empty && checks.json_valid !== false && checks.png_valid !== false && checks.zip_valid !== false;
    return { path: file, artifact: rec, checks };
  }
}

function mimeFor(ext) {
  const map = { png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', gif: 'image/gif', webp: 'image/webp', json: 'application/json', txt: 'text/plain', log: 'text/plain', html: 'text/html', pdf: 'application/pdf', zip: 'application/zip' };
  return map[String(ext).toLowerCase()] || 'application/octet-stream';
}