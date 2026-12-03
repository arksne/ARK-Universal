"""New 0.4 operations, isolated project files, legacy compatibility."""
import argparse,json,sys
from pathlib import Path
import ark_quality as q
import ark_adaptive as adaptive
import ark_review
import ark_geometry as g
import ark_production as old

def run(job,root):
    op=job['operation'];args=job.get('args',{});out=q.path(root,job['output']);q.req(not out.exists(),"refuse overwrite")
    if op in g.GENERATORS:
        q.req(out.suffix.lower() in ('.stl','.obj','.ply'),"mesh format")
        m=g.GENERATORS[op](**args);r=old.topology(m)
        q.req(r['pass'],"generated mesh gate failed")
        with out.open('xb') as f:
            raw=m.export(file_type=out.suffix[1:]);f.write(raw.encode('utf8') if isinstance(raw,str) else raw)
        return {'pass':True,'topology':r,'sha256':q.sha(out),'output':str(out)}
    if op=='receipt':r={'pass':True,'hashes':q.receipt(root,args['files'])}
    elif op=='verify_receipt':r=q.verify(root,args['hashes'])
    elif op=='bound_review':r=ark_review.review(root,args)
    elif op in adaptive.OPERATIONS:r=adaptive.OPERATIONS[op](**args)
    elif op in q.OPERATIONS:r=q.OPERATIONS[op](**args)
    else:return old.run_job(job,root)
    with out.open('x',encoding='utf8') as f:json.dump(r,f,indent=2,allow_nan=False)
    return r
def main():
    a=argparse.ArgumentParser();a.add_argument('job',type=Path);p=a.parse_args().job.resolve()
    r=run(json.loads(p.read_text(encoding='utf-8-sig')),p.parent);print(json.dumps(r,allow_nan=False));return 0 if r.get('pass',r.get('topology',{}).get('pass',True)) else 1
if __name__=='__main__':sys.exit(main())
