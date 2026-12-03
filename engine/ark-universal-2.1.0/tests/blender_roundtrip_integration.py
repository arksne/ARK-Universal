"""Opt-in actual Blender integration; never loads live scenes."""
import sys,subprocess,tempfile,json
from pathlib import Path
import cv2,numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'runtime'))
import ark_v20 as a
from ark_visual import digest
def main():
 with tempfile.TemporaryDirectory(prefix='ark-blender-wide-') as td:
  d=Path(td)
  cmd=[str(a.discover_blender()),'-b','--disable-autoexec','--factory-startup','--python-exit-code','1','-P',str(ROOT/'tests/fixtures/blender_roundtrip.py'),'--',str(d)]
  r=subprocess.run(cmd,capture_output=True,text=True,encoding='utf8',errors='replace',timeout=90)
  if r.returncode:raise RuntimeError(r.stdout[-3000:]+r.stderr[-3000:])
  roundtrip=json.loads((d/'roundtrip.json').read_text())
  assert roundtrip['pass'] is True
  image=cv2.imread(str(d/'fixture.png'))
  assert image.shape==(96,96,3) and np.std(image)>1
  rows={}
  for name,obj,expected in [('source','FixtureCube',True),('empty','EmptyMesh',False)]:
   (d/f'{name}.json').write_text(json.dumps({'report':name+'-qa.json','objects':[{'name':obj,'closed':True}]}))
   x=a.run({'operation':'blender_worker','args':{'worker':'asset_integrity','source':name+'.blend','job':name+'.json','timeout':60},'output':name+'-dispatch.json'},d)
   assert x['pass'] is expected,(name,x)
   q=json.loads((d/f'{name}-qa.json').read_text())
   assert q['source_sha256']==digest(d/f'{name}.blend') and q['pass'] is expected
   rows[name]=q['objects']
  print(json.dumps({'pass':True,'roundtrip':roundtrip,'render_shape':image.shape,'render_std':float(np.std(image)),'render_sha256':digest(d/'fixture.png'),'glb_sha256':digest(d/'fixture.glb'),'asset_qa':rows,'scope':'temporary authored fixture; not visual or skinning acceptance; artifacts removed'},indent=2))
if __name__=='__main__':main()
