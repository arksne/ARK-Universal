"""Exact-area UV triangle intersections in the 0..1 tile, with bounded candidate sweep."""
import numpy as np,math
from ark_quality import req,arr,number
def area(p):
    return abs(float(np.dot(p[:,0],np.roll(p[:,1],-1))-np.dot(p[:,1],np.roll(p[:,0],-1))))*.5 if len(p)>=3 else 0.
def cross(a,b):return float(a[0]*b[1]-a[1]*b[0])
def clip(poly,tri):
    if cross(tri[1]-tri[0],tri[2]-tri[0])<0:tri=tri[::-1]
    p=list(poly)
    for a,b in zip(tri,np.roll(tri,-1,axis=0)):
        if not p:break
        new=[];prev=p[-1];dp=cross(b-a,prev-a)
        for cur in p:
            dc=cross(b-a,cur-a)
            if (dp>=-1e-12)!=(dc>=-1e-12):
                if abs(dp-dc)>1e-20:new.append(prev+(cur-prev)*(dp/(dp-dc)))
            if dc>=-1e-12:new.append(cur)
            prev=cur;dp=dc
        p=new
    return np.array(p)
def uv_quality(triangles,world_areas=None,texture_size=2048,epsilon=1e-10,max_pairs=100000):
    a=arr(triangles);req(a.ndim==3 and a.shape[1:]==(3,2) and 1<=len(a)<=100000,'UV triangle shape/budget')
    eps=number(epsilon,1e-14,.001);req(type(max_pairs) is int and 1<=max_pairs<=2000000 and type(texture_size) is int and 16<=texture_size<=16384,'audit budget')
    u=a[:,1]-a[:,0];v=a[:,2]-a[:,0];areas=np.abs(u[:,0]*v[:,1]-u[:,1]*v[:,0])*.5
    deg=np.flatnonzero(areas<=eps);outside=np.flatnonzero(np.any((a< -1e-6)|(a>1+1e-6),axis=(1,2)))
    lo=a.min(axis=1);hi=a.max(axis=1);active=[];pairs=0;hits=0;examples=[];complete=True
    for i in np.argsort(lo[:,0],kind='stable'):
        if areas[i]<=eps:continue
        active=[j for j in active if hi[j,0]>lo[i,0]]
        for j in active:
            if min(hi[i,1],hi[j,1])<=max(lo[i,1],lo[j,1]):continue
            if pairs>=max_pairs:complete=False;break
            pairs+=1;overlap=area(clip(a[i],a[j]))
            if overlap>eps:
                hits+=1
                if len(examples)<200:examples.append({'pair':[int(j),int(i)],'area':overlap})
        if not complete:break
        active.append(int(i))
    density=None
    if world_areas is not None:
        w=arr(world_areas,(len(a),));req(np.all(w>0),'positive world triangle areas')
        d=texture_size*np.sqrt(areas/w)
        density={'p05_px_per_m':float(np.percentile(d,5)),'median_px_per_m':float(np.median(d)),'p95_px_per_m':float(np.percentile(d,95))}
    return {'pass':bool(complete and not len(deg) and not len(outside) and not hits),'complete':complete,'triangles':len(a),'degenerate':len(deg),'outside':len(outside),'candidate_pairs':pairs,'overlaps':hits,'examples':examples,'texel_density':density,'scope':'positive-area overlaps, same UV tile, intentional mirrored/stacked UV must be handled separately; no UDIM'}
