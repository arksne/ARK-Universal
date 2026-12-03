"""ARK CPU geometry and evidence primitives. No learned models or remote APIs."""
import argparse, hashlib, json, math, os, pathlib, time
import numpy as np
import cv2
import trimesh
from scipy.interpolate import PchipInterpolator
from scipy.spatial import cKDTree
from skimage.measure import marching_cubes

PROFILE={"name":"Maximum Fidelity","max_attempts":8,"max_voxels":8_000_000,"max_triangles":2_000_000,"max_seconds":300,"silhouette_iou":.95,"views":8,"all_animation_frames":True}
def require(ok,msg):
    if not ok: raise ValueError(msg)
def finite(x):
    a=np.asarray(x,dtype=float); require(np.all(np.isfinite(a)),"nonfinite input");return a
def sha(p):return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
def mask(path):
    im=cv2.imread(str(path),cv2.IMREAD_UNCHANGED)
    require(im is not None,"unreadable reference")
    require(im.ndim==2 or im.shape[2]==4,"provide binary grayscale mask or alpha; no automatic semantic segmentation")
    g=im if im.ndim==2 else im[:,:,3]
    require(np.any(g>127),"empty reference mask")
    return g>127
def reference_info(m):
    m=np.asarray(m,bool);require(m.ndim==2 and m.any(),"empty reference")
    y,x=np.where(m)
    return {"shape":list(m.shape),"area":int(m.sum()),"bbox":[int(x.min()),int(y.min()),int(x.max()+1),int(y.max()+1)],"centroid":[float(x.mean()),float(y.mean())]}
def calibrate(world,uv,K,dist=None):
    w=finite(world);u=finite(uv);K=finite(K);require(len(w)>=6 and w.shape==(len(u),3),"six or more 3D-2D landmarks required")
    d=np.zeros(5) if dist is None else finite(dist)
    ok,r,t=cv2.solvePnP(w,u,K,d);require(ok,"PnP failed")
    v,_=cv2.projectPoints(w,r,t,K,d);err=np.linalg.norm(v.reshape(-1,2)-u,axis=1)
    return {"R":cv2.Rodrigues(r)[0].tolist(),"t":t.ravel().tolist(),"rms_px":float(np.sqrt(np.mean(err**2)))}
def fidelity(ref,pred,threshold=.95):
    a=np.asarray(ref,bool);b=np.asarray(pred,bool);require(a.shape==b.shape and a.any(),"masks must match and reference nonempty")
    union=np.count_nonzero(a|b);iou=np.count_nonzero(a&b)/union
    return {"iou":float(iou),"pass":bool(iou>=threshold),"threshold":threshold,"missing_pixels":int((a&~b).sum()),"excess_pixels":int((b&~a).sum())}
def surface_distance(a,b,count=10000,tolerance=.01):
    require(0<count<=100000,"sample budget")
    # deterministic surface samples, bidirectional closest triangle queries
    x=trimesh.sample.sample_surface(a,count,seed=42)[0];y=trimesh.sample.sample_surface(b,count,seed=43)[0]
    d=np.concatenate([trimesh.proximity.closest_point(b,x)[1],trimesh.proximity.closest_point(a,y)[1]])
    p95=float(np.percentile(d,95));return {"p95":p95,"max_sample":float(d.max()),"rms":float(np.sqrt(np.mean(d*d))),"pass":p95<=tolerance,"tolerance":tolerance}
def grid(bounds,step,max_voxels=PROFILE["max_voxels"]):
    b=finite(bounds);require(b.shape==(2,3) and np.all(b[1]>b[0]) and step>0,"invalid grid")
    shape=np.ceil((b[1]-b[0])/step).astype(int)+1
    require(math.prod(map(int,shape))<=max_voxels,"voxel budget exceeded")
    return [np.linspace(b[0,i],b[1,i],shape[i]) for i in range(3)]
def isosurface(field,axes,level=0):
    require(np.isfinite(field).all() and field.min()<level<field.max(),"empty or full field")
    v,f,_,_=marching_cubes(field,level=level,spacing=tuple(float(x[1]-x[0]) for x in axes),allow_degenerate=False)
    v+=np.array([x[0] for x in axes]);m=trimesh.Trimesh(v,f,process=True);m.fix_normals();return m
def visual_hull(masks,projections,bounds,step):
    require(len(masks)==len(projections)>=2,"two calibrated views minimum")
    axes=grid(bounds,step);shape=tuple(map(len,axes));inside=np.ones(shape,bool)
    Y,Z=np.meshgrid(axes[1],axes[2],indexing="ij")
    for i,x in enumerate(axes[0]):
        pts=np.stack([np.full(Y.size,x),Y.ravel(),Z.ravel(),np.ones(Y.size)],axis=1);valid=np.ones(len(pts),bool)
        for m,P in zip(masks,projections):
            m=np.asarray(m,bool);P=finite(P);require(P.shape==(3,4),"projection 3x4")
            q=pts@P.T;positive=q[:,2]>1e-8;uv=np.rint(q[:,:2]/np.maximum(q[:,2:],1e-8)).astype(np.int64)
            hit=positive&(uv[:,0]>=0)&(uv[:,0]<m.shape[1])&(uv[:,1]>=0)&(uv[:,1]<m.shape[0])
            hit[hit]=m[uv[hit,1],uv[hit,0]];valid&=hit
        inside[i]=valid.reshape(shape[1:])
    # boundary touch means ROI may truncate reconstructed object: reject, do not hide with caps.
    require(not any(np.take(inside,i,axis=j).any() for j in range(3) for i in (0,-1)),"visual hull touches reconstruction boundary; expand ROI")
    return isosurface(inside.astype(np.float32),axes,.5)
def loft(sections,n=64,rings=64):
    s=finite(sections);require(s.ndim==2 and s.shape[1]==3 and len(s)>=3 and np.all(np.diff(s[:,0])>0) and np.all(s[:,1:]>0),"sections [z,rx,ry], ordered positive radii")
    require(8<=n<=512 and 3<=rings<=512,"loft budget")
    z=np.linspace(s[0,0],s[-1,0],rings);r=PchipInterpolator(s[:,0],s[:,1:],axis=0)(z);t=np.arange(n)*2*np.pi/n
    v=np.stack([r[:,0,None]*np.cos(t),r[:,1,None]*np.sin(t),np.broadcast_to(z[:,None],(rings,n))],axis=-1).reshape(-1,3)
    f=[]
    for j in range(rings-1):
        for i in range(n):
            a=j*n+i;b=j*n+(i+1)%n;f.extend([(a,b,b+n),(a,b+n,a+n)])
    v=np.vstack([v,[0,0,z[0]],[0,0,z[-1]]])
    for i in range(n):f.extend([(rings*n,(i+1)%n,i),(rings*n+1,(rings-1)*n+i,(rings-1)*n+(i+1)%n)])
    m=trimesh.Trimesh(v,f,process=True);m.fix_normals();return m
def organic(capsules,step=.04,smooth=.08):
    require(1<=len(capsules)<=128 and smooth>=0,"capsule budget")
    aa=[];bb=[];rr=[]
    for c in capsules:
        a,b=finite(c["a"]),finite(c["b"]);r=float(c["radius"]);require(a.shape==b.shape==(3,) and r>0,"invalid capsule")
        aa.append(a);bb.append(b);rr.append(r)
    aa=np.array(aa);bb=np.array(bb);rr=np.array(rr)
    axes=grid([np.minimum(aa,bb).min(0)-rr.max()-3*step-smooth,np.maximum(aa,bb).max(0)+rr.max()+3*step+smooth],step)
    field=np.empty(tuple(map(len,axes)),np.float32);Y,Z=np.meshgrid(axes[1],axes[2],indexing="ij")
    for i,x in enumerate(axes[0]):
        p=np.stack([np.full(Y.shape,x),Y,Z],axis=-1);f=np.full(Y.shape,np.inf)
        for a,b,r in zip(aa,bb,rr):
            d=b-a;u=np.clip(np.sum((p-a)*d,axis=-1)/max(np.dot(d,d),1e-12),0,1)
            g=np.linalg.norm(p-a-u[...,None]*d,axis=-1)-r
            if smooth>0 and np.isfinite(f).all():
                h=np.maximum(smooth-np.abs(f-g),0)/smooth;f=np.minimum(f,g)-h*h*smooth*.25
            else:f=np.minimum(f,g)
        field[i]=f
    return isosurface(field,axes)
def detail(mesh,amplitude,frequency):
    require(0<frequency<=10000 and 0<=amplitude<=float(mesh.extents.min())*.05,"detail amplitude budget")
    out=mesh.copy();v=np.asarray(mesh.vertices);n=mesh.vertex_normals
    d=amplitude*np.sin(v[:,0]*frequency)*np.cos(v[:,1]*frequency)*np.sin(v[:,2]*frequency+.7)
    out.vertices=v+n*d[:,None];return out
def topology(mesh,max_triangles=PROFILE["max_triangles"],closed=True):
    bad=int(np.sum(mesh.area_faces<=1e-12));finite_ok=bool(np.isfinite(mesh.vertices).all())
    result={"vertices":len(mesh.vertices),"triangles":len(mesh.faces),"degenerate":bad,"watertight":bool(mesh.is_watertight),"winding":bool(mesh.is_winding_consistent),"finite":finite_ok}
    result["pass"]=finite_ok and bad==0 and 0<len(mesh.faces)<=max_triangles and mesh.is_winding_consistent and (mesh.is_watertight or not closed)
    return result
def uv_atlas(mesh):
    import xatlas
    vm,faces,uv=xatlas.parametrize(np.asarray(mesh.vertices,np.float32),np.asarray(mesh.faces,np.uint32))
    return trimesh.Trimesh(vertices=mesh.vertices[vm],faces=faces,visual=trimesh.visual.TextureVisuals(uv=uv),process=False)
def continuity(mesh,limit_deg=35):
    deg=np.degrees(mesh.face_adjacency_angles);require(len(deg)>0,"no adjacent faces")
    return {"max_deg":float(deg.max()),"p95_deg":float(np.percentile(deg,95)),"sharp_edges":int((deg>limit_deg).sum()),"pass":bool(np.all(deg<=limit_deg))}
def collision(a,b):
    mgr=trimesh.collision.CollisionManager();mgr.add_object("a",a)
    hit,contacts=mgr.in_collision_single(b,return_data=True)
    # Triangle boundary collision alone misses containment, so check inside if both are closed.
    contained=False
    if a.is_watertight and b.is_watertight:
        contained=bool(np.all(a.contains(b.vertices)) or np.all(b.contains(a.vertices)))
    return {"collision":bool(hit or contained),"contact_count":len(contacts),"containment":contained,"pass":not(hit or contained)}
def triangulate(projections,observations):
    P=[finite(x) for x in projections];obs=[finite(x) for x in observations]
    require(len(P)==len(obs)>=2 and all(p.shape==(3,4) for p in P) and all(o.shape==obs[0].shape for o in obs) and obs[0].ndim==2 and obs[0].shape[1]==2,"matched 2D landmarks and projection matrices")
    pts=[]
    for i in range(len(obs[0])):
        A=np.array([r for p,o in zip(P,obs) for r in (o[i,0]*p[2]-p[0],o[i,1]*p[2]-p[1])]);_,sv,v=np.linalg.svd(A);require(sv[-2]>1e-9 and abs(v[-1,3])>1e-9,"degenerate triangulation")
        x=v[-1,:3]/v[-1,3];require(all((p@np.r_[x,1])[2]>0 for p in P),"point behind camera");pts.append(x)
    return np.array(pts)
def spring(target,fps=30,frequency=3,damping=.85):
    x=finite(target);require(len(x)>1 and fps>0 and frequency>0 and damping>=0,"motion parameters")
    dt=1/fps;w=2*np.pi*frequency;steps=max(1,math.ceil(w*dt/.2));require(steps<=100,"motion budget");h=dt/steps
    pos=x[0].copy();vel=np.zeros_like(pos);out=[pos.copy()]
    for goal in x[1:]:
        for _ in range(steps):vel+=(w*w*(goal-pos)-2*damping*w*vel)*h;pos+=vel*h
        out.append(pos.copy())
    return np.array(out)
def animation_qa(positions,fps,contact=(),contact_tol=.02,loop=False,loop_tol=.01,edges=(),stretch_tol=.05):
    p=finite(positions);require(p.ndim==3 and p.shape[2]==3 and len(p)>=2 and fps>0,"expected frames x joints x xyz")
    speed=np.linalg.norm(np.diff(p,axis=0)*fps,axis=2);fail=[];slip=[]
    for c in contact:
        j,start,end=c["joint"],c["start"],c["end"];require(0<=j<p.shape[1] and 0<=start<end<len(p),"invalid contact interval")
        d=float(np.max(np.linalg.norm(p[start:end+1,j]-p[start,j],axis=1)));slip.append(d)
        if d>contact_tol:fail.append("contact slip")
    seam=float(np.linalg.norm(p[0]-p[-1],axis=1).max())
    if loop and seam>loop_tol:fail.append("loop discontinuity")
    stretch=[]
    for j,k in edges:
        l=np.linalg.norm(p[:,j]-p[:,k],axis=1);require(l[0]>1e-8,"zero-length rest link");e=float(np.max(np.abs(l/l[0]-1)));stretch.append(e)
        if e>stretch_tol:fail.append("link stretch")
    return {"pass":not fail,"errors":fail,"frames":len(p),"max_speed":float(speed.max()),"loop_error":seam,"contact_slip":slip,"link_stretch":stretch}
def material_sample(image,m):
    im=np.asarray(image);m=np.asarray(m,bool);require(im.shape[:2]==m.shape and im.ndim==3 and im.shape[2]>=3 and m.any(),"image/mask mismatch")
    rgb=im[:,:,:3][m].astype(float)/255;linear=np.where(rgb<=.04045,rgb/12.92,((rgb+.055)/1.055)**2.4)
    return {"linear_rgb_median":np.median(linear,axis=0).tolist(),"status":"appearance_only","warning":"lighting, BRDF and intrinsic albedo cannot be uniquely recovered from an uncalibrated image"}
def completeness(required,present):
    require(len(set(required))==len(required) and len(required)>0,"unique required parts")
    missing=sorted(set(required)-set(present));return {"pass":not missing,"missing":missing}
def accept(evidence,required,visual_approved=False):
    require(len(required)>0 and len(set(required))==len(required),"explicit required gates")
    missing=[k for k in required if k not in evidence];failed=[k for k in required if k in evidence and evidence[k].get("pass") is not True]
    return {"ok":True,"pass":not missing and not failed and visual_approved is True,"errors":missing+failed+([] if visual_approved is True else ["visual review unverified"]),"warnings":[],"missing":missing,"failed":failed}
def optimize_mask(ref,pred,radius=12):
    require(0<=radius<=64,"search budget")
    a=np.asarray(ref,bool);b=np.asarray(pred,bool);require(a.shape==b.shape and a.any() and b.any(),"mask mismatch")
    best=(-1,None)
    for dy in range(-radius,radius+1):
        for dx in range(-radius,radius+1):
            t=cv2.warpAffine(b.astype(np.uint8),np.float32([[1,0,dx],[0,1,dy]]),(b.shape[1],b.shape[0]),flags=cv2.INTER_NEAREST,borderMode=cv2.BORDER_CONSTANT)>0
            score=fidelity(a,t)["iou"]
            if score>best[0]:best=(score,[dx,dy])
    return {"iou":best[0],"shift_xy":best[1],"pass":best[0]>=PROFILE["silhouette_iou"]}
def refine(candidates,evaluate,max_attempts=8,max_seconds=300):
    require(1<=max_attempts<=32 and max_seconds>0,"invalid budget")
    start=time.monotonic();attempts=[];best=None
    for i,c in enumerate(candidates):
        if i>=max_attempts or time.monotonic()-start>=max_seconds:break
        r=evaluate(c);require(isinstance(r,dict) and np.isfinite(float(r["score"])),"invalid evaluation")
        attempts.append({"candidate":c,"result":r})
        if best is None or r["score"]>best["result"]["score"]:best=attempts[-1]
        if r.get("pass") is True:return {"pass":True,"selected":attempts[-1],"attempts":attempts}
    return {"pass":False,"selected":best,"attempts":attempts,"reason":"budget or candidates exhausted"}
def generate(kind,args):
    if kind=="loft":return loft(**args)
    if kind=="organic":return organic(**args)
    if kind=="cad":
        from build123d import Box, Cylinder, export_stl
        import tempfile
        size=finite(args["size"]);radius=float(args["hole_radius"]);require(size.shape==(3,) and np.all(size>0) and 0<radius<min(size[:2])/2,"CAD dimensions")
        shape=Box(*map(float,size))-Cylinder(radius,float(size[2])*2)
        require(shape.is_valid,"invalid CAD shape")
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/"cad.stl";export_stl(shape,p,tolerance=.001,angular_tolerance=.05);return trimesh.load_mesh(p)
    raise ValueError("unknown generator")
def load_mesh(p):
    m=trimesh.load_mesh(p);require(isinstance(m,trimesh.Trimesh) and len(m.faces)>0,"mesh required");return m
def run_job(job,root):
    root=pathlib.Path(root).resolve()
    def path(name):
        p=(root/name).resolve();require(p.is_relative_to(root),"path outside job root");return p
    op=job["operation"];a=job.get("args",{});out=path(job["output"]);require(not out.exists(),"refuse overwrite")
    if op=="generate":
        m=generate(a["kind"],a["parameters"]);m.export(out);return {"output":str(out),"topology":topology(m),"sha256":sha(out)}
    if op=="visual_hull":
        m=visual_hull([mask(path(x)) for x in a["masks"]],a["projections"],a["bounds"],a["step"]);m.export(out);return {"output":str(out),"topology":topology(m),"sha256":sha(out)}
    if op=="detail":
        m=detail(load_mesh(path(a["mesh"])),a["amplitude"],a["frequency"]);m.export(out);return {"output":str(out),"topology":topology(m)}
    if op=="uv":
        m=uv_atlas(load_mesh(path(a["mesh"])));m.export(out);return {"output":str(out),"vertices":len(m.vertices)}
    if op=="reference":r=reference_info(mask(path(a["mask"])))
    elif op=="calibrate":r=calibrate(**a)
    elif op=="fidelity":r=fidelity(mask(path(a["reference"])),mask(path(a["candidate"])),a.get("threshold",.95))
    elif op=="surface_distance":r=surface_distance(load_mesh(path(a["reference"])),load_mesh(path(a["candidate"])),a.get("count",10000),a.get("tolerance",.01))
    elif op=="topology":r=topology(load_mesh(path(a["mesh"])),closed=a.get("closed",True))
    elif op=="continuity":r=continuity(load_mesh(path(a["mesh"])),a.get("limit_deg",35))
    elif op=="collision":r=collision(load_mesh(path(a["a"])),load_mesh(path(a["b"])))
    elif op=="triangulate":r={"positions":triangulate(**a).tolist()}
    elif op=="spring":r={"positions":spring(**a).tolist()}
    elif op=="animation_qa":r=animation_qa(**a)
    elif op=="material_sample":
        im=cv2.imread(str(path(a["image"])));require(im is not None,"unreadable color image");r=material_sample(cv2.cvtColor(im,cv2.COLOR_BGR2RGB),mask(path(a["mask"])))
    elif op=="completeness":r=completeness(**a)
    elif op=="optimize_mask":r=optimize_mask(mask(path(a["reference"])),mask(path(a["candidate"])),a.get("radius",12))
    elif op=="accept":r=accept(**a)
    elif op=="profile":r=PROFILE.copy()
    elif op=="refine_loft":
        target=load_mesh(path(a["reference"]));candidates=a["candidates"]
        def evaluate(c):
            m=loft(**c);t=topology(m);d=surface_distance(target,m,count=a.get("samples",3000),tolerance=a.get("tolerance",.01))
            return {"pass":t["pass"] and d["pass"],"score":-d["p95"],"distance":d,"topology":t}
        r=refine(candidates,evaluate,a.get("max_attempts",PROFILE["max_attempts"]))
        if r["pass"]:
            targetout=path(a["mesh_output"]);require(not targetout.exists(),"refuse mesh overwrite");loft(**r["selected"]["candidate"]).export(targetout);r["mesh_sha256"]=sha(targetout)
    else:raise ValueError("unknown operation: "+op)
    out.write_text(json.dumps(r,indent=2,allow_nan=False),encoding="utf8");return r
def main():
    p=argparse.ArgumentParser();p.add_argument("job",type=pathlib.Path);args=p.parse_args()
    job=json.loads(args.job.read_text(encoding="utf-8-sig"));result=run_job(job,args.job.parent)
    print(json.dumps(result,allow_nan=False));return 0 if result.get("pass",result.get("topology",{}).get("pass",True)) else 1
if __name__=="__main__":raise SystemExit(main())
