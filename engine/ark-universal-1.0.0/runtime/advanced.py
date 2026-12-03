"""Optional real CPU/C++ backend adapters, bounded schemas, no arbitrary executable input."""
import math,numpy as np
from pathlib import Path
from production import safe
def pendulum_sim(length=1,mass=1,angle=.4,dt=.002,steps=1000):
 import mujoco
 if not all(math.isfinite(x) and x>0 for x in [length,mass,dt]) or not math.isfinite(angle) or not 1<=steps<=10000 or not .0001<=dt<=.02:raise ValueError('simulation budget')
 xml=f'<mujoco><option timestep="{dt}" gravity="0 0 -9.81" integrator="RK4"/><worldbody><body><joint name="hinge" type="hinge" axis="0 1 0"/><geom type="capsule" fromto="0 0 0 0 0 {-length}" size=".025" mass="{mass}"/></body></worldbody></mujoco>'
 m=mujoco.MjModel.from_xml_string(xml);d=mujoco.MjData(m);d.qpos[0]=angle;mujoco.mj_forward(m,d);q=[]
 for k in range(steps):
  mujoco.mj_step(m,d);q.append(float(d.qpos[0]))
 return {'pass':bool(np.isfinite(q).all()),'min_angle_rad':min(q),'max_angle_rad':max(q),'samples':steps,'angles_rad':q,'scope':'single hinge RK4 example; not vehicle or full-body simulation'}
def usd_mesh_roundtrip(root,vertices,faces,usd_output):
 from pxr import Usd,UsdGeom,Vt,Gf
 out=safe(root,usd_output)
 if out.exists() or out.suffix.lower() not in ('.usda','.usdc') or not 3<=len(vertices)<=100000 or not faces:raise ValueError('USD bounds')
 if any(len(v)!=3 or not all(math.isfinite(x) for x in v) for v in vertices) or any(len(f)<3 or any(type(i)!=int or i<0 or i>=len(vertices) for i in f) for f in faces):raise ValueError('invalid mesh')
 st=Usd.Stage.CreateNew(str(out));UsdGeom.SetStageUpAxis(st,UsdGeom.Tokens.z);UsdGeom.SetStageMetersPerUnit(st,1)
 m=UsdGeom.Mesh.Define(st,'/Asset');m.CreatePointsAttr([Gf.Vec3f(*v) for v in vertices]);m.CreateFaceVertexCountsAttr([len(f) for f in faces]);m.CreateFaceVertexIndicesAttr([i for f in faces for i in f]);st.GetRootLayer().Save()
 st=Usd.Stage.Open(str(out));m=UsdGeom.Mesh.Get(st,'/Asset');actual=np.asarray(m.GetPointsAttr().Get());err=float(np.max(np.abs(actual-np.asarray(vertices))))
 return {'pass':err<1e-5 and list(m.GetFaceVertexCountsAttr().Get())==[len(f) for f in faces] and list(m.GetFaceVertexIndicesAttr().Get())==[i for f in faces for i in f],'vertices':len(actual),'max_error_m':err,'file':usd_output,'scope':'single static mesh, not full rig/USD exchange'}
def materialx_surface(root,base_color,roughness,metalness,material_output):
 import MaterialX as mx
 p=safe(root,material_output)
 if p.exists() or p.suffix.lower()!='.mtlx' or len(base_color)!=3 or not all(math.isfinite(x) and 0<=x<=1 for x in [*base_color,roughness,metalness]):raise ValueError('PBR input')
 doc=mx.createDocument();lib=mx.createDocument();mx.loadLibraries(mx.getDefaultDataLibraryFolders(),mx.getDefaultDataSearchPath(),lib);doc.importLibrary(lib)
 surf=doc.addNode('standard_surface','ark_surface','surfaceshader');surf.setInputValue('base_color',mx.Color3(*base_color),'color3');surf.setInputValue('specular_roughness',roughness,'float');surf.setInputValue('metalness',metalness,'float')
 mat=doc.addNode('surfacematerial','ark_material','material');mat.setConnectedNode('surfaceshader',surf)
 valid,msg=doc.validate();mx.writeToXmlFile(doc,str(p));r=mx.createDocument();mx.readFromXmlFile(r,str(p));ok,notes=r.validate()
 return {'pass':bool(valid and ok),'file':material_output,'validation':str(msg)+str(notes),'scope':'MaterialX standard_surface graph, not rendered shader parity'}
def harmonic_scalar(vertices,faces,boundary,values):
 import igl
 v=np.asarray(vertices,dtype=np.float64);f=np.asarray(faces,dtype=np.int64);b=np.asarray(boundary,dtype=np.int64);bc=np.asarray(values,dtype=np.float64)
 if v.ndim!=2 or v.shape[1]!=3 or f.ndim!=2 or f.shape[1]!=3 or len(v)>100000 or len(b)!=len(bc) or len(b)==0 or not np.isfinite(v).all() or not np.isfinite(bc).all() or np.any(f<0) or np.any(f>=len(v)) or np.any(b<0) or np.any(b>=len(v)):raise ValueError('mesh/boundary')
 r=np.asarray(igl.harmonic(v,f,b,bc.reshape(-1,1),1)).reshape(-1);err=float(np.max(np.abs(r[b]-bc)))
 return {'pass':bool(np.isfinite(r).all() and err<1e-7),'values':r.tolist(),'boundary_error':err,'scope':'harmonic scalar field, not full retopology or skinning'}
def optimize_quadratic(bounds,target,trials=40,seed=42):
 import optuna
 if not 1<=len(bounds)<=16 or len(bounds)!=len(target) or not 1<=trials<=200 or any(len(b)!=2 or b[0]>=b[1] for b in bounds):raise ValueError('bounds')
 optuna.logging.set_verbosity(optuna.logging.WARNING);st=optuna.create_study(sampler=optuna.samplers.TPESampler(seed=seed),direction='minimize')
 def objective(t):return sum((t.suggest_float(str(i),lo,hi)-target[i])**2 for i,(lo,hi) in enumerate(bounds))
 st.optimize(objective,n_trials=trials,n_jobs=1);return {'pass':math.isfinite(st.best_value),'best_value':st.best_value,'params':st.best_params,'trials':len(st.trials),'scope':'bounded quadratic benchmark only; not arbitrary executable objectives'}
def trace_graph(labels):
 from opentelemetry.sdk.trace import TracerProvider
 from opentelemetry.sdk.trace.export import SimpleSpanProcessor
 from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
 if not 1<=len(labels)<=100 or any(not isinstance(x,str) or len(x)>128 for x in labels):raise ValueError('trace labels')
 exp=InMemorySpanExporter();provider=TracerProvider();provider.add_span_processor(SimpleSpanProcessor(exp));tracer=provider.get_tracer('ark')
 with tracer.start_as_current_span('ark.graph'):
  for label in labels:
   with tracer.start_as_current_span(label):pass
 spans=exp.get_finished_spans();r={'pass':len(spans)==len(labels)+1,'spans':[{'name':s.name,'duration_ns':s.end_time-s.start_time} for s in spans]};provider.shutdown();return r
