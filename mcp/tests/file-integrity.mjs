import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {execFileSync} from 'node:child_process';
import {Security} from '../src/core/security.js';
import {Backups} from '../src/core/backup.js';
import {Registry} from '../src/registry.js';
import {register} from '../src/tools/fs.js';
const root=fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(),'ark-file-integrity-'))),work=path.join(root,'workspace');
fs.mkdirSync(work);
const sec=Object.create(Security.prototype);sec.config={};sec.roots=[work];sec.rootPaths=[work];
const backups=new Backups(sec,{backupDir:path.join(root,'backups')});
const ctx={security:sec,backups,config:{autoBackup:true}},reg=new Registry(ctx);register(reg,ctx);
const call=async(name,args)=>(await reg.call(name,args)).envelope;
let pass=0,fail=0;
async function test(name,fn){try{await fn();pass++;console.log('PASS',name)}catch(e){fail++;console.log('FAIL',name,e.stack||e.message)}}
const w=n=>path.join(work,n);
const patch=(file,before,after)=>'--- a/'+file+'\n+++ b/'+file+'\n@@ -1 +1 @@\n-'+before+'\n+'+after+'\n';
try{
 await test('real file backup restore preserves prior contents',async()=>{
  const f=w('file.txt');fs.writeFileSync(f,'original');const b=await backups.create(f);
  fs.writeFileSync(f,'current');const r=await backups.restore(b.id);assert.equal(fs.readFileSync(f,'utf8'),'original');assert(r.previous_backup_id);
  assert.equal(fs.readFileSync(path.join(backups.backupDir,r.previous_backup_id),'utf8'),'current');
 });
 await test('corrupt file backup refused before target mutation',async()=>{
  const f=w('corrupt.txt');fs.writeFileSync(f,'original');const b=await backups.create(f);fs.writeFileSync(f,'current');fs.writeFileSync(b.dest,'corrupt');
  await assert.rejects(backups.restore(b.id),e=>e.code==='BACKUP_INTEGRITY');assert.equal(fs.readFileSync(f,'utf8'),'current');
 });
 await test('directory backup restores actual bytes and empty directories',async()=>{
  const f=w('dir');fs.mkdirSync(f);fs.mkdirSync(path.join(f,'empty'));fs.writeFileSync(path.join(f,'a'),'original');const b=await backups.create(f);
  fs.writeFileSync(path.join(f,'a'),'changed');fs.writeFileSync(path.join(f,'new'),'new');
  const r=await backups.restore(b.id);assert(r.integrity_verified);assert.equal(fs.readFileSync(path.join(f,'a'),'utf8'),'original');assert(!fs.existsSync(path.join(f,'new')));assert(fs.statSync(path.join(f,'empty')).isDirectory());
 });
 await test('corrupt directory backup cannot restore',async()=>{
  const f=w('dir');const b=await backups.create(f);fs.writeFileSync(path.join(b.dest,'a'),'changed payload');
  await assert.rejects(backups.restore(b.id),e=>e.code==='BACKUP_INTEGRITY');assert.equal(fs.readFileSync(path.join(f,'a'),'utf8'),'original');
 });
 await test('manifest cannot redirect payload outside its identity',async()=>{
  const f=w('file.txt'),b=await backups.create(f);const m=path.join(backups.backupDir,b.id+'.json');
  const j=JSON.parse(fs.readFileSync(m,'utf8'));j.dest=f;fs.writeFileSync(m,JSON.stringify(j));
  await assert.rejects(backups.restore(b.id),e=>e.code==='BACKUP_INVALID');
 });
 await test('real patch modifies file and backs up original',async()=>{
  const f=w('patch.txt');fs.writeFileSync(f,'old\n');const r=await call('apply_patch',{cwd:work,patch:patch('patch.txt','old','new')});assert(r.success,r.error_message);
  assert.equal(fs.readFileSync(f,'utf8'),'new\n');assert(backups.list().some(b=>b.source===f));
 });
 await test('invalid second hunk leaves first file unchanged',async()=>{
  fs.writeFileSync(w('one.txt'),'one\n');fs.writeFileSync(w('two.txt'),'two\n');
  const r=await call('apply_patch',{cwd:work,patch:patch('one.txt','one','changed')+patch('two.txt','wrong','changed')});
  assert.equal(r.success,false);assert.equal(fs.readFileSync(w('one.txt'),'utf8'),'one\n');assert.equal(fs.readFileSync(w('two.txt'),'utf8'),'two\n');
 });
 await test('protected deletion rejected before mutation',async()=>{
  fs.writeFileSync(w('protected.txt'),'keep\n');sec.config.protectedWritePaths=[w('protected.txt')];
  try{const r=await call('apply_patch',{cwd:work,patch:'--- a/protected.txt\n+++ /dev/null\n@@ -1 +0,0 @@\n-keep\n'});assert.equal(r.success,false);assert.equal(fs.readFileSync(w('protected.txt'),'utf8'),'keep\n')}finally{sec.config.protectedWritePaths=[]}
 });
 await test('patch creation and deletion actual files',async()=>{
  let r=await call('apply_patch',{cwd:work,patch:'--- /dev/null\n+++ b/created.txt\n@@ -0,0 +1 @@\n+new\n'});assert(r.success,r.error_message);assert.equal(fs.readFileSync(w('created.txt'),'utf8'),'new\n');
  r=await call('apply_patch',{cwd:work,patch:'--- a/created.txt\n+++ /dev/null\n@@ -1 +0,0 @@\n-new\n'});assert(r.success,r.error_message);assert(!fs.existsSync(w('created.txt')));
 });
 const python=process.env.ARK_PYTHON||path.resolve(import.meta.dirname,'../../.venv/Scripts/python.exe');
 execFileSync(python,['-I','-B','-c',[
  'import zipfile,tarfile,io,sys,stat',
  'from pathlib import Path',
  'r=Path(sys.argv[1])',
  'with zipfile.ZipFile(r/"good.zip","w") as z: z.writestr("nested/a.txt",b"archive data")',
  'with zipfile.ZipFile(r/"bad.zip","w") as z: z.writestr("../escape.txt",b"fixture")',
  'with zipfile.ZipFile(r/"link.zip","w") as z:\n e=zipfile.ZipInfo("linked");e.create_system=3;e.external_attr=(stat.S_IFLNK|0o777)<<16;z.writestr(e,"target")',
  'with zipfile.ZipFile(r/"duplicate.zip","w") as z: z.writestr("A.txt","a");z.writestr("a.txt","b")',
  'with tarfile.open(r/"good.tar.gz","w:gz") as t:\n b=b"tar data";e=tarfile.TarInfo("nested/b.txt");e.size=len(b);t.addfile(e,io.BytesIO(b))',
  'with tarfile.open(r/"link.tar","w") as t:\n e=tarfile.TarInfo("linked");e.type=tarfile.SYMTYPE;e.linkname="target";t.addfile(e)'
 ].join('\n'),work]);
 await test('ZIP extraction actual bytes',async()=>{const r=await call('extract_archive',{archive:w('good.zip'),destination:w('zip-out')});assert(r.success,r.error_message);assert.equal(fs.readFileSync(w('zip-out/nested/a.txt'),'utf8'),'archive data')});
 await test('TAR extraction actual bytes',async()=>{const r=await call('extract_archive',{archive:w('good.tar.gz'),destination:w('tar-out')});assert(r.success,r.error_message);assert.equal(fs.readFileSync(w('tar-out/nested/b.txt'),'utf8'),'tar data')});
 await test('archive extraction cannot overwrite existing files',async()=>{const r=await call('extract_archive',{archive:w('good.zip'),destination:w('zip-out')});assert.equal(r.success,false);assert.equal(fs.readFileSync(w('zip-out/nested/a.txt'),'utf8'),'archive data')});
 for(const name of ['bad.zip','link.zip','duplicate.zip','link.tar'])await test('reject archive '+name,async()=>{const dest=w('rejected-'+name);const r=await call('extract_archive',{archive:w(name),destination:dest});assert.equal(r.success,false);assert(!fs.existsSync(dest));assert(!fs.existsSync(w('escape.txt')))});
 await test('staging cleanup',()=>assert(!fs.readdirSync(work).some(n=>n.startsWith('.ark-extract-')||n.startsWith('.ark-restore-')||n.startsWith('.ark-patch-'))));
}finally{fs.rmSync(root,{recursive:true,force:true})}
console.log('TOTAL',pass,'/',pass+fail);process.exitCode=fail?1:0;
