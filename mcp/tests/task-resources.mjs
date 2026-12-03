import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {TaskManager} from '../src/core/tasks.js';
const root=fs.mkdtempSync(path.join(os.tmpdir(),'ark-resource-'));
let passed=0,failed=0;
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function test(name,fn){try{await fn();passed++;console.log('PASS',name)}catch(e){failed++;console.log('FAIL',name,e.stack||e.message)}}
try{
 await test('actual stdout/stderr writes bounded on disk, truncation explicit',async()=>{
  const m=new TaskManager({taskDir:path.join(root,'logs'),maxLogBytes:1024});
  const t=await m.start({command:process.execPath,args:['-e','process.stdout.write("x".repeat(50000));process.stderr.write("y".repeat(50000));']});
  const r=await m.wait(t.id,12000);assert.equal(r.status,'completed');assert.equal(r.stdout_bytes,1024);assert.equal(r.stderr_bytes,1024);assert.equal(r.logs_truncated,true);assert.equal(r.logs_complete,false);
 });
 await test('actual wall-clock timeout kills job and descendant',async()=>{
  const d=path.join(root,'timeout');fs.mkdirSync(d);
  const started=path.join(d,'started'),finished=path.join(d,'finished');
  const script=path.join(d,'parent.cjs'),sub=path.join(d,'child.cjs');
  fs.writeFileSync(sub,'const fs=require("fs");fs.writeFileSync(process.argv[2],"started");setTimeout(()=>fs.writeFileSync(process.argv[3],"finished"),4000)');
  fs.writeFileSync(script,'const c=require("child_process").spawn(process.execPath,[process.argv[2],process.argv[3],process.argv[4]],{stdio:"ignore",detached:true,windowsHide:true});c.unref();setTimeout(()=>{},6000)');
  const m=new TaskManager({taskDir:path.join(d,'tasks'),maxRuntimeMs:2000});
  const t=await m.start({command:process.execPath,args:[script,sub,started,finished]});
  const r=await m.wait(t.id,12000);assert.equal(r.status,'failed');assert.equal(r.timed_out,true);assert.equal(r.tree_confirmed,true);assert(fs.existsSync(started),'descendant start required');await sleep(3500);assert(!fs.existsSync(finished));
 });
 await test('active task limit refuses before creating another task',async()=>{
  const m=new TaskManager({taskDir:path.join(root,'active'),maxActiveTasks:1});
  const t=await m.start({command:process.execPath,args:['-e','setTimeout(()=>{},10000)']});
  try{await assert.rejects(m.start({command:process.execPath,args:['-e','process.exit(0)']}),e=>e.code==='TASK_LIMIT');assert.equal(m.tasks.size,1);}
  finally{for(let i=0;i<80&&m.refresh(t.id).status==='starting';i++)await sleep(100);const r=await m.cancel(t.id);assert.equal(r.confirmed,true);}
 });
 await test('kernel limits queried and excess memory allocation denied',async()=>{
  const d=path.join(root,'memory');fs.mkdirSync(d);
  const started=path.join(d,'started'),allocated=path.join(d,'allocated');
  const limit=256*1024**2,m=new TaskManager({taskDir:path.join(d,'tasks'),maxJobMemoryBytes:limit,maxJobCpuRate:5000});
  const t=await m.start({command:process.execPath,args:['-e','const fs=require("fs");fs.writeFileSync(process.argv[1],"started");const b=Buffer.alloc(384*1024*1024,7);fs.writeFileSync(process.argv[2],String(b.length));',started,allocated]});
  const r=await m.wait(t.id,15000);assert.equal(r.status,'failed');assert(r.tree_confirmed);assert(fs.existsSync(started),'allocation attempt must start');assert(!fs.existsSync(allocated));
  const c=JSON.parse(fs.readFileSync(path.join(m.taskDir,t.id,'containment.json'),'utf8'));
  assert.equal(c.resource_limits_verified,true);assert.equal(c.max_job_memory_bytes,limit);assert.equal(c.max_job_cpu_rate,5000);
 });
 await test('kernel process cap blocks additional children',async()=>{
  const d=path.join(root,'procs');fs.mkdirSync(d);
  const parent=path.join(d,'parent.cjs'),child=path.join(d,'child.cjs'),report=path.join(d,'report.json');
  fs.writeFileSync(child,'setTimeout(()=>{},2000)');
  fs.writeFileSync(parent,'const {spawn}=require("child_process"),fs=require("fs");let started=0,failed=0;const children=[];for(let i=0;i<6;i++){try{const c=spawn(process.execPath,[process.argv[2]],{stdio:"ignore",windowsHide:true});c.on("spawn",()=>started++);c.on("error",()=>failed++);children.push(c)}catch(e){failed++}}setTimeout(()=>fs.writeFileSync(process.argv[3],JSON.stringify({started,failed})),900)');
  const m=new TaskManager({taskDir:path.join(d,'tasks'),maxJobProcesses:4});
  const t=await m.start({command:process.execPath,args:[parent,child,report]});
  const r=await m.wait(t.id,15000);assert.equal(r.status,'completed',JSON.stringify({status:r.status,error:r.error,stderr:m.readOutput(t.id,'stderr').text}));assert(r.tree_confirmed);
  const q=JSON.parse(fs.readFileSync(report,'utf8'));assert(q.started>=1&&q.started<=2,JSON.stringify(q));assert.equal(q.started+q.failed,6);
 });
 await test('invalid resource configuration rejected',()=>assert.throws(()=>new TaskManager({taskDir:path.join(root,'bad'),maxLogBytes:0}),e=>e.code==='INVALID_CONFIG'));
}finally{fs.rmSync(root,{recursive:true,force:true})}
console.log('TOTAL',passed,'/',passed+failed);process.exitCode=failed?1:0;
