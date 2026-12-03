"""One-command technical production pipeline, with artifact-bound visual review.
Uses installed isolated Python + an explicitly trusted Blender executable.
All project files are scoped to the job directory; refuses overwrites.
"""
import argparse, json, pathlib, sys, subprocess, time, os
import ark_production as a
import ark_reference_fit as fit
HERE=pathlib.Path(__file__).resolve().parent
def read(p):return json.loads(p.read_text(encoding="utf-8-sig"))
def write(p,r):
    with p.open("x",encoding="utf8") as f:json.dump(r,f,indent=2,allow_nan=False)
def scoped(root,name):
    p=(root/name).resolve();a.require(p.is_relative_to(root),"path escapes project");return p
def run(jobfile,blender):
    root=jobfile.parent.resolve();job=read(jobfile)
    a.require(job.get("profile","Maximum Fidelity")=="Maximum Fidelity","unsupported production profile")
    fitfile=scoped(root,job["fit_job"]);blfile=scoped(root,job["blender_job"])
    a.require(fitfile.parent==blfile.parent==root,"job manifests must share root")
    rf=read(fitfile);rb=read(blfile);receipt=scoped(root,job["receipt"])
    a.require(not receipt.exists(),"receipt already exists")
    selected=scoped(root,rf["mesh_output"]);resultfit=scoped(root,rf["output"]);qa=scoped(root,rb["report"]);asset=scoped(root,rb["output"])
    a.require(not any(p.exists() for p in [selected,resultfit,qa,asset]),"refuse overwrite")
    a.require(any(scoped(root,o["mesh"])==selected for o in rb["parts"]),"Blender job must consume selected geometry")
    start=time.monotonic()
    result=fit.run(rf,root)
    if not result["pass"]:
        r={"ok":True,"pass":False,"errors":["reference gate failed"],"warnings":[],"final_accepted":False,"stage":"reference"}
        write(receipt,r);return r
    # Use independently launched Blender with timeout. Timeout kills direct process.
    timeout=int(job.get("blender_timeout_s",300));a.require(1<=timeout<=1800,"Blender timeout")
    cmd=[str(blender),"-b","--factory-startup","--disable-autoexec","--python-exit-code","1","-P",str(HERE/"ark_blender.py"),"--",str(blfile)]
    with (root/"blender.log").open("x",encoding="utf8") as log:
        proc=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,timeout=timeout)
    if proc.returncode or not qa.is_file() or not asset.is_file():
        r={"ok":True,"pass":False,"errors":["Blender technical gate failed"],"warnings":[],"final_accepted":False,"stage":"blender","exit_code":proc.returncode}
        write(receipt,r);return r
    q=read(qa)
    a.require(q.get("pass") is True,"technical report failed")
    renders=[pathlib.Path(p).resolve() for p in q["renders"]]
    a.require(len(renders)>=1 and all(x.is_relative_to(root) and x.is_file() for x in renders),"required rendered paths missing or invalid")
    hashes={str(x.relative_to(root)):a.sha(x) for x in [selected,resultfit,qa,asset,*renders]}
    r={"ok":True,"pass":False,"technical_pass":True,"errors":["visual review pending"],"warnings":[],"final_accepted":False,"stage":"review","profile":"Maximum Fidelity","artifacts":hashes,"elapsed_seconds":time.monotonic()-start}
    write(receipt,r);return r
def review(receipt,reviewfile,out):
    root=receipt.parent.resolve();r=read(receipt);v=read(reviewfile)
    a.require(r.get("technical_pass") is True and r.get("stage")=="review","technical gates not passed")
    for name,digest in r["artifacts"].items():a.require(a.sha(scoped(root,name))==digest,"artifact changed: "+name)
    a.require(v.get("reviewed_receipt_sha256")==a.sha(receipt),"review not bound to receipt")
    a.require(v.get("reviewer") and isinstance(v.get("observations"),list) and v["observations"],"explicit visual observations required")
    a.require(type(v.get("approved")) is bool,"explicit Boolean approval")
    a.require(isinstance(v.get("limitations"),list),"limitations required")
    accepted=v["approved"] is True
    result={"ok":True,"pass":accepted,"errors":[] if accepted else ["visual review rejected"],"warnings":[],"final_accepted":accepted,"review":v,"artifacts":r["artifacts"]}
    write(out,result);return result
def main():
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest="command",required=True)
    x=sub.add_parser("run");x.add_argument("job",type=pathlib.Path);x.add_argument("--blender",required=True,type=pathlib.Path)
    y=sub.add_parser("review");y.add_argument("receipt",type=pathlib.Path);y.add_argument("review",type=pathlib.Path);y.add_argument("output",type=pathlib.Path)
    q=p.parse_args()
    r=run(q.job.resolve(),q.blender.resolve()) if q.command=="run" else review(q.receipt.resolve(),q.review.resolve(),q.output.resolve())
    print(json.dumps(r,allow_nan=False))
    # Review-pending is intentionally nonzero: cannot be mistaken for completed QA.
    return 0 if r["pass"] else 1
if __name__=="__main__":raise SystemExit(main())
