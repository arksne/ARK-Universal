import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import {spawn} from 'node:child_process';
import {TaskManager} from '../src/core/tasks.js';
import {PWSH,PKG_ROOT} from '../src/core/util.js';
const root=fs.mkdtempSync(path.join(os.tmpdir(),'ark-job-test-'));
const delay=ms=>new Promise(r=>setTimeout(r,ms));
let passed=0,failed=0;
async function test(name,fn){try{await fn();passed++;console.log('PASS',name)}catch(e){failed++;console.log('FAIL',name,e.stack||e.message)}}
async function until(fn,ms=12000){const end=Date.now()+ms;while(Date.now()<end){const x=fn();if(x)return x;await delay(50)}throw Error('fixture deadline')}
const supervisor=path.join(PKG_ROOT,'src','native','job-supervisor.ps1'),runner=path.join(PKG_ROOT,'src','core','runner.mjs');
function fixture(tag,finishParent=false){
 const dir=path.join(root,tag);fs.mkdirSync(dir);
 const start=path.join(dir,'started'),end=path.join(dir,'finished'),child=path.join(dir,'child.cjs'),parent=path.join(dir,'parent.cjs');
 fs.writeFileSync(child,'const fs=require("fs");fs.writeFileSync(process.argv[2],"started");setTimeout(()=>fs.writeFileSync(process.argv[3],"finished"),3500)');
 fs.writeFileSync(parent,'const fs=require("fs");const cp=require("child_process").spawn(process.execPath,[process.argv[2],process.argv[3],process.argv[4]],{stdio:"ignore",detached:true,windowsHide:true});cp.unref();const t=setInterval(()=>{if(fs.existsSync(process.argv[3])&&'+finishParent+'){clearInterval(t);process.exit(0)}},30);setTimeout(()=>process.exit(0),7500)');
 return {dir,start,end,args:[parent,child,start,end]};
}
function ownSupervisor(f,exe=process.execPath,commit=true){
 const taskDir=path.join(f.dir,'t_fixture_deadbeef');fs.mkdirSync(taskDir);
 fs.writeFileSync(path.join(taskDir,'cmd.json'),JSON.stringify({task_id:path.basename(taskDir),run_id:'fixture-run',command:process.execPath,args:f.args,encoding:'utf8'}));
 const proc=spawn(PWSH,['-NoLogo','-NoProfile','-NonInteractive','-File',supervisor,'-NodeExe',exe,'-Runner',runner,'-TaskDir',taskDir],{windowsHide:true,stdio:'ignore'});
 if(commit)fs.writeFileSync(path.join(taskDir,'launch.json'),JSON.stringify({task_id:path.basename(taskDir),run_id:'fixture-run',runner_pid:proc.pid}),{flag:'wx'});
 const exited=new Promise(resolve=>{proc.once('exit',(code,signal)=>resolve({code,signal}));proc.once('error',e=>resolve({error:e.message}));});
 return {proc,exited,taskDir};
}
try{
 await test('normal completion drains surviving descendant before final receipt',async()=>{
  const f=fixture('normal',true),m=new TaskManager({taskDir:path.join(f.dir,'tasks')});
  const t=await m.start({command:process.execPath,args:f.args});
  const result=await m.wait(t.id,15000);assert.equal(result.status,'completed');assert.equal(result.tree_confirmed,true);
  assert(fs.existsSync(f.start));await delay(3800);assert(!fs.existsSync(f.end));
 });
 await test('supervisor crash closes job handle and kills descendants',async()=>{
  const f=fixture('crash'),s=ownSupervisor(f);
  try{
   await until(()=>fs.existsSync(f.start));assert(fs.existsSync(path.join(s.taskDir,'containment.json')));
   assert(s.proc.kill());await s.exited;await delay(3800);
   assert(!fs.existsSync(f.end));assert(!fs.existsSync(path.join(s.taskDir,'exit.json')),'crashed owner cannot attest final state');
  }finally{if(s.proc.exitCode===null&&s.proc.signalCode===null)s.proc.kill();}
 });
 await test('failed launch never executes command and has no verified tree receipt',async()=>{
  const f=fixture('launch-failure'),s=ownSupervisor(f,path.join(f.dir,'missing.exe'));
  await s.exited;const r=JSON.parse(fs.readFileSync(path.join(s.taskDir,'exit.json'),'utf8'));
  assert.equal(r.launch_confirmed,false);assert.equal(r.tree_confirmed,false);assert.equal(r.exit_code,-1);assert(!fs.existsSync(f.start));
 });
 await test('missing committed launcher identity prevents execution',async()=>{
  const f=fixture('missing-launch'),s=ownSupervisor(f,process.execPath,false);
  await s.exited;const r=JSON.parse(fs.readFileSync(path.join(s.taskDir,'exit.json'),'utf8'));
  assert.equal(r.launch_confirmed,false);assert.equal(r.tree_confirmed,false);assert(!fs.existsSync(f.start));
 });
 await test('manager process actually exits, new manager recovers contained job',async()=>{
  const f=fixture('manager-restart'),tasks=path.join(f.dir,'tasks');
  const launcher=path.join(f.dir,'launch.mjs'),managerUrl=new URL('../src/core/tasks.js',import.meta.url).href;
  fs.writeFileSync(launcher,'import {TaskManager} from '+JSON.stringify(managerUrl)+';const m=new TaskManager({taskDir:'+JSON.stringify(tasks)+'});const t=await m.start({command:process.execPath,args:'+JSON.stringify(f.args)+'});console.log(t.id);');
  const proc=spawn(process.execPath,[launcher],{windowsHide:true,stdio:['ignore','pipe','pipe']});let id='',stderr='';
  proc.stdout.on('data',b=>id+=b);proc.stderr.on('data',b=>stderr+=b);
  const code=await new Promise((resolve,reject)=>{proc.once('error',reject);proc.once('close',resolve)});
  assert.equal(code,0,stderr);id=id.trim();assert.match(id,/^t_/);
  const metaPath=path.join(tasks,id,'meta.json');const meta=JSON.parse(fs.readFileSync(metaPath,'utf8'));meta.runner_pid=null;fs.writeFileSync(metaPath,JSON.stringify(meta));
  const m=new TaskManager({taskDir:tasks});await until(()=>fs.existsSync(f.start));const c=await m.cancel(id);
  assert.equal(c.confirmed,true);assert.equal(c.tree_confirmed,true);await delay(3800);assert(!fs.existsSync(f.end));
 });
}finally{fs.rmSync(root,{recursive:true,force:true})}
console.log('TOTAL',passed,'/',passed+failed);process.exitCode=failed?1:0;
