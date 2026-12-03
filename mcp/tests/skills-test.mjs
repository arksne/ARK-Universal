// Native skill engine + router test (no mocks: reads the installed 28+1 skills)
import path from 'node:path';
import { SkillEngine } from '../src/skills/engine.js';
import { SkillRouter } from '../src/skills/router.js';

const config = {
  skills: {
    roots: [path.resolve(import.meta.dirname, '../../plugin/skills')],
    max_preflight_skills: 10,
  },
};

const results = [];
function check(name, ok, detail = '') {
  results.push({ name, ok, detail });
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? ' вЂ” ' + detail : ''}`);
}

const engine = new SkillEngine({ config });
const idx = await engine.ensureIndex({ force: true });
check('index skills', idx.count >= 29, `count=${idx.count} version=${idx.version}`);

const names = engine.list().map((e) => e.name);
for (const required of ['ark-blender-production', 'blender-core', 'blender-asset-qa', 'blender-character-rigging', 'blender-animation', 'blender-export-pipelines']) {
  check(`skill present: ${required}`, names.includes(required));
}
const withResources = engine.list().filter((e) => e.resources.length > 0);
check('skills expose resources', withResources.length >= 10, `${withResources.length} skills with scripts/references`);

const router = new SkillRouter(engine, config);
const queries = [
  ['РЎРѕР·РґР°Р№ СЂРµР°Р»РёСЃС‚РёС‡РЅРѕРіРѕ РІРѕР»РєР°-РѕР±РѕСЂРѕС‚РЅСЏ СЃ С€РµСЂСЃС‚СЊСЋ, СЂРёРіРѕРј Рё Р°РЅРёРјР°С†РёРµР№ С…РѕРґСЊР±С‹ РґР»СЏ Roblox', ['blender-sculpting', 'blender-character-rigging', 'blender-animation', 'blender-hair-grooming', 'blender-export-pipelines']],
  ['СЃРґРµР»Р°С‚СЊ РјРµС‡ СЃ PBR С‚РµРєСЃС‚СѓСЂРѕР№ Рё Р·Р°РїРµС‡СЊ РЅРѕСЂРјР°Р»Рё', ['blender-hardsurface-modeling', 'blender-pbr-materials', 'blender-texture-baking']],
  ['Р·Р°РјРѕРґРµР»СЊ РЅРёР·РєРѕРїРѕР»РёРіРѕРЅР°Р»СЊРЅРѕРіРѕ РїРµСЂСЃРѕРЅР°Р¶Р° РґР»СЏ РјРѕР±РёР»СЊРЅРѕР№ РёРіСЂС‹', ['blender-retopology-uv', 'blender-character-rigging', 'blender-game-optimization']],
  ['СЃРѕР·РґР°Р№ РєР°РјРµРЅРЅС‹Р№ РґР°РЅР¶ СЃ РїСЂРѕС†РµРґСѓСЂРЅРѕР№ СЂР°СЃС‚РёС‚РµР»СЊРЅРѕСЃС‚СЊСЋ', ['blender-environment-kits', 'blender-geometry-nodes']],
  ['Р°РЅРёРјРёСЂСѓР№ С†РёРєР» С…РѕРґСЊР±С‹ РїРµСЂСЃРѕРЅР°Р¶Р°', ['blender-animation', 'blender-character-rigging']],
  ['РЅСѓР¶РµРЅ СЃРєРµР»РµС‚ Рё СЃРєРёРЅРЅРёРЅРі РґР»СЏ РіСѓРјР°РЅРѕРёРґР°', ['blender-character-rigging']],
  ['СЃРґРµР»Р°Р№ РјРёРјРёРєСѓ Р»РёС†Р° Рё shape keys', ['blender-facial-shapekeys']],
  ['СЌРєСЃРїРѕСЂС‚РёСЂСѓР№ РјРѕРґРµР»СЊ РІ FBX РґР»СЏ Unity', ['blender-export-pipelines']],
  ['РѕС‚СЂРµРЅРґРµСЂРё С‚СѓСЂРЅС‚РµР№Р±Р» СЃРѕ СЃС‚СѓРґРёР№РЅС‹Рј СЃРІРµС‚РѕРј', ['blender-rendering', 'blender-lighting-lookdev']],
  ['Р·Р°РїРµРєРё AO Рё РЅРѕСЂРјР°Р»Рё СЃ high poly', ['blender-texture-baking']],
  ['РґРѕР¶РґСЊ Рё СЃРЅРµРі РІ СЃС†РµРЅРµ, РїРѕРіРѕРґРЅС‹Рµ VFX', ['blender-weather-fx']],
  ['РѕРїС‚РёРјРёР·РёСЂСѓР№ РїРѕР»РёРіРѕРЅС‹ Рё LOD', ['blender-game-optimization']],
  ['РѕРґРµРЅСЊ РїРµСЂСЃРѕРЅР°Р¶Р° РІ РєСѓСЂС‚РєСѓ Рё С€С‚Р°РЅС‹', ['blender-clothing']],
  ['РіРµРѕРјРµС‚СЂРёС‡РµСЃРєРёРµ РЅРѕРґС‹ РґР»СЏ scatter РєР°РјРЅРµР№', ['blender-geometry-nodes']],
  ['СЃРѕР·РґР°Р№ РѕСЂСѓР¶РёРµ sci-fi СЃ hard surface', ['blender-hardsurface-modeling']],
  ['Р·Р°РєР°С‚РЅРѕРµ РѕСЃРІРµС‰РµРЅРёРµ РЅР° РїР»СЏР¶Рµ', ['blender-time-of-day', 'blender-lighting-lookdev']],
  ['РјРѕРЅС‚Р°Р¶ РІРёРґРµРѕ РІ Blender sequencer', ['blender-video-editing']],
  ['Blender Р°РґРґРѕРЅ СЃ РѕРїРµСЂР°С‚РѕСЂРѕРј Рё РїР°РЅРµР»СЊСЋ', ['blender-addon-development']],
  ['Anime toon shader СЃ outline', ['blender-stylized-npr']],
  ['РїРѕР»РЅС‹Р№ С†РёРєР» production ready Р°СЃСЃРµС‚Р°', ['blender-workflow-recipes']],
  ['rig a quadruped creature and make a walk cycle', ['blender-character-rigging', 'blender-animation']],
  ['bake normal maps for a gun', ['blender-texture-baking', 'blender-hardsurface-modeling']],
];

let routeFailures = 0;
for (const [q, expected] of queries) {
  const r = router.route(q);
  const got = new Set(r.order);
  const mandatoryOk = r.mandatory.length === 3;
  const missing = expected.filter((e) => !got.has(e));
  const ok = mandatoryOk && missing.length === 0;
  if (!ok) routeFailures++;
  check(`route: ${q.slice(0, 52)}`, ok, ok ? `${r.order.length} skills` : `missing=${missing.join(', ')} mandatory=${r.mandatory.length}`);
}
check('all 22 routes include mandatory set', routeFailures === 0, `${routeFailures} failures`);

// Progressive disclosure: route must not load all 29.
const r1 = router.route(queries[0][0]);
check('route is selective', r1.order.length <= 10, `${r1.order.length} selected`);
check('route explains choices', r1.selected.every((s) => s.reasons.length > 0) && !!r1.explanation);

const core = await engine.load('blender-core');
check('load full SKILL.md', core.content.length > 2000 && core.bytes > 2000, `bytes=${core.bytes}`);
const qa = await engine.load('blender-asset-qa');
check('asset-qa resources listed', qa.resources.some((r) => r.path.includes('scripts/qa_check.py')), `${qa.resources.length} resources`);

const res = await engine.resource('blender-asset-qa', 'scripts/qa_check.py');
check('read skill script', res.content.includes('def ') && res.bytes > 1000, `bytes=${res.bytes}`);

let traversalBlocked = false;
try { await engine.resource('blender-asset-qa', '../../../../Windows/win.ini'); } catch (e) { traversalBlocked = e.code === 'PATH_DENIED' || e.code === 'NOT_FOUND'; }
check('path traversal blocked', traversalBlocked);
let absBlocked = false;
try { await engine.resource('blender-asset-qa', 'C:\\Windows\\win.ini'); } catch (e) { absBlocked = e.code === 'PATH_DENIED'; }
check('absolute resource path blocked', absBlocked);

const many = await engine.loadMany(r1.order, { maxBytes: 400000 });
const loadedBytes = many.reduce((n, s) => n + (s.bytes || 0), 0);
check('preflight payload sized', loadedBytes > 10000 && loadedBytes < 600000, `${loadedBytes} bytes, ${many.filter((m) => !m.skipped).length} loaded`);

const reload = await engine.reload ? { skipped: true } : null;
const idx2 = await engine.ensureIndex({ force: true });
check('reindex stable', idx2.version === idx.version, `version=${idx2.version}`);

const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} passed`);
process.exit(failed.length ? 1 : 0);