// Local OAuth authorization store. Only credential digests are persisted.
// The owner configures the canonical MCP audience; no request-derived trust.
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { STATE_DIR, ensureDirSync, readJsonSync, writeJsonAtomicSync, nowIso, err } from './core/util.js';
const ACCESS_TTL_SEC=3600,REFRESH_TTL_SEC=30*24*3600,CODE_TTL_SEC=600;
const digest=s=>crypto.createHash('sha256').update(s).digest('hex');
const own=(o,k)=>typeof k==='string'&&Object.hasOwn(o,k)?o[k]:null;
const tokenSyntax=s=>typeof s==='string'&&/^[a-f0-9]{64}$/.test(s);
const equal=(a,b)=>typeof a==='string'&&typeof b==='string'&&Buffer.byteLength(a)===Buffer.byteLength(b)&&crypto.timingSafeEqual(Buffer.from(a),Buffer.from(b));
export class OAuthStore {
 constructor({file=path.join(STATE_DIR,'oauth.json'),resource}={}){
  if(typeof resource!=='string'||!resource.endsWith('/mcp'))throw Error('Canonical MCP resource required');
  this.file=file;this.resource=resource;ensureDirSync(path.dirname(file));
  const prior=readJsonSync(file,null);
  // v2 migrates client registrations, invalidates old plaintext credentials.
  this.data=prior?.format===2&&prior.resource===resource?prior:{format:2,resource,clients:prior?.clients||{},codes:{},tokens:{},refresh:{}};
  if(prior&&(prior.format!==2||prior.resource!==resource))this.save();
  this.prune();
 }
 save(){writeJsonAtomicSync(this.file,this.data);}
 prune(){
  const now=Date.now();let changed=false;
  for(const table of ['codes','tokens','refresh'])for(const [k,v] of Object.entries(this.data[table])){
   if(!Number.isFinite(v?.expires_at)||v.expires_at<=now){delete this.data[table][k];changed=true;}
  }
  if(changed)this.save();
 }
 registerClient({redirect_uris,client_name}){
  if(!Array.isArray(redirect_uris)||redirect_uris.length<1||redirect_uris.length>8||new Set(redirect_uris).size!==redirect_uris.length)throw err('INVALID_PARAMS','1–8 unique redirect URIs required');
  for(const u of redirect_uris){
   if(typeof u!=='string'||u.length>2048)throw err('INVALID_PARAMS','Invalid redirect URI');
   let parsed;try{parsed=new URL(u)}catch{throw err('INVALID_PARAMS','Invalid redirect URI')}
   const local=['localhost','127.0.0.1','[::1]'].includes(parsed.hostname);
   if(parsed.username||parsed.password||u.includes('#')||(parsed.protocol!=='https:'&&!(parsed.protocol==='http:'&&local)))throw err('INVALID_PARAMS','HTTPS or loopback redirect without userinfo or fragment required');
  }
  if(Object.keys(this.data.clients).length>=256)throw err('LIMIT','Client registration limit');
  const client_id=crypto.randomUUID();
  const c={client_id,client_name:String(client_name||'MCP client').slice(0,120),redirect_uris:[...redirect_uris],token_endpoint_auth_method:'none',grant_types:['authorization_code','refresh_token'],response_types:['code'],created_at:nowIso()};
  this.data.clients[client_id]=c;this.save();return c;
 }
 getClient(id){return own(this.data.clients,id);}
 checkRequest({client_id,redirect_uri,code_challenge,code_challenge_method,resource,scope}){
  const client=this.getClient(client_id);
  if(!client||!client.redirect_uris.includes(redirect_uri))throw err('INVALID_REQUEST','Client or redirect mismatch');
  if(typeof code_challenge!=='string'||!/^[A-Za-z0-9_-]{43}$/.test(code_challenge)||code_challenge_method!=='S256')throw err('INVALID_REQUEST','Valid PKCE S256 challenge required');
  if(resource&&resource!==this.resource)throw err('INVALID_REQUEST','Resource mismatch');
  if(scope&&scope!=='mcp')throw err('INVALID_REQUEST','Unsupported scope');
  return {client_id,redirect_uri,code_challenge,resource:this.resource,scope:'mcp'};
 }
 createCode(params){
  this.prune();const rec=this.checkRequest(params);
  if(Object.keys(this.data.codes).length>=256)throw err('LIMIT','Pending code limit');
  const code=crypto.randomBytes(32).toString('hex');
  this.data.codes[digest(code)]={...rec,expires_at:Date.now()+CODE_TTL_SEC*1000};this.save();return code;
 }
 exchangeCode({code,client_id,redirect_uri,code_verifier,resource}){
  this.prune();const key=tokenSyntax(code)?digest(code):null,rec=own(this.data.codes,key);
  if(!rec||rec.client_id!==client_id||rec.redirect_uri!==redirect_uri||(resource&&resource!==rec.resource)||rec.resource!==this.resource)throw err('INVALID_GRANT','Invalid authorization grant');
  if(typeof code_verifier!=='string'||!/^[A-Za-z0-9._~-]{43,128}$/.test(code_verifier))throw err('INVALID_GRANT','Invalid PKCE verifier');
  const challenge=crypto.createHash('sha256').update(code_verifier).digest('base64url');
  if(!equal(challenge,rec.code_challenge))throw err('INVALID_GRANT','PKCE verification failed');
  delete this.data.codes[key];this.save();
  return this.issueToken(rec);
 }
 issueToken({client_id,scope='mcp',resource=this.resource}){
  this.prune();
  if(!this.getClient(client_id)||scope!=='mcp'||resource!==this.resource)throw err('INVALID_GRANT','Invalid token binding');
  if(Object.keys(this.data.tokens).length>=512||Object.keys(this.data.refresh).length>=512)throw err('LIMIT','Token limit');
  const access_token=crypto.randomBytes(32).toString('hex'),refresh_token=crypto.randomBytes(32).toString('hex'),access_key=digest(access_token);
  this.data.tokens[access_key]={client_id,scope,resource,expires_at:Date.now()+ACCESS_TTL_SEC*1000};
  this.data.refresh[digest(refresh_token)]={client_id,scope,resource,access_key,expires_at:Date.now()+REFRESH_TTL_SEC*1000};
  this.save();return {access_token,token_type:'Bearer',expires_in:ACCESS_TTL_SEC,refresh_token,scope};
 }
 refresh({refresh_token,client_id,resource}){
  this.prune();const key=tokenSyntax(refresh_token)?digest(refresh_token):null,rec=own(this.data.refresh,key);
  if(!rec||rec.client_id!==client_id||rec.resource!==this.resource||(resource&&resource!==rec.resource))throw err('INVALID_GRANT','Invalid refresh grant');
  delete this.data.refresh[key];delete this.data.tokens[rec.access_key];this.save();return this.issueToken(rec);
 }
 validate(accessToken,resource=this.resource){
  if(!tokenSyntax(accessToken))return null;
  const rec=own(this.data.tokens,digest(accessToken));
  if(!rec||!Number.isFinite(rec.expires_at)||rec.expires_at<=Date.now()||rec.scope!=='mcp'||rec.resource!==resource||resource!==this.resource||!this.getClient(rec.client_id))return null;
  return rec;
 }
 revokeAll(){this.data.codes={};this.data.tokens={};this.data.refresh={};this.save();}
 stats(){this.prune();return {clients:Object.keys(this.data.clients).length,active_tokens:Object.keys(this.data.tokens).length,pending_codes:Object.keys(this.data.codes).length};}
}
