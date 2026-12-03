"""Adaptive Fidelity Engine: deterministic planning and evidence gates."""
import math
from ark_quality import req,number,arr,ids
import numpy as np

def integer(v,lo=0,hi=100000000):
    req(type(v) is int and lo<=v<=hi,'integer range')
    return v

def allocate(parts,budget):
    """Reserve base geometry, then rank incremental detail by visibility and importance.
    Levels are incremental triangle costs, not generated geometry."""
    budget=integer(budget,1)
    ids([p['id'] for p in parts]);req(len(parts)<=10000,'part budget')
    rows={};used=0
    for p in parts:
        i=p['id'];b=integer(p['base']);pix=number(p['pixels'],0,1e8);weight=number(p['importance'],0,1)
        req(type(p['required']) is bool and isinstance(p['levels'],list) and len(p['levels'])<=8,'part schema')
        costs=[integer(x,1) for x in p['levels']]
        rows[i]={'triangles':b,'level':0,'pixels':pix,'importance':weight,'required':p['required'],'costs':costs};used+=b
    if used>budget:return {'pass':False,'reason':'base geometry exceeds budget','used':used,'budget':budget,'parts':rows}
    while True:
        options=[]
        for i,r in rows.items():
            k=r['level'];costs=r['costs']
            if k<len(costs) and r['pixels']>=8*2**k and used+costs[k]<=budget:
                score=(math.log2(1+r['pixels'])*r['importance']*(1.25 if r['required'] else 1))/(costs[k]*(k+1))
                if score>0:options.append((-score,i,costs[k]))
        if not options:break
        _,i,cost=min(options);r=rows[i];r['level']+=1;r['triangles']+=cost;used+=cost
    return {'pass':True,'used':used,'budget':budget,'parts':rows,'scope':'triangle allocation only; declared projected pixel size, no visibility inference or automatic mesh generation'}

def broadphase(bounds,max_pairs=200000,margin=0):
    """Sweep and prune; no same-parent or same-material exclusion."""
    req(isinstance(bounds,list) and len(bounds)<=10000,'bounds budget')
    if bounds:ids([b['id'] for b in bounds])
    max_pairs=integer(max_pairs,1,1000000);margin=number(margin,0,100)
    b=[]
    for r in bounds:
        lo=arr(r['lo'],(3,));hi=arr(r['hi'],(3,));req(np.all(lo<=hi),'invalid bounds');b.append((float(lo[0]),r['id'],lo,hi))
    active=[];pairs=[]
    for _,i,lo,hi in sorted(b,key=lambda r:(r[0],r[1])):
        active=[a for a in active if a[3][0]+margin>=lo[0]]
        for _,j,l,h in active:
            if np.all(lo<=h+margin) and np.all(l<=hi+margin):
                if len(pairs)>=max_pairs:return {'pairs':pairs,'complete':False,'objects':len(b),'scope':'AABB candidates; truncated'}
                pairs.append(sorted([i,j]))
        active.append((float(lo[0]),i,lo,hi))
    return {'pairs':sorted(pairs),'complete':True,'objects':len(b),'scope':'AABB candidates, not actual mesh intersections'}

def audit_uv(triangles,epsilon=1e-10):
    """Bounds and zero-area UV triangle checks (not overlap or texel density)."""
    epsilon=number(epsilon,0,.01)
    if not triangles:return {'pass':False,'triangles':0,'degenerate':0,'out_of_bounds':0,'reason':'no UV triangles'}
    a=arr(triangles);req(a.ndim==3 and a.shape[1:]==(3,2),'UV triangle shape')
    u=a[:,1]-a[:,0];v=a[:,2]-a[:,0];areas=np.abs(u[:,0]*v[:,1]-u[:,1]*v[:,0])/2
    deg=int(np.sum(areas<=epsilon));outside=int(np.sum(np.any((a<-.00001)|(a>1.00001),axis=(1,2))))
    return {'pass':not(deg or outside),'triangles':len(a),'degenerate':deg,'out_of_bounds':outside,'scope':'normalized 0..1 UV bounds and triangle area only; UDIM needs separate policy'}

SEVERITY={'critical':0,'major':1,'minor':2,'info':3}
def rank_repairs(findings):
    req(isinstance(findings,list) and len(findings)<=10000,'finding budget')
    if findings:ids([f['id'] for f in findings])
    for f in findings:
        req(f['severity'] in SEVERITY and all(isinstance(f[k],str) and f[k].strip() for k in ('area','observation','action')),'finding schema')
    return sorted(findings,key=lambda f:(SEVERITY[f['severity']],f['id']))

def assess_views(required,views):
    ids(required);req(isinstance(views,list) and len(views)<=1000,'view budget')
    if views:ids([v['view'] for v in views])
    by={v['view']:v for v in views}
    missing=[i for i in required if i not in by or by[i].get('reviewed') is not True or not by[i].get('observations')]
    findings=[]
    for v in views:
        req(isinstance(v.get('observations'),list),'explicit observations required')
        for f in rank_repairs(v['observations']):findings.append({**f,'id':v['view']+':'+f['id'],'view':v['view']})
    ordered=rank_repairs(findings);blocking=[f['id'] for f in ordered if f['severity'] in ('critical','major')]
    return {'pass':not missing and not blocking,'missing':missing,'blocking':blocking,'repairs':ordered,'scope':'agent-authored visual observations; not autonomous image interpretation'}

def layer_recipe(base_color,roughness,metallic,coat=0,wear=None,dirt=None):
    """Material plan with bounded parameters; no inferred BRDF."""
    col=arr(base_color,(3,));req(np.all((0<=col)&(col<=1)),'linear RGB')
    result={'base_color':col.tolist(),'roughness':number(roughness,0,1),'metallic':number(metallic,0,1),'coat':number(coat,0,1)}
    for key,v in [('wear',wear),('dirt',dirt)]:
        if v is None:continue
        c=arr(v['color'],(3,));req(np.all((0<=c)&(c<=1)),'linear RGB')
        result[key]={'color':c.tolist(),'coverage':number(v['coverage'],0,1),'scale':number(v['scale'],.01,10000),'roughness':number(v['roughness'],0,1)}
    return {'pass':True,'recipe':result,'scope':'validated procedural material plan; coverage is a target, not measured result'}
OPERATIONS={'adaptive_allocate':allocate,'collision_candidates':broadphase,'uv_triangle_audit':audit_uv,'repair_queue':lambda findings:{'pass':True,'repairs':rank_repairs(findings)},'review_views':assess_views,'layer_recipe':layer_recipe}
