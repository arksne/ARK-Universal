"""Create procedural layered material on a versioned saved asset.
No external textures, no inverse rendering, no automatic assignment to unrelated objects."""
import bpy,sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from ark_quality import req,path,sha,ids
from ark_adaptive import layer_recipe

def run(spec,root):
    source=Path(bpy.data.filepath);req(source.is_file(),'saved asset required');before=sha(source)
    out=path(root,spec['output']);rep=path(root,spec['report']);req(out.suffix=='.blend' and not out.exists() and not rep.exists(),'new output required')
    recipe=layer_recipe(**spec['recipe'])['recipe']
    name=spec['name'];req(isinstance(name,str) and name.strip() and name not in bpy.data.materials,'unique material')
    names=spec['objects'];ids(names);obs=[bpy.data.objects.get(n) for n in names];req(all(o and o.type=='MESH' for o in obs),'exact mesh names')
    m=bpy.data.materials.new(name);m.use_nodes=True;m.diffuse_color=(*recipe['base_color'],1)
    nd=m.node_tree.nodes;links=m.node_tree.links;bs=next(n for n in nd if n.type=='BSDF_PRINCIPLED')
    bs.inputs['Base Color'].default_value=(*recipe['base_color'],1);bs.inputs['Metallic'].default_value=recipe['metallic'];bs.inputs['Roughness'].default_value=recipe['roughness'];bs.inputs['Coat Weight'].default_value=recipe['coat']
    previous={'Base Color':None,'Roughness':None,'Metallic':None}
    constants={'Base Color':(*recipe['base_color'],1),'Roughness':recipe['roughness'],'Metallic':recipe['metallic']}
    coord=nd.new('ShaderNodeTexCoord')
    for kind in ('wear','dirt'):
        if kind not in recipe:continue
        r=recipe[kind]
        if r['coverage']==0:continue
        noise=nd.new('ShaderNodeTexNoise');noise.label='ARK '+kind;noise.inputs['Scale'].default_value=r['scale'];noise.inputs['Detail'].default_value=3
        links.new(coord.outputs['Generated'],noise.inputs['Vector'])
        mask=nd.new('ShaderNodeMapRange');mask.clamp=True
        threshold=1-r['coverage'];mask.inputs['From Min'].default_value=max(0,min(.99,threshold-.08));mask.inputs['From Max'].default_value=max(.01,min(1,threshold+.08))
        links.new(noise.outputs['Fac'],mask.inputs['Value'])
        color=nd.new('ShaderNodeMixRGB');links.new(mask.outputs['Result'],color.inputs[0])
        if previous['Base Color']:links.new(previous['Base Color'],color.inputs[1])
        else:color.inputs[1].default_value=constants['Base Color']
        color.inputs[2].default_value=(*r['color'],1);previous['Base Color']=color.outputs[0]
        for key,value in [('Roughness',r['roughness']),('Metallic',1.0 if kind=='wear' else 0.0)]:
            mix=nd.new('ShaderNodeMapRange');mix.inputs['From Min'].default_value=0;mix.inputs['From Max'].default_value=1;links.new(mask.outputs['Result'],mix.inputs['Value'])
            if previous[key]:links.new(previous[key],mix.inputs['To Min'])
            else:mix.inputs['To Min'].default_value=constants[key]
            mix.inputs['To Max'].default_value=value;previous[key]=mix.outputs['Result']
    for key,socket in previous.items():
        if socket:links.new(socket,bs.inputs[key])
    for o in obs:
        if o.data.users>1:o.data=o.data.copy()
        slot=spec.get('slot',0);req(type(slot) is int and 0<=slot<len(o.data.materials),'existing material slot required')
        o.data.materials[slot]=m
    req(sha(source)==before,'source changed')
    bpy.ops.wm.save_as_mainfile(filepath=str(out),copy=True)
    result={'pass':True,'source_sha256':before,'output_sha256':sha(out),'objects':names,'material':name,'recipe':recipe,'scope':'procedural noise masks; actual coverage and visual look not measured; wear assumes exposed metal'}
    with rep.open('x',encoding='utf8') as f:json.dump(result,f,indent=2)
    print(json.dumps({'pass':True,'objects':len(obs),'material':name}))
if __name__=='__main__':
    p=Path(sys.argv[sys.argv.index('--')+1]).resolve();run(json.loads(p.read_text(encoding='utf-8-sig')),p.parent)
