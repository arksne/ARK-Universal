import assert from 'node:assert/strict';
import path from 'node:path';
import { Registry,S,P } from '../src/registry.js';
import { SkillEngine } from '../src/skills/engine.js';
import { SkillRouter } from '../src/skills/router.js';
import { ok } from '../src/core/result.js';
const checks=[];
async function test(name,f){try{await f();checks.push([name,true]);console.log('PASS',name)}catch(e){checks.push([name,false]);console.log('FAIL',name,e.message)}}
const cfg={skills:{roots:[path.resolve(import.meta.dirname,'../../plugin/skills')],max_preflight_skills:16}};
const engine=new SkillEngine({config:cfg});await engine.ensureIndex();
const router=new SkillRouter(engine,cfg);
await test('A01 Russian dragon animation selects creature and animation',()=>{const a=router.route('дракон анимация');assert(a.combos.includes('character'));assert(a.combos.includes('animation'));assert(a.order.includes('blender-animation'));assert(a.order.includes('blender-sculpting'))});
await test('A01 RU/EN equivalent combos',()=>assert.deepEqual(router.route('дракон анимация').combos,router.route('dragon animation').combos));
await test('A02 engineering not Blender',()=>{let r=router.route('fix Python bug');assert(r.order.includes('ark-debugging'));assert(!r.order.includes('blender-core'))});
await test('A02 research',()=>{let r=router.route('исследуй научные статьи');assert(r.order.includes('ark-research'));assert(!r.order.includes('blender-core'))});
await test('A02 data',()=>{let r=router.route('analyze SQL dataset');assert(r.order.includes('ark-data-intelligence'));assert(!r.order.includes('blender-core'))});
await test('A02 Roblox scripting not implicit Blender',()=>{let r=router.route('fix Luau script in Roblox');assert(r.order.includes('ark-roblox-pipeline'));assert(!r.order.includes('blender-core'))});
await test('A02 mixed explicitly selected domains',()=>{let r=router.route('debug Python Blender addon');assert(r.order.includes('ark-debugging'));assert(r.order.includes('blender-core'))});
await test('A02 generic route no arbitrary 3D',()=>{let r=router.route('hello');assert(!r.order.includes('blender-core'))});
await test('route dependency order and cap',()=>{const r=router.route('dragon animation',{maxSkills:8});assert(r.order.length<=8);assert(r.order.indexOf('blender-core')<r.order.indexOf('blender-asset-qa'));if(r.order.includes('blender-animation'))assert(r.order.indexOf('blender-character-rigging')<r.order.indexOf('blender-animation')&&r.order.includes('blender-character-rigging'))});
await test('reject insufficient mandatory budget',()=>assert.throws(()=>router.route('dragon animation',{maxSkills:2}),e=>e.code==='INVALID_PARAMS'));
await test('missing required skill reported',()=>{const incomplete={list:()=>engine.list().filter(s=>s.name!=='blender-core'),get:n=>engine.get(n)};const r=new SkillRouter(incomplete,cfg).route('dragon animation');assert(r.missing.includes('blender-core'));assert(!r.order.includes('blender-asset-qa'))});
await test('explicit 3D preflight for neutral request',()=>{const r=router.route('inspect asset',{domain:'3d'});assert(r.domains.includes('3d'));assert(r.order.includes('blender-core'))});
await test('word boundary avoids rig in trigger',()=>{const r=router.route('fix trigger bug');assert(!r.order.includes('blender-core'))});
await test('skill loading does not exceed budget on first item',async()=>{const rows=await engine.loadMany(['blender-core'],{maxBytes:1});assert.equal(rows[0].skipped,true)});
let calls=0;const reg=new Registry({});
reg.add({name:'fixture',inputSchema:S({n:P.integer('integer',{minimum:1,maximum:5}),mode:P.string('mode',{enum:['a','b']}),nested:P.object('strict',{properties:{names:P.array('names',{type:'string'},{minItems:1})},required:['names'],additionalProperties:false})},['n']),handler:a=>{calls++;return ok(a)}});
for(const [name,arg] of [['type',{n:'2'}],['range',{n:-5}],['extra',{n:2,extra:true}],['enum',{n:2,mode:'c'}],['nested',{n:2,nested:{names:[9]}}],['array root',[]],['null root',null],['nonfinite',{n:Infinity}],['required',{}]]){
 await test('A03 reject '+name,async()=>{const prev=calls;const r=await reg.call('fixture',arg);assert.equal(r.envelope.success,false);assert.equal(r.envelope.error_code,'INVALID_PARAMS');assert.equal(calls,prev)});
}
await test('A03 valid handler',async()=>{const prev=calls;const r=await reg.call('fixture',{n:2,mode:'a',nested:{names:['x']}});assert.equal(r.envelope.success,true);assert.equal(calls,prev+1)});
console.log('TOTAL',checks.filter(x=>x[1]).length,'/',checks.length);
process.exitCode=checks.some(x=>!x[1])?1:0;