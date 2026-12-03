"""Run OpenSim inverse dynamics on caller-supplied local model/recorded coordinates/GRF setup.
Trusted explicitly reviewed XML only. Dedicated isolated vendor installation."""
import sys,os,json,time,xml.etree.ElementTree as ET
from pathlib import Path
import numpy as np
from ark_visual import safe,digest
ROOT=Path(__file__).resolve().parents[1]
def opensim_inverse(root,setup,model,coordinates,external_loads,force_data,output_dir):
 root=Path(root).resolve();files={k:safe(root,v) for k,v in [('setup',setup),('model',model),('coordinates',coordinates),('external_loads',external_loads),('force_data',force_data)]}
 out=safe(root,output_dir)
 if out.exists() or any(not p.is_file() for p in files.values()):raise ValueError('new output directory and local files')
 # Parse reviewed upstream XML and explicitly bind paths; disable inherited force exclusions only if user changes setup.
 tree=ET.parse(files['setup']);tool=tree.getroot().find('InverseDynamicsTool')
 if tool is None:raise ValueError('InverseDynamicsTool XML required')
 # Ensure GRF descriptor refers to the expected local data, not arbitrary path.
 loads=ET.parse(files['external_loads']);found=[e for e in loads.getroot().iter() if e.tag=='datafile']
 if len(found)!=1 or Path(found[0].text.strip()).name!=files['force_data'].name:raise ValueError('force data mismatch')
 out.mkdir();found[0].text=str(files['force_data']);loads.write(out/'loads.xml',encoding='utf-8',xml_declaration=True)
 for name,value in [('model_file',str(files['model'])),('coordinates_file',str(files['coordinates'])),('external_loads_file',str(out/'loads.xml')),('results_directory',str(out)),('output_gen_force_file','forces.sto')]:
  e=tool.find(name)
  if e is None:e=ET.SubElement(tool,name)
  e.text=value
 setup_out=out/'setup.xml';tree.write(setup_out,encoding='utf8',xml_declaration=True)
 sys.path.append(str(ROOT/'vendor_biomechanics'));import opensim as osim
 t=time.perf_counter();cwd=Path.cwd()
 try:
  os.chdir(out)
  solver=osim.InverseDynamicsTool(str(setup_out));ok=solver.run()
 finally:os.chdir(cwd)
 p=out/'forces.sto'
 if not ok or not p.exists():raise ValueError('OpenSim inverse dynamics failed')
 lines=p.read_text(encoding='utf-8-sig').splitlines();idx=next(i for i,x in enumerate(lines) if x.strip().lower()=='endheader');labels=lines[idx+1].split()[1:];data=np.loadtxt(lines[idx+2:]);times=data[:,0];values=data[:,1:]
 if values.shape[1]!=len(labels):raise ValueError('output column mismatch')
 if len(times)<10 or not np.isfinite(values).all():raise ValueError('invalid output')
 return {'pass':True,'engine':osim.GetVersion(),'seconds':time.perf_counter()-t,'rows':len(times),'coordinates':len(labels),'time_range_s':[float(times[0]),float(times[-1])],'outputs':{'file':str(p.relative_to(root)),'sha256':digest(p)},'max_abs_generalized_force':{k:float(np.max(np.abs(values[:,i]))) for i,k in enumerate(labels)},'inputs':{k:{'file':str(v.relative_to(root)),'sha256':digest(v)} for k,v in files.items()},'scope':'actual musculoskeletal inverse dynamics with recorded kinematics and measured external loads; net generalized forces, not per-muscle force estimation or character retargeting'}
