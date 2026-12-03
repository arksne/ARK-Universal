// Universal PC MCP - 3D task router (RU/EN intent -> mandatory + specialized skills)
import { err } from '../core/util.js';

const MANDATORY = [
  { name: 'ark-blender-production', reason: 'Master production workflow: mandatory for every Blender/3D task.' },
  { name: 'blender-core', reason: 'Execution model for bpy, context, locale-safe API use and verification.' },
  { name: 'blender-asset-qa', reason: 'Mandatory review gate: no asset is delivered without QA.' },
];

const DEPS = {
  'blender-asset-qa': ['blender-core'],
  'blender-character-rigging': ['blender-core', 'blender-asset-qa'],
  'blender-facial-shapekeys': ['blender-character-rigging'],
  'blender-animation': ['blender-character-rigging'],
  'blender-clothing': ['blender-character-rigging', 'blender-asset-qa'],
  'blender-retopology-uv': ['blender-core'],
  'blender-sculpting': ['blender-core'],
  'blender-pbr-materials': ['blender-core'],
  'blender-texturing': ['blender-pbr-materials'],
  'blender-texture-baking': ['blender-texturing'],
  'blender-environment-kits': ['blender-core'],
  'blender-geometry-nodes': ['blender-core'],
  'blender-weather-fx': ['blender-geometry-nodes'],
  'blender-hair-grooming': ['blender-core'],
  'blender-export-pipelines': ['blender-game-optimization', 'blender-asset-qa'],
  'blender-game-optimization': ['blender-asset-qa'],
  'blender-rendering': ['blender-lighting-lookdev'],
  'blender-lighting-lookdev': ['blender-core'],
  'blender-hardsurface-modeling': ['blender-core'],
  'blender-simulation': ['blender-animation'],
  'blender-stylized-npr': ['blender-pbr-materials'],
  'blender-time-of-day': ['blender-lighting-lookdev'],
  'blender-video-editing': [],
  'blender-addon-development': ['blender-core'],
  'blender-pipeline-automation': ['blender-core'],
  'blender-scene-setup': ['blender-core'],
  'blender-workflow-recipes': [],
};

// [pattern, weight]; patterns are matched as lowercase substrings (RU stems + EN words).
const KEYWORDS = {
  'blender-sculpting': [['скульпт', 4], ['лепк', 4], ['sculpt', 4], ['dynatopo', 2], ['multires', 2], ['органич', 2], ['organic', 2], ['монстр', 2], ['monster', 2], ['существо', 2], ['creature', 2], ['волк', 2], ['wolf', 2], ['оборот', 3], ['werewolf', 3], ['дракон', 3], ['dragon', 3], ['звер', 3], ['beast', 3], ['животн', 2], ['animal', 2], ['птиц', 2], ['bird', 2], ['рыб', 2], ['fish', 2]],
  'blender-retopology-uv': [['ретопо', 4], ['retopo', 4], ['тополог', 3], ['topology', 3], ['lowpoly', 3], ['низкополигон', 4], ['low-poly', 3], ['low poly', 3], ['uv', 3], ['развертк', 2], ['развёртк', 2], ['unwrap', 2], ['квады', 2], ['quad', 2]],
  'blender-character-rigging': [['риг', 4], ['rig', 4], ['скелет', 4], ['skeleton', 4], ['кост', 3], ['bone', 3], ['арматур', 3], ['armature', 3], ['скиннинг', 3], ['skinning', 3], ['skin weight', 3], ['вес', 2], ['weight', 2], ['rigify', 3], ['ik', 2], ['fk', 1], ['деформац', 2], ['deform', 2]],
  'blender-facial-shapekeys': [['лиц', 4], ['мимик', 4], ['facial', 4], ['expression', 3], ['эмоц', 3], ['shape key', 4], ['shapekey', 4], ['шейпк', 3], ['blendshape', 4], ['морф', 2], ['mouth', 1], ['глаз', 1], ['eye', 1]],
  'blender-animation': [['анимац', 4], ['анимир', 4], ['ходьб', 3], ['animation', 4], ['keyframe', 3], ['цикл', 3], ['loop', 3], ['walk', 3], ['бег', 2], ['run cycle', 3], ['прыж', 2], ['jump', 2], ['танц', 2], ['dance', 2], ['походк', 3], ['gait', 3], ['mocap', 3], ['nla', 2], ['idle', 3]],
  'blender-clothing': [['одежд', 4], ['clothing', 4], ['clothes', 4], ['рубашк', 3], ['штаны', 3], ['shirt', 3], ['pants', 3], ['плать', 3], ['dress', 3], ['куртк', 2], ['jacket', 2], ['тканев', 2], ['garment', 3]],
  'blender-hair-grooming': [['волос', 4], ['hair', 4], ['fur', 4], ['мех', 4], ['шерст', 4], ['бород', 3], ['beard', 3], ['бров', 2], ['eyebrow', 2], ['groom', 3]],
  'blender-hardsurface-modeling': [['оружи', 4], ['weapon', 4], ['меч', 4], ['sword', 4], ['клинок', 4], ['blade', 4], ['gun', 4], ['пистолет', 4], ['rifle', 4], ['техник', 2], ['vehicle', 3], ['машин', 2], ['броня', 3], ['armor', 3], ['hard surface', 4], ['hard-surface', 4], ['hardsurface', 4], ['проп', 2], ['prop', 2], ['робот', 3], ['robot', 3], ['механ', 3], ['mech', 3]],
  'blender-pbr-materials': [['материал', 4], ['material', 4], ['pbr', 4], ['шейдер', 3], ['shader', 3], ['principled', 2], ['металл', 2], ['metal', 2], ['roughness', 2], ['альбедо', 2], ['albedo', 2]],
  'blender-texturing': [['текстур', 4], ['texture', 4], ['покрас', 3], ['painting', 3], ['декал', 3], ['decal', 3], ['тримшит', 3], ['trim sheet', 3], ['поврежден', 2], ['wear', 2], ['гряз', 2], ['dirt', 2]],
  'blender-texture-baking': [['запеч', 4], ['запек', 4], ['bake', 4], ['baking', 4], ['normal map', 4], ['normals', 3], ['normal', 2], ['нормал', 3], ['нормалмап', 3], ['orm', 2], ['ao map', 3], [' ao ', 2], ['ambient occlusion', 3], ['high to low', 3], ['high-to-low', 3], ['high poly', 3], ['high-poly', 3]],
  'blender-environment-kits': [['окружен', 4], ['environment', 4], ['локац', 3], ['level', 3], ['terrain', 4], ['местност', 4], ['ландшафт', 4], ['лес', 3], ['forest', 3], ['город', 3], ['city', 3], ['пещер', 3], ['cave', 3], ['модульн', 3], ['modular', 3], ['данж', 3], ['dungeon', 3]],
  'blender-geometry-nodes': [['geometry nodes', 4], ['geometry-nodes', 4], ['geonodes', 3], ['геометрическ', 3], ['процедурн', 3], ['procedural', 3], ['scatter', 3], ['инстанс', 2], ['instance', 2], ['ноды', 1], ['node tree', 2]],
  'blender-lighting-lookdev': [['освещ', 4], ['lighting', 4], ['свет', 3], ['light', 2], ['студи', 3], ['studio', 3], ['hdri', 3], ['lookdev', 3], ['look-dev', 3], ['трехточечн', 3], ['three point', 3]],
  'blender-rendering': [['рендер', 4], ['render', 4], ['турнтейбл', 3], ['turntable', 3], ['кадр', 2], ['eevee', 2], ['cycles', 2], ['preview', 2], ['превью', 2]],
  'blender-weather-fx': [['дожд', 4], ['rain', 4], ['снег', 4], ['snow', 4], ['погод', 4], ['weather', 4], ['шторм', 3], ['storm', 3], ['туман', 3], ['fog', 3], ['молн', 3], ['lightning', 3], ['vfx', 3], ['эффект', 2], ['effect', 2]],
  'blender-game-optimization': [['оптимиз', 4], ['optimiz', 4], ['полигон', 3], ['polycount', 4], ['lod', 4], ['бюджет', 3], ['budget', 3], ['производительн', 3], ['performance', 3], ['draw call', 3], ['тексел', 2], ['texel', 2]],
  'blender-export-pipelines': [['экспорт', 4], ['export', 4], ['fbx', 4], ['glb', 4], ['gltf', 4], ['roblox', 4], ['роблокс', 4], ['unity', 3], ['unreal', 3], ['godot', 3], ['usd', 3], ['импорт', 2], ['import', 2]],
  'blender-simulation': [['симуляц', 4], ['simulation', 4], ['cloth sim', 4], ['ткань', 3], ['cloth', 3], ['физик', 3], ['physics', 3], ['rigid body', 3], ['fluid', 3], ['жидкост', 3], ['разрушен', 2], ['destruction', 2]],
  'blender-scene-setup': [['коллекц', 3], ['collection', 3], ['именован', 3], ['naming', 3], ['единиц', 2], ['units', 2], ['масштаб сцены', 3], ['scene setup', 3], ['asset library', 2], ['ассет библиотек', 2]],
  'blender-stylized-npr': [['стилиз', 4], ['stylized', 4], ['anime', 4], ['аниме', 4], ['toon', 4], ['cartoon', 3], ['мульт', 3], ['cel', 3], ['outline', 3], ['контур', 2]],
  'blender-time-of-day': [['время суток', 4], ['time of day', 4], ['закат', 4], ['sunset', 4], ['рассвет', 4], ['dawn', 4], ['ночь', 3], ['night', 3], ['golden hour', 4], ['сумерк', 3], ['dusk', 3]],
  'blender-video-editing': [['видео', 3], ['video edit', 4], ['монтаж', 3], ['sequencer', 3], ['nla strip', 2], ['трек', 1], ['tracking', 2], ['трекинг', 2]],
  'blender-pipeline-automation': [['пакетн', 4], ['batch', 4], ['pipeline', 3], ['конвейер', 3], ['автоматизац', 3], ['automation', 3], ['headless', 3], ['ci', 2]],
  'blender-addon-development': [['аддон', 4], ['addon', 4], ['extension', 3], ['плагин blender', 4], ['blender addon', 4], ['operator', 2], ['panel', 1]],
  'blender-workflow-recipes': [['полный цикл', 4], ['workflow', 3], ['с нуля', 3], ['complete asset', 3], ['production ready', 3], ['готовая модель', 3]],
};

const COMBOS = [
  { id: 'character', patterns: ['персонаж', 'character', 'существо', 'creature', 'монстр', 'monster', 'hero', 'npc', 'животн', 'animal', 'звер', 'beast', 'волк', 'wolf', 'оборот', 'werewolf', 'дракон', 'dragon', 'птиц', 'bird', 'рыб', 'fish', 'кот', 'cat', 'пёс', 'dog', 'лис', 'fox', 'медвед', 'bear'], skills: [['blender-sculpting', 3], ['blender-retopology-uv', 3], ['blender-pbr-materials', 2], ['blender-character-rigging', 3], ['blender-facial-shapekeys', 2], ['blender-game-optimization', 2]], reason: 'organic character/creature production set' },
  { id: 'weapon', patterns: ['оружи', 'weapon', 'меч', 'sword', 'gun', 'пистолет', 'rifle', 'armor', 'броня', 'vehicle', 'машин', 'robot', 'робот', 'mech', 'техник'], skills: [['blender-hardsurface-modeling', 3], ['blender-pbr-materials', 2], ['blender-texturing', 2], ['blender-texture-baking', 1]], reason: 'hard-surface / weapon production set' },
  { id: 'environment', patterns: ['окружен', 'environment', 'локац', 'level', 'terrain', 'ландшафт', 'лес', 'forest', 'город', 'city', 'пещер', 'cave', 'данж', 'dungeon'], skills: [['blender-environment-kits', 3], ['blender-geometry-nodes', 2], ['blender-lighting-lookdev', 1], ['blender-game-optimization', 1]], reason: 'world/environment production set' },
  { id: 'animation', patterns: ['анимац', 'анимир', 'animation', 'ходьб', 'walk', 'бег', 'run cycle', 'цикл', 'loop', 'танц', 'dance', 'idle', 'прыж', 'jump'], skills: [['blender-character-rigging', 2], ['blender-animation', 4], ['blender-simulation', 1]], reason: 'animation production set (rig + motion)' },
  { id: 'roblox', patterns: ['roblox', 'роблокс', 'r15', 'r6'], skills: [['blender-export-pipelines', 4], ['blender-game-optimization', 3], ['blender-character-rigging', 1], ['blender-animation', 1]], reason: 'Roblox delivery: export pipeline + game budgets' },
  { id: 'stylized', patterns: ['аниме', 'anime', 'toon', 'cel', 'стилиз', 'stylized', 'cartoon', 'мульт'], skills: [['blender-stylized-npr', 3], ['blender-pbr-materials', 1]], reason: 'stylized/NPR look' },
];

function normalize(q) {
  return String(q || '')
    .normalize('NFKC')
    .toLowerCase()
    .replace(/ё/g, 'е')
    .replace(/[^\p{L}\p{N}\s._-]+/gu, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

function matches(text, pattern) {
  const p = normalize(pattern);
  if (!p) return false;
  if (/^[a-z0-9]+$/u.test(p)) return text.split(/[^\p{L}\p{N}]+/u).includes(p);
  return text.includes(p);
}

const DOMAIN_RULES = {
  engineering: ['python','javascript','typescript','luau','code','coding','debug','bug','repository','refactor','api','script','код','скрипт','отлад','ошибк','рефактор','репозитор','программир'],
  research: ['research','sources','papers','literature','compare evidence','исслед','научн','источник','стать'],
  data: ['sql','dataset','duckdb','csv','statistics','data analysis','данн','статистик','таблиц'],
  roblox: ['roblox','luau','роблокс'],
};
const THREE_D = ['blender','блендер','3d','mesh','меш','dragon','дракон','creature','существ','персонаж','character','animation','анимац','анимир','sculpt','скульпт','риг','rig','skeleton','скелет','render','рендер','fbx','gltf','modeling','моделир','замодел','uv','pbr','текстур','texture','geometry nodes','геометрические ноды','scatter','walk cycle','hair','шерст','волк','оборот','меч','оружи','sword','gun','weapon','одежд','clothing','данж','environment','terrain','vfx','lod','shape keys','shape key','bake','high poly','запеч','запек','toon','anime','sequencer','production ready','освещ','турнтейбл','lowpoly','низкополигон','полиго','погод','дожд','закат','мимик','full cycle','quadruped','модел','asset','ассет','geonodes','hard surface'];
const GENERAL = [
  {name:'ark-master-router',reason:'Project preflight and general task routing'},
  {name:'ark-verification',reason:'Evidence-based verification'},
];
const DOMAIN_SKILLS = {
  engineering: ['ark-engineering','ark-debugging','ark-code-intelligence'],
  research: ['ark-research','ark-deep-research'],
  data: ['ark-data-intelligence'],
  roblox: ['ark-roblox-pipeline'],
};

export class SkillRouter {
  constructor(engine, config = {}) {
    this.engine = engine;
    this.maxSkills = Number(config.skills?.max_preflight_skills) || 10;
    this.mandatory = MANDATORY;
  }

  _has(text, patterns) {
    return patterns.some((p) => matches(text,p));
  }

  route(query, { maxSkills = null, domain = null } = {}) {
    if (typeof query !== 'string' || !query.trim()) throw err('INVALID_PARAMS', 'query must be a non-empty string');
    const text = normalize(query);
    const domains = Object.entries(DOMAIN_RULES).filter(([,p])=>this._has(text,p)).map(([k])=>k);
    if (domain && !['3d',...Object.keys(DOMAIN_RULES),'general'].includes(domain)) throw err('INVALID_PARAMS','Unknown domain');
    if (domain && !domains.includes(domain)) domains.push(domain);
    const explicit3d = this._has(text,['blender','блендер','3d','mesh','меш','fbx','gltf','dragon','дракон','sculpt','скульпт','rig','риг','pbr','uv','geometry nodes','геометрические ноды']);
    const is3d = domain==='3d' || explicit3d || (!domains.includes('engineering') && this._has(text,THREE_D));
    if (is3d && !domains.includes('3d')) domains.push('3d');
    if (!domains.length) domains.push('general');
    const installed = new Set(this.engine.list().map((e) => e.name));
    const scores = new Map();
    const reasons = new Map();

    const add = (name, score, reason) => {
      if (!installed.has(name)) return;
      scores.set(name, (scores.get(name) || 0) + score);
      if (!reasons.has(name)) reasons.set(name, []);
      const list = reasons.get(name);
      if (!list.includes(reason)) list.push(reason);
    };

    for (const [skill, patterns] of (is3d ? Object.entries(KEYWORDS) : [])) {
      for (const [pat, weight] of patterns) {
        if (matches(text,pat)) add(skill, weight, `matched "${pat}"`);
      }
    }

    const firedCombos = [];
    for (const combo of (is3d ? COMBOS : [])) {
      if (!this._has(text, combo.patterns)) continue;
      firedCombos.push(combo.id);
      for (const [skill, weight] of combo.skills) add(skill, weight, combo.reason);
    }

    for (const d of domains) for (const skill of DOMAIN_SKILLS[d] || []) add(skill,20,'domain: '+d);
    const mandatorySet = is3d ? [...GENERAL,...this.mandatory] : GENERAL;
    // Mandatory and dependencies are never silently truncated. Select complete bundles
    // in rank order, with a deterministic dependency-first traversal.
    const missing = new Set();
    const mandatory = mandatorySet.filter(m => {
      if (!installed.has(m.name)) { missing.add(m.name); return false; }
      return true;
    });
    const limit = maxSkills ?? this.maxSkills;
    if (!Number.isInteger(limit) || limit < 1 || limit > 110) throw err('INVALID_PARAMS','maxSkills must be 1..110');
    if (limit < mandatorySet.length) throw err('INVALID_PARAMS','maxSkills below mandatory count '+mandatorySet.length);
    const order = [];
    const selectedNames = new Set();
    const closure = (name, visiting=new Set(), done=new Set()) => {
      if (visiting.has(name)) throw err('SKILL_DEPENDENCY_CYCLE', name);
      if (done.has(name)) return [];
      if (!installed.has(name)) { missing.add(name); return null; }
      visiting.add(name);
      const result=[];
      for (const dep of DEPS[name] || []) {
        const part=closure(dep,visiting,done);
        if (part===null) { visiting.delete(name); return null; }
        result.push(...part);
      }
      visiting.delete(name);done.add(name);result.push(name);
      return result;
    };
    const addBundle = name => {
      const deps=closure(name);
      if(deps===null)return false;
      const pending=deps.filter(n=>!selectedNames.has(n));
      if(order.length+pending.length>limit)return false;
      for(const n of pending){selectedNames.add(n);order.push(n);}
      return true;
    };
    for(const m of mandatory) if(!addBundle(m.name)) missing.add(m.name);
    for(const [name] of [...scores.entries()].sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0]))) addBundle(name);
    const selected=order.map(name=>{
      const m=mandatory.find(x=>x.name===name);
      return {name,score:m?100:scores.get(name)||1,required:!!m,reasons:m?[m.reason]:reasons.get(name)||['required dependency']};
    });
    const specialized=selected.filter(s=>!s.required);
    const categories = [...new Set(order.map((n) => this.engine.get(n).category))];
    const plan = is3d ? [
      'Read the mandatory skills above before touching Blender.',
      'Inspect the current scene (read-only) and confirm the target asset and constraints.',
      `Build with: ${order.filter((n) => !this.mandatory.some((m) => m.name === n)).join(', ') || 'scene setup / modeling tools'}.`,
      'Run geometry/material checks, then render front/side/back/three-quarter views and THE MODEL MUST LOOK AT THEM before approving.',
      'Fix defects, re-check, then export and reimport for validation.',
      'Verify through supported actual QA routes; do not claim unavailable tools.',
    ] : ['Read project instructions and selected skills.','Inspect inputs and constraints.','Execute the scoped task and independently verify results.'];

    return {
      query,
      normalized: text,
      domains,
      combos: firedCombos,
      mandatory,
      selected,
      order,
      categories,
      missing: [...missing].sort(),
      plan,
      explanation: `Selected ${order.length} skills: ${mandatory.length} mandatory, ${specialized.length} specialized${firedCombos.length ? ` (intents: ${firedCombos.join(', ')})` : ''}.`,
    };
  }
}