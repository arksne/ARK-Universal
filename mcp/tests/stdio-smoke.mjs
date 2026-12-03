// Actual MCP transport integration in disposable state, without reading the owner's config.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import {Client} from '@modelcontextprotocol/sdk/client/index.js';
import {StdioClientTransport} from '@modelcontextprotocol/sdk/client/stdio.js';
const root=path.resolve(import.meta.dirname,'../..');
const temp=fs.mkdtempSync(path.join(os.tmpdir(),'ark-stdio-'));
const mcp=path.join(temp,'mcp'),work=path.join(temp,'workspace');
const links=[];
let client;
try {
 fs.mkdirSync(mcp);fs.mkdirSync(work);
 fs.cpSync(path.join(root,'mcp','src'),path.join(mcp,'src'),{recursive:true});
 fs.copyFileSync(path.join(root,'mcp','package.json'),path.join(mcp,'package.json'));
 for(const [to,from] of [[path.join(mcp,'node_modules'),path.join(root,'mcp','node_modules')],[path.join(temp,'engine'),path.join(root,'engine')]]){
   fs.symlinkSync(from,to,'junction');links.push(to);
 }
 fs.writeFileSync(path.join(mcp,'config.json'),JSON.stringify({roots:[work],auth:{mode:'oauth',oauthAllowedTools:['ark_runtime_capabilities']},allowSystemWrite:false,autoBackup:true,git:{allowPush:false,allowRemote:false},gui:{enabled:false},browser:{enabled:false},externalMcpEnabled:false,blender:{enabled:false},skills:{roots:[path.join(root,'plugin','skills')]},audit:{enabled:false}}));
 const python=process.env.ARK_PYTHON||path.join(root,'.venv','Scripts','python.exe');
 const transport=new StdioClientTransport({command:process.execPath,args:[path.join(mcp,'src','index.js'),'--transport','stdio'],cwd:mcp,env:{...process.env,ARK_PYTHON:python,ARK_HOME:root},stderr:'pipe'});
 transport.stderr?.on('data',()=>{});
 client=new Client({name:'ark-portable-smoke',version:'0.1'},{capabilities:{}});
 await client.connect(transport);
 const call=async(name,args={})=>(await client.callTool({name,arguments:args},undefined,{timeout:45000})).structuredContent;
 const good=async(n,a)=>{const r=await call(n,a);assert.equal(r?.success,true,n+': '+r?.error_code+' '+r?.error_message);return r.result};
 const tools=(await client.listTools()).tools;assert.equal(tools.length,156);
 const caps=await good('ark_runtime_capabilities');assert.equal(Object.keys(caps.operations).length,165);
 const en=await good('skill_route',{query:'dragon animation'}),ru=await good('skill_route',{query:'\u0434\u0440\u0430\u043a\u043e\u043d \u0430\u043d\u0438\u043c\u0430\u0446\u0438\u044f'});assert.deepEqual(en.combos,ru.combos);assert(en.combos.includes('animation'));
 const file=path.join(work,'fixture.txt');await good('write_file',{path:file,content:'fixture'});assert.equal((await good('read_file',{path:file})).content,'fixture');
 const outside=path.join(temp,'outside.txt');fs.writeFileSync(outside,'fixture-outside');assert.equal((await call('read_file',{path:outside})).success,false);
 const job=path.join(work,'job.json');fs.writeFileSync(job,JSON.stringify({operation:'fabrik',args:{joints:[[0,0,0],[1,0,0],[2,0,0]],target:[1,1,0]},output:'result.json'}));
 assert.equal((await call('ark_runtime_run',{job,confirmed:false})).success,false);
 const t=await good('ark_runtime_run',{job,confirmed:true});let result;
 for(let i=0;i<150;i++){result=await good('get_task_status',{task_id:t.task_id});if(['completed','failed','canceled','orphaned'].includes(result.status))break;await new Promise(r=>setTimeout(r,100))}
 assert.equal(result.status,'completed');assert.equal(result.tree_confirmed,true);assert.equal(result.receipt_verified,true);
 const report=JSON.parse(fs.readFileSync(path.join(work,'result.json'),'utf8'));assert.equal(report.pass,true);assert.equal(report.target_error_m,0);
 await good('emergency_stop');assert.equal((await call('write_file',{path:file,content:'not-written'})).error_code,'STOP_ACTIVE');assert.equal(fs.readFileSync(file,'utf8'),'fixture');await good('clear_emergency_stop');
 console.log('PASS actual stdio initialize/list/skills/file policy/confirmed job/stop gate; 156 tools, 165 routes');
}finally{
 if(client)await client.close();
 for(const link of links)fs.rmdirSync(link);
 await fs.promises.rm(temp,{recursive:true,force:true,maxRetries:20,retryDelay:100});
}
