// Detached task runner. Spawned by the MCP server as a separate process so that
// long-running commands survive server restarts. Writes UTF-8 logs + exit.json.
import fs from 'node:fs';
import path from 'node:path';
import { writeHeartbeatSync } from './heartbeat.mjs';
import { spawn } from 'node:child_process';
import {psRun,writeJsonAtomicSync,truncateUtf8} from './util.js';

const taskDir = process.argv[2];
if (!taskDir) process.exit(2);

const cfg = JSON.parse(fs.readFileSync(path.join(taskDir, 'cmd.json'), 'utf8'));
if (typeof cfg.run_id!=='string' || cfg.task_id!==path.basename(taskDir)) process.exit(2);
const ownerPid=Number(process.env.ARK_JOB_OWNER_PID);
if(process.platform!=='win32'||!Number.isInteger(ownerPid)||ownerPid<=0)process.exit(2);
const identity={task_id:cfg.task_id,run_id:cfg.run_id,runner_pid:ownerPid,contained_runner_pid:process.pid};
const receipt=(file,extra)=>writeJsonAtomicSync(path.join(taskDir,file),{...identity,...extra});

const outPath = path.join(taskDir, 'stdout.log');
const errPath = path.join(taskDir, 'stderr.log');
const pidPath = path.join(taskDir, 'pid.txt');

const outStream = fs.createWriteStream(outPath, { flags: 'a' });
const errStream = fs.createWriteStream(errPath, { flags: 'a' });

function makeDecoder(enc) {
  if (!enc || enc === 'utf8') enc='utf-8';
  try {
    const td = new TextDecoder(enc);
    return { decode: (buf) => td.decode(buf, { stream: true }), end: () => td.decode() };
  } catch {
    return { decode: (buf) => buf.toString('utf8'), end: () => '' };
  }
}
const outDec = makeDecoder(cfg.encoding);
const errDec = makeDecoder(cfg.encoding);

function quoteArg(value) {
  const s = String(value);
  if (s === '') return '""';
  if (/[\s"&|<>^()%!]/.test(s)) return `"${s.replace(/"/g, '""')}"`;
  return s;
}

const cap=cfg.max_log_bytes??8*1024*1024;
if(!Number.isSafeInteger(cap)||cap<1024||cap>64*1024*1024)process.exit(2);
let child;
try {
  let spawnCmd = cfg.command;
  let spawnArgs = cfg.args || [];
  if (cfg.shell) {
    // npm/npx/pnpm/yarn are .cmd shims on Windows: run them through cmd.exe with proper quoting.
    spawnCmd = 'cmd.exe';
    spawnArgs = ['/d', '/s', '/c', [cfg.command, ...spawnArgs].map(quoteArg).join(' ')];
  }
  child = spawn(spawnCmd, spawnArgs, {
    cwd: cfg.cwd || undefined,
    shell: false,
    windowsHide: true,
    env: { ...process.env, ...(cfg.env || {}) },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
} catch (e) {
  receipt('runner-exit.json',{exit_code:-1,canceled:false,error:String(e.message||e),ended_at:new Date().toISOString()});
  process.exit(1);
}

if (child.pid) {
  try { fs.writeFileSync(pidPath, String(child.pid)); } catch { /* ignore */ }
}

let outBytes=0,errBytes=0,logsTruncated=false,logFailure=false;
function boundedWrite(stream,text,isErr){
 if(!text)return;
 const left=cap-(isErr?errBytes:outBytes);
 const part=truncateUtf8(text,Math.max(0,left));logsTruncated ||= part.truncated;
 if(isErr)errBytes+=part.bytes;else outBytes+=part.bytes;
 if(part.bytes)stream.write(part.text);
}
for(const stream of [outStream,errStream])stream.on('error',()=>{logFailure=true;});
child.stdout.on('data',buf=>boundedWrite(outStream,outDec.decode(buf),false));
child.stderr.on('data',buf=>boundedWrite(errStream,errDec.decode(buf),true));

let finishing=false, busy=false, status='running', startTicks=null;
const live=()=>!finishing && child.pid && child.exitCode===null && child.signalCode===null;
const heartbeat=()=>writeHeartbeatSync(taskDir,{...identity,at:new Date().toISOString(),child_pid:child.pid??null,status});
const identityPromise=(process.platform==='win32' && live()
 ? psRun('proc.ps1','identity',{pid:child.pid},{timeoutMs:4000}).then(r=>{if(r.ok && live())startTicks=r.start_ticks;}).catch(()=>{})
 : Promise.resolve());
heartbeat();
const heartbeatTimer=setInterval(()=>{if(!finishing){try{heartbeat()}catch{/* transient state write; manager fails closed if stale */}}},1000);
const pollTimer=setInterval(async()=>{
 if(busy||finishing)return;
 let req;
 const file=path.join(taskDir,'control.json');
 try{req=JSON.parse(fs.readFileSync(file,'utf8'));}catch{return;}
 if(req.action==='cancel')return; // supervisor terminates the whole job
 if(req.task_id!==cfg.task_id || req.run_id!==cfg.run_id || !/^[a-f0-9-]{36}$/.test(req.request_id||''))return;
 busy=true;
 let ok=false,error=null;
 try{
  if(!live())throw Error('Owned child has already exited');
  if(req.action==='pause'||req.action==='resume'){
   await identityPromise;
   if(!live()||!startTicks)throw Error('Child creation identity unavailable');
   if(req.action==='pause'&&status!=='running'||req.action==='resume'&&status!=='paused')throw Error('Invalid state transition');
   const res=await psRun('proc.ps1',req.action==='pause'?'suspend':'resume',{pid:child.pid,expected_start_ticks:startTicks},{timeoutMs:4000});
   if(!res.ok)throw Error(res.error||'Native control failed');
   status=req.action==='pause'?'paused':'running';
   if(!finishing)heartbeat();
  }else throw Error('Unknown control request');
  ok=true;
 }catch(e){error=String(e.message||e);}
 try{fs.unlinkSync(file);receipt(`ack-${req.request_id}.json`,{request_id:req.request_id,ok,error});}catch{}
 busy=false;
},100);
function finish(code, signal, error) {
 if(finishing)return;
 finishing=true;
 clearInterval(pollTimer);clearInterval(heartbeatTimer);
 try {const rest=outDec.end();if(rest)boundedWrite(outStream,rest,false);}catch{}
 try {const rest=errDec.end();if(rest)boundedWrite(errStream,rest,true);}catch{}
 const payload={exit_code:Number.isInteger(code)?code:-1,signal:signal||null,ended_at:new Date().toISOString(),error:error||null,canceled:false,logs_truncated:logsTruncated,logs_complete:!logsTruncated&&!logFailure};
 // Persist final receipt after both logs have flushed.
 outStream.end(()=>errStream.end(()=>{
   try{receipt('runner-exit.json',payload);}catch{process.exit(1);}
   process.exit(0);
 }));
}
child.on('error',e=>finish(-1,null,String(e.message||e)));
child.on('close',(code,signal)=>finish(code,signal,null));
