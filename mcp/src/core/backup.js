// Bounded, integrity-checked local backup store. State directory must be trusted.
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import path from 'node:path';
import {STATE_DIR,ensureDirSync,nowIso,uid,hashFile,readJsonSync,writeJsonAtomic,err} from './util.js';
const BACKUP_DIR=path.join(STATE_DIR,'backups');
const ID=/^b_[a-z0-9]+_[a-f0-9]+$/;
const MAX_ENTRIES=20000,MAX_BYTES=2*1024**3;
async function inventory(root){
 const rows=[];let bytes=0;
 const stack=[['',root]];
 while(stack.length){
  if(rows.length>=MAX_ENTRIES)throw err('BACKUP_LIMIT','Backup entry budget');
  const [rel,p]=stack.pop(),st=await fsp.lstat(p);
  if(st.isSymbolicLink()||(!st.isDirectory()&&!st.isFile())||(st.isFile()&&st.nlink!==1))throw err('BACKUP_INVALID','Unsupported linked or special backup entry');
  if(st.isDirectory()){
   rows.push({path:rel,type:'directory'});
   for(const n of (await fsp.readdir(p)).sort().reverse())stack.push([rel?rel+'/'+n:n,path.join(p,n)]);
  }else{
   bytes+=st.size;if(bytes>MAX_BYTES)throw err('BACKUP_LIMIT','Backup byte budget');
   rows.push({path:rel,type:'file',size:st.size,sha256:await hashFile(p)});
  }
 }
 return {bytes,rows};
}
function same(a,b){return JSON.stringify(a)===JSON.stringify(b)}
async function copy(src,dst,type){
 if(type==='directory')await fsp.cp(src,dst,{recursive:true,force:false,errorOnExist:true});
 else await fsp.copyFile(src,dst,fs.constants.COPYFILE_EXCL);
}
export class Backups {
 constructor(security,{backupDir=BACKUP_DIR}={}){
  this.security=security;this.backupDir=path.resolve(backupDir);ensureDirSync(this.backupDir);
 }
 async create(sourcePath,{label=null}={}){
  const abs=this.security.assertTree(sourcePath),id=uid('b'),dest=path.join(this.backupDir,id);
  const original=await inventory(abs),type=original.rows[0].type;
  try{
   await copy(abs,dest,type);
   const payload=await inventory(dest),after=await inventory(abs);
   if(!same(original,payload)||!same(original,after))throw err('BACKUP_INTEGRITY','Source changed or backup differs');
   const manifest={format:2,id,source:abs,dest,type,size:type==='file'?original.bytes:null,sha256:type==='file'?original.rows[0].sha256:null,entries:original.rows.length,inventory:original,created_at:nowIso(),label:label==null?null:String(label).slice(0,120)};
   await writeJsonAtomic(path.join(this.backupDir,id+'.json'),manifest);
   return manifest;
  }catch(e){await fsp.rm(dest,{recursive:true,force:true});throw e;}
 }
 list(){
  return fs.readdirSync(this.backupDir).filter(f=>f.endsWith('.json')&&ID.test(f.slice(0,-5))).map(f=>readJsonSync(path.join(this.backupDir,f),null)).filter(m=>m?.format===2).sort((a,b)=>b.created_at.localeCompare(a.created_at));
 }
 async restore(backupId,{to=null}={}){
  const id=String(backupId);
  if(!ID.test(id))throw err('BACKUP_INVALID','Invalid backup ID or unverified legacy backup');
  const manifest=readJsonSync(path.join(this.backupDir,id+'.json'),null),dest=path.join(this.backupDir,id);
  if(!manifest||manifest.format!==2||manifest.id!==id||manifest.dest!==dest||!['file','directory'].includes(manifest.type))throw err('BACKUP_INVALID','Backup manifest missing or invalid');
  const actual=await inventory(dest);
  if(!same(actual,manifest.inventory)||actual.rows[0].type!==manifest.type)throw err('BACKUP_INTEGRITY','Backup payload does not match recorded inventory');
  const target=this.security.resolve(to||manifest.source,{write:true});
  const exists=fs.existsSync(target);
  if(exists)this.security.assertTree(target,{write:true});
  // Stage and verify the restored bytes before touching the target.
  await fsp.mkdir(path.dirname(target),{recursive:true});
  const stage=path.join(path.dirname(target),'.ark-restore-'+uid('stage'));
  const old=path.join(path.dirname(target),'.ark-restore-'+uid('old'));
  this.security.resolve(stage,{write:true});this.security.resolve(old,{write:true});
  let displaced=false,published=false,prior=null;
  try{
   await copy(dest,stage,manifest.type);
   if(!same(await inventory(stage),actual))throw err('BACKUP_INTEGRITY','Staged restore differs');
   if(exists){
    prior=await this.create(target,{label:'before restore'});
    await fsp.rename(target,old);displaced=true;
   }
   if(fs.existsSync(target))throw err('DEST_EXISTS','Restore target changed');
   await fsp.rename(stage,target);published=true;
   if(displaced)await fsp.rm(old,{recursive:true,force:true});
   return {restored:target,from:dest,created_at:manifest.created_at,previous_backup_id:prior?.id??null,integrity_verified:true};
  }catch(e){
   if(displaced&&!published&&!fs.existsSync(target))await fsp.rename(old,target);
   throw e;
  }finally{if(fs.existsSync(stage))await fsp.rm(stage,{recursive:true,force:true});}
 }
}
