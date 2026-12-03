"""Bounded reusable section surfaces and mechanical features. No hidden shape inference."""
import numpy as np
import trimesh
from scipy.interpolate import PchipInterpolator
from ark_quality import req,arr,number

def count(n,lo,hi):
    req(type(n) is int and lo<=n<=hi,"mesh budget");return n
def finish(v,f):
    m=trimesh.Trimesh(vertices=v,faces=f,process=True);m.fix_normals()
    req(m.is_watertight and m.is_winding_consistent and m.volume>1e-12 and np.min(m.area_faces)>1e-12,"invalid or degenerate mesh")
    return m
def shell(rings,closed_path=False):
    v=np.asarray(rings,float);k,n,_=v.shape;f=[]
    for j in range(k if closed_path else k-1):
        for i in range(n):
            a=j*n+i;b=j*n+(i+1)%n;c=((j+1)%k)*n+(i+1)%n;d=((j+1)%k)*n+i
            f.extend([(a,b,c),(a,c,d)])
    out=v.reshape(-1,3).tolist()
    if not closed_path:
        for j in (0,k-1):
            ring=v[j];center=ring.mean(0)
            _,s,vh=np.linalg.svd(ring-center);req(s[1]>1e-9 and s[-1]<max(s[0],1)*1e-7,"end section must be planar")
            uv=(ring-center)@vh[:2].T;edges=np.roll(uv,-1,axis=0)-uv;cross=edges[:,0]*np.roll(edges,-1,axis=0)[:,1]-edges[:,1]*np.roll(edges,-1,axis=0)[:,0]
            req(np.all(cross>=-1e-9) or np.all(cross<=1e-9),"end sections must be convex")
            cidx=len(out);out.append(center.tolist())
            for i in range(n):f.append((cidx,j*n+i,j*n+(i+1)%n))
    return finish(out,f)
def section_loft(sections,samples_per_ring=64,longitudinal=64):
    a=arr(sections);req(a.ndim==3 and a.shape[2]==3 and 2<=len(a)<=128 and 3<=a.shape[1]<=256,"ordered corresponding section vertices")
    n=count(samples_per_ring,3,512);k=count(longitudinal,2,512)
    req(n>=a.shape[1] and n%a.shape[1]==0,"samples must be multiple of control vertex count")
    per=n//a.shape[1];rr=[]
    for ring in a:
        delta=np.roll(ring,-1,axis=0)-ring;req(np.all(np.linalg.norm(delta,axis=1)>1e-8),"repeated ring vertex")
        rr.append((ring[:,None,:]+delta[:,None,:]*np.arange(per)[None,:,None]/per).reshape(n,3))
    t=np.r_[0,np.cumsum(np.linalg.norm(np.diff(a.mean(1),axis=0),axis=1))]
    req(np.all(np.diff(t)>1e-8),"distinct ordered section centers")
    samples=PchipInterpolator(t,np.asarray(rr),axis=0)(np.linspace(0,t[-1],k))
    return shell(samples)
def lathe(profile,segments=64):
    a=arr(profile);n=count(segments,8,512)
    req(a.ndim==2 and a.shape[1]==2 and 3<=len(a)<=256 and np.all(a[:,0]>1e-8),"closed radial/axial profile with positive radii")
    req(np.all(np.linalg.norm(np.roll(a,-1,axis=0)-a,axis=1)>1e-8),"no repeated profile point")
    t=np.arange(n)*2*np.pi/n
    # rings in profile order, axis Z
    v=np.stack([a[:,0,None]*np.cos(t),a[:,0,None]*np.sin(t),np.broadcast_to(a[:,1,None],(len(a),n))],axis=-1)
    return shell(v,True)
def pipe(points,radius,segments=24):
    a=arr(points);n=count(segments,8,128);r=number(radius,1e-7,1e5)
    req(a.ndim==2 and a.shape[1]==3 and 2<=len(a)<=1024,"path points")
    d=np.diff(a,axis=0);length=np.linalg.norm(d,axis=1);req(np.all(length>1e-8),"repeated path point")
    u=d/length[:,None];req(np.all(np.sum(u[1:]*u[:-1],axis=1)>-.95),"path reversal")
    t=np.vstack([u[0],u[:-1]+u[1:],u[-1]]);t/=np.linalg.norm(t,axis=1)[:,None]
    x=np.eye(3)[np.argmin(np.abs(t[0]))];x-=t[0]*np.dot(x,t[0]);x/=np.linalg.norm(x)
    theta=np.arange(n)*2*np.pi/n;v=[]
    for pt,tan in zip(a,t):
        x=x-tan*np.dot(x,tan);req(np.linalg.norm(x)>1e-7,"sharp bend needs intermediate path point");x/=np.linalg.norm(x)
        y=np.cross(tan,x);v.append(pt+r*(np.cos(theta)[:,None]*x+np.sin(theta)[:,None]*y))
    return shell(v)
GENERATORS={'section_loft':section_loft,'lathe':lathe,'pipe':pipe}
