"""Generic reference-fit and acceptance orchestration for explicit CPU candidates.
No automated artistic approval; calibrated silhouettes and/or an aligned 3D reference required.
"""
import argparse, pathlib, json, math, hashlib, time
import numpy as np, cv2
import ark_production as a
def projection_mask(mesh,P,shape):
    P=a.finite(P);a.require(P.shape==(3,4),"projection matrix 3x4")
    h,w=map(int,shape);a.require(0<h<=4096 and 0<w<=4096 and h*w<=8_000_000,"image budget")
    q=np.c_[mesh.vertices,np.ones(len(mesh.vertices))]@P.T
    a.require(np.all(q[:,2]>1e-7),"all mesh vertices must be in front of camera")
    uv=q[:,:2]/q[:,2:];a.require(np.max(np.abs(uv))<1e6,"projection out of bounds")
    uv=np.rint(uv).astype(np.int32)
    out=np.zeros((h,w),np.uint8)
    for tri in uv[mesh.faces]:
        if tri[:,0].max()<0 or tri[:,0].min()>=w or tri[:,1].max()<0 or tri[:,1].min()>=h:continue
        cv2.fillConvexPoly(out,tri,1)
    return out.astype(bool)
def mask_gate(mesh,views,threshold):
    results=[]
    for v in views:
        r=a.fidelity(v["mask"],projection_mask(mesh,v["projection"],v["mask"].shape),threshold)
        results.append({"id":v["id"],**r})
    return {"pass":bool(results) and all(v["pass"] for v in results),"views":results,"worst_iou":min((v["iou"] for v in results),default=0)}
def readjob(p):
    return json.loads(pathlib.Path(p).read_text(encoding="utf-8-sig"))
def run(job,root):
    root=pathlib.Path(root).resolve()
    def p(n):
        path=(root/n).resolve();a.require(path.is_relative_to(root),"path escapes project");return path
    out=p(job["output"]);mesh_out=p(job["mesh_output"]);a.require(not out.exists() and not mesh_out.exists(),"no overwrite")
    training=[];holdout=[];ids=set()
    for view in job.get("views",[]):
        a.require(view["id"] not in ids,"duplicate view");ids.add(view["id"])
        item={"id":view["id"],"mask":a.mask(p(view["mask"])),"projection":view["projection"]}
        (holdout if view.get("holdout",False) else training).append(item)
    ref=a.load_mesh(p(job["reference_mesh"])) if job.get("reference_mesh") else None
    a.require(ref is not None or (len(training)>=2 and len(holdout)>=1),"aligned mesh reference or at least two fitting views and one held-out view required")
    threshold=float(job.get("iou_threshold",a.PROFILE["silhouette_iou"]));a.require(0<threshold<=1,"threshold")
    tolerance=float(job.get("surface_tolerance",.01));a.require(tolerance>0,"tolerance")
    start=time.monotonic();limit=int(job.get("max_attempts",a.PROFILE["max_attempts"]));a.require(1<=limit<=32,"attempt budget")
    seconds=float(job.get("max_seconds",a.PROFILE["max_seconds"]));a.require(seconds>0,"time budget")
    attempts=[];selected=None;best_score=-math.inf
    for c in job["candidates"][:limit]:
        if time.monotonic()-start>=seconds:break
        m=a.load_mesh(p(c["mesh"])) if "mesh" in c else a.generate(c["kind"],c["parameters"])
        topo=a.topology(m)
        fit=mask_gate(m,training,threshold) if training else None
        surface=a.surface_distance(ref,m,count=int(job.get("samples",2000)),tolerance=tolerance) if ref is not None else None
        score=(fit["worst_iou"] if fit else 1)-(surface["p95"]/tolerance if surface else 0)
        passed=topo["pass"] and (fit is None or fit["pass"]) and (surface is None or surface["pass"])
        record={"candidate":c,"topology":topo,"fit":fit,"surface":surface,"fit_pass":passed,"score":score}
        attempts.append(record)
        if passed and score>best_score:best_score=score;selected=(m,record)
    result={"ok":True,"pass":False,"errors":[],"warnings":[],"attempts":attempts,"profile":a.PROFILE["name"],"visual_review":"pending","final_accepted":False}
    if selected is None:result["errors"].append("no candidate passed fitting gates")
    else:
        m,record=selected;result["selected"]=record
        check=mask_gate(m,holdout,threshold) if holdout else None
        result["holdout"]=check
        # Held-out view is independent: never choose a different candidate using it.
        if check is not None and not check["pass"]:result["errors"].append("held-out view failed")
        else:
            m.export(mesh_out);result["mesh_sha256"]=a.sha(mesh_out);result["pass"]=True
    out.write_text(json.dumps(result,indent=2,allow_nan=False),encoding="utf8");return result
if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("job",type=pathlib.Path);args=parser.parse_args()
    r=run(readjob(args.job),args.job.parent);print(json.dumps(r,allow_nan=False));raise SystemExit(0 if r["pass"] else 1)
