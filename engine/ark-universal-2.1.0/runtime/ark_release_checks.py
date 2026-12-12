"""Explicit requirement contracts and independent bounded probes. No user report grants PASS."""
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib,math
import numpy as np
import trimesh
from ark_deep21 import template_fit,sweep_mesh,joint_limits,support_balance,spring_track,retarget_local,texture_budget,landmark_projection

# Candidate routes are not certification. Empty routes mean the feature is not implemented.
# Full acceptance requires each listed independent check, including real fixtures where specified.
def contract(routes,acceptance):return {'candidate_routes':routes,'full_acceptance':acceptance,'full_verifier':'not_implemented'}
CONTRACTS={
 'G01':contract(['template_fit'],'Real licensed anatomical mesh: landmark errors, preserved topology, self-intersections and deformation across subjects.'),
 'G02':contract(['sweep_mesh'],'Curved and variable profiles: reopened mesh, radius/orientation errors, manifold edges, self-intersections, degenerate input rejection.'),
 'G03':contract(['blender_worker:detail_region','sculpt_strokes'],'Measured masked edits, outside-mask preservation, valid topology and visual inspection.'),
 'G04':contract(['anatomical_loops','blender_worker:surface_review'],'Real anatomical mesh, quad flow, joint deformation and topology review; authored rings alone insufficient.'),
 'G05':contract(['sew_patterns','blender_worker:cloth_pattern'],'Pattern dimensions, sewing closure, fit and collision across animated real garment.'),
 'G06':contract(['blender_worker:asset_integrity'],'Independent source/reimport comparison of UVs, materials, texture links, names and topology.'),
 'G07':contract(['blender_worker:bake_compare','bake_quality'],'High/low real mesh pair, normal-map and rendered error, UV and seam checks.'),
 'A01':contract(['joint_limits','blender_worker:audit_motion'],'Joint limits, actual sampled movement, frame-rate and angle convention tests on real rig.'),
 'A02':contract(['retarget_local'],'Recorded motion with different rest bases, orientation accuracy, root movement and contact review.'),
 'A03':contract(['support_balance'],'Known support polygon and independent measured COM of real rig, dynamic cases separately scoped.'),
 'A04':contract(['spring_track'],'Analytic reference trajectory, step response, multiple time steps, stability and bounded secondary motion on rig.'),
 'A05':contract(['multi_effector_ik','blender_worker:limb_bake_rig','deformation_audit'],'Reachable/unreachable IK, FK switch continuity, constraints and actual corrective skin deformation.'),
 'A06':contract(['blender_worker:contact','blender_worker:audit_motion','weight_audit','loop_audit'],'Actual animated scene: contacts, weights, loops, frame coverage and reimport.'),
 'A07':contract(['gait_targets','blender_worker:author_motion','blender_worker:audit_motion'],'Real walking, stopping, interacting, contacts and complete mesh collision checks; no complete backend.'),
 'O01':contract(['blender_worker:dynamic_lod'],'Measured camera distance transitions, render fidelity, frame timings and persistence.'),
 'O02':contract(['blender_worker:compute_probe'],'Measured Edit/Preview/Final profile differences and hardware data; probe alone insufficient.'),
 'O03':contract(['texture_budget','blender_worker:texture_resize'],'Actual memory measurements, texture resampling and measured visual error.'),
 'O04':contract(['blender_worker:optimize_scene','blender_worker:uv_repair'],'Instancing, deduplication and atlas with independent data-preservation and memory measurements.'),
 'O05':contract(['blender_worker:compute_probe'],'Controlled CPU/GPU FPS and memory benchmark on real scenes; discovery alone insufficient.'),
 'V01':contract(['visual_hull'],'Calibrated real multiview dataset and held-out views, geometry distance and coverage.'),
 'V02':contract(['landmark_projection'],'Independent holdout camera/landmarks, nonduplicated views and measured projection error.'),
 'V03':contract(['regional_compare'],'Independent regions of real reference and candidate, color/material and defect measurement.'),
 'V04':contract(['template_fit','bounded_repair'],'Reproducible defect measurement before/after, independent holdout, bounded repair and regression.'),
 'V05':contract(['anatomy_detect','neural_depth_surface','fit_body_photo'],'General semantic reference and learned 3D benchmark; current bounded models insufficient.'),
 'V06':contract(['neural_depth_surface','visual_hull'],'Licensed real scans/photos and independent ground truth, calibrated scale and held-out geometry.'),
 'P01':contract(['capabilities'],'Unified registry, executable compatibility matrix, job schemas and failure handling across all historical routes.'),
 'P02':contract(['cached_pipeline'],'Hash validation, authenticated or independent cache receipts, stale/forged/corrupt evidence, concurrency and invalidation.'),
 'P03':contract(['release_gate'],'Independent complete requirement verifiers, positive and negative release fixtures, no missing IDs or self-assertions.'),
 'P04':contract(['execute_pipeline','blender_worker:clip_preview'],'One real asset, rig, motion, render and video with independently bound artifacts.'),
 'P05':contract(['capabilities','blender_worker:compute_probe'],'Clean install, chat/panel actual use and supported Blender LTS E2E.'),
 'P06':contract(['production_gate','character_visual_gate','bounded_repair'],'Independent multi-angle visual review, defect queue and verified corrective cycle.'),
 'P07':contract(['cached_pipeline','execute_pipeline'],'Process cancellation/restart recovery, output integrity and safe resumption under real fault injection.'),
 'P08':contract(['blender_worker:cloth_pattern','blender_worker:fire'],'Same real animated character, cloth/hair/FX, collision and temporal fidelity.'),
 'O06':contract(['blender_worker:preserve_fx','fx_quality_gate'],'Real source/optimized FX comparison over all required frames, independent image/material checks and measured speed.'),
}

def _template():
 v=[[0,0,0],[1,0,0],[2,0,0],[3,0,0]]
 r=template_fit(v,[[0,1],[1,2],[2,3]],[{'vertex':0,'target':[0,.1,0]},{'vertex':3,'target':[3,0,0]}])
 result=np.asarray(r['vertices']);error=float(np.max(np.abs(result[[0,3]]-[[0,.1,0],[3,0,0]])))
 return {'pass':bool(r['pass'] and result.shape==(4,3) and np.isfinite(result).all() and error<1e-9 and 0<result[1,1]<.1),'anchor_error':error,'vertices':len(result)}

def _sweep():
 with TemporaryDirectory(prefix='ark-release-probe-') as td:
  root=Path(td)
  r=sweep_mesh(root,[{'center':[0,0,z],'radii':[.2,.1]} for z in [0,.5,1]],'sweep.ply',segments=32)
  f=root/'sweep.ply'
  # Re-read serialized artifact; do not trust returned mesh metadata alone.
  m=trimesh.load_mesh(f,process=False)
  edges=np.sort(m.edges,axis=1);_,incidence=np.unique(edges,axis=0,return_counts=True)
  bounds=m.bounds;vol=float(m.volume);expected=.2*.1*math.pi
  error=float(np.max(np.abs(bounds-[[-.2,-.1,0],[.2,.1,1]])))
  return {'pass':bool(r['pass'] and len(m.vertices)==96 and len(m.faces)==188 and np.all(incidence==2) and m.is_winding_consistent and error<1e-6 and abs(vol-expected)/expected<.02),'vertices':len(m.vertices),'triangles':len(m.faces),'closed_edges':bool(np.all(incidence==2)),'bounds_error_m':error,'volume_m3':vol,'analytic_volume_m3':expected,'artifact_sha256':hashlib.sha256(f.read_bytes()).hexdigest(),'artifact_retained':False}

def _limits():
 limits=[[[-30,30],[-15,15],[-20,20]]]
 good=joint_limits([[[0,0,0]],[[2,1,0]]],limits)
 bad=joint_limits([[[0,0,0]],[[45,0,0]]],limits)
 fast=joint_limits([[[0,0,0]],[[20,0,0]]],limits)
 return {'pass':bool(good['pass'] and not bad['pass'] and bad['limit_violations']==1 and not fast['pass'] and good['max_euler_speed_deg_s']==48),'measured_speed':good['max_euler_speed_deg_s'],'expected_speed':48,'out_of_bounds_rejected':not bad['pass'],'overspeed_rejected':not fast['pass']}

def _balance():
 polygon=[[-1,-1],[1,-1],[1,1],[-1,1]]
 inside=support_balance([[0,0,1]],polygon);outside=support_balance([[1.5,0,1]],polygon)
 return {'pass':bool(inside['pass'] and not outside['pass'] and abs(inside['min_margin_m']-1)<1e-9 and abs(outside['min_margin_m']+.5)<1e-9),'inside_margin':inside['min_margin_m'],'outside_margin':outside['min_margin_m']}

def _spring():
 targets=[[0.]]*10+[[1.]]*100
 result=spring_track(targets);x=np.asarray(result['positions']);error=float(abs(x[-1,0]-1))
 return {'pass':bool(result['pass'] and x.shape==(110,1) and np.isfinite(x).all() and x[0,0]==0 and 0<x[10,0]<1 and error<1e-4),'final_error':error,'first_step':float(x[10,0])}

def _retarget():
 # Analytic quarter turn about Z conjugated by a quarter turn about X: axis becomes -Y.
 q=[[[0,0,0,1]],[[0,0,math.sqrt(.5),math.sqrt(.5)]]]
 b=[[math.sqrt(.5),0,0,math.sqrt(.5)]]
 r=retarget_local(q,b,24,48)
 end=np.asarray(r['quaternions'][-1][0]);expected=np.array([0,-math.sqrt(.5),0,math.sqrt(.5)])
 error=float(min(np.linalg.norm(end-expected),np.linalg.norm(end+expected)))
 return {'pass':bool(len(r['times_s'])==3 and error<1e-9 and np.allclose(np.linalg.norm(r['quaternions'],axis=-1),1)),'quaternion_error':error,'frames':len(r['times_s'])}
def _texture():
 # Independent RGBA8 square oracle: sum 1 + 4 + ... + 4**k texels, including 1x1.
 r=texture_budget([{'id':'fixture','width':1024,'height':1024,'min_side':256}],2)
 before_bytes=4*(4**11-1)//3
 after_bytes=4*(4**10-1)//3
 image=r['images'][0]
 ok=r['pass'] and r['before_mb']*1024**2==before_bytes and r['after_mb']*1024**2==after_bytes
 return {'pass':bool(ok and image['w']==image['h']==512),'before_mib':r['before_mb'],'after_mib':r['after_mb']}
def _projection():
 p=[[0,0,0],[.2,.1,0]]
 v={'id':'held','holdout':True,'projection':[[100,0,0,64],[0,100,0,64],[0,0,0,1]],'pixels':[[64,64],[84,74]]}
 good=landmark_projection(p,[v]);bad=landmark_projection(p,[{**v,'pixels':[[64,64],[94,74]]}])
 return {'pass':bool(good['pass'] and not bad['pass'] and good['views'][0]['max_px']<1e-9 and abs(bad['views'][0]['max_px']-10)<1e-9),'zero_error':good['views'][0]['max_px'],'perturbed_error':bad['views'][0]['max_px']}
PROBES={'A02':_retarget,'O03':_texture,'V02':_projection,'G01':_template,'G02':_sweep,'A01':_limits,'A03':_balance,'A04':_spring}
def run_probe(id):
 if id not in PROBES:return {'pass':False,'status':'NOT_TESTED','scope':'no independent probe implemented'}
 try:
  result=PROBES[id]()
  return {**result,'status':'PASS' if result.get('pass') is True else 'FAIL','scope':'bounded synthetic fixture; not full requirement acceptance'}
 except Exception as exc:
  return {'pass':False,'status':'FAIL','error':type(exc).__name__,'scope':'bounded synthetic fixture'}