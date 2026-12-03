"""Inspect or regenerate selected base-mesh UVs in a versioned copy; no live scene edit."""
import bpy,sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from ark_quality import req,ids,path,sha
from ark_uv_quality import uv_quality

def check(o,spec):
    m=o.data
    if not m.uv_layers.active:return {'pass':False,'reason':'missing UV'}
    m.calc_loop_triangles();uv=m.uv_layers.active
    coords=[[list(uv.uv[i].vector) for i in t.loops] for t in m.loop_triangles]
    if not coords:return {'pass':False,'reason':'empty mesh'}
    world=[o.matrix_world@v.co for v in m.vertices]
    areas=[(world[t.vertices[1]]-world[t.vertices[0]]).cross(world[t.vertices[2]]-world[t.vertices[0]]).length*.5 for t in m.loop_triangles]
    r=uv_quality(coords,areas if all(a>0 for a in areas) else None,texture_size=spec.get('texture_size',2048),max_pairs=spec.get('max_pairs',200000))
    r['geometry_degenerate_triangles']=sum(a<=0 for a in areas);r['pass']=r['pass'] and not r['geometry_degenerate_triangles'];return r

def run(spec,root):
    src=Path(bpy.data.filepath);req(src.is_file(),'saved blend required');before=sha(src)
    names=spec['objects'];ids(names);req(len(names)<=100,'object budget')
    obs=[bpy.data.objects.get(n) for n in names];req(all(o and o.type=='MESH' for o in obs),'exact mesh names')
    rep=path(root,spec['report']);req(not rep.exists(),'no overwrite')
    mode=spec.get('mode','audit');req(mode in ('audit','unwrap'),'mode')
    out=None
    if mode=='unwrap':
        out=path(root,spec['output']);req(out.suffix=='.blend' and not out.exists() and out!=rep,'versioned blend required')
        for o in obs:
            req(o.name in bpy.context.view_layer.objects and o.visible_get(),'visible mesh in active view layer required')
            if o.data.users>1:o.data=o.data.copy()
            # Preserve original UV layers; create a uniquely named new active layer.
            new=o.data.uv_layers.new(name='ARK060 Unwrap');o.data.uv_layers.active=new
            bpy.ops.object.select_all(action='DESELECT');o.select_set(True);bpy.context.view_layer.objects.active=o
            bpy.ops.object.mode_set(mode='EDIT');bpy.ops.mesh.select_all(action='SELECT');bpy.ops.uv.smart_project(island_margin=.025);bpy.ops.object.mode_set(mode='OBJECT')
    rows={o.name:check(o,spec) for o in obs};passed=all(v['pass'] for v in rows.values())
    req(sha(src)==before,'source changed')
    result={'pass':bool(passed),'source_sha256':before,'objects':rows,'scope':'base mesh active UV single tile per object; no cross-object shared-atlas checks; smart projection, not semantic seam optimization'}
    if out and passed:
        bpy.ops.wm.save_as_mainfile(filepath=str(out),copy=True);result['output_sha256']=sha(out)
    with rep.open('x',encoding='utf8') as f:json.dump(result,f,indent=2,allow_nan=False)
    print(json.dumps({'pass':result['pass'],'objects':len(rows),'output_sha256':result.get('output_sha256')}))
    if not passed:raise RuntimeError('UV gate failed; report saved')
if __name__=='__main__':
    p=Path(sys.argv[sys.argv.index('--')+1]).resolve();run(json.loads(p.read_text(encoding='utf-8-sig')),p.parent)
