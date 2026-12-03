import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { buildContext } from '../src/server.js';

const {registry,ctx}=buildContext({transport:'stdio'});
const names=new Set(registry.list().map(t=>t.name));
for(const name of ['skill_list','skill_load','skill_route','ark_skill_load_many','ark_pipeline_run','ark_pipeline_resume','ark_pipeline_status','ark_artifact_review']) assert(names.has(name), 'Missing '+name);
const q=await registry.call('ark_skill_load_many',{names:['blender-core','blender-asset-qa']});
assert(q.envelope.success,JSON.stringify(q.envelope));
assert(q.envelope.result.length===2);
assert(q.envelope.result.every(x=>x.content?.length>1000));
console.log('PASS registry and skill loader');
const root=fs.mkdtempSync(path.join(os.tmpdir(),'ark-registry-v003-'));
const base=path.join(os.homedir(),'3D-Production');
console.log('ISOLATED_FIXTURES '+root);
function copyProject(name, files) {
  const dst=path.join(root,name);
  fs.mkdirSync(dst);
  for(const file of files) fs.cpSync(path.join(base,name,file),path.join(dst,file),{recursive:true});
  return dst;
}
async function call(name,args) {
  const r=await registry.call(name,args);
  assert(r.envelope.success,JSON.stringify(r.envelope));
  return r;
}
async function execute(project,tool,want,markers) {
  const t=await call(tool,{project});
  const id=t.envelope.result.task_id;
  const result=await ctx.tasks.wait(id,60000);
  assert.equal(result.exit_code,want,JSON.stringify(result));
  const log=ctx.tasks.readOutput(id,'stdout',0,4096).text;
  for(const marker of markers) assert(log.includes(marker),log);
  console.log('PASS '+tool+' '+path.basename(project)+' exit='+want+' task='+id);
}
const files=['build.py','qa.py','render.py','pipeline.json'];
for(const [name,img] of [['ark-pipeline-smoke','probe.png'],['ark-pipeline-smoke-v002','probe_v002.png']]){
  const p=copyProject(name,name.endsWith('v002')?[...files,'vendor']:files);
  const fresh=await call('ark_pipeline_status',{project:p});
  assert.equal(fresh.envelope.result.status,'not_started');
  await execute(p,'ark_pipeline_run',0,['PASS build','PASS qa','PASS render']);
  await execute(p,'ark_pipeline_resume',0,['SKIP build','SKIP qa','SKIP render']);
  const s=await call('ark_pipeline_status',{project:p});
  assert.equal(s.envelope.result.status,'completed');
  const pic=await call('ark_artifact_review',{path:path.join(p,img)});
  assert(pic.images.length===1&&pic.images[0].mimeType==='image/png');
  const rejected=await registry.call('ark_artifact_review',{path:path.join(p,'pipeline.json')});
  assert(!rejected.envelope.success);
  console.log('PASS status, image review and nonimage rejection '+name);
}
const negative=path.join(root,'negative');
fs.mkdirSync(negative);
const strict=path.join(root,'ark-pipeline-smoke-v002');
for(const file of ['qa.py','render.py','vendor'])fs.cpSync(path.join(strict,file),path.join(negative,file),{recursive:true});
fs.copyFileSync(path.join(base,'ark-pipeline-smoke','probe.blend'),path.join(negative,'probe_v002.blend'));
const manifest=JSON.parse(fs.readFileSync(path.join(strict,'pipeline.json'),'utf8'));
manifest.stages=manifest.stages.slice(1);
fs.writeFileSync(path.join(negative,'pipeline.json'),JSON.stringify(manifest));
await execute(negative,'ark_pipeline_run',1,['FAIL qa QA rejected']);
assert(!fs.existsSync(path.join(negative,'probe_v002.png')));
const bad=await call('ark_pipeline_status',{project:negative});
assert.equal(bad.envelope.result.status,'failed');
console.log('PASS actual MCP task negative gate');
console.log('ALL ARK REGISTRY CHECKS PASSED');
