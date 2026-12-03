"""Versioned feature assembly from explicit positions, orientations, materials and bone attachments."""
import bpy,bmesh,sys,json
from pathlib import Path
from mathutils import Vector
sys.path.insert(0,str(Path(__file__).resolve().parent))
from ark_quality import req,path,sha,arr
from ark_features import TEMPLATES
from ark_blender import mesh_report

def run(spec,root):
    source=Path(bpy.data.filepath);req(source.is_file(),'saved input');before=sha(source)
    out=path(root,spec['output']);report=path(root,spec['report']);req(out.suffix=='.blend' and not out.exists() and not report.exists(),'versioned output required')
    c=bpy.data.collections.get(spec['collection']);req(c is not None,'collection missing')
    s=bpy.context.scene;s.frame_set(spec.get('rest_frame',1));bpy.context.view_layer.update()
    rows=spec['features'];req(isinstance(rows,list) and 0<len(rows)<=2000,'feature budget')
    names=[r['name'] for r in rows];req(len(names)==len(set(names)) and all(n not in bpy.data.objects for n in names),'unique new names required')
    obs=[]
    for r in rows:
        kind=r['template'];req(kind in TEMPLATES,'unknown feature template')
        v,f=TEMPLATES[kind](**r['parameters']);me=bpy.data.meshes.new(r['name']);me.from_pydata(v,[],f);me.update()
        bm=bmesh.new();bm.from_mesh(me);bmesh.ops.recalc_face_normals(bm,faces=bm.faces);bm.to_mesh(me);bm.free()
        o=bpy.data.objects.new(r['name'],me);c.objects.link(o)
        mat=bpy.data.materials.get(r['material']);req(mat is not None,'missing material');me.materials.append(mat)
        o.location=arr(r['position'],(3,)).tolist();axis=Vector(arr(r['axis'],(3,)).tolist());req(axis.length>1e-8,'zero axis');o.rotation_euler=axis.to_track_quat('Z','Y').to_euler()
        if r.get('parent'):
            par=bpy.data.objects.get(r['parent']);req(par is not None,'parent missing')
            bpy.context.view_layer.update();w=o.matrix_world.copy();o.parent=par
            if r.get('bone'):
                req(par.type=='ARMATURE' and r['bone'] in par.data.bones,'bone missing');o.parent_type='BONE';o.parent_bone=r['bone']
            o.matrix_world=w
        else:req(not r.get('bone'),'bone needs parent')
        o['ARK template']=kind;obs.append(o)
    bpy.context.view_layer.update();dg=bpy.context.evaluated_depsgraph_get();checks={o.name:mesh_report(o,dg) for o in obs}
    req(all(v['pass'] for v in checks.values()),'generated geometry gate')
    req(sha(source)==before,'source changed')
    bpy.ops.wm.save_as_mainfile(filepath=str(out),copy=True)
    result={'pass':True,'created':len(obs),'source_sha256':before,'output_sha256':sha(out),'checks':checks,'scope':'authored placements and rigid attachment; UV and collision review separate'}
    with report.open('x',encoding='utf8') as f:json.dump(result,f,indent=2)
    print(json.dumps({'pass':True,'created':len(obs),'output_sha256':result['output_sha256']}))
if __name__=='__main__':
    p=Path(sys.argv[sys.argv.index('--')+1]).resolve();run(json.loads(p.read_text(encoding='utf-8-sig')),p.parent)
