"""Deterministic semantic, reference, quality and provenance gates; no learned models."""
import math, hashlib, json
from pathlib import Path
import numpy as np

def req(x,msg):
    if not x: raise ValueError(msg)
def arr(x,shape=None):
    a=np.asarray(x,dtype=float)
    req(np.isfinite(a).all() and (shape is None or a.shape==shape),"finite array / shape")
    return a
def number(x,lo,hi):
    req(not isinstance(x,bool) and isinstance(x,(int,float)) and math.isfinite(x) and lo<=x<=hi,"numeric range")
    return float(x)
def ids(x):
    req(isinstance(x,list) and len(x)>0 and all(isinstance(v,str) and v.strip() for v in x) and len(x)==len(set(x)),"nonempty unique ids")
    return set(x)
def graph(nodes,present):
    req(isinstance(nodes,list) and 0<len(nodes)<=10000,"node budget")
    req(isinstance(present,list) and all(isinstance(x,str) for x in present),"present object names")
    names=ids([n['id'] for n in nodes]); by={n['id']:n for n in nodes}; roots=[];errors=[];inferred=[];claimed={}
    for n in nodes:
        i=n['id']; p=n.get('parent'); source=n.get('source')
        req(p is None or p in names,"missing parent: "+i)
        if p is None:roots.append(i)
        req(type(n.get('level')) is int and 1<=n['level']<=5 and isinstance(n.get('kind'),str) and n['kind'].strip(),"semantic level or kind")
        req(source in ('observed','measured','inferred','designed'),"explicit provenance")
        if source in ('observed','measured'):req(isinstance(n.get('evidence'),list) and n['evidence'] and all(isinstance(e,str) and e.strip() for e in n['evidence']),"missing evidence: "+i)
        if source=='inferred':inferred.append(i)
        obs=n.get('objects',[]);req(isinstance(obs,list) and all(isinstance(o,str) and o for o in obs) and len(obs)==len(set(obs)),"object list")
        if n.get('required',True) and not obs and not any(v.get('parent')==i for v in nodes):errors.append("empty required leaf: "+i)
        for o in obs:
            if o in claimed:errors.append("duplicate ownership: "+o)
            claimed[o]=i
            if o not in present:errors.append("missing object: "+o)
        if 'dimensions_m' in n: req(np.all(arr(n['dimensions_m'],(3,))>0),"positive dimensions")
        if 'attachment' in n:
            a=n['attachment'];req(p is not None,"attachment needs parent")
            d=float(np.linalg.norm(arr(a['parent_point'],(3,))-arr(a['child_point'],(3,))))
            if d>number(a['tolerance_m'],0,100):errors.append("attachment gap: "+i)
    for i in names:
        seen=set();j=i
        while j is not None:
            req(j not in seen,"cycle: "+i);seen.add(j);j=by[j].get('parent')
    req(bool(roots),"no root")
    return dict(pass_=not errors,**{'pass':not errors},errors=errors,inferred=inferred,roots=roots,nodes=len(nodes),unassigned=sorted(set(present)-set(claimed)),scope="declared inventory, not visual or geometric semantic recognition")
def landmarks(reference,candidate,image_size,tolerance=.01):
    a,b=arr(reference),arr(candidate);sz=arr(image_size,(2,))
    req(a.shape==b.shape and a.ndim==2 and a.shape[1]==2 and len(a)>=2 and np.all(sz>0),"matched 2D landmarks and positive image dimensions")
    t=number(tolerance,0,1);d=np.linalg.norm(a-b,axis=1)/np.linalg.norm(sz)
    return {'pass':bool(d.max()<=t),'max_normalized':float(d.max()),'rms_normalized':float(np.sqrt(np.mean(d*d))),'per_landmark':d.tolist(),'tolerance':t}
PROFILES={'game':{'max_triangles':150000,'max_texture_px':2048,'max_materials':48},'high':{'max_triangles':750000,'max_texture_px':4096,'max_materials':128},'cinematic':{'max_triangles':5000000,'max_texture_px':8192,'max_materials':256}}
def profile(name):
    req(name in PROFILES,"unknown profile");return PROFILES[name].copy()
def budget(name,triangles,texture_px,materials):
    p=profile(name);v={'max_triangles':triangles,'max_texture_px':texture_px,'max_materials':materials}
    for x in v.values():req(type(x) is int and x>=0,"nonnegative integer usage")
    errors=[k for k in p if v[k]>p[k]]
    return {'pass':not errors,'errors':errors,'limits':p,'usage':v,'scope':'declared resource usage, not hardware performance'}
def material(kind,metallic,roughness,coat,transmission,micro_bump_m):
    req(kind in ('paint','metal','rubber','glass','skin','fabric','wood','stone','plastic'),"material category")
    v={k:number(x,0,1) for k,x in [('metallic',metallic),('roughness',roughness),('coat',coat),('transmission',transmission)]}
    v['micro_bump_m']=number(micro_bump_m,0,.02)
    errors=[]
    if kind=='glass' and (metallic>.2 or transmission<.5):errors.append('glass recipe not transmissive dielectric')
    if kind in ('rubber','skin','fabric','wood','stone','plastic') and metallic>.15:errors.append('dielectric material has excessive metallic')
    if kind=='paint' and micro_bump_m>.002:errors.append('paint bump exceeds 2 mm')
    return {'pass':not errors,'kind':kind,'recipe':v,'errors':errors,'scope':'heuristic parameter gate, not inverse material reconstruction'}
def rolling(distance,angle_rad,radius,tolerance_m=.01):
    d,a=arr(distance),arr(angle_rad);req(d.shape==a.shape and d.ndim==1 and len(d)>=2,"paired samples")
    r=number(radius,1e-8,1e5);t=number(tolerance_m,0,1e5)
    residual=np.abs((d-d[0])-(a-a[0])*r)
    return {'pass':bool(residual.max()<=t),'max_slip_m':float(residual.max()),'tolerance_m':t,'scope':'signed path length and unwrapped angle; no tire deformation'}
def actuator(base,target,endpoint,tolerance_m=.001):
    a,b,c=arr(base),arr(target),arr(endpoint);req(a.shape==b.shape==c.shape and a.ndim==2 and a.shape[1]==3 and len(a)>0,"paired endpoint XYZ")
    t=number(tolerance_m,0,1e5);e=np.linalg.norm(b-c,axis=1);lengths=np.linalg.norm(b-a,axis=1)
    return {'pass':bool(e.max()<=t),'max_endpoint_error_m':float(e.max()),'min_length_m':float(lengths.min()),'max_length_m':float(lengths.max())}
def compare(baseline,candidate,gates,required,metrics,tolerance=0.0):
    ids(required);ids(metrics);t=number(tolerance,0,1)
    missing=[g for g in required if g not in gates];failed=[g for g in required if g in gates and gates[g] is not True];delta={}
    for k in metrics:
        if k not in baseline or k not in candidate:missing.append(k);continue
        delta[k]=number(candidate[k],0,1)-number(baseline[k],0,1)
    regressed=[k for k,d in delta.items() if d < -t-1e-12]
    improved=any(d>t+1e-12 for d in delta.values())
    return {'pass':not missing and not failed and not regressed and improved,'missing':missing,'failed':failed,'regressed':regressed,'delta':delta,'improved':improved,'scope':'normalized higher-is-better metrics, no averaging away failed gates'}
def path(root,name):
    req(isinstance(name,str) and name and not Path(name).is_absolute(),"relative path required")
    root=Path(root).resolve();p=(root/name).resolve();req(p.is_relative_to(root) and p!=root,"path escapes root");return p
def sha(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def receipt(root,files):
    ids(files);return {n:sha(path(root,n)) for n in files}
def verify(root,hashes):
    req(isinstance(hashes,dict) and hashes,"nonempty hashes")
    bad=[]
    for n,d in hashes.items():
        p=path(root,n)
        if not p.is_file() or sha(p)!=d:bad.append(n)
    return {'pass':not bad,'changed':bad}
OPERATIONS={'semantic_graph':graph,'landmarks':landmarks,'profile_v4':profile,'budget_v4':budget,'material_recipe':material,'rolling_qa':rolling,'actuator_qa':actuator,'version_compare':compare}
