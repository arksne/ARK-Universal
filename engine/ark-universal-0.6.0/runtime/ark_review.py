"""Bind multi-view review to exact asset, renders and technical report.
A review receipt is not proof of independent photography or human authorship."""
import json
from ark_quality import req,path,sha,ids
from ark_adaptive import assess_views
def review(root,spec):
    asset=path(root,spec['asset']);tech=path(root,spec['technical_report'])
    report=json.loads(tech.read_text(encoding='utf-8-sig'))
    digest=sha(asset)
    req(report.get('blend_sha256',report.get('source_sha256'))==digest,'technical evidence is stale or mismatched')
    req(type(report.get('pass')) is bool,'technical report missing gate')
    required=spec['required_views'];ids(required)
    views=spec['views'];hashes={spec['asset']:digest,spec['technical_report']:sha(tech)}
    ids([v['view'] for v in views])
    ids([v['render'] for v in views])
    for v in views:
        p=path(root,v['render']);req(p.suffix.lower() in ('.png','.jpg','.jpeg') and p.stat().st_size>32,'image evidence required')
        h=sha(p);req(h==v['sha256'],'render changed since review')
        hashes[v['render']]=h
        req(isinstance(v.get('reviewer'),str) and v['reviewer'].strip(),'reviewer provenance required')
    result=assess_views(required,views)
    return {'pass':report['pass'] and result['pass'],'technical_pass':report['pass'],'visual_pass':result['pass'],'review':result,'hashes':hashes,'scope':'hash-bound agent or human observations; no automatic image interpretation or calibrated fidelity'}
