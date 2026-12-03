import assert from 'node:assert/strict';
import http from 'node:http';
import fs from 'node:fs';import os from 'node:os';import path from 'node:path';import crypto from 'node:crypto';
import {startHttpServer} from '../src/http.js';
import {Registry,S} from '../src/registry.js';
import {ok} from '../src/core/result.js';
const dir=fs.mkdtempSync(path.join(os.tmpdir(),'ark-http-security-'));
const owner=crypto.randomBytes(32).toString('hex');
const ctx={config:{auth:{mode:'oauth',oauthAllowedTools:['fixture_read']}},security:{
 verifyBearer:h=>h==='Bearer '+owner,stopped:()=>false,audit:()=>{},
 rotateToken:()=>crypto.randomBytes(32).toString('hex')
}};
const registry=new Registry(ctx);let called=0;
registry.add({name:'fixture_read',oauthSafe:true,inputSchema:S(),handler:async()=>ok({fixture:true})});
registry.add({name:'fixture_write',inputSchema:S(),handler:async()=>{called++;return ok({fixture:true})}});
let server,n=0,f=0;
async function test(name,fn){try{await fn();n++;console.log('PASS',name)}catch(e){f++;console.log('FAIL',name,e.message)}}
try{
 await test('unauthenticated listener refused',async()=>assert.rejects(startHttpServer({...ctx,config:{auth:{mode:'none'}}},registry,{port:0,oauthFile:path.join(dir,'none.json')})));
 await test('unsafe tool cannot enter limited OAuth profile',async()=>assert.rejects(startHttpServer({...ctx,config:{auth:{mode:'oauth',oauthAllowedTools:['fixture_write']}}},registry,{port:0,oauthFile:path.join(dir,'unsafe.json')})));
 await test('nonloopback listener refused',async()=>assert.rejects(startHttpServer(ctx,registry,{host:'0.0.0.0',port:0,oauthFile:path.join(dir,'remote.json')})));
 server=await startHttpServer(ctx,registry,{host:'127.0.0.1',port:0,oauthFile:path.join(dir,'oauth.json')});
 const base=server.url;
 const req=(p,opts={})=>fetch(base+p,{redirect:'manual',...opts});
 const post=(p,data,headers={})=>req(p,{method:'POST',headers:{'content-type':'application/json',...headers},body:JSON.stringify(data)});
 await test('unauthorized MCP and owner panel rejected',async()=>{assert.equal((await req('/mcp')).status,401);assert.equal((await req('/api/metrics')).status,401)});
 await test('query token rejected, owner header accepted',async()=>{assert.equal((await req('/api/metrics?token='+owner)).status,401);assert.equal((await req('/api/metrics',{headers:{'x-upcm-token':owner}})).status,200)});
 await test('untrusted origin rejected',async()=>assert.equal((await req('/health',{headers:{origin:'https://untrusted.example'}})).status,403));
 await test('untrusted host rejected',async()=>{const status=await new Promise((resolve,reject)=>{const r=http.get(base+'/health',{headers:{host:'untrusted.example'}},res=>{res.resume();resolve(res.statusCode)});r.on('error',reject)});assert.equal(status,403)});
 await test('forwarded headers cannot change issuer',async()=>{const r=await req('/.well-known/oauth-authorization-server',{headers:{'x-forwarded-host':'untrusted.example','x-forwarded-proto':'https'}});assert.equal((await r.json()).issuer,base)});
 const client=await (await post('/oauth/register',{redirect_uris:['https://client.example/cb']})).json();
 const verifier='v'.repeat(43),challenge=crypto.createHash('sha256').update(verifier).digest('base64url');
 const auth={client_id:client.client_id,redirect_uri:client.redirect_uris[0],code_challenge:challenge,code_challenge_method:'S256',resource:base+'/mcp',scope:'mcp',response_type:'code'};
 await test('OAuth consent requires owner',async()=>{const r=await req('/oauth/approve',{method:'POST',body:new URLSearchParams({...auth,owner_token:'wrong'})});assert.equal(r.status,403)});
 const approved=await req('/oauth/approve',{method:'POST',body:new URLSearchParams({...auth,owner_token:owner})});
 assert.equal(approved.status,302);
 const code=new URL(approved.headers.get('location')).searchParams.get('code');
 const token=await (await post('/oauth/token',{grant_type:'authorization_code',code,client_id:client.client_id,redirect_uri:auth.redirect_uri,code_verifier:verifier,resource:auth.resource})).json();
 assert(token.access_token);
 const oauthHeaders={authorization:'Bearer '+token.access_token,accept:'application/json, text/event-stream'};
 await test('OAuth cannot access owner panel',async()=>{assert.equal((await req('/api/metrics',{headers:oauthHeaders})).status,401);assert.equal((await post('/api/token/rotate',{},oauthHeaders)).status,401)});
 const init=await post('/mcp',{jsonrpc:'2.0',id:1,method:'initialize',params:{protocolVersion:'2025-03-26',capabilities:{},clientInfo:{name:'fixture',version:'1'}}},oauthHeaders);
 assert.equal(init.status,200,await init.clone().text());const sid=init.headers.get('mcp-session-id');assert(sid);
 const session={...oauthHeaders,'mcp-session-id':sid};
 await post('/mcp',{jsonrpc:'2.0',method:'notifications/initialized'},session);
 await test('OAuth tool listing and call enforced',async()=>{
  const r=await post('/mcp',{jsonrpc:'2.0',id:2,method:'tools/list'},session);const j=await r.json();assert.deepEqual(j.result.tools.map(t=>t.name),['fixture_read']);
  const call=await post('/mcp',{jsonrpc:'2.0',id:3,method:'tools/call',params:{name:'fixture_write',arguments:{}}},session);const v=await call.json();assert.equal(v.result.structuredContent.error_code,'TOOL_FORBIDDEN');assert.equal(called,0);
  const good=await post('/mcp',{jsonrpc:'2.0',id:4,method:'tools/call',params:{name:'fixture_read',arguments:{}}},session);assert.equal((await good.json()).result.structuredContent.success,true)
 });
 await test('session cannot be reused by a different token',async()=>{const other=server.oauth.issueToken({client_id:client.client_id});const r=await post('/mcp',{jsonrpc:'2.0',id:5,method:'tools/list'},{...session,authorization:'Bearer '+other.access_token});assert.equal(r.status,404)});
 await test('revoked token cannot reuse session',async()=>{server.oauth.revokeAll();assert.equal((await post('/mcp',{jsonrpc:'2.0',id:6,method:'tools/list'},session)).status,401)});
}finally{if(server)await server.close();fs.rmSync(dir,{recursive:true,force:true})}
console.log('TOTAL',n,'/',n+f);process.exitCode=f?1:0;
