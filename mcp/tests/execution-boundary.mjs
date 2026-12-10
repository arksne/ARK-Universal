import fs from 'node:fs';import os from 'node:os';import path from 'node:path';import assert from 'node:assert/strict';
import {runProcess} from '../src/core/util.js';import {Registry} from '../src/registry.js';import {Security} from '../src/core/security.js';import {register as dev} from '../src/tools/dev.js';import {TerminalManager} from '../src/core/terminals.js';
const dir=fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(),'ark-exec-boundary-')));
const sec=Object.create(Security.prototype);sec.roots=[dir];sec.rootPaths=[dir];sec.config={};const ctx={security:sec,config:{}};
const reg=new Registry(ctx);dev(reg,ctx);let pass=0,fail=0;
async function test(n,f){try{await f();console.log('PASS',n);pass++}catch(e){console.log('FAIL',n,e.message);fail++}}
try{
 await test('runProcess exact byte cap and truncation flags',async()=>{const r=await runProcess(process.execPath,['-e','process.stdout.write("x".repeat(65536));process.stderr.write("y".repeat(65536))'],{timeoutMs:5000,maxBuffer:1024});assert.equal(Buffer.byteLength(r.stdout),1024);assert.equal(Buffer.byteLength(r.stderr),1024);assert.equal(r.truncated,true)});
 const manifest=path.join(dir,'package.json');fs.writeFileSync(manifest,JSON.stringify({name:'fixture',dependencies:{fixture:'1.0.0'}}));
 await test('inspect allowed manifest',async()=>{const r=await reg.call('inspect_dependencies',{path:dir});assert.equal(r.envelope.result.dependencies.fixture,'1.0.0')});
 await test('inspect denied manifest blocked',async()=>{sec.config.denyReadPaths=[manifest];try{const r=await reg.call('inspect_dependencies',{path:dir});assert.equal(r.envelope.success,false);assert.equal(r.envelope.error_code,'PATH_DENIED')}finally{sec.config.denyReadPaths=[]}});
 await test('terminal invalid shell fails before spawn',async()=>{const t=new TerminalManager({security:sec});try{await assert.rejects(t.start({shell:'invalid'}),e=>e.code==='INVALID_PARAMS')}finally{t.closeAll()}});
 await test('actual cmd command completion marker',async()=>{const t=new TerminalManager({security:sec});try{const s=await t.start({shell:'cmd'});const r=await t.send(s.session_id,'echo fixture-marker',{timeoutMs:5000});assert.equal(r.completed,true);assert(r.output.includes('fixture-marker'));}finally{t.closeAll()}});
 await test('oversized manifest rejected before parsing',async()=>{fs.writeFileSync(manifest,' '.repeat(1048577));const r=await reg.call('inspect_dependencies',{path:dir});assert.equal(r.envelope.error_code,'MANIFEST_LIMIT')});
}finally{fs.rmSync(dir,{recursive:true,force:true})}
console.log('TOTAL',pass,'/',pass+fail);process.exitCode=fail?1:0;
