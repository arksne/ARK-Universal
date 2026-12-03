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
  'blender-sculpting': [['СЃРєСѓР»СЊРїС‚', 4], ['Р»РµРїРє', 4], ['sculpt', 4], ['dynatopo', 2], ['multires', 2], ['РѕСЂРіР°РЅРёС‡', 2], ['organic', 2], ['РјРѕРЅСЃС‚СЂ', 2], ['monster', 2], ['СЃСѓС‰РµСЃС‚РІРѕ', 2], ['creature', 2], ['РІРѕР»Рє', 2], ['wolf', 2], ['РѕР±РѕСЂРѕС‚', 3], ['werewolf', 3], ['РґСЂР°РєРѕРЅ', 3], ['dragon', 3], ['Р·РІРµСЂ', 3], ['beast', 3], ['Р¶РёРІРѕС‚РЅ', 2], ['animal', 2], ['РїС‚РёС†', 2], ['bird', 2], ['СЂС‹Р±', 2], ['fish', 2]],
  'blender-retopology-uv': [['СЂРµС‚РѕРїРѕ', 4], ['retopo', 4], ['С‚РѕРїРѕР»РѕРі', 3], ['topology', 3], ['lowpoly', 3], ['low-poly', 3], ['low poly', 3], ['uv', 3], ['СЂР°Р·РІРµСЂС‚Рє', 2], ['СЂР°Р·РІС‘СЂС‚Рє', 2], ['unwrap', 2], ['РєРІР°РґС‹', 2], ['quad', 2]],
  'blender-character-rigging': [['СЂРёРі', 4], ['rig', 4], ['СЃРєРµР»РµС‚', 4], ['skeleton', 4], ['РєРѕСЃС‚', 3], ['bone', 3], ['Р°СЂРјР°С‚СѓСЂ', 3], ['armature', 3], ['СЃРєРёРЅРЅРёРЅРі', 3], ['skinning', 3], ['skin weight', 3], ['РІРµСЃ', 2], ['weight', 2], ['rigify', 3], ['ik', 2], ['fk', 1], ['РґРµС„РѕСЂРјР°С†', 2], ['deform', 2]],
  'blender-facial-shapekeys': [['Р»РёС†', 4], ['РјРёРјРёРє', 4], ['facial', 4], ['expression', 3], ['СЌРјРѕС†', 3], ['shape key', 4], ['shapekey', 4], ['С€РµР№РїРє', 3], ['blendshape', 4], ['РјРѕСЂС„', 2], ['mouth', 1], ['РіР»Р°Р·', 1], ['eye', 1]],
  'blender-animation': [['Р°РЅРёРјР°С†', 4], ['Р°РЅРёРјР°С†РёСЏ', 4], ['animation', 4], ['keyframe', 3], ['С†РёРєР»', 3], ['loop', 3], ['walk', 3], ['Р±РµРі', 2], ['run cycle', 3], ['РїСЂС‹Р¶', 2], ['jump', 2], ['С‚Р°РЅС†', 2], ['dance', 2], ['РїРѕС…РѕРґРє', 3], ['gait', 3], ['mocap', 3], ['nla', 2], ['idle', 3]],
  'blender-clothing': [['РѕРґРµР¶Рґ', 4], ['clothing', 4], ['clothes', 4], ['СЂСѓР±Р°С€Рє', 3], ['С€С‚Р°РЅС‹', 3], ['shirt', 3], ['pants', 3], ['РїР»Р°С‚СЊ', 3], ['dress', 3], ['РєСѓСЂС‚Рє', 2], ['jacket', 2], ['С‚РєР°РЅРµРІ', 2], ['garment', 3]],
  'blender-hair-grooming': [['РІРѕР»РѕСЃ', 4], ['hair', 4], ['fur', 4], ['РјРµС…', 4], ['С€РµСЂСЃС‚', 4], ['Р±РѕСЂРѕРґ', 3], ['beard', 3], ['Р±СЂРѕРІ', 2], ['eyebrow', 2], ['groom', 3]],
  'blender-hardsurface-modeling': [['РѕСЂСѓР¶Рё', 4], ['weapon', 4], ['РјРµС‡', 4], ['sword', 4], ['РєР»РёРЅРѕРє', 4], ['blade', 4], ['gun', 4], ['РїРёСЃС‚РѕР»РµС‚', 4], ['rifle', 4], ['С‚РµС…РЅРёРє', 2], ['vehicle', 3], ['РјР°С€РёРЅ', 2], ['Р±СЂРѕРЅСЏ', 3], ['armor', 3], ['hard surface', 4], ['hard-surface', 4], ['hardsurface', 4], ['РїСЂРѕРї', 2], ['prop', 2], ['СЂРѕР±РѕС‚', 3], ['robot', 3], ['РјРµС…Р°РЅ', 3], ['mech', 3]],
  'blender-pbr-materials': [['РјР°С‚РµСЂРёР°Р»', 4], ['material', 4], ['pbr', 4], ['С€РµР№РґРµСЂ', 3], ['shader', 3], ['principled', 2], ['РјРµС‚Р°Р»Р»', 2], ['metal', 2], ['roughness', 2], ['Р°Р»СЊР±РµРґРѕ', 2], ['albedo', 2]],
  'blender-texturing': [['С‚РµРєСЃС‚СѓСЂ', 4], ['texture', 4], ['РїРѕРєСЂР°СЃ', 3], ['painting', 3], ['РґРµРєР°Р»', 3], ['decal', 3], ['С‚СЂРёРјС€РёС‚', 3], ['trim sheet', 3], ['РїРѕРІСЂРµР¶РґРµРЅ', 2], ['wear', 2], ['РіСЂСЏР·', 2], ['dirt', 2]],
  'blender-texture-baking': [['Р·Р°РїРµС‡', 4], ['Р·Р°РїРµРє', 4], ['bake', 4], ['baking', 4], ['normal map', 4], ['normals', 3], ['normal', 2], ['РЅРѕСЂРјР°Р»', 3], ['РЅРѕСЂРјР°Р»РјР°Рї', 3], ['orm', 2], ['ao map', 3], [' ao ', 2], ['ambient occlusion', 3], ['high to low', 3], ['high-to-low', 3], ['high poly', 3], ['high-poly', 3]],
  'blender-environment-kits': [['РѕРєСЂСѓР¶РµРЅ', 4], ['environment', 4], ['Р»РѕРєР°С†', 3], ['level', 3], ['terrain', 4], ['РјРµСЃС‚РЅРѕСЃС‚', 4], ['Р»Р°РЅРґС€Р°С„С‚', 4], ['Р»РµСЃ', 3], ['forest', 3], ['РіРѕСЂРѕРґ', 3], ['city', 3], ['РїРµС‰РµСЂ', 3], ['cave', 3], ['РјРѕРґСѓР»СЊРЅ', 3], ['modular', 3], ['РґР°РЅР¶', 3], ['dungeon', 3]],
  'blender-geometry-nodes': [['geometry nodes', 4], ['geometry-nodes', 4], ['geonodes', 3], ['РіРµРѕРјРµС‚СЂРёС‡РµСЃРє', 3], ['РїСЂРѕС†РµРґСѓСЂРЅ', 3], ['procedural', 3], ['scatter', 3], ['РёРЅСЃС‚Р°РЅСЃ', 2], ['instance', 2], ['РЅРѕРґС‹', 1], ['node tree', 2]],
  'blender-lighting-lookdev': [['РѕСЃРІРµС‰', 4], ['lighting', 4], ['СЃРІРµС‚', 3], ['light', 2], ['СЃС‚СѓРґРё', 3], ['studio', 3], ['hdri', 3], ['lookdev', 3], ['look-dev', 3], ['С‚СЂРµС…С‚РѕС‡РµС‡РЅ', 3], ['three point', 3]],
  'blender-rendering': [['СЂРµРЅРґРµСЂ', 4], ['render', 4], ['С‚СѓСЂРЅС‚РµР№Р±Р»', 3], ['turntable', 3], ['РєР°РґСЂ', 2], ['eevee', 2], ['cycles', 2], ['preview', 2], ['РїСЂРµРІСЊСЋ', 2]],
  'blender-weather-fx': [['РґРѕР¶Рґ', 4], ['rain', 4], ['СЃРЅРµРі', 4], ['snow', 4], ['РїРѕРіРѕРґ', 4], ['weather', 4], ['С€С‚РѕСЂРј', 3], ['storm', 3], ['С‚СѓРјР°РЅ', 3], ['fog', 3], ['РјРѕР»РЅ', 3], ['lightning', 3], ['vfx', 3], ['СЌС„С„РµРєС‚', 2], ['effect', 2]],
  'blender-game-optimization': [['РѕРїС‚РёРјРёР·', 4], ['optimiz', 4], ['РїРѕР»РёРіРѕРЅ', 3], ['polycount', 4], ['lod', 4], ['Р±СЋРґР¶РµС‚', 3], ['budget', 3], ['РїСЂРѕРёР·РІРѕРґРёС‚РµР»СЊРЅ', 3], ['performance', 3], ['draw call', 3], ['С‚РµРєСЃРµР»', 2], ['texel', 2]],
  'blender-export-pipelines': [['СЌРєСЃРїРѕСЂС‚', 4], ['export', 4], ['fbx', 4], ['glb', 4], ['gltf', 4], ['roblox', 4], ['СЂРѕР±Р»РѕРєСЃ', 4], ['unity', 3], ['unreal', 3], ['godot', 3], ['usd', 3], ['РёРјРїРѕСЂС‚', 2], ['import', 2]],
  'blender-simulation': [['СЃРёРјСѓР»СЏС†', 4], ['simulation', 4], ['cloth sim', 4], ['С‚РєР°РЅСЊ', 3], ['cloth', 3], ['С„РёР·РёРє', 3], ['physics', 3], ['rigid body', 3], ['fluid', 3], ['Р¶РёРґРєРѕСЃС‚', 3], ['СЂР°Р·СЂСѓС€РµРЅ', 2], ['destruction', 2]],
  'blender-scene-setup': [['РєРѕР»Р»РµРєС†', 3], ['collection', 3], ['РёРјРµРЅРѕРІР°РЅ', 3], ['naming', 3], ['РµРґРёРЅРёС†', 2], ['units', 2], ['РјР°СЃС€С‚Р°Р± СЃС†РµРЅС‹', 3], ['scene setup', 3], ['asset library', 2], ['Р°СЃСЃРµС‚ Р±РёР±Р»РёРѕС‚РµРє', 2]],
  'blender-stylized-npr': [['СЃС‚РёР»РёР·', 4], ['stylized', 4], ['anime', 4], ['Р°РЅРёРјРµ', 4], ['toon', 4], ['cartoon', 3], ['РјСѓР»СЊС‚', 3], ['cel', 3], ['outline', 3], ['РєРѕРЅС‚СѓСЂ', 2]],
  'blender-time-of-day': [['РІСЂРµРјСЏ СЃСѓС‚РѕРє', 4], ['time of day', 4], ['Р·Р°РєР°С‚', 4], ['sunset', 4], ['СЂР°СЃСЃРІРµС‚', 4], ['dawn', 4], ['РЅРѕС‡СЊ', 3], ['night', 3], ['golden hour', 4], ['СЃСѓРјРµСЂРє', 3], ['dusk', 3]],
  'blender-video-editing': [['РІРёРґРµРѕ', 3], ['video edit', 4], ['РјРѕРЅС‚Р°Р¶', 3], ['sequencer', 3], ['nla strip', 2], ['С‚СЂРµРє', 1], ['tracking', 2], ['С‚СЂРµРєРёРЅРі', 2]],
  'blender-pipeline-automation': [['РїР°РєРµС‚РЅ', 4], ['batch', 4], ['pipeline', 3], ['РєРѕРЅРІРµР№РµСЂ', 3], ['Р°РІС‚РѕРјР°С‚РёР·Р°С†', 3], ['automation', 3], ['headless', 3], ['ci', 2]],
  'blender-addon-development': [['Р°РґРґРѕРЅ', 4], ['addon', 4], ['extension', 3], ['РїР»Р°РіРёРЅ blender', 4], ['blender addon', 4], ['operator', 2], ['panel', 1]],
  'blender-workflow-recipes': [['РїРѕР»РЅС‹Р№ С†РёРєР»', 4], ['workflow', 3], ['СЃ РЅСѓР»СЏ', 3], ['complete asset', 3], ['production ready', 3], ['РіРѕС‚РѕРІР°СЏ РјРѕРґРµР»СЊ', 3]],
};

const COMBOS = [
  { id: 'character', patterns: ['РїРµСЂСЃРѕРЅР°Р¶', 'character', 'СЃСѓС‰РµСЃС‚РІРѕ', 'creature', 'РјРѕРЅСЃС‚СЂ', 'monster', 'hero', 'npc', 'Р¶РёРІРѕС‚РЅ', 'animal', 'Р·РІРµСЂ', 'beast', 'РІРѕР»Рє', 'wolf', 'РѕР±РѕСЂРѕС‚', 'werewolf', 'РґСЂР°РєРѕРЅ', 'dragon', 'РїС‚РёС†', 'bird', 'СЂС‹Р±', 'fish', 'РєРѕС‚', 'cat', 'РїС‘СЃ', 'dog', 'Р»РёСЃ', 'fox', 'РјРµРґРІРµРґ', 'bear'], skills: [['blender-sculpting', 3], ['blender-retopology-uv', 3], ['blender-pbr-materials', 2], ['blender-character-rigging', 3], ['blender-facial-shapekeys', 2], ['blender-game-optimization', 2]], reason: 'organic character/creature production set' },
  { id: 'weapon', patterns: ['РѕСЂСѓР¶Рё', 'weapon', 'РјРµС‡', 'sword', 'gun', 'РїРёСЃС‚РѕР»РµС‚', 'rifle', 'armor', 'Р±СЂРѕРЅСЏ', 'vehicle', 'РјР°С€РёРЅ', 'robot', 'СЂРѕР±РѕС‚', 'mech', 'С‚РµС…РЅРёРє'], skills: [['blender-hardsurface-modeling', 3], ['blender-pbr-materials', 2], ['blender-texturing', 2], ['blender-texture-baking', 1]], reason: 'hard-surface / weapon production set' },
  { id: 'environment', patterns: ['РѕРєСЂСѓР¶РµРЅ', 'environment', 'Р»РѕРєР°С†', 'level', 'terrain', 'Р»Р°РЅРґС€Р°С„С‚', 'Р»РµСЃ', 'forest', 'РіРѕСЂРѕРґ', 'city', 'РїРµС‰РµСЂ', 'cave', 'РґР°РЅР¶', 'dungeon'], skills: [['blender-environment-kits', 3], ['blender-geometry-nodes', 2], ['blender-lighting-lookdev', 1], ['blender-game-optimization', 1]], reason: 'world/environment production set' },
  { id: 'animation', patterns: ['Р°РЅРёРјР°С†', 'animation', 'walk', 'Р±РµРі', 'run cycle', 'С†РёРєР»', 'loop', 'С‚Р°РЅС†', 'dance', 'idle', 'РїСЂС‹Р¶', 'jump'], skills: [['blender-character-rigging', 2], ['blender-animation', 4], ['blender-simulation', 1]], reason: 'animation production set (rig + motion)' },
  { id: 'roblox', patterns: ['roblox', 'СЂРѕР±Р»РѕРєСЃ', 'r15', 'r6'], skills: [['blender-export-pipelines', 4], ['blender-game-optimization', 3], ['blender-character-rigging', 1], ['blender-animation', 1]], reason: 'Roblox delivery: export pipeline + game budgets' },
  { id: 'stylized', patterns: ['Р°РЅРёРјРµ', 'anime', 'toon', 'cel', 'СЃС‚РёР»РёР·', 'stylized', 'cartoon', 'РјСѓР»СЊС‚'], skills: [['blender-stylized-npr', 3], ['blender-pbr-materials', 1]], reason: 'stylized/NPR look' },
];

function normalize(q) {
  return String(q || '')
    .toLowerCase()
    .replace(/С‘/g, 'Рµ')
    .replace(/[^\p{L}\p{N}\s._-]+/gu, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

export class SkillRouter {
  constructor(engine, config = {}) {
    this.engine = engine;
    this.maxSkills = Number(config.skills?.max_preflight_skills) || 10;
    this.mandatory = MANDATORY;
  }

  _has(text, patterns) {
    return patterns.some((p) => text.includes(p));
  }

  route(query, { maxSkills = null } = {}) {
    if (typeof query !== 'string' || !query.trim()) throw err('INVALID_PARAMS', 'query must be a non-empty string');
    const text = normalize(query);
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

    for (const [skill, patterns] of Object.entries(KEYWORDS)) {
      for (const [pat, weight] of patterns) {
        if (text.includes(pat)) add(skill, weight, `matched "${pat}"`);
      }
    }

    const firedCombos = [];
    for (const combo of COMBOS) {
      if (!this._has(text, combo.patterns)) continue;
      firedCombos.push(combo.id);
      for (const [skill, weight] of combo.skills) add(skill, weight, combo.reason);
    }

    // Dependencies (transitive), added with the dependent's score.
    const depsToAdd = [];
    for (const [name, score] of scores.entries()) {
      for (const dep of DEPS[name] || []) depsToAdd.push([dep, Math.max(1, score - 1), name]);
    }
    for (const [dep, score, by] of depsToAdd) add(dep, score, `dependency of ${by}`);

    // Mandatory set is always present (if installed), even for a generic request.
    const mandatory = [];
    for (const m of this.mandatory) {
      if (!installed.has(m.name)) continue;
      mandatory.push({ name: m.name, reason: m.reason });
      scores.set(m.name, (scores.get(m.name) || 0) + 100);
      reasons.set(m.name, [m.reason]);
    }
    // Master gate depends on core+qa conceptually; order is handled below.

    const missing = this.mandatory.filter((m) => !installed.has(m.name)).map((m) => m.name);

    const specialized = [...scores.entries()]
      .filter(([name]) => !mandatory.some((m) => m.name === name))
      .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
      .slice(0, Math.max(0, (Number(maxSkills) || this.maxSkills) - mandatory.length));

    const selected = [
      ...mandatory.map((m) => ({ name: m.name, score: 100, required: true, reasons: [m.reason] })),
      ...specialized.map(([name, score]) => ({ name, score, required: false, reasons: reasons.get(name) || ['selected by task context'] })),
    ];

    const order = selected.map((s) => s.name);
    const categories = [...new Set(order.map((n) => this.engine.get(n).category))];
    const plan = [
      'Read the mandatory skills above before touching Blender.',
      'Inspect the current scene (read-only) and confirm the target asset and constraints.',
      `Build with: ${order.filter((n) => !this.mandatory.some((m) => m.name === n)).join(', ') || 'scene setup / modeling tools'}.`,
      'Run geometry/material checks, then render front/side/back/three-quarter views and THE MODEL MUST LOOK AT THEM before approving.',
      'Fix defects, re-check, then export and reimport for validation.',
      'Call blender_finish only with every required gate passing.',
    ];

    return {
      query,
      normalized: text,
      combos: firedCombos,
      mandatory,
      selected,
      order,
      categories,
      missing,
      plan,
      explanation: `Selected ${order.length} skills: ${mandatory.length} mandatory, ${specialized.length} specialized${firedCombos.length ? ` (intents: ${firedCombos.join(', ')})` : ''}.`,
    };
  }
}