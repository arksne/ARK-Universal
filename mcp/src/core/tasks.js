// Universal PC MCP - persistent background task manager
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import {spawn} from 'node:child_process';
import {
  PKG_ROOT, STATE_DIR, PWSH, ensureDirSync, uid, nowIso, readJsonSync, writeJsonAtomicSync,
  err, sleep,
} from './util.js';

export const TASK_DIR = path.join(STATE_DIR, 'tasks');
const RUNNER = path.join(PKG_ROOT, 'src', 'core', 'runner.mjs');
const SUPERVISOR=path.join(PKG_ROOT,'src','native','job-supervisor.ps1');
const LAUNCHER=path.join(PKG_ROOT,'src','native','job-launch.ps1');

const ACTIVE = new Set(['starting','running','paused']);
const FINAL = new Set(['completed','failed','canceled','orphaned']);
const HEARTBEAT_MS = 15000;
function bound(meta, row) {
  return Boolean(row && typeof meta.run_id==='string' && row.run_id===meta.run_id && row.task_id===meta.id &&
    Number.isInteger(meta.runner_pid) && meta.runner_pid>0 && row.runner_pid===meta.runner_pid);
}

function launchBound(meta,launch){return Boolean(launch&&typeof meta.run_id==='string'&&launch.task_id===meta.id&&launch.run_id===meta.run_id&&Number.isSafeInteger(launch.runner_pid)&&launch.runner_pid>0);}
function containmentBound(meta,row){return bound(meta,row)&&row.mode==='windows_job'&&row.assigned_before_execution===true&&row.resource_limits_verified===true&&row.max_job_memory_bytes===meta.max_job_memory_bytes&&row.max_job_processes===meta.max_job_processes&&row.max_job_cpu_rate===meta.max_job_cpu_rate&&Number.isSafeInteger(row.contained_runner_pid)&&row.contained_runner_pid>0;}
function freshHeartbeat(meta,hb,containment) {
  const age=Date.now()-Date.parse(hb?.at);
  return containmentBound(meta,containment)&&hb?.contained_runner_pid===containment.contained_runner_pid&&bound(meta,hb) && Number.isFinite(age) && age>=-1000 && age<=HEARTBEAT_MS &&
    ['running','paused'].includes(hb.status);
}

export class TaskManager {
  constructor({ security, maxOutputBytes = 200000, taskDir = TASK_DIR, maxLogBytes = 8*1024*1024, maxRuntimeMs = 30*60*1000, maxActiveTasks = 4,maxJobMemoryBytes=4*1024**3,maxJobProcesses=32,maxJobCpuRate=7500 }) {
    this.security = security;
    this.maxOutputBytes = maxOutputBytes;
    for(const [n,v,min,max] of [['maxLogBytes',maxLogBytes,1024,64*1024*1024],['maxRuntimeMs',maxRuntimeMs,1000,4*60*60*1000],['maxActiveTasks',maxActiveTasks,1,16],['maxJobMemoryBytes',maxJobMemoryBytes,128*1024**2,16*1024**3],['maxJobProcesses',maxJobProcesses,4,128],['maxJobCpuRate',maxJobCpuRate,100,10000]])if(!Number.isSafeInteger(v)||v<min||v>max)throw err('INVALID_CONFIG',n+' outside supported budget');
    this.maxLogBytes=maxLogBytes;this.maxRuntimeMs=maxRuntimeMs;this.maxActiveTasks=maxActiveTasks;this.maxJobMemoryBytes=maxJobMemoryBytes;this.maxJobProcesses=maxJobProcesses;this.maxJobCpuRate=maxJobCpuRate;
    this.taskDir = path.resolve(taskDir);
    ensureDirSync(this.taskDir);
    this.tasks = new Map();
    this._load();
  }

  _taskDir(id) { return path.join(this.taskDir, id); }

  _load() {
    let dirs = [];
    try { dirs = fs.readdirSync(this.taskDir, { withFileTypes: true }).filter((d) => d.isDirectory()).map((d) => d.name); } catch { return; }
    for (const id of dirs) {
      if(this.tasks.has(id))continue;
      const meta = readJsonSync(path.join(this._taskDir(id), 'meta.json'), null);
      if (!meta || meta.id!==id || !/^t_[a-z0-9]+_[a-f0-9]+$/.test(id)) continue;
      this.tasks.set(id, { meta, waiters: new Set(), canceled: false, paused: false });
      this.refresh(id);
    }
  }

  _save(id) {
    const t = this.tasks.get(id);
    if (!t) return;
    writeJsonAtomicSync(path.join(this._taskDir(id), 'meta.json'), t.meta);
  }

  async start({ command, args = [], cwd = null, shell = false, encoding = 'utf8', name = null, kind = 'command', env = null }) {
    if(process.platform!=='win32')throw err('TASK_CONTAINMENT_UNAVAILABLE','Windows Job Object backend required');
    if (!command || typeof command !== 'string') throw err('INVALID_PARAMS', 'command is required');
    if(this.security?.stopped?.())throw err('STOP_ACTIVE','Emergency stop is active');
    const lock=path.join(this.taskDir,'.admission.lock');
    let fd,id,dir,meta;
    try{fd=fs.openSync(lock,'wx');}catch(e){if(e.code==='EEXIST')throw err('TASK_ADMISSION_BUSY','Task admission locked; retry or inspect stale lock with server stopped');throw e;}
    try{
      this._load();
      // Count incomplete reservations as unconfirmed. A crash cannot silently free capacity.
      const dirs=fs.readdirSync(this.taskDir,{withFileTypes:true}).filter(d=>/^t_[a-z0-9]+_[a-f0-9]+$/.test(d.name));
      if(dirs.some(d=>!d.isDirectory()||!this.tasks.has(d.name)))throw err('TASK_STATE_UNCONFIRMED','Incomplete or invalid task reservation');
      if(dirs.length>=512)throw err('TASK_STORAGE_LIMIT','Task record limit reached; clean up confirmed completed tasks');
      for(const key of this.tasks.keys())if(!fs.existsSync(this._taskDir(key)))this.tasks.delete(key);
      if(this.security?.stopped?.())throw err('STOP_ACTIVE','Emergency stop is active');
    const active=[...this.tasks.keys()].filter(id=>{const m=this.refresh(id);return ACTIVE.has(m.status)||m.status==='orphaned';}).length;
    if(active>=this.maxActiveTasks)throw err('TASK_LIMIT','Active or unconfirmed task limit reached');
    id = uid('t');
    dir = this._taskDir(id);
    fs.mkdirSync(dir);
    meta = {
      id,
      run_id: crypto.randomUUID(),
      name: name || path.basename(String(command)).slice(0, 80),
      kind,
      command,
      args,
      cwd,
      shell: !!shell,
      encoding,
      max_log_bytes:this.maxLogBytes,max_runtime_ms:this.maxRuntimeMs,max_job_memory_bytes:this.maxJobMemoryBytes,max_job_processes:this.maxJobProcesses,max_job_cpu_rate:this.maxJobCpuRate,
      status: 'starting',
      pid: null,
      runner_pid: null,
      started_at: nowIso(),
      ended_at: null,
      exit_code: null,
      duration_ms: null,
      error: null,
      stdout_bytes: 0,
      stderr_bytes: 0,
      artifacts: [],
    };
    writeJsonAtomicSync(path.join(dir, 'cmd.json'), { task_id:id, run_id:meta.run_id, command, args, cwd, shell: !!shell, encoding, env: env || {},max_log_bytes:this.maxLogBytes,max_runtime_ms:this.maxRuntimeMs,max_job_memory_bytes:this.maxJobMemoryBytes,max_job_processes:this.maxJobProcesses,max_job_cpu_rate:this.maxJobCpuRate });
    this.tasks.set(id, { meta, waiters: new Set(), canceled: false, paused: false });
    this._save(id);

    }finally{fs.closeSync(fd);fs.unlinkSync(lock);}
    // Windows Start-Process owns an independent hidden console. The short-lived
    // launch helper is not the supervisor, and cannot own the job handle.
    let launchError=null;
    if(this.security?.stopped?.()){
      meta.status='orphaned';meta.error='Admission interrupted by emergency stop before launch';this._save(id);
      throw err('STOP_ACTIVE','Task launch blocked by emergency stop');
    }
    const helper=spawn(PWSH,['-NoLogo','-NoProfile','-NonInteractive','-File',LAUNCHER,'-NodeExe',process.execPath,'-Runner',RUNNER,'-TaskDir',dir,'-Supervisor',SUPERVISOR],{cwd:PKG_ROOT,windowsHide:true,stdio:'ignore'});
    helper.once('error',e=>{launchError=String(e.message)});
    helper.once('exit',code=>{if(code!==0)launchError='Launch helper exit '+code;});
    helper.unref();
    let launch=null;
    const deadline=Date.now()+10000;
    while(Date.now()<deadline&&!launchError){
      launch=readJsonSync(path.join(dir,'launch.json'),null);
      if(launch?.task_id===id&&launch.run_id===meta.run_id&&Number.isSafeInteger(launch.runner_pid)&&launch.runner_pid>0)break;
      launch=null;await sleep(50);
    }
    if(!launch){
      meta.status='orphaned';meta.receipt_verified=false;
      meta.error='Supervisor launch not confirmed: '+(launchError||'missing launch receipt');
      this._save(id);throw err('TASK_LAUNCH_UNCONFIRMED',meta.error);
    }
    const pid=launch.runner_pid;
    meta.runner_pid=pid;meta.pid=pid;this._save(id);
    return meta;
  }

  get(id) { return this.tasks.get(String(id)) || null; }

  refresh(id) {
    const t = this.tasks.get(id);
    if (!t) return null;
    const dir = this._taskDir(id);
    if(t.meta.runner_pid==null){
      const launch=readJsonSync(path.join(dir,'launch.json'),null);
      if(launchBound(t.meta,launch)){t.meta.runner_pid=launch.runner_pid;this._save(id);}
    }
    const containment=readJsonSync(path.join(dir,'containment.json'),null);
    const exit = readJsonSync(path.join(dir, 'exit.json'), null);
    const validExit = containmentBound(t.meta,containment)&&bound(t.meta,exit)&&exit.launch_confirmed===true&&exit.contained_runner_pid===containment.contained_runner_pid && exit.tree_confirmed===true && exit.containment==='windows_job' && Number.isInteger(exit.exit_code) &&
      typeof exit.canceled==='boolean' && Number.isFinite(Date.parse(exit.ended_at)) &&
      Date.parse(exit.ended_at)>=Date.parse(t.meta.started_at) && Date.parse(exit.ended_at)<=Date.now()+1000;
    if (validExit) {
      t.meta.ended_at=exit.ended_at;
      t.meta.status=exit.canceled ? 'canceled' : exit.exit_code===0 ? 'completed' : 'failed';
      t.meta.exit_code=exit.exit_code;
      t.meta.error=exit.error || null;
      t.meta.duration_ms=Math.max(0,Date.parse(exit.ended_at)-Date.parse(t.meta.started_at));
      t.meta.receipt_verified=true;
      t.meta.tree_confirmed=true;
      t.meta.logs_complete=exit.logs_complete===true;
      t.meta.logs_truncated=exit.logs_truncated===true;
      t.meta.timed_out=exit.timed_out===true;
      if (!t.savedReceipt) {this._save(id);t.savedReceipt=true;}
    } else if(bound(t.meta,exit)&&exit.containment==='windows_job'&&exit.tree_confirmed===false){
      t.meta.status='orphaned';t.meta.receipt_verified=false;t.meta.tree_confirmed=false;
      t.meta.error=exit.error||'Job did not produce confirmed termination';this._save(id);
    } else if (FINAL.has(t.meta.status) && t.meta.status!=='orphaned') {
      t.meta.receipt_verified=false; t.meta.tree_confirmed=false;
      if(t.meta.run_id) {
        t.meta.status='orphaned';
        t.meta.error='Terminal metadata without valid runner receipt';
        this._save(id);
      }
    } else if (ACTIVE.has(t.meta.status)||t.meta.status==='orphaned') {
      const hb=readJsonSync(path.join(dir,'heartbeat.json'),null);
      if (freshHeartbeat(t.meta,hb,containment)) {
        t.meta.status=hb.status;
        t.meta.pid=Number.isInteger(hb.child_pid)?hb.child_pid:null;
      } else if (!t.meta.run_id || Date.now()-Date.parse(t.meta.started_at)>HEARTBEAT_MS || !Number.isFinite(Date.parse(t.meta.started_at))) {
        t.meta.status='orphaned';
        t.meta.error='Runner identity/heartbeat unavailable; process state unknown, no PID-based control';
        t.meta.receipt_verified=false; t.meta.tree_confirmed=false;
        this._save(id);
      }
    }
    try {
      const st = fs.statSync(path.join(dir, 'stdout.log'));
      t.meta.stdout_bytes = st.size;
    } catch { /* no output yet */ }
    try {
      const st = fs.statSync(path.join(dir, 'stderr.log'));
      t.meta.stderr_bytes = st.size;
    } catch { /* no output yet */ }
    return t.meta;
  }

  async wait(id, timeoutMs = 0) {
    const t = this.get(id);
    if (!t) throw err('TASK_NOT_FOUND', `Unknown task: ${id}`);
    const deadline = Date.now() + (timeoutMs > 0 ? timeoutMs : 0);
    for (;;) {
      const meta = this.refresh(id);
      if (['completed', 'failed', 'canceled', 'orphaned'].includes(meta.status)) return meta;
      if (timeoutMs > 0 && Date.now() >= deadline) return meta;
      await sleep(timeoutMs>0?Math.min(200,Math.max(1,deadline-Date.now())):200);
    }
  }

  readOutput(id, stream = 'stdout', offset = 0, limit = null) {
    const t = this.get(id);
    if (!t) throw err('TASK_NOT_FOUND', `Unknown task: ${id}`);
    const file = path.join(this._taskDir(id), stream === 'stderr' ? 'stderr.log' : 'stdout.log');
    if (!Number.isSafeInteger(offset)||offset<0) throw err('INVALID_PARAMS','invalid output offset');
    const max=Math.min(this.maxOutputBytes, Math.max(1, Number(limit)||this.maxOutputBytes));
    let fd, total=0, slice=Buffer.alloc(0);
    try {
      fd=fs.openSync(file,'r');total=fs.fstatSync(fd).size;
      const size=Math.min(max,Math.max(0,total-offset));
      const buf=Buffer.alloc(size);
      const got=fs.readSync(fd,buf,0,size,offset);
      slice=buf.subarray(0,got);
    } catch(e) { if(e.code!=='ENOENT')throw e; }
    finally { if(fd!==undefined)fs.closeSync(fd); }
    const truncated=offset+slice.length<total;
    return {text:slice.toString('utf8'),bytes_total:total,offset,truncated,next_cursor:truncated?String(offset+slice.length):null};
  }

  async _control(id, action) {
    const t=this.refresh(id);
    if(!t)throw err('TASK_NOT_FOUND',`Unknown task: ${id}`);
    if(!ACTIVE.has(t.status))throw err('TASK_CONTROL_UNAVAILABLE','Task is not under verified active runner control');
    const dir=this._taskDir(id);
    const hb=readJsonSync(path.join(dir,'heartbeat.json'),null);
    if(!freshHeartbeat(t,hb,readJsonSync(path.join(dir,'containment.json'),null)))throw err('TASK_CONTROL_UNAVAILABLE','No current runner heartbeat');
    const request_id=crypto.randomUUID();
    const request={task_id:id,run_id:t.run_id,request_id,action};
    const file=path.join(dir,'control.json');
    try {fs.writeFileSync(file,JSON.stringify(request),{encoding:'utf8',flag:'wx'});}
    catch(e){if(e.code==='EEXIST')throw err('TASK_CONTROL_BUSY','Another control request is pending');throw e;}
    const deadline=Date.now()+7000;
    while(Date.now()<deadline){
      const ack=readJsonSync(path.join(dir,`ack-${request_id}.json`),null);
      if(bound(t,ack)&&ack.request_id===request_id){
        if(ack.ok!==true)throw err('TASK_CONTROL_FAILED',ack.error||'Runner refused control');
        return ack;
      }
      const state=this.refresh(id);
      if(FINAL.has(state.status))return {ok:false,terminal:true};
      await sleep(100);
    }
    throw err('TASK_CONTROL_UNCONFIRMED','Runner did not confirm request; process state not assumed');
  }

  async cancel(id) {
    const t=this.refresh(id);
    if(!t)throw err('TASK_NOT_FOUND',`Unknown task: ${id}`);
    if(t.status==='starting') {
      for(let i=0;i<30 && t.status==='starting';i++){await sleep(100);this.refresh(id);}
    }
    if(t.status==='orphaned')throw err('TASK_CONTROL_UNAVAILABLE','Unknown process state; no PID-based cancellation');
    if(FINAL.has(t.status))return {task_id:id,status:t.status,tree_confirmed:t.tree_confirmed===true,confirmed:t.status==='canceled'&&t.tree_confirmed===true,message:'Task already finished'};
    await this._control(id,'cancel');
    const m=await this.wait(id,5000);
    return {task_id:id,status:m.status,exit_code:m.exit_code,confirmed:m.status==='canceled'&&m.tree_confirmed===true,tree_confirmed:m.tree_confirmed===true,scope:'Windows Job Object; kernel active-process count checked'};
  }

  async pause(id) {
    const t=this.refresh(id);
    if(!t||t.status!=='running')throw err('TASK_NOT_RUNNING','Task is not running');
    await this._control(id,'pause');
    return {task_id:id,status:this.refresh(id).status,scope:'direct child only; pause/resume does not suspend the entire job'};
  }

  async resume(id) {
    const t=this.refresh(id);
    if(!t||t.status!=='paused')throw err('TASK_NOT_RUNNING','Task is not paused');
    await this._control(id,'resume');
    return {task_id:id,status:this.refresh(id).status,scope:'direct child only; pause/resume does not suspend the entire job'};
  }

  list({ status = null, limit = 100 } = {}) {
    this._load();
    const out = [];
    for (const id of this.tasks.keys()) {
      const meta = this.refresh(id);
      if (!meta || meta.id!==id || !/^t_[a-z0-9]+_[a-f0-9]+$/.test(id)) continue;
      if (status && meta.status !== status) continue;
      out.push(meta);
    }
    return out.sort((a, b) => (a.started_at < b.started_at ? 1 : -1)).slice(0, Math.max(1, Number(limit) || 100));
  }

  cleanup(id, { force = false } = {}) {
    const t = this.refresh(id);
    if (!t) throw err('TASK_NOT_FOUND', `Unknown task: ${id}`);
    if (ACTIVE.has(t.status) || t.status==='orphaned' || t.receipt_verified!==true) {
      throw err('TASK_RUNNING', `Task ${id} is still ${t.status}; requires confirmed completion; force cannot bypass`);
    }
    const dir = this._taskDir(id);
    try { fs.rmSync(dir, { recursive: true, force: true }); } catch (e) { throw err('CLEANUP_FAILED', String(e.message || e)); }
    this.tasks.delete(id);
    return { removed: id };
  }

  addArtifact(id, artifact) {
    const t = this.get(id);
    if (!t) throw err('TASK_NOT_FOUND', `Unknown task: ${id}`);
    t.meta.artifacts.push(artifact);
    this._save(id);
    return artifact;
  }

  async killAll() {
    this._load();
    const results = [];
    for (const id of this.tasks.keys()) {
      const m=this.refresh(id);
      if(m.status==='orphaned') {results.push({task_id:id,status:'orphaned',confirmed:false,error:'Unknown process state; not signaled'});continue;}
      if(ACTIVE.has(m.status)) {
        try{results.push(await this.cancel(id));}catch(e){results.push({task_id:id,confirmed:false,error:String(e.message||e)});}
      }
    }
    return results;
  }

  summary() {
    const counts = {};
    for (const id of this.tasks.keys()) {
      const s = this.refresh(id)?.status || 'unknown';
      counts[s] = (counts[s] || 0) + 1;
    }
    return { total: this.tasks.size, by_status: counts };
  }
}