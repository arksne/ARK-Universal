"""Add initial Smart UV maps to a versioned copy; never overwrite an input. Not an artist UV solution."""
import bpy,sys,json,math,hashlib
from pathlib import Path
def req(ok,msg):
    if not ok:raise ValueError(msg)
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def run(spec,root):
    source=Path(bpy.data.filepath).resolve();req(source.is_file(),'saved source required')
    output=(root/spec['output']).resolve();report=(root/spec['report']).resolve()
    req(output.is_relative_to(root) and report.is_relative_to(root) and output.suffix=='.blend' and report.suffix=='.json' and output!=source and not output.exists() and not report.exists(),'versioned outputs required')
    old=sha(source);collection=bpy.data.collections.get(spec['collection']);req(collection is not None,'missing collection')
    candidates=[o for o in collection.all_objects if o.type=='MESH' and not o.data.uv_layers]
    req(len(candidates)<=int(spec.get('max_objects',1000))<=2000,'object budget')
    if bpy.context.object and bpy.context.object.mode!='OBJECT':bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.object.select_all(action='DESELECT')
    angle=math.radians(float(spec.get('angle_deg',66)));margin=float(spec.get('margin',.01))
    req(0<angle<=math.pi/2 and 0<=margin<=.1,'unwrap parameters')
    done=[];failed=[]
    for ob in candidates:
        if ob.hide_get() or ob.hide_viewport or ob.name not in bpy.context.view_layer.objects:failed.append({'object':ob.name,'error':'not editable in current view layer'});continue
        # split shared mesh before unwrap, preserve all geometry and animation.
        if ob.data.users>1:ob.data=ob.data.copy()
        ob.data.uv_layers.new(name='ARK initial UV')
        bpy.context.view_layer.objects.active=ob;ob.select_set(True)
        try:
            bpy.ops.object.mode_set(mode='EDIT');bpy.ops.mesh.select_all(action='SELECT')
            status=bpy.ops.uv.smart_project(angle_limit=angle,island_margin=margin)
            bpy.ops.object.mode_set(mode='OBJECT')
            uv=ob.data.uv_layers.active
            coords=[tuple(x.vector) for x in uv.uv]
            req('FINISHED' in status and coords and all(math.isfinite(v) and -.001<=v<=1.001 for x in coords for v in x),'invalid generated UV')
            done.append(ob.name)
        except Exception as e:
            if ob.mode!='OBJECT':bpy.ops.object.mode_set(mode='OBJECT')
            if ob.data.uv_layers.active:ob.data.uv_layers.remove(ob.data.uv_layers.active)
            failed.append({'object':ob.name,'error':str(e)})
        finally:ob.select_set(False)
    remaining=[o.name for o in collection.all_objects if o.type=='MESH' and not o.data.uv_layers]
    result={'pass':not failed and not remaining,'source_sha256':old,'generated':len(done),'failed':failed,'remaining_missing':remaining,'scope':'initial per-mesh Smart UV projection; no overlap, seam, texel density, atlas or visual texture acceptance'}
    req(sha(source)==old,'source changed')
    if result['pass']:
        bpy.ops.wm.save_as_mainfile(filepath=str(output),copy=True);result['output_sha256']=sha(output)
    with report.open('x',encoding='utf8') as f:json.dump(result,f,indent=2)
    print(json.dumps(result))
    if not result['pass']:raise RuntimeError('UV gate failed; original preserved')
if __name__=='__main__':
    p=Path(sys.argv[sys.argv.index('--')+1]).resolve();run(json.loads(p.read_text(encoding='utf-8-sig')),p.parent)
