import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {TaskManager} from '../src/core/tasks.js';
const root=fs.mkdtempSync(path.join(os.tmpdir(),'ark-task-audit-'));
let pass=0,fail=0;
async function test(name,fn){try{await fn();console.log('PASS',name);pass++}catch(e){console.log('FAIL',name,e.message);fail++}}
function fixture(status='running'){
 const d=fs.mkdtempSync(path.join(root,'fixture-'));
 const m=Object.create(TaskManager.prototype);m._taskDir=()=>d;m.tasks=new Map();m.maxOutputBytes=32;
 const meta={id:'fixture',status,runner_pid:process.pid,pid:process.pid,started_at:new Date(Date.now()-60000).toISOString()};
 m.tasks.set('fixture',{meta,waiters:new Set(),canceled:false});
 return {m,d,meta};
}
try{
 await test('A08 unverified recovered PID cannot be running',()=>{const {m}=fixture();assert.equal(m.refresh('fixture').status,'orphaned')});
 await test('A19 unbound exit not completion',()=>{const {m,d}=fixture();fs.writeFileSync(path.join(d,'exit.json'),'{"exit_code":0}');assert.notEqual(m.refresh('fixture').status,'completed')});
 await test('A20 unverified paused state becomes orphaned',()=>{const {m}=fixture('paused');assert.equal(m.refresh('fixture').status,'orphaned')});
 await test('A18 bounded wait callbacks',async()=>{const {m}=fixture();await m.wait('fixture',650);assert.equal(m.get('fixture').waiters.size,0)});
 await test('A21 output limit capped',()=>{const {m,d}=fixture();fs.writeFileSync(path.join(d,'stdout.log'),'x'.repeat(1000));const r=m.readOutput('fixture','stdout',0,1000);assert.equal(r.text.length,32);assert.equal(r.truncated,true)});
 await test('wrong run identity cannot complete or signal',async()=>{
  const {m,d,meta}=fixture();meta.run_id='expected';
  fs.writeFileSync(path.join(d,'exit.json'),JSON.stringify({task_id:meta.id,run_id:'other',runner_pid:process.pid,exit_code:0,canceled:false,ended_at:new Date().toISOString()}));
  assert.equal(m.refresh('fixture').status,'orphaned');
  await assert.rejects(m.cancel('fixture'),e=>e.code==='TASK_CONTROL_UNAVAILABLE');
  assert.throws(()=>m.cleanup('fixture',{force:true}),e=>e.code==='TASK_RUNNING');
 });
 await test('stale paused heartbeat is not trusted',()=>{
  const {m,d,meta}=fixture('paused');meta.run_id='expected';
  fs.writeFileSync(path.join(d,'heartbeat.json'),JSON.stringify({task_id:meta.id,run_id:meta.run_id,runner_pid:meta.runner_pid,status:'paused',at:new Date(Date.now()-60000).toISOString()}));
  assert.equal(m.refresh('fixture').status,'orphaned');
 });
 await test('unverified terminal metadata is not confirmed',()=>{
  const {m,meta}=fixture('completed');meta.run_id='expected';meta.receipt_verified=true;
  assert.equal(m.refresh('fixture').status,'orphaned');assert.equal(meta.receipt_verified,false);
 });
 const manager=new TaskManager({taskDir:path.join(root,'real'),maxOutputBytes:1024});
 const delay=ms=>new Promise(r=>setTimeout(r,ms));
 async function ready(m,id){
  for(let i=0;i<80;i++){const r=m.refresh(id);if(r.status==='running')return r;if(['failed','orphaned','completed','canceled'].includes(r.status))throw Error('unexpected '+r.status);await delay(100)}
  throw Error('runner not ready')
 }
 await test('actual short command and bound completion receipt',async()=>{
  const x=await manager.start({command:process.execPath,args:['-e','process.stdout.write("fixture-ok")']});
  const m=await manager.wait(x.id,10000);
  assert.equal(m.status,'completed');assert.equal(m.receipt_verified,true);
  assert.equal(manager.readOutput(x.id).text,'fixture-ok');
 });
 await test('actual nonzero exit',async()=>{
  const x=await manager.start({command:process.execPath,args:['-e','process.exit(7)']});
  const m=await manager.wait(x.id,10000);
  assert.equal(m.status,'failed');assert.equal(m.exit_code,7);assert.equal(m.receipt_verified,true);
 });
 await test('recovered runner, pause/resume, cancel and terminal receipt',async()=>{
  const x=await manager.start({command:process.execPath,args:['-e','const t=setInterval(()=>process.stdout.write("tick\\n"),100);setTimeout(()=>{clearInterval(t);process.exit(0)},30000)']});
  try{
   await ready(manager,x.id);
   const recovered=new TaskManager({taskDir:path.join(root,'real'),maxOutputBytes:1024});
   assert.equal(recovered.refresh(x.id).status,'running');
   await recovered.wait(x.id,650);
   assert.equal(recovered.get(x.id).waiters.size,0);
   assert.throws(()=>recovered.cleanup(x.id,{force:true}),e=>e.code==='TASK_RUNNING');
   const pause=await recovered.pause(x.id);assert.equal(pause.status,'paused');
   await delay(200);const before=recovered.refresh(x.id).stdout_bytes;
   await delay(350);assert.equal(recovered.refresh(x.id).stdout_bytes,before);
   assert.equal((await recovered.resume(x.id)).status,'running');
   await delay(350);assert(recovered.refresh(x.id).stdout_bytes>before);
   const cancel=await recovered.cancel(x.id);assert.equal(cancel.confirmed,true);assert.equal(cancel.status,'canceled');
   const again=new TaskManager({taskDir:path.join(root,'real')});
   assert.equal(again.refresh(x.id).status,'canceled');assert.equal(again.refresh(x.id).receipt_verified,true);
  }finally{
   // Test-owned fixture only. It also self-terminates after 30 seconds.
   const m=manager.refresh(x.id);if(['running','paused'].includes(m.status))try{await manager.cancel(x.id)}catch{}
  }
 });
 // Never cancel or signal the fake PID. All real control tests use owned fixtures.
}finally{fs.rmSync(root,{recursive:true,force:true})}
console.log('TOTAL',pass,'/',pass+fail);process.exitCode=fail?1:0;