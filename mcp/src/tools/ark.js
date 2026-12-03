import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { S, P } from '../registry.js';
import { ok } from '../core/result.js';
import { PKG_ROOT, err, hashFile, runProcess } from '../core/util.js';

export function register(registry, ctx) {
  const project = p => ctx.security.resolveDir(p);
  const state = p => {
    const dir = project(p);
    const file = ctx.security.resolve(path.join(dir,'.ark','state.json'));
    return fs.existsSync(file) ? JSON.parse(fs.readFileSync(file,'utf8')) : {status:'not_started',stages:{}};
  };
  const launch = async (args, command) => {
    const dir = project(args.project);
    ctx.security.resolve(path.join(dir,'pipeline.json'),{mustExist:true});
    const t = await ctx.tasks.start({command:'python',args:[path.join(PKG_ROOT,'scripts','ark_pipeline.py'),command,dir],cwd:dir,name:'ARK pipeline',kind:'ark_pipeline'});
    return ok({task_id:t.id,project:dir,status:t.status,note:'Poll get_task_status; inspect ark_pipeline_status for stage results.'},{task_id:t.id});
  };
  const runtime = path.resolve(PKG_ROOT,'..','engine','ark-universal-2.1.0','runtime','ark_v20.py');
  const python = process.env.ARK_PYTHON || path.resolve(PKG_ROOT,'..','.venv','Scripts','python.exe');
  registry.addAll([
    {name:'ark_runtime_capabilities',oauthSafe:true,group:'ark',description:'Discover actual ARK 3.0 runtime operations and Blender workers. Read before executing an ARK job.',annotations:{readOnlyHint:true},inputSchema:S(),handler:async()=>{
      const r=await runProcess(python,['-B','-c','import sys,json;sys.path.insert(0,sys.argv[1]);import ark_v20;print(json.dumps(ark_v20.caps()))',path.dirname(runtime)],{timeoutMs:30000});
      if(r.code!==0)throw err('ARK_RUNTIME_UNAVAILABLE',String(r.stderr).slice(-2000));
      return ok(JSON.parse(r.stdout.trim()));
    }},
    {name:'ark_runtime_run',group:'ark',description:'Run an explicitly trusted ARK JSON job inside a configured project root. May create files or control a local Blender/Roblox project. Discover capabilities first; inspect inputs and authorize side effects. Returns task ID; poll and inspect report, not automatic artistic approval.',annotations:{readOnlyHint:false,destructiveHint:true},inputSchema:S({job:P.string('Absolute or allowed project-local JSON job file'),confirmed:P.boolean('True only after checking job and approving its side effects')},['job','confirmed']),handler:async args=>{
      if(args.confirmed!==true)throw err('INVALID_PARAMS','Explicit confirmation required');
      const j=ctx.security.resolve(args.job,{mustExist:true});
      if(path.extname(j)!=='.json'||fs.statSync(j).size>1048576)throw err('INVALID_PARAMS','JSON job required, <=1MB');
      const bytes=fs.readFileSync(j);
      let d;try{d=JSON.parse(bytes.toString('utf8').replace(/^\uFEFF/,''));}catch{throw err('INVALID_PARAMS','Malformed JSON job');}
      const sha=crypto.createHash('sha256').update(bytes).digest('hex');
      if(!d||typeof d.operation!=='string'||typeof d.output!=='string'||path.isAbsolute(d.output))throw err('INVALID_PARAMS','operation and relative output required');
      const out=ctx.security.resolve(path.resolve(path.dirname(j),d.output),{write:true});
      if(!out.startsWith(path.dirname(j)+path.sep)||fs.existsSync(out))throw err('INVALID_PARAMS','new project-local output required');
      const pre=await runProcess(python,['-B',runtime,j,'--validate','--expect-sha256',sha],{cwd:path.dirname(j),timeoutMs:30000,maxBuffer:262144});
      if(pre.code!==0)throw err('INVALID_PARAMS','Runtime preflight: '+String(pre.stderr||pre.stdout).slice(-2000));
      const t=await ctx.tasks.start({command:python,args:['-B',runtime,j,'--expect-sha256',sha],cwd:path.dirname(j),name:'ARK runtime '+d.operation,kind:'ark_runtime',env:{PYTHONDONTWRITEBYTECODE:'1'}});
      return ok({task_id:t.id,status:t.status,report:out},{task_id:t.id});
    }},
    ...['run','resume'].map(command=>({
      name:'ark_pipeline_'+command,group:'ark',description:'Start a trusted local manifest of Python/isolated Blender stages. Persists hashed stage checkpoints; skips only matching verified outputs. Returns a background task ID.',
      annotations:{readOnlyHint:false,destructiveHint:true},
      inputSchema:S({project:P.string('Allowed project directory with pipeline.json')},['project']),
      handler:args=>launch(args,command)
    })),
    {name:'ark_pipeline_status',group:'ark',description:'Read persistent pipeline stage receipts. Check actual task status separately; a running receipt may be stale after interruption.',annotations:{readOnlyHint:true},inputSchema:S({project:P.string('Project directory')},['project']),handler:async args=>ok(state(args.project))},
    {name:'ark_artifact_review',group:'ark',description:'Return an existing PNG/JPEG from allowed roots as an actual MCP image, with SHA256. No visual approval is implied.',annotations:{readOnlyHint:true},inputSchema:S({path:P.string('PNG or JPEG path')},['path']),handler:async args=>{
      const p=ctx.security.resolve(args.path,{mustExist:true});
      const st=fs.statSync(p);if(!st.isFile()||st.size>8*1024*1024||st.size===0)throw err('INVALID_ARTIFACT','Image must be nonempty and <=8MB');
      const data=fs.readFileSync(p);const png=data.subarray(0,8).equals(Buffer.from([137,80,78,71,13,10,26,10]));const jpeg=data[0]===255&&data[1]===216&&data[data.length-2]===255&&data[data.length-1]===217;
      if(!png&&!jpeg)throw err('INVALID_ARTIFACT','Not PNG or JPEG');
      return {envelope:ok({path:p,bytes:st.size,sha256:await hashFile(p)}),images:[{data:data.toString('base64'),mimeType:png?'image/png':'image/jpeg'}]};
    }},
    {name:'ark_skill_load_many',group:'ark',description:'Load explicit installed skills in one request (maximum 16; 120 KB cap). Returns skipped entries explicitly.',annotations:{readOnlyHint:true},inputSchema:S({names:P.array('Exact skill names')},['names']),handler:async args=>{
      if(!Array.isArray(args.names)||args.names.length<1||args.names.length>16||args.names.some(n=>typeof n!=='string'))throw err('INVALID_PARAMS','Provide 1-16 names');
      await ctx.skillsEngine.ensureIndex();
      return ok(await ctx.skillsEngine.loadMany([...new Set(args.names)],{maxBytes:120000}));
    }}
  ]);
}
