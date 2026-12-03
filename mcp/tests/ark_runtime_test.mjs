import {buildContext} from '../src/server.js';
import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';
const {registry,ctx}=buildContext({transport:'stdio'});
try {
 const c=await registry.call('ark_runtime_capabilities',{});
 assert(c.envelope.success,JSON.stringify(c.envelope));
 assert.equal(c.envelope.result.version,'3.0.0-rc.1');
 assert.equal(c.envelope.result.workers.length,37);
 assert.equal(Object.keys(c.envelope.result.operations).length,165);
 await ctx.skillsEngine.ensureIndex();
 assert.equal(ctx.skillsEngine.entries.size,110);
 const d=fs.mkdtempSync(path.join(ctx.security.roots[0],'mcp-smoke-'));
 const job=path.join(d,'job.json');
 fs.writeFileSync(job,JSON.stringify({operation:'fabrik',args:{joints:[[0,0,0],[1,0,0],[2,0,0]],target:[1,1,0]},output:'result.json'}));
 let q=await registry.call('ark_runtime_run',{job,confirmed:false});
 assert(!q.envelope.success,'confirmation ignored');
 const original=fs.readFileSync(job,'utf8');
 for(const bad of ['{"operation":"capabilities","args":{"typo":1},"output":"result.json"}','{"operation":"profile","operation":"capabilities","output":"result.json"}']){
  fs.writeFileSync(job,bad);
  const n=ctx.tasks.summary().total;
  const rejected=await registry.call('ark_runtime_run',{job,confirmed:true});
  assert.equal(rejected.envelope.success,false);
  assert.equal(rejected.envelope.error_code,'INVALID_PARAMS');
  assert.equal(ctx.tasks.summary().total,n,'invalid job started a task');
 }
 fs.writeFileSync(job,original);
 q=await registry.call('ark_runtime_run',{job,confirmed:true});
 assert(q.envelope.success,JSON.stringify(q.envelope));
 const result=await ctx.tasks.wait(q.envelope.result.task_id,30000);
 assert.equal(result.exit_code,0,JSON.stringify(result));
 assert.equal(JSON.parse(fs.readFileSync(path.join(d,'result.json'),'utf8')).pass,true);
 console.log('PASS real MCP runtime job, skills and confirmation gate',registry.list().length);
} finally {ctx.blenderClient?.close();}
