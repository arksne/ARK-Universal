// Strict text-only unified diff contract; never run git apply in the live project.
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {err,runProcess,hashFile,uid} from './util.js';
function invalid(msg){throw err('PATCH_INVALID',msg)}
function header(line,prefix){
 if(!line.startsWith(prefix))invalid('Expected unified diff header');
 const n=line.slice(prefix.length);
 if(n==='/dev/null')return null;
 if(!n.startsWith(prefix==='--- '?'a/':'b/'))invalid('Explicit a/ and b/ paths required');
 const rel=n.slice(2);
 if(!rel||rel.length>512||!rel.split('/').every(s=>/^[A-Za-z0-9_. -]+$/.test(s)&&s!=='.'&&s!=='..'&&!/[. ]$/.test(s)&&!/^\.git$/i.test(s)))invalid('Unsupported or ambiguous patch path');
 return rel;
}
export function parsePatch(text){
 if(Buffer.byteLength(text)>1024*1024||text.includes('\0'))invalid('Patch budget or binary input');
 const lines=text.replace(/\r\n/g,'\n').split('\n');if(lines.at(-1)==='')lines.pop();
 let i=0;const files=[],names=new Set();
 while(i<lines.length){
  let gitHeader=null;
  if(lines[i].startsWith('diff --git ')){gitHeader=lines[i++];if(/^index [a-f0-9]+\.\.[a-f0-9]+(?: 100644)?$/.test(lines[i]||''))i++;}
  const old=header(lines[i++]||'','--- '),next=header(lines[i++]||'','+++ ');
  if(!old&&!next||old&&next&&old!==next)invalid('Renames and copies are unsupported');
  const rel=old||next;
  if(gitHeader&&gitHeader!=='diff --git a/'+rel+' b/'+rel)invalid('Inconsistent git header');
  if(names.has(rel.toLowerCase())||files.length>=40)invalid('Duplicate file or patch file limit');names.add(rel.toLowerCase());
  const normalized=['--- '+(old?'a/'+old:'/dev/null'),'+++ '+(next?'b/'+next:'/dev/null')];
  let hunks=0;
  while(i<lines.length&&lines[i].startsWith('@@ ')){
   const m=/^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?: .*)?$/.exec(lines[i]);
   if(!m)invalid('Bad hunk header');
   let a=Number(m[2]??1),b=Number(m[4]??1);
   if(!Number.isSafeInteger(a)||!Number.isSafeInteger(b)||a+b>200000)invalid('Hunk budget');
   normalized.push(lines[i++]);hunks++;
   while(a||b){
    const l=lines[i++];if(l===undefined)invalid('Truncated hunk');
    if(l.startsWith(' ')){a--;b--;}else if(l.startsWith('-'))a--;else if(l.startsWith('+'))b--;else invalid('Invalid hunk line');
    if(a<0||b<0)invalid('Hunk length mismatch');
    normalized.push(l);
    if(lines[i]==='\\ No newline at end of file')normalized.push(lines[i++]);
   }
  }
  if(!hunks)invalid('Patch must contain text hunks');
  files.push({rel,old:!!old,next:!!next,text:normalized.join('\n')+'\n'});
 }
 if(!files.length)invalid('Empty patch');return files;
}
export async function applyCheckedPatch(root,text,security,backup){
 const files=parsePatch(text),temp=await fsp.mkdtemp(path.join(os.tmpdir(),'ark-patch-'));
 try{
  const staged=path.join(temp,'tree');await fsp.mkdir(staged);
  for(const f of files){
   f.target=security.resolve(path.join(root,...f.rel.split('/')),{write:true,mustExist:f.old});
   f.stage=path.join(staged,...f.rel.split('/'));
   if(f.old){
    const st=await fsp.stat(f.target);
    if(!st.isFile()||st.size>16*1024**2)invalid('Source must be bounded regular file');
    f.sha=await hashFile(f.target);await fsp.mkdir(path.dirname(f.stage),{recursive:true});
    await fsp.copyFile(f.target,f.stage);
    if(await hashFile(f.stage)!==f.sha)invalid('Source changed');
   }else if(fs.existsSync(f.target))invalid('New file already exists');
  }
  const patch=path.join(temp,'patch.diff');await fsp.writeFile(patch,files.map(f=>f.text).join(''),'utf8');
  const args=['-c','core.autocrlf=false','-c','core.eol=lf','apply','--no-index','--whitespace=nowarn',patch];
  const check=await runProcess('git',[...args.slice(0,-1),'--check',patch],{cwd:staged,timeoutMs:30000});
  if(check.code!==0)throw err('PATCH_CONFLICT',String(check.stderr||'Patch check failed').slice(-2000));
  const applied=await runProcess('git',args,{cwd:staged,timeoutMs:30000});
  if(applied.code!==0)throw err('PATCH_CONFLICT',String(applied.stderr||'Patch staging failed').slice(-2000));
  for(const f of files){
   if(f.next!==fs.existsSync(f.stage))invalid('Unexpected staged result');
   if(f.next&&(!(await fsp.stat(f.stage)).isFile()||(await fsp.stat(f.stage)).size>16*1024**2))invalid('Staged result budget');
   if(f.old){if(await hashFile(f.target)!==f.sha)invalid('Source changed');await backup(f.target);}
  }
  // All conflicts, source files and backups checked before the first mutation.
  // Publication is per-file; not an atomic multi-file transaction.
  for(const f of files){
   security.resolve(f.target,{write:true,mustExist:f.old});
   if(f.old&&await hashFile(f.target)!==f.sha||!f.old&&fs.existsSync(f.target))invalid('Source changed before publication');
  }
  for(const f of files){
   if(!f.next){await fsp.unlink(f.target);continue;}
   await fsp.mkdir(path.dirname(f.target),{recursive:true});
   const dest=path.join(path.dirname(f.target),'.ark-patch-'+uid('stage'));
   security.resolve(dest,{write:true});
   try{
    await fsp.copyFile(f.stage,dest,fs.constants.COPYFILE_EXCL);
    if(f.old)await fsp.rename(dest,f.target);
    else await fsp.link(dest,f.target);
   }finally{if(fs.existsSync(dest))await fsp.unlink(dest);}
  }
  return {method:'checked staged git apply',files:files.map(f=>f.target),transactional:false};
 }finally{await fsp.rm(temp,{recursive:true,force:true});}
}
