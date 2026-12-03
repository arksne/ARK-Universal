// Native skill engine + router test (no mocks: reads the installed 28+1 skills)
import path from 'node:path';
import fs from 'node:fs';
import os from 'node:os';
import {execFileSync} from 'node:child_process';
import { SkillEngine } from '../src/skills/engine.js';
import { SkillRouter } from '../src/skills/router.js';

const config = {
  skills: {
    roots: [path.resolve(import.meta.dirname, '../../plugin/skills')],
    max_preflight_skills: 16,
  },
};

const results = [];
function check(name, ok, detail = '') {
  results.push({ name, ok, detail });
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? ' — ' + detail : ''}`);
}

const engine = new SkillEngine({ config });
const idx = await engine.ensureIndex({ force: true });
check('index skills', idx.count >= 29, `count=${idx.count} version=${idx.version}`);

const names = engine.list().map((e) => e.name);
for (const required of ['ark-blender-production', 'blender-core', 'blender-asset-qa', 'blender-character-rigging', 'blender-animation', 'blender-export-pipelines']) {
  check(`skill present: ${required}`, names.includes(required));
}
const withResources = engine.list().filter((e) => e.resources.length > 0);
check('portable wrapper catalog has no bundled upstream resources', withResources.length === 0, `${withResources.length} skills with scripts/references`);

const router = new SkillRouter(engine, config);
const queries = [
  ['Создай реалистичного волка-оборотня с шерстью, ригом и анимацией ходьбы для Roblox', ['blender-sculpting', 'blender-character-rigging', 'blender-animation', 'blender-hair-grooming', 'blender-export-pipelines']],
  ['сделать меч с PBR текстурой и запечь нормали', ['blender-hardsurface-modeling', 'blender-pbr-materials', 'blender-texture-baking']],
  ['замодель низкополигонального персонажа для мобильной игры', ['blender-retopology-uv', 'blender-character-rigging', 'blender-game-optimization']],
  ['создай каменный данж с процедурной растительностью', ['blender-environment-kits', 'blender-geometry-nodes']],
  ['анимируй цикл ходьбы персонажа', ['blender-animation', 'blender-character-rigging']],
  ['нужен скелет и скиннинг для гуманоида', ['blender-character-rigging']],
  ['сделай мимику лица и shape keys', ['blender-facial-shapekeys']],
  ['экспортируй модель в FBX для Unity', ['blender-export-pipelines']],
  ['отрендери турнтейбл со студийным светом', ['blender-rendering', 'blender-lighting-lookdev']],
  ['запеки AO и нормали с high poly', ['blender-texture-baking']],
  ['дождь и снег в сцене, погодные VFX', ['blender-weather-fx']],
  ['оптимизируй полигоны и LOD', ['blender-game-optimization']],
  ['одень персонажа в куртку и штаны', ['blender-clothing']],
  ['геометрические ноды для scatter камней', ['blender-geometry-nodes']],
  ['создай оружие sci-fi с hard surface', ['blender-hardsurface-modeling']],
  ['закатное освещение на пляже', ['blender-time-of-day', 'blender-lighting-lookdev']],
  ['монтаж видео в Blender sequencer', ['blender-video-editing']],
  ['Blender аддон с оператором и панелью', ['blender-addon-development']],
  ['Anime toon shader с outline', ['blender-stylized-npr']],
  ['полный цикл production ready ассета', ['blender-workflow-recipes']],
  ['rig a quadruped creature and make a walk cycle', ['blender-character-rigging', 'blender-animation']],
  ['bake normal maps for a gun', ['blender-texture-baking', 'blender-hardsurface-modeling']],
];

let routeFailures = 0;
for (const [q, expected] of queries) {
  const r = router.route(q);
  const got = new Set(r.order);
  const mandatoryOk = r.mandatory.length === 5 && r.missing.length === 0;
  const missing = expected.filter((e) => !got.has(e));
  const ok = mandatoryOk && missing.length === 0;
  if (!ok) routeFailures++;
  check(`route: ${q.slice(0, 52)}`, ok, ok ? `${r.order.length} skills` : `missing=${missing.join(', ')} mandatory=${r.mandatory.length}`);
}
check('all 22 routes include mandatory set', routeFailures === 0, `${routeFailures} failures`);

// Progressive disclosure: route must not load all 29.
const r1 = router.route(queries[0][0]);
check('route is selective', r1.order.length <= 16, `${r1.order.length} selected`);
check('route explains choices', r1.selected.every((s) => s.reasons.length > 0) && !!r1.explanation);

const core = await engine.load('blender-core');
check('load full portable wrapper', core.content.includes('Original EL4CTEO skill') && core.bytes>500, `bytes=${core.bytes}`);
const qa = await engine.load('blender-asset-qa');
check('QA wrapper points to original', qa.content.includes('EL4CTEO') && qa.resources.length===0);
let missingResource=false;
try{await engine.resource('blender-asset-qa','scripts/qa_check.py')}catch(e){missingResource=e.code==='NOT_FOUND'}
check('portable missing resource explicitly rejected',missingResource);
// Original resource assertions are retained against the actual pinned checkout,
// separate from the intentionally lightweight wrappers.
const upstream=process.env.ARK_TEST_UPSTREAM;
if(upstream){
  const revision=execFileSync('git',['-C',upstream,'rev-parse','HEAD'],{encoding:'utf8'}).trim();
  check('pinned upstream revision',revision==='e21818b3bc3a27aba73f516722ddc95d82f18854',revision);
  const original=new SkillEngine({config:{skills:{roots:[path.join(upstream,'skills')]}}});
  await original.ensureIndex();
  check('upstream skills expose resources',original.list().filter(e=>e.resources.length>0).length>=10);
  const origCore=await original.load('blender-core');
  check('upstream full core',origCore.content.length>2000 && origCore.bytes>2000);
  const origQa=await original.load('blender-asset-qa');
  check('upstream QA resources listed',origQa.resources.some(r=>r.path.includes('scripts/qa_check.py')));
  const res=await original.resource('blender-asset-qa','scripts/qa_check.py');
  check('upstream read skill script',res.content.includes('def ') && res.bytes>1000);
}else console.log('NOT_TESTED original upstream resource checks (set ARK_TEST_UPSTREAM)');
let traversalBlocked = false;
try { await engine.resource('blender-asset-qa', '../../../../Windows/win.ini'); } catch (e) { traversalBlocked = e.code === 'PATH_DENIED' || e.code === 'NOT_FOUND'; }
check('path traversal blocked', traversalBlocked);
let absBlocked = false;
try { await engine.resource('blender-asset-qa', 'C:\\Windows\\win.ini'); } catch (e) { absBlocked = e.code === 'PATH_DENIED'; }
check('absolute resource path blocked', absBlocked);

const many = await engine.loadMany(r1.order, { maxBytes: 400000 });
const loadedBytes = many.reduce((n, s) => n + (s.bytes || 0), 0);
check('preflight payload sized', loadedBytes > 0 && loadedBytes <= 400000, `${loadedBytes} bytes, ${many.filter((m) => !m.skipped).length} loaded`);

const reload = await engine.reload ? { skipped: true } : null;
const idx2 = await engine.ensureIndex({ force: true });
check('reindex stable', idx2.version === idx.version, `version=${idx2.version}`);

const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} passed`);
process.exit(failed.length ? 1 : 0);