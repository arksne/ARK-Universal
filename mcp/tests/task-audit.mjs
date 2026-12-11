import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {TaskManager} from '../src/core/tasks.js';
import {writeHeartbeatSync} from '../src/core/heartbeat.mjs';
const root=fs.mkdtempSync(path.join(os.tmpdir(),'ark-task-audit-'));
let pass=0,fail=0;
async function test(name,fn){try{await fn();console.log('PASS',name);pass++}catch(e){console.log('FAIL',name,e.message);fail++}}
// Test-only context: keep the original error object and avoid extra work between task calls.
async function withPhaseContext(run){
 let phase='start';
 try{return await run(label=>{phase=label})}
 catch(cause){throw new Error(`[${phase}] ${cause.message}`,{cause})}
}
// On a fixture failure only, inspect names, never contents. Do not log paths or I/O errors.
const receiptNames=['launch.json','containment.json','heartbeat.json','runner-exit.json','exit.json'];
function receiptSummary(getDir,stat=fs.lstatSync){
 let dir;
 try{dir=getDir()}catch{} // Diagnostics must not replace the original failure.
 const entries=receiptNames.map(name=>{
  let state='unavailable';
  if(dir){
   try{if(stat(path.join(dir,name)).isFile())state='present'}
   catch(e){if(e?.code==='ENOENT')state='missing'}
  }
  return name+'='+state;
 });
 return entries.join(', ');
}
function withReceiptSnapshot(cause,getDir,stat){
 return new Error(cause.message+' [receipts: '+receiptSummary(getDir,stat)+']',{cause});
}
// Only failed short/nonzero status checks register. Observe once at the existing cleanup boundary.
function makeLateReceipts({now=()=>performance.now(),stat=fs.lstatSync,emit=line=>console.log(line)}={}){
 const pending=[];
 return {
  annotate(cause,getDir,label){
   if(label)try{pending.push({label,getDir,at:now()})}catch{} // Preserve the assertion if tracking fails.
   return withReceiptSnapshot(cause,getDir,stat);
  },
  flush(){
   for(const {label,getDir,at} of pending.splice(0)){
    try{
     const elapsed=Math.floor(now()-at);
     emit(`LATE ${label} +${elapsed}ms [receipts: ${receiptSummary(getDir,stat)}]`);
    }catch{} // A diagnostic must not interfere with another observation or normal cleanup.
   }
  }
 };
}
const lateReceipts=makeLateReceipts();
function assertFixtureStatus(actual,expected,getDir,label,late=lateReceipts){
 try{assert.equal(actual,expected)}
 catch(cause){throw late.annotate(cause,getDir,label)}
}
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
 await test('late receipt tracking does no diagnostic work on success',()=>{
  let calls=0;
  const unexpected=()=>{calls++;throw Error('unexpected diagnostic')};
  const late=makeLateReceipts({now:unexpected,stat:unexpected,emit:unexpected});
  assertFixtureStatus('completed','completed',unexpected,'short',late);
  late.flush();assert.equal(calls,0);
 });
 await test('late receipts distinguish arrival from absence without repeating a sample',()=>{
  const lines=[],seen=[];let clock=10,arrived=false;
  const late=makeLateReceipts({now:()=>clock,emit:line=>lines.push(line),stat:file=>{
   const name=path.basename(file),label=path.basename(path.dirname(file));seen.push([label,name]);
   if(name==='launch.json'||(arrived&&label==='short'))return {isFile:()=>true};
   throw Object.assign(Error('synthetic detail'),{code:'ENOENT'});
  }});
  for(const [label,expected] of [['short','completed'],['nonzero','failed']]){
   assert.throws(()=>assertFixtureStatus('starting',expected,()=>label,label,late),
    e=>e.cause?.code==='ERR_ASSERTION' && e.cause.actual==='starting' && e.cause.expected===expected
     && e.message.endsWith('[receipts: launch.json=present, containment.json=missing, heartbeat.json=missing, runner-exit.json=missing, exit.json=missing]'));
   clock+=10;
  }
  const expectedReads=['short','nonzero'].flatMap(label=>receiptNames.map(name=>[label,name]));
  assert.deepEqual(seen,expectedReads);assert.deepEqual(lines,[]);
  seen.length=0;arrived=true;late.flush();late.flush();
  assert.deepEqual(seen,expectedReads);
  assert.deepEqual(lines,[
   'LATE short +20ms [receipts: launch.json=present, containment.json=present, heartbeat.json=present, runner-exit.json=present, exit.json=present]',
   'LATE nonzero +10ms [receipts: launch.json=present, containment.json=missing, heartbeat.json=missing, runner-exit.json=missing, exit.json=missing]'
  ]);
 });
 const manager=new TaskManager({taskDir:path.join(root,'real'),maxOutputBytes:1024});
 const delay=ms=>new Promise(r=>setTimeout(r,ms));
 async function ready(m,id){
  for(let i=0;i<80;i++){const r=m.refresh(id);if(r.status==='running')return r;if(['failed','orphaned','completed','canceled'].includes(r.status))throw Error('unexpected '+r.status);await delay(100)}
  throw Error('runner not ready')
 }
 // Observation only: Windows CI saw receipt files by ~29s; TaskManager still decides validity and status.
 const fixtureObservationMs=process.platform==='win32'?35000:10000;
 await test('actual short command and bound completion receipt',async()=>{
  const x=await manager.start({command:process.execPath,args:['-e','process.stdout.write("fixture-ok")']});
  const m=await manager.wait(x.id,fixtureObservationMs);
  assertFixtureStatus(m.status,'completed',()=>manager._taskDir(x.id),'short');assert.equal(m.receipt_verified,true);
  assert.equal(manager.readOutput(x.id).text,'fixture-ok');
 });
 await test('actual nonzero exit',async()=>{
  const x=await manager.start({command:process.execPath,args:['-e','process.exit(7)']});
  const m=await manager.wait(x.id,fixtureObservationMs);
  assertFixtureStatus(m.status,'failed',()=>manager._taskDir(x.id),'nonzero');assert.equal(m.exit_code,7);assert.equal(m.receipt_verified,true);
 });
 await test('heartbeat retries only the staged Windows rename',()=>{
  const d=fs.mkdtempSync(path.join(root,'heartbeat-'));
  const target=path.join(d,'heartbeat.json'), before='{"at":"old"}', next={at:'new',status:'running'};
  fs.writeFileSync(target,before);
  const staged=[], waits=[];
  writeHeartbeatSync(d,next,{platform:'win32',wait:ms=>waits.push(ms),renameSync:(temp,dest)=>{
   assert.equal(dest,target);assert.equal(fs.readFileSync(dest,'utf8'),before);
   assert.equal(fs.readFileSync(temp,'utf8'),JSON.stringify(next,null,2));staged.push(temp);
   if(staged.length<=2)throw Object.assign(Error('fixture contention'),{code:staged.length===1?'EPERM':'EBUSY'});
   fs.renameSync(temp,dest);
  }});
  assert.deepEqual(waits,[10,20]);assert.equal(staged.length,3);assert.equal(new Set(staged).size,1);
  assert.deepEqual(JSON.parse(fs.readFileSync(target,'utf8')),next);assert.deepEqual(fs.readdirSync(d),['heartbeat.json']);
 });
 await test('failed heartbeat retains last snapshot and surfaces the rename error',()=>{
  for(const [platform,code,attempts] of [['win32','EPERM',3],['win32','EIO',1],['linux','EBUSY',1]]){
   const d=fs.mkdtempSync(path.join(root,'heartbeat-')), target=path.join(d,'heartbeat.json');
   const before='{"at":"old"}', cause=Object.assign(Error('injected rename error'),{code});
   fs.writeFileSync(target,before);let calls=0,waits=0;
   assert.throws(()=>writeHeartbeatSync(d,{at:'new'},{platform,
    wait:()=>{waits++},renameSync:()=>{calls++;throw cause}}),e=>e===cause);
   assert.equal(calls,attempts);assert.equal(waits,attempts-1);
   assert.equal(fs.readFileSync(target,'utf8'),before);assert.deepEqual(fs.readdirSync(d),['heartbeat.json']);
  }
 });
 await test('fixture status diagnostics are lazy and preserve failures',()=>{
  let called=false;
  assertFixtureStatus('completed','completed',()=>{called=true;throw Error('not needed')});
  assert.equal(called,false);
  assert.throws(()=>assertFixtureStatus('starting','completed',()=>{throw Error('private diagnostic failure')}),
   e=>e.cause?.code==='ERR_ASSERTION' && e.cause.actual==='starting' && e.cause.expected==='completed'
    && e.message.includes('exit.json=unavailable') && !e.message.includes('private diagnostic failure'));
 });
 await test('fixture receipt summary contains only fixed names and availability',()=>{
  const original=Error('synthetic startup failure'),seen=[];
  const error=withReceiptSnapshot(original,()=>root,file=>{
   const name=path.basename(file);seen.push(name);
   if(name==='launch.json')return {isFile:()=>true};
   throw Object.assign(Error('private I/O detail'),{code:name==='heartbeat.json'?'EACCES':'ENOENT'});
  });
  assert.deepEqual(seen,['launch.json','containment.json','heartbeat.json','runner-exit.json','exit.json']);
  assert.equal(error.cause,original);
  assert.equal(error.message,'synthetic startup failure [receipts: launch.json=present, containment.json=missing, heartbeat.json=unavailable, runner-exit.json=missing, exit.json=missing]');
 });
 await test('phase diagnostic preserves the underlying error',async()=>{
  const cause=new Error('synthetic failure');
  await assert.rejects(withPhaseContext(async at=>{at('resume');throw cause}),
   e=>e.message==='[resume] synthetic failure' && e.cause===cause);
 });
 await test('recovered runner, pause/resume, cancel and terminal receipt',()=>withPhaseContext(async at=>{
  const x=await manager.start({command:process.execPath,args:['-e','const t=setInterval(()=>process.stdout.write("tick\\n"),100);setTimeout(()=>{clearInterval(t);process.exit(0)},30000)']});
  try{
   at('wait for runner');
   try{await ready(manager,x.id)}catch(cause){throw withReceiptSnapshot(cause,()=>manager._taskDir(x.id))}
   at('recover running task');
   const recovered=new TaskManager({taskDir:path.join(root,'real'),maxOutputBytes:1024});
   assert.equal(recovered.refresh(x.id).status,'running');
   at('waiter cleanup');
   await recovered.wait(x.id,650);
   assert.equal(recovered.get(x.id).waiters.size,0);
   at('refuse cleanup while running');
   assert.throws(()=>recovered.cleanup(x.id,{force:true}),e=>e.code==='TASK_RUNNING');
   at('pause');
   const pause=await recovered.pause(x.id);assert.equal(pause.status,'paused');
   at('paused output');
   await delay(200);const before=recovered.refresh(x.id).stdout_bytes;
   await delay(350);assert.equal(recovered.refresh(x.id).stdout_bytes,before);
   at('resume');
   assert.equal((await recovered.resume(x.id)).status,'running');
   at('resumed output');
   await delay(350);assert(recovered.refresh(x.id).stdout_bytes>before);
   at('cancel');
   const cancel=await recovered.cancel(x.id);assert.equal(cancel.confirmed,true);assert.equal(cancel.status,'canceled');
   at('recover terminal receipt');
   const again=new TaskManager({taskDir:path.join(root,'real')});
   assert.equal(again.refresh(x.id).status,'canceled');assert.equal(again.refresh(x.id).receipt_verified,true);
  }finally{
   // Test-owned fixture only. It also self-terminates after 30 seconds.
   try{
    const m=manager.refresh(x.id);if(['running','paused'].includes(m.status))try{await manager.cancel(x.id)}catch{}
   }catch(cause){at('fixture cleanup');throw cause}
  }
 }));
 // Never cancel or signal the fake PID. All real control tests use owned fixtures.
}finally{
 try{lateReceipts.flush()}catch{} // Keep suite cleanup unconditional.
 fs.rmSync(root,{recursive:true,force:true});
}
console.log('TOTAL',pass,'/',pass+fail);process.exitCode=fail?1:0;