import assert from 'node:assert/strict';
import fs from 'node:fs';import os from 'node:os';import path from 'node:path';import crypto from 'node:crypto';
import {OAuthStore} from '../src/oauth.js';
import {Security} from '../src/core/security.js';
import {Registry} from '../src/registry.js';
import {register} from '../src/tools/fs.js';
import {register as registerRouter} from '../src/tools/router.js';
const root=fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(),'ark-security-')));
const workspace=path.join(root,'workspace'),denied=path.join(workspace,'denied'),outside=path.join(root,'outside');
for(const d of [workspace,denied,outside])fs.mkdirSync(d,{recursive:true});
fs.writeFileSync(path.join(denied,'fixture.txt'),'fixture-private-marker');fs.writeFileSync(path.join(outside,'fixture.txt'),'fixture-outside-marker');
fs.symlinkSync(denied,path.join(workspace,'alias'),'junction');
const sec=Object.create(Security.prototype);sec.config={denyReadPaths:[denied],protectedWritePaths:[denied],audit:{enabled:false}};sec.roots=[workspace];sec.rootPaths=[workspace];
function store(){const s=Object.create(OAuthStore.prototype);s.data={clients:{},codes:{},tokens:{},refresh:{}};s.save=()=>{};s.resource='https://ark.example/mcp';return s}
const verifier='a'.repeat(43),challenge=crypto.createHash('sha256').update(verifier).digest('base64url');
function grant(){const s=store(),c=s.registerClient({redirect_uris:['https://client.example/callback']});const params={client_id:c.client_id,redirect_uri:c.redirect_uris[0],code_challenge:challenge,code_challenge_method:'S256',scope:'mcp',resource:s.resource};return {s,c,params}}
let n=0,f=0;async function test(name,fn){try{await fn();console.log('PASS',name);n++}catch(e){console.log('FAIL',name,e.message);f++}}
try{
 await test('canonical deny path applies through junction',()=>assert.throws(()=>sec.resolve(path.join(workspace,'alias','fixture.txt'),{mustExist:true}),e=>e.code==='PATH_DENIED'));
 await test('protected destination cannot be reached by alias',()=>{sec.config.denyReadPaths=[];try{assert.throws(()=>sec.resolve(path.join(workspace,'alias','new.txt'),{write:true}),e=>e.code==='PATH_PROTECTED')}finally{sec.config.denyReadPaths=[denied]}});
 await test('recursive search excludes protected contents',async()=>{const ctx={security:sec,config:sec.config},r=new Registry(ctx);register(r,ctx);const q=await r.call('search_content',{path:workspace,query:'fixture-private-marker'});assert(q.envelope.success);assert.equal(q.envelope.result.matches.length,0)});
 await test('bulk copy refuses protected descendants',async()=>{const ctx={security:sec,config:{...sec.config,autoBackup:false}},r=new Registry(ctx);register(r,ctx);const dst=path.join(workspace,'copied');const q=await r.call('copy_file',{source:workspace,destination:dst});assert.equal(q.envelope.success,false);assert(!fs.existsSync(dst))});
 await test('write ancestor of protected path denied',()=>assert.throws(()=>sec.resolve(workspace,{write:true}),e=>e.code==='PATH_DENIED'));
 await test('ADS and reserved device paths rejected',()=>{for(const p of ['fixture.txt:secret','NUL.txt','fixture.txt.'])assert.throws(()=>sec.resolve(path.join(workspace,p)),e=>e.code==='INVALID_PATH')});
 await test('hardlink cannot expose protected fixture',()=>{const p=path.join(workspace,'hardlink.txt');fs.linkSync(path.join(denied,'fixture.txt'),p);try{assert.throws(()=>sec.resolve(p,{mustExist:true}),e=>e.code==='PATH_DENIED')}finally{fs.unlinkSync(p)}});
 await test('directory tree omits protected descendants',async()=>{const ctx={security:sec,config:sec.config},r=new Registry(ctx);register(r,ctx);const q=await r.call('get_directory_tree',{path:workspace});assert(q.envelope.success);assert(!JSON.stringify(q.envelope.result.tree).includes('fixture.txt'))});
 await test('copy cannot overwrite its own source',async()=>{const p=path.join(workspace,'normal.txt');fs.writeFileSync(p,'keep');const ctx={security:sec,config:sec.config},r=new Registry(ctx);register(r,ctx);const q=await r.call('copy_file',{source:p,destination:p,overwrite:true});assert.equal(q.envelope.success,false);assert.equal(fs.readFileSync(p,'utf8'),'keep')});
 await test('audit stores metadata not command contents',()=>{sec.auditPath=path.join(root,'audit.jsonl');sec.config.audit={enabled:true,maxBytes:4096};try{sec.audit({tool:'fixture',args:{script:'fixture-sensitive-argument'},ok:true});const raw=fs.readFileSync(sec.auditPath,'utf8');assert(!raw.includes('fixture-sensitive-argument'));assert.equal(sec.readAuditTail(1).entries[0].tool,'fixture')}finally{sec.config.audit={enabled:false}}});
 await test('backup is complete before overwrite',async()=>{const p=path.join(workspace,'backup-test.txt');fs.writeFileSync(p,'before');let saved;const ctx={security:sec,config:{autoBackup:true},backups:{create:async()=>{await new Promise(r=>setTimeout(r,80));saved=fs.readFileSync(p,'utf8');return {id:'fixture-backup'}}}};const r=new Registry(ctx);register(r,ctx);const q=await r.call('write_file',{path:p,content:'after'});assert.equal(q.envelope.success,true);assert.equal(saved,'before');assert.equal(q.envelope.result.backup_id,'fixture-backup');assert.equal(fs.readFileSync(p,'utf8'),'after')});
 await test('backup failure prevents mutation',async()=>{const p=path.join(workspace,'backup-failure.txt');fs.writeFileSync(p,'before');const ctx={security:sec,config:{autoBackup:true},backups:{create:async()=>{throw Error('fixture failure')}}};const r=new Registry(ctx);register(r,ctx);const q=await r.call('write_file',{path:p,content:'after'});assert.equal(q.envelope.error_code,'BACKUP_FAILED');assert.equal(fs.readFileSync(p,'utf8'),'before')});
 await test('legacy audit entries do not reveal args',()=>{sec.auditPath=path.join(root,'legacy-audit.jsonl');fs.writeFileSync(sec.auditPath,JSON.stringify({tool:'fixture',args:{script:'fixture-private-command'}})+'\n');assert(!JSON.stringify(sec.readAuditTail()).includes('fixture-private-command'))});
 await test('external MCP default cannot discover or connect',async()=>{
  const ctx={config:{externalServers:{fixture:{command:'not-executed-fixture'}}}},r=new Registry(ctx);registerRouter(r,ctx);
  const list=await r.call('list_mcp_servers',{});assert.deepEqual(list.envelope.result.servers,[]);
  const q=await r.call('list_server_tools',{server:'fixture'});assert.equal(q.envelope.error_code,'EXTERNAL_MCP_DISABLED');
 });
 await test('client and redirect are mandatory on exchange',()=>{const {s,params}=grant();const code=s.createCode(params);assert.throws(()=>s.exchangeCode({code,code_verifier:verifier}));});
 await test('PKCE challenge syntax required',()=>{const {s,params}=grant();assert.throws(()=>s.createCode({...params,code_challenge:'bad'}))});
 await test('PKCE verifier syntax required',()=>{const {s,params}=grant();const code=s.createCode({...params,code_challenge:crypto.createHash('sha256').update('x').digest('base64url')});assert.throws(()=>s.exchangeCode({code,client_id:params.client_id,redirect_uri:params.redirect_uri,code_verifier:'x'}))});
 await test('wrong resource and scope rejected',()=>{const {s,params}=grant();assert.throws(()=>s.createCode({...params,resource:'https://other.example/mcp'}));assert.throws(()=>s.createCode({...params,scope:'unknown'}))});
 await test('refresh client required',()=>{const {s,params}=grant();const t=s.issueToken(params);assert.throws(()=>s.refresh({refresh_token:t.refresh_token}))});
 await test('invalid redirect fragment and userinfo denied',()=>{const s=store();for(const u of ['https://client.example/cb#fragment','https://user@client.example/cb'])assert.throws(()=>s.registerClient({redirect_uris:[u]}))});
 await test('token not stored in plaintext',()=>{const {s,params}=grant();const t=s.issueToken(params);assert(!JSON.stringify(s.data).includes(t.access_token));assert(!JSON.stringify(s.data).includes(t.refresh_token))});
 await test('invalid resource cannot validate a valid token',()=>{const {s,params}=grant();const t=s.issueToken(params);assert.equal(s.validate(t.access_token,'https://other.example/mcp'),null)});
 await test('prototype properties cannot authenticate',()=>{const s=store();assert.equal(s.validate('__proto__'),null);assert.equal(s.getClient('constructor'),null)});
 await test('persisted credentials survive reopen only as digests',()=>{const file=path.join(root,'oauth.json'),resource='https://ark.example/mcp';let s=new OAuthStore({file,resource});const c=s.registerClient({redirect_uris:['https://client.example/cb']});const t=s.issueToken({client_id:c.client_id});assert(!fs.readFileSync(file,'utf8').includes(t.access_token));s=new OAuthStore({file,resource});assert(s.validate(t.access_token));const other=new OAuthStore({file,resource:'https://new.example/mcp'});assert.equal(other.validate(t.access_token),null)});
 await test('valid exchange and rotation',()=>{const {s,params}=grant();const code=s.createCode(params);const t=s.exchangeCode({...params,code,code_verifier:verifier});assert(s.validate(t.access_token));assert.throws(()=>s.exchangeCode({...params,code,code_verifier:verifier}));const next=s.refresh({refresh_token:t.refresh_token,client_id:params.client_id});assert(s.validate(next.access_token));assert.equal(s.validate(t.access_token),null);assert.throws(()=>s.refresh({refresh_token:t.refresh_token,client_id:params.client_id}))});
}finally{fs.rmSync(root,{recursive:true,force:true})}
console.log('TOTAL',n,'/',n+f);process.exitCode=f?1:0;
