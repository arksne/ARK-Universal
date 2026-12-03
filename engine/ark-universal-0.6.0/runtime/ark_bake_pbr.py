"""Cycles texture baking for one UV-mapped material per object. Saved input is read-only."""
import bpy,sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from ark_quality import req,path,sha,ids

def run(spec,root):
    source=Path(bpy.data.filepath);req(source.is_file(),'saved asset required');before=sha(source)
    target=bpy.data.objects.get(spec['object']);req(target and target.type=='MESH' and target.data.uv_layers.active,'UV-mapped mesh required')
    req(len(target.data.materials)==1 and target.data.materials[0] and target.data.materials[0].use_nodes,'one node material required')
    original=target.data.materials[0];m=original.copy()
    if target.data.users>1:target.data=target.data.copy()
    target.data.materials[0]=m
    nodes=m.node_tree.nodes;links=m.node_tree.links
    outputs=[n for n in nodes if n.type=='OUTPUT_MATERIAL' and n.is_active_output];req(len(outputs)==1,'active material output required')
    outnode=outputs[0];surface=outnode.inputs['Surface'];req(surface.is_linked,'surface shader required')
    bs=surface.links[0].from_node;req(bs.type=='BSDF_PRINCIPLED','direct Principled surface required')
    maps=spec['maps'];ids(maps);req(set(maps)<= {'base_color','roughness','metallic','normal','ao'},'supported map types')
    size=spec.get('size',512);req(type(size) is int and 32<=size<=4096,'texture resolution')
    prefix=spec['prefix'];req(isinstance(prefix,str) and prefix and all(c.isalnum() or c in '_-' for c in prefix),'simple file prefix')
    report=path(root,spec['report']);files={k:path(root,prefix+'-'+k+'.png') for k in maps};req(not report.exists() and report not in files.values() and all(not p.exists() for p in files.values()),'new outputs only')
    scene=bpy.context.scene;scene.render.engine='CYCLES';scene.cycles.device='CPU';scene.cycles.samples=spec.get('samples',8);req(1<=scene.cycles.samples<=128,'sample budget')
    bpy.ops.object.select_all(action='DESELECT');target.select_set(True);bpy.context.view_layer.objects.active=target
    high=spec.get('high_poly')
    if high:
        req(maps==['normal'],'selected-to-active supports normal only in this worker')
        h=bpy.data.objects.get(high);req(h and h.type=='MESH' and h!=target,'high-poly mesh required');h.select_set(True)
        req(0<=spec.get('cage_extrusion',.01)<=1 and 0<spec.get('max_ray_distance',.1)<=10,'ray/cage budget')
    receipt={}
    for k in maps:
        im=bpy.data.images.new('ARK060 '+k,width=size,height=size,alpha=False,float_buffer=False)
        im.colorspace_settings.name='sRGB' if k=='base_color' else 'Non-Color'
        tex=nodes.new('ShaderNodeTexImage');tex.image=im
        for n in nodes:n.select=False
        tex.select=True;nodes.active=tex
        emit=None;old=None
        if k in ('base_color','metallic'):
            socket=bs.inputs['Base Color' if k=='base_color' else 'Metallic'];old=surface.links[0].from_socket
            emit=nodes.new('ShaderNodeEmission')
            if socket.is_linked:links.new(socket.links[0].from_socket,emit.inputs['Color'])
            elif k=='base_color':emit.inputs['Color'].default_value=socket.default_value
            else:
                v=float(socket.default_value);emit.inputs['Color'].default_value=(v,v,v,1)
            links.new(emit.outputs[0],surface);typ='EMIT'
        else:typ={'roughness':'ROUGHNESS','normal':'NORMAL','ao':'AO'}[k]
        args={'type':typ,'margin':max(2,size//64),'use_clear':True,'use_selected_to_active':bool(high)}
        if high:args.update(cage_extrusion=spec.get('cage_extrusion',.01),max_ray_distance=spec.get('max_ray_distance',.1))
        r=bpy.ops.object.bake(**args);req('FINISHED' in r,'bake failed: '+k)
        im.filepath_raw=str(files[k]);im.file_format='PNG';im.save()
        req(files[k].is_file() and files[k].stat().st_size>32,'bake output missing')
        receipt[k]={'file':files[k].name,'sha256':sha(files[k]),'bytes':files[k].stat().st_size,'resolution':list(im.size)}
        if emit:links.new(old,surface);nodes.remove(emit)
        nodes.remove(tex);bpy.data.images.remove(im)
    req(sha(source)==before,'source changed')
    result={'pass':True,'source_sha256':before,'maps':receipt,'scope':'Cycles maps on existing UV, direct Principled single material; separate UV overlap/density and visual acceptance required; no height inference'}
    with report.open('x',encoding='utf8') as f:json.dump(result,f,indent=2)
    print(json.dumps(result))
if __name__=='__main__':
    p=Path(sys.argv[sys.argv.index('--')+1]).resolve();run(json.loads(p.read_text(encoding='utf-8-sig')),p.parent)
