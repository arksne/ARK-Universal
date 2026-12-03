"""Hash-bound knowledge snapshots, measurements and independent experiment gates."""
import json,math
from ark_quality import req,ids,path,sha,number
from ark_deep_research import knowledge_search

def knowledge_snapshot(root,records):
    req(isinstance(records,list) and 0<len(records)<=5000,'record budget');ids([r['id'] for r in records])
    entries=[]
    for r in records:
        req(isinstance(r['text'],str) and 0<len(r['text'])<=10000 and isinstance(r.get('tags',[]),list) and all(isinstance(t,str) for t in r.get('tags',[])),'record schema')
        names=r['artifacts'];ids(names);req(len(names)<=30,'evidence budget')
        h={n:sha(path(root,n)) for n in names}
        req(r.get('status') in ('observed','experiment','decision'),'explicit knowledge provenance')
        entries.append({'id':r['id'],'text':r['text'],'tags':r.get('tags',[]),'status':r['status'],'hashes':h})
    return {'pass':True,'records':entries,'scope':'versioned knowledge snapshot; provenance recorded, truth not automatically established'}

def knowledge_retrieve(root,snapshot,query,limit=10):
    p=path(root,snapshot);req(p.stat().st_size<=20_000_000,'snapshot budget');data=json.loads(p.read_text(encoding='utf-8-sig'));records=data['records'];valid=[];stale=[]
    req(len(records)<=5000,'record budget')
    for r in records:
        hs=r['hashes'];req(isinstance(hs,dict) and 0<len(hs)<=30,'artifact receipt')
        if all(path(root,n).is_file() and sha(path(root,n))==h for n,h in hs.items()):valid.append(r)
        else:stale.append(r['id'])
    return {'pass':not stale,'results':knowledge_search(valid,query,limit),'stale':stale,'scope':'BM25 lexical and tag retrieval of hash-current records; not embedding-based semantic search'}

def dimension_conflicts(measurements):
    req(isinstance(measurements,list) and 1<=len(measurements)<=5000,'measurement budget')
    grouped={}
    for m in measurements:
        k=m['part']+':'+m['dimension'];req(isinstance(m['source'],str) and m['source'].strip(),'measurement provenance')
        v=number(m['meters'],1e-8,1e6);u=number(m['uncertainty_m'],0,1e6)
        grouped.setdefault(k,[]).append({'source':m['source'],'min':max(0,v-u),'max':v+u})
    result=[]
    for k,rows in sorted(grouped.items()):
        lo=max(r['min'] for r in rows);hi=min(r['max'] for r in rows)
        result.append({'dimension':k,'pass':lo<=hi,'intersection_m':[lo,hi] if lo<=hi else None,'evidence':rows,'sources':len(set(r['source'] for r in rows))})
    return {'pass':all(r['pass'] for r in result),'dimensions':result,'scope':'measurement uncertainty intervals in meters; not automatic photo-scale extraction'}

def experiment_select(root,criteria,candidates):
    req(isinstance(criteria,list) and 1<=len(criteria)<=50 and 1<=len(candidates)<=32,'experiment budget')
    ids([c['metric'] for c in criteria]);ids([c['id'] for c in candidates])
    for c in criteria:
        req(c['direction'] in ('min','max'),'metric direction');number(c['threshold'],-1e20,1e20);number(c['weight'],0,1e6)
    req(sum(c['weight'] for c in criteria)>0,'positive weight')
    rows=[]
    for c in candidates:
        p=path(root,c['report']);req(p.stat().st_size<=20_000_000,'report budget');r=json.loads(p.read_text(encoding='utf-8-sig'))
        artifact=path(root,c['artifact']);h=sha(artifact);req(r.get('artifact_sha256')==h,'measurement report not bound to artifact')
        vals=r['metrics'];failed=[];scores=[]
        for metric in criteria:
            v=number(vals[metric['metric']],-1e20,1e20);t=metric['threshold'];direction=1 if metric['direction']=='max' else -1
            if (v-t)*direction<0:failed.append(metric['metric'])
            scores.append(metric['weight']*direction*(v-t)/max(abs(t),1e-6))
        rows.append({'id':c['id'],'pass':not failed and r.get('pass') is True,'failed':failed,'score':sum(scores),'artifact_sha256':h,'report_sha256':sha(p)})
    accepted=sorted([r for r in rows if r['pass']],key=lambda r:(-r['score'],r['id']))
    return {'pass':bool(accepted),'selected':accepted[0]['id'] if accepted else None,'candidates':rows,'scope':'candidate reports must be hash-current; hard thresholds cannot be averaged away, score only ranks passing candidates; no independent truth guarantee'}


def scene_diff(root,before,after,position_tolerance=.0001):
    from ark_quality import arr
    import numpy as np
    t=number(position_tolerance,0,100)
    def read(n):
        p=path(root,n);req(p.stat().st_size<=100_000_000,'scene snapshot budget');r=json.loads(p.read_text(encoding='utf-8-sig'))
        req(r.get('pass') is True and len(r['frames'])==1,'single-frame perception snapshot required')
        return r,{o['id']:o for o in r['frames'][0]['objects']}
    a,A=read(before);b,B=read(after);changed=[]
    for n in sorted(A.keys()&B.keys()):
        x,y=A[n],B[n];fields=[]
        for k in ('type','parent','parent_bone','materials','triangles','vertices','uv_layers'):
            if x.get(k)!=y.get(k):fields.append(k)
        d=float(np.linalg.norm(arr(x['world_matrix'],(4,4))[:3,3]-arr(y['world_matrix'],(4,4))[:3,3]))
        if d>t:fields.append('translation')
        if not np.allclose(arr(x['world_matrix'],(4,4))[:3,:3],arr(y['world_matrix'],(4,4))[:3,:3],atol=1e-6,rtol=0):fields.append('rotation_or_scale')
        if 'bounds' in x and 'bounds' in y and float(np.max(np.abs(arr(x['bounds'],(2,3))-arr(y['bounds'],(2,3)))))>t:fields.append('bounds')
        if fields:changed.append({'object':n,'fields':fields,'translation_m':d})
    mat=[n for n in sorted(set(a['materials'])|set(b['materials'])) if a['materials'].get(n)!=b['materials'].get(n)]
    return {'pass':True,'source_hashes':[a['asset_sha256'],b['asset_sha256']],'added':sorted(B.keys()-A.keys()),'removed':sorted(A.keys()-B.keys()),'changed':changed,'changed_material_graphs':mat,'scope':'named objects and material node graphs; not semantic recognition or exact vertex-by-vertex equivalence'}
