"""Semantic fixtures executed through the active dispatcher, not direct legacy imports."""
import sys,tempfile,unittest,math,json,hashlib
from pathlib import Path
import numpy as np,cv2,trimesh
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'runtime'))
import ark_v20 as a
class RouteFixtures(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);self.seq=0
 def run_op(self,op,args,expected=True):
  self.seq+=1;name=f'report{self.seq}.json'
  r=a.run({'operation':op,'args':args,'output':name},self.root)
  self.assertIs(r['pass'],expected)
  self.assertEqual(json.loads((self.root/name).read_text()),r)
  return r
 def images(self):
  x=np.zeros((64,64,4),np.uint8);x[16:48,16:48]=[10,100,230,255];y=x.copy();y[16:48,16:48,:3]=[230,20,10]
  for n,z in [('ref.png',x),('bad.png',y),('same.png',x)]:self.assertTrue(cv2.imwrite(str(self.root/n),z))
 def landmark_args(self,**view_fields):
  view=dict(id='camera',projection=[[1,0,0,0],[0,1,0,0],[0,0,1,0]],pixels=[[0,0],[1,0]])
  return dict(points=[[0,0,1],[1,0,1]],views=[{**view,**view_fields}])
 def test_landmark_projection_requires_declared_holdout(self):
  for fields,held in [({},False),({'holdout':False},False),({'holdout':True},True)]:
   with self.subTest(fields=fields):
    row=self.run_op('landmark_projection',self.landmark_args(**fields),held)['views'][0]
    self.assertIs(row['holdout'],held);self.assertIs(row['pass'],True)
    self.assertEqual((row['p95_px'],row['max_px']),(0,0))
  bad=self.landmark_args(holdout=True,pixels=[[0,4],[1,4]])
  self.assertEqual(self.run_op('landmark_projection',bad,False)['views'][0]['p95_px'],4)
 def test_landmark_projection_rejects_non_boolean_holdout_without_report(self):
  for i,value in enumerate(['false','true',0,1,None]):
   with self.subTest(value=value):
    out=f'invalid-holdout-{i}.json'
    with self.assertRaisesRegex(ValueError,'holdout'):
     a.run({'operation':'landmark_projection','args':self.landmark_args(holdout=value),'output':out},self.root)
    self.assertFalse((self.root/out).exists())
 def shifted_landmark_view(self,view_id):
  return dict(id=view_id,holdout=True,projection=[[1,0,0,1],[0,1,0,0],[0,0,1,0]],pixels=[[1,0],[2,0]])
 def test_landmark_projection_keeps_distinct_training_and_holdout(self):
  args=self.landmark_args();train=args['views'][0]
  held=self.shifted_landmark_view('shifted')
  for views in ([train,held],[held,train]):
   rows=self.run_op('landmark_projection',{**args,'views':views})['views']
   self.assertEqual([(r['id'],r['holdout'],r['p95_px'],r['max_px']) for r in rows],
                    [(v['id'],v.get('holdout',False),0,0) for v in views])
  # Different observations on the same side of the split remain valid.
  args['views'].extend([{**train,'id':'repeat'},held])
  self.assertEqual(len(self.run_op('landmark_projection',args)['views']),3)
 def test_landmark_projection_rejects_reused_views_without_report(self):
  args=self.landmark_args();train=args['views'][0]
  duplicate=self.shifted_landmark_view(train['id'])
  reused={**train,'id':'renamed','holdout':True,
          'projection':[[1.,0,0,-0.],[0,1,0,0],[0,0,1.,0]]}
  other=self.shifted_landmark_view('other')
  for i,(views,reason) in enumerate([([train,duplicate],'duplicate view id'),
                                     ([train,{**duplicate,'holdout':False}],'duplicate view id'),
                                     ([train,other,reused],'projection'),
                                     ([reused,other,train],'projection')]):
   with self.subTest(case=i):
    out=f'reused-landmark-{i}.json'
    with self.assertRaisesRegex(ValueError,reason):
     a.run({'operation':'landmark_projection','args':{**args,'views':views},'output':out},self.root)
    self.assertFalse((self.root/out).exists())
 def template_args(self):
  return dict(vertices=[[0,0,0],[1,0,0],[0,1,0]],edges=[[0,1],[1,2],[2,0]],
              landmarks=[dict(vertex=0,target=[0,0,0]),dict(vertex=1,target=[1,0,.1])])
 def test_template_fit_preserves_integer_anchors_and_smoothing(self):
  r=self.run_op('template_fit',self.template_args())
  self.assertEqual(r['vertices'][:2],[[0,0,0],[1,0,.1]])
  self.assertEqual(r['anchor_error'],0)
  self.assertAlmostEqual(r['max_displacement'],.1)
  self.assertAlmostEqual(r['vertices'][2][2],.1/(2*math.sqrt(2)+1))
 def test_template_fit_rejects_invalid_indices_without_report(self):
  for field in ('edge','landmark'):
   for i,value in enumerate((True,False,1.0,1.5,'1',None,-1,3,2**100,[1])):
    with self.subTest(field=field,value=value):
     args=self.template_args();out=f'invalid-template-{field}-{i}.json'
     # Both boolean substitutions would otherwise refer to valid, distinct vertices.
     slot=0 if value is False else 1
     if field=='edge':args['edges'][0][slot]=value
     else:args['landmarks'][slot]['vertex']=value
     with self.assertRaises(ValueError):a.run({'operation':'template_fit','args':args,'output':out},self.root)
     self.assertFalse((self.root/out).exists())
 def test_template_fit_requires_scalar_anchor_indices(self):
  args=self.template_args()
  for point in args['landmarks']:point['vertex']=[point['vertex']]
  with self.assertRaises(ValueError):a.run({'operation':'template_fit','args':args,'output':'nested.json'},self.root)
  self.assertFalse((self.root/'nested.json').exists())
 def test_template_fit_native_numpy_index_types(self):
  # The JSON dispatcher cannot carry typed arrays; use its registered kernel.
  fit=a.PURE['template_fit'];args=self.template_args()
  expected=fit(**args)
  for dtype in (np.int32,np.uint64):
   self.assertEqual(fit(**{**args,'edges':np.asarray(args['edges'],dtype=dtype)}),expected)
  for dtype in (bool,float,object,'datetime64[ns]','timedelta64[ns]'):
   with self.subTest(dtype=dtype),self.assertRaises(ValueError):
    fit(**{**args,'edges':np.asarray(args['edges'],dtype=dtype)})
  for value in (np.bool_(True),np.timedelta64(1,'ns'),np.timedelta64(1,'s')):
   with self.subTest(vertex=value),self.assertRaises(ValueError):
    bad=self.template_args();bad['landmarks'][1]['vertex']=value
    fit(**bad)
 def test_multi_effector_ik_preserves_integer_tree_at_rest(self):
  joints=[[0,0,0],[1,0,0],[1,1,0]]
  targets=[dict(joint=i,position=joints[i]) for i in (2,1)]
  r=self.run_op('multi_effector_ik',dict(joints=joints,parents=[-1,0,1],targets=targets))
  self.assertEqual(r['joints'],joints)
  self.assertEqual((r['target_max_m'],r['bone_max_m']),(0,0))
 def test_multi_effector_ik_rejects_invalid_indices_without_report(self):
  joints=[[0,0,0],[1,0,0]]
  cases=[(parents,1) for parents in ([-1.5,0],[0,0],[-1,-.5],[-1,False],[-1,'0'],[-1,0.0],[-1,None],[-1,-1],[-1,1],[-1,2**100])]
  cases.extend(([-1,0],joint) for joint in (1.9,True,'1',1.0,None,-1,2,2**100))
  for i,(parents,joint) in enumerate(cases):
   with self.subTest(parents=parents,joint=joint):
    out=f'invalid-ik-{i}.json'
    args=dict(joints=joints,parents=parents,targets=[dict(joint=joint,position=joints[1])])
    with self.assertRaises(ValueError):a.run({'operation':'multi_effector_ik','args':args,'output':out},self.root)
    self.assertFalse((self.root/out).exists())
 def sew_args(self,output):
  panels=[dict(id=name,pattern=[[0,0],[1,0],[0,1]],initial=[[0,0,0],[side,0,0],[0,1,0]],faces=[[0,1,2]])
          for name,side in [('A',1),('B',-1)]]
  return dict(panels=panels,seams=[dict(a='A',b='B',pairs=[[0,0],[2,2]])],colliders=[],
              output=output,steps=1,iterations=2,dt=.05)
 def test_sew_patterns_pins_only_the_authored_panel(self):
  for panel in (0,1):
   with self.subTest(panel=panel):
    mesh=self.root/f'panels-{panel}.obj';args=self.sew_args(mesh.name)
    args['panels'][panel]['pins']=[1]
    r=self.run_op('sew_patterns',args)
    self.assertEqual(r['seam_pairs'],[[0,3],[2,5]])
    self.assertEqual(r['mesh']['sha256'],hashlib.sha256(mesh.read_bytes()).hexdigest())
    vertices=[list(map(float,line.split()[1:])) for line in mesh.read_text().splitlines() if line.startswith('v ')]
    self.assertEqual(len(vertices),6)
    self.assertEqual(vertices[3*panel+1],args['panels'][panel]['initial'][1])
    # Both tips have local index 1, but only the unpinned one falls.
    self.assertAlmostEqual(vertices[3*(1-panel)+1][2],-9.81*.05**2,places=8)
 def test_sew_patterns_rejects_invalid_local_pins_without_outputs(self):
  # On the combined mesh, 4 in A aliases B[1] and -2 in B aliases A[1].
  cases=[(0,[4]),(1,[-2]),(0,[3]),(1,[-1])]
  cases.extend((1,[value]) for value in (True,False,1.0,1.9,'1',None,[1],2**100))
  cases.extend((0,pins) for pins in ('1',{'1':True},None,1,[1,1]))
  for n,(panel,pins) in enumerate(cases):
   with self.subTest(panel=panel,pins=pins):
    mesh=self.root/f'bad-panels-{n}.obj';report=self.root/f'bad-panels-{n}.json'
    args=self.sew_args(mesh.name);args['panels'][panel]['pins']=pins
    with self.assertRaises(ValueError):
     a.run({'operation':'sew_patterns','args':args,'output':report.name},self.root)
    self.assertFalse(mesh.exists());self.assertFalse(report.exists())
 def test_deformation_audit_measures_integer_edges(self):
  rest=[[0,0,0],[1,0,0],[2,0,0]];args=dict(rest=rest,posed=rest,edges=[[1,2],[0,1]])
  good=self.run_op('deformation_audit',args)
  self.assertEqual((good['min_ratio'],good['max_ratio'],good['bad_edges']),(1,1,0))
  stretched=self.run_op('deformation_audit',{**args,'posed':[[0,0,0],[1,0,0],[3,0,0]]},False)
  self.assertEqual((stretched['min_ratio'],stretched['max_ratio'],stretched['bad_edges']),(1,2,1))
 def test_deformation_audit_rejects_invalid_indices_without_report(self):
  rest=[[0,0,0],[1,0,0]]
  for i,edge in enumerate([[-.5,1],[0,1.9],[False,1],[0,True],[0,'1'],[0,1.0],[-1,1],[0,2],[0,2**100]]):
   with self.subTest(edge=edge):
    out=f'invalid-edge-{i}.json';args=dict(rest=rest,posed=rest,edges=[edge])
    with self.assertRaises(ValueError):a.run({'operation':'deformation_audit','args':args,'output':out},self.root)
    self.assertFalse((self.root/out).exists())
 def test_actuator_qa(self):
  args=dict(base=[[0,0,0]],target=[[1,0,0]],endpoint=[[1,0,0]])
  self.assertEqual(self.run_op('actuator_qa',args)['max_endpoint_error_m'],0)
  self.run_op('actuator_qa',{**args,'endpoint':[[1,.1,0]]},False)
 def test_rolling_qa(self):
  args=dict(distance=[0,1],angle_rad=[0,2],radius=.5)
  self.assertEqual(self.run_op('rolling_qa',args)['max_slip_m'],0)
  self.run_op('rolling_qa',{**args,'angle_rad':[0,1]},False)
 def test_texture_budget_exact_mip_payload(self):
  # A thin tail continues down to 1x1 even when the source cannot be resized.
  for w,h,bpp,size in [(4096,1,4,32764),(1,4096,4,32764),(3,3,4,40),(1,1,4,4),(7,5,3,126)]:
   image=dict(id='map',width=w,height=h,bytes_per_pixel=bpp)
   for limit in (size-1,size):
    with self.subTest(w=w,h=h,bpp=bpp,limit=limit):
     r=self.run_op('texture_budget',dict(images=[image],budget_mb=limit/1024**2),limit==size)
     self.assertEqual((r['before_mb']*1024**2,r['after_mb']*1024**2),(size,size))
     self.assertEqual((r['images'][0]['w'],r['images'][0]['h']),(w,h))
 def test_texture_budget_uses_mip_cost_for_resizing(self):
  # 2x16 costs 188 bytes vs 184 for 6x6 despite its smaller base area.
  images=[dict(id='strip',width=2,height=16,min_side=1),dict(id='square',width=6,height=6,min_side=1)]
  r=self.run_op('texture_budget',dict(images=images,budget_mb=244/1024**2))
  self.assertEqual([(i['id'],i['w'],i['h']) for i in r['images']],[('strip',1,8),('square',6,6)])
  self.assertEqual((r['before_mb']*1024**2,r['after_mb']*1024**2),(372,244))
 def test_texture_budget_priority_and_resize_floor(self):
  # 8x4 costs 172 bytes, 4x2 costs 44. min_side stops resizing, not mip accounting.
  for priority,limit,shapes,size in [(1,216,[(4,2),(8,4)],216),(2,216,[(8,4),(4,2)],216),(2,87,[(4,2),(4,2)],88)]:
   with self.subTest(priority=priority,limit=limit):
    images=[dict(id='a',width=8,height=4,min_side=2,importance=priority),dict(id='b',width=8,height=4,min_side=2)]
    r=self.run_op('texture_budget',dict(images=images,budget_mb=limit/1024**2),size<=limit)
    self.assertEqual([(i['w'],i['h']) for i in r['images']],shapes)
    self.assertEqual((r['before_mb']*1024**2,r['after_mb']*1024**2),(344,size))
 def test_budget_v4(self):
  self.run_op('budget_v4',dict(name='game',triangles=100,texture_px=1024,materials=2))
  self.run_op('budget_v4',dict(name='game',triangles=150001,texture_px=1024,materials=2),False)
 def test_profile_v4(self):
  r=self.run_op('profile_v4',{'name':'game'});self.assertEqual(r['max_triangles'],150000)
  with self.assertRaises(ValueError):self.run_op('profile_v4',{'name':'invalid'})
 def test_material_recipe(self):
  args=dict(kind='glass',metallic=0,roughness=.1,coat=0,transmission=1,micro_bump_m=0)
  self.run_op('material_recipe',args);self.run_op('material_recipe',{**args,'metallic':1},False)
 def test_semantic_graph(self):
  node={'id':'body','level':1,'kind':'body','source':'designed','objects':['Body']}
  self.run_op('semantic_graph',dict(nodes=[node],present=['Body']))
  self.run_op('semantic_graph',dict(nodes=[node],present=[]),False)
 def test_version_compare(self):
  args=dict(baseline={'shape':.8},candidate={'shape':.9},gates={'mesh':True},required=['mesh'],metrics=['shape'])
  self.run_op('version_compare',args);self.run_op('version_compare',{**args,'gates':{'mesh':False}},False)
 def test_adaptive_allocate(self):
  parts=[dict(id='part',base=100,pixels=100,importance=1,required=True,levels=[50,100])]
  self.assertEqual(self.run_op('adaptive_allocate',dict(parts=parts,budget=150))['used'],150)
  self.run_op('adaptive_allocate',dict(parts=parts,budget=99),False)
 def test_collision_candidates(self):
  bounds=[dict(id='a',lo=[0,0,0],hi=[1,1,1]),dict(id='b',lo=[.5,0,0],hi=[2,1,1])]
  r=self.run_op('collision_candidates',dict(bounds=bounds));self.assertEqual(r['pairs'],[['a','b']]);self.assertTrue(r['complete'])
  self.run_op('collision_candidates',dict(bounds=bounds+[dict(id='c',lo=[0,0,0],hi=[1,1,1])],max_pairs=1),False)
  with self.assertRaises(ValueError):self.run_op('collision_candidates',dict(bounds=[{**bounds[0],'lo':[2,0,0]}]))
 def test_uv_triangle_audit(self):
  self.run_op('uv_triangle_audit',dict(triangles=[[[0,0],[1,0],[0,1]]]))
  self.run_op('uv_triangle_audit',dict(triangles=[[[0,0],[1,0],[2,0]]]),False)
 def test_repair_queue_and_review_views(self):
  f=lambda id,severity:dict(id=id,severity=severity,area='mesh',observation='fixture',action='inspect')
  x=[f('b','minor'),f('a','critical')]
  self.assertEqual(self.run_op('repair_queue',dict(findings=x))['repairs'][0]['id'],'a')
  with self.assertRaises(ValueError):self.run_op('repair_queue',dict(findings=x+x))
  self.run_op('review_views',dict(required=['front'],views=[dict(view='front',reviewed=True,observations=[f('note','info')])]))
  self.run_op('review_views',dict(required=['front'],views=[]),False)
 def test_research_plan(self):
  self.assertEqual(self.run_op('research_plan',dict(question='fixture question',depth='R5'))['experiment_budget'],6)
  with self.assertRaises(ValueError):self.run_op('research_plan',dict(question='',depth='R5'))
 def test_resource_snapshot(self):
  r=self.run_op('resource_snapshot',{});self.assertGreater(r['ram_total_bytes'],0);self.assertGreater(r['cpu_logical'],0)
 def test_verify_receipt(self):
  p=self.root/'bytes.txt';p.write_bytes(b'original')
  args=dict(hashes={'bytes.txt':hashlib.sha256(b'original').hexdigest()})
  self.run_op('verify_receipt',args);p.write_bytes(b'changed');self.run_op('verify_receipt',args,False)
 def test_appearance_compare(self):
  self.images();self.assertAlmostEqual(self.run_op('appearance_compare',dict(reference='ref.png',candidate='same.png'))['iou'],1)
  self.run_op('appearance_compare',dict(reference='ref.png',candidate='bad.png'),False)
 def depth_comparison(self,op):
  # Scale equivalent channel values across both PNG encodings. Keep mask edges inside the frame.
  dark=np.zeros((32,32,4),np.uint8);dark[4:28,4:28]=[32,32,32,128];dark[4:28,4:12,3]=127
  light=dark.copy();light[4:28,4:28,:3]=192
  for name,im in [('dark',dark),('light',light)]:
   hi=im.astype(np.uint16)*257
   hi[im[:,:,3]==127,3]=32767;hi[im[:,:,3]==128,3]=32768
   for depth,img in [(8,im),(16,hi)]:
    self.assertTrue(cv2.imwrite(str(self.root/f'{name}{depth}.png'),img))
  def compare(ref,candidate,expected):
   args=dict(reference=ref+'.png',candidate=candidate+'.png')
   if op=='regional_compare':
    args.update(regions=[dict(id='all',rect=[0,0,32,32])],output=f'heat{self.seq}.png')
   report=self.run_op(op,args,expected)
   return report['regions'][0] if op=='regional_compare' else report
  with self.subTest(case='mixed depth and half-alpha boundary'):
   same=compare('dark8','dark16',True)
   self.assertEqual((same['iou'],same['mean_delta_e']),(1.,0.))
  with self.subTest(case='16-bit gray contrast'):
   baseline=compare('dark8','light8',False);changed=compare('dark16','light16',False)
   self.assertGreater(baseline['mean_delta_e'],50)
   self.assertAlmostEqual(changed['mean_delta_e'],baseline['mean_delta_e'],places=3)
 def test_appearance_compare_png_depth(self):
  self.depth_comparison('appearance_compare')
 def test_regional_compare_png_depth(self):
  self.depth_comparison('regional_compare')
 def test_bake_quality_png_depth(self):
  # Synthetic, hash-bound render records, not a Blender bake. The left band is below half alpha.
  asset=self.root/'asset.bin';asset.write_bytes(b'bake fixture')
  sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
  records={}
  for depth,dtype,scale in [(8,np.uint8,1),(16,np.uint16,257)]:
   for gray in (32,192):
    img=np.full((48,48,4),gray*scale,dtype)
    half=1<<(depth-1);img[:,:,3]=half;img[:,:8,3]=half-1
    path=self.root/f'gray{gray}-{depth}.png';self.assertTrue(cv2.imwrite(str(path),img))
    records[depth,gray]=dict(file=path.name,sha256=sha(path))
  def measure(high,plain,baked,expected):
   view=dict(id='front',high=records[high],plain=records[plain],baked=records[baked])
   manifest=self.root/'bake.json';manifest.write_text(json.dumps(
    {'pass':True,'source_sha256':sha(asset),'views':[view]}),encoding='utf-8')
   return self.run_op('bake_quality',dict(asset=asset.name,manifest=manifest.name),expected)['views'][0]
  baseline=measure((8,192),(8,32),(8,192),True)
  self.assertGreater(baseline['before_mean_delta_e'],50);self.assertEqual(baseline['pixels'],48*39)
  with self.subTest(case='corrected 16-bit gray'):
   actual=measure((16,192),(16,32),(16,192),True)
   self.assertAlmostEqual(actual['before_mean_delta_e'],baseline['before_mean_delta_e'],places=3)
   self.assertEqual((actual['after_mean_delta_e'],actual['improvement'],actual['pixels']),(0.,1.,baseline['pixels']))
  with self.subTest(case='encoding difference is not an improvement'):
   actual=measure((16,32),(8,32),(16,32),False)
   self.assertEqual((actual['before_mean_delta_e'],actual['after_mean_delta_e'],actual['improvement']),(0.,0.,0.))
 def test_bounded_repair_preserves_candidate_depth(self):
  regions=[dict(id='train',rect=[0,0,6,8]),dict(id='check',rect=[6,0,6,8],holdout=True)]
  sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
  for ref_dtype,src_dtype in [(np.uint8,np.uint8),(np.uint16,np.uint16),(np.uint8,np.uint16),(np.uint16,np.uint8)]:
   with self.subTest(ref=ref_dtype,src=src_dtype):
    ref_max,src_max=map(lambda dt:np.iinfo(dt).max,(ref_dtype,src_dtype))
    ref=np.full((8,12,4),ref_max,ref_dtype);src=np.full((8,12,4),src_max,src_dtype)
    ref[:,:,:3]=np.array([64,48,32])*(ref_max//255);src[:,:,:3]=np.array([32,48,64])*(src_max//255)
    # Contradictory colors below half alpha must not affect the fit. The selected gain is global.
    for im,maximum,color in [(ref,ref_max,[1,220,150]),(src,src_max,[230,16,127])]:
     im[:2,:,:3]=np.array(color)*(maximum//255);im[:2,:,3]=maximum//2;im[2,:,3]=maximum//2+1
    if src_dtype==np.uint16:src[6,9,:3]+=np.array([1,3,2],np.uint16)
    for name,im in [('ref.png',ref),('src.png',src)]:self.assertTrue(cv2.imwrite(str(self.root/name),im))
    inputs=[self.root/'ref.png',self.root/'src.png'];before=list(map(sha,inputs))
    name=f'fixed-{self.seq}.png'
    report=self.run_op('bounded_repair',dict(reference='ref.png',candidate='src.png',regions=regions,steps=1,output=name))
    result=self.root/name;actual=cv2.imread(str(result),cv2.IMREAD_UNCHANGED)
    self.assertEqual(actual.dtype,src.dtype);np.testing.assert_array_equal(actual[:,:,3],src[:,:,3])
    expected=np.clip(src[:,:,:3]*np.array([2.,1.,.5]),0,src_max).astype(src_dtype)
    np.testing.assert_array_equal(actual[:,:,:3],expected)
    self.assertEqual(report['output'],dict(file=name,sha256=sha(result)));self.assertEqual(list(map(sha,inputs)),before)
 def test_bounded_repair_does_not_fit_holdout(self):
  src=np.full((6,8,4),65535,np.uint16);src[:,:,:3]=12345
  ref=src.copy();ref[:,4:,:3]=40000
  for name,im in [('ref.png',ref),('src.png',src)]:self.assertTrue(cv2.imwrite(str(self.root/name),im))
  regions=[dict(id='train',rect=[0,0,4,6]),dict(id='check',rect=[4,0,4,6],holdout=True)]
  report=self.run_op('bounded_repair',dict(reference='ref.png',candidate='src.png',regions=regions,output='fixed.png'),False)
  self.assertEqual(report['before'],report['after']);self.assertGreater(report['after'][1]['mean_delta_e'],5)
  np.testing.assert_array_equal(cv2.imread(str(self.root/'fixed.png'),cv2.IMREAD_UNCHANGED),src)
 def test_compare_rgb(self):
  self.images();args=dict(reference='ref.png',candidate='same.png',regions=[dict(id='center',rect=[16,16,32,32],fire=True)])
  self.run_op('compare_rgb',args);self.run_op('compare_rgb',{**args,'candidate':'bad.png'},False)
 def test_compare_rgb_warm_counts_and_empty_reference(self):
  for name,color in [('cold.png',[0,0,0]),('warm.png',[0,120,220])]:
   self.assertTrue(cv2.imwrite(str(self.root/name),np.full((8,8,3),color,np.uint8)))
  for ref,cand,required,passed,counts,loss,iou in [
   ('cold.png','cold.png',True,False,(0,0),0.,0.),
   ('cold.png','cold.png',False,True,(0,0),0.,0.),
   ('warm.png','warm.png',True,True,(64,64),0.,1.),
   ('warm.png','cold.png',True,False,(64,0),1.,0.),
   ('cold.png','warm.png',True,False,(0,64),0.,0.)]:
   with self.subTest(reference=ref,candidate=cand,required=required):
    region=dict(id='effect',rect=[0,0,8,8],fire=required)
    result=self.run_op('compare_rgb',dict(reference=ref,candidate=cand,regions=[region]),passed)
    full,row=result['regions']
    self.assertIs(row['pass'],passed)
    if ref==cand:
     self.assertIs(full['pass'],True)
     self.assertEqual((row['ssim'],row['mean_delta_e'],row['p95_delta_e']),(1.,0.,0.))
    for item in (full,row):
     self.assertEqual((item['warm_pixels_reference'],item['warm_pixels_candidate']),counts)
     self.assertEqual((item['warm_area_loss'],item['warm_iou']),(loss,iou))
 def test_compare_rgb_inclusive_warm_loss_limit(self):
  # A one-level green change crosses the mask cutoff without failing RGB quality.
  for count in (40,41,39,38,37):
   pixels=np.full((8,8,3),[0,65,220],np.uint8)
   pixels.reshape(-1,3)[:count,1]=66
   self.assertTrue(cv2.imwrite(str(self.root/f'{count}.png'),pixels))
  region=dict(id='effect',rect=[0,0,8,8],fire=True)
  args=dict(reference='40.png',regions=[region])
  for count,loss,passed in [(41,0.,True),(39,.025,True),(38,.05,True),(37,.075,False)]:
   with self.subTest(count=count):
    result=self.run_op('compare_rgb',{**args,'candidate':f'{count}.png'},passed)
    full,row=result['regions']
    self.assertIs(full['pass'],True)
    self.assertIs(row['pass'],passed)
    self.assertEqual((row['warm_pixels_reference'],row['warm_pixels_candidate']),(40,count))
    self.assertGreaterEqual(row['warm_iou'],.9)
    self.assertEqual(row['warm_area_loss'],loss)
  tighter={**args,'candidate':'38.png','max_fire_loss':math.nextafter(.05,0.)}
  self.assertEqual(self.run_op('compare_rgb',tighter,False)['regions'][1]['warm_area_loss'],.05)
 def test_fx_quality_gate_reports_missing_required_warmth(self):
  asset=self.root/'asset.bin';asset.write_bytes(b'synthetic FX fixture')
  sha=lambda path:hashlib.sha256(path.read_bytes()).hexdigest()
  image=self.root/'cold.png'
  self.assertTrue(cv2.imwrite(str(image),np.zeros((8,8,3),np.uint8)))
  frame=dict(frame=1,file=image.name,sha256=sha(image),seconds=1.)
  manifest={'pass':True,'source_sha256':sha(asset),'baseline':[frame],'shared':[frame],'eevee':[frame]}
  (self.root/'fx.json').write_text(json.dumps(manifest),encoding='utf8')
  args=dict(manifest='fx.json',asset=asset.name,regions=[dict(id='required',rect=[0,0,8,8],fire=True)],required_frames=[1])
  report=self.run_op('fx_quality_gate',args,False)
  self.assertEqual(report['source_sha256'],sha(asset))
  for view in (report['views'][0],report['eevee_comparison'][0]):
   self.assertEqual((view['frame'],view['reference_sha256'],view['candidate_sha256']),(1,sha(image),sha(image)))
   self.assertIs(view['pass'],False)
   self.assertIs(view['regions'][1]['pass'],False)
   self.assertEqual(view['regions'][1]['warm_area_loss'],0.)
 def test_render_mask(self):
  self.images();r=self.run_op('render_mask',dict(source='ref.png',mask_output='mask.png'))
  self.assertEqual(r['coverage'],.25);self.assertEqual(int(np.count_nonzero(cv2.imread(str(self.root/'mask.png'),0))),1024)
  with self.assertRaises(ValueError):self.run_op('render_mask',dict(source='ref.png',mask_output='mask2.png',alpha_threshold=0))
 def render_fidelity_fixture(self):
  asset=self.root/'asset.bin';asset.write_bytes(b'synthetic asset fixture')
  sha=lambda path:hashlib.sha256(path.read_bytes()).hexdigest()
  source_sha=sha(asset);views=[];records=[]
  for view_id,start in [('front',4),('side',16)]:
   mask=np.zeros((32,32),np.uint8);mask[8:24,start:start+10]=255
   rgba=np.zeros((32,32,4),np.uint8);rgba[:,:,3]=mask
   ref=f'{view_id}-ref.png';render=f'{view_id}.png'
   self.assertTrue(cv2.imwrite(str(self.root/ref),mask))
   self.assertTrue(cv2.imwrite(str(self.root/render),rgba))
   views.append({'id':view_id,'reference':ref})
   records.append(dict(id=view_id,file=render,sha256=sha(self.root/render),asset_sha256=source_sha))
  manifest={'pass':True,'source_sha256':source_sha,'views':records}
  args=dict(asset=asset.name,render_manifest='manifest.json',views=views,required=['front','side'],holdout=['side'])
  return args,manifest
 def test_render_mask_alpha_depth_and_thresholds(self):
  sha=lambda path:hashlib.sha256(path.read_bytes()).hexdigest()
  for dtype,scale in [(np.uint8,1),(np.uint16,257)]:
   for threshold in [127,200,200.5]:
    with self.subTest(dtype=dtype,threshold=threshold):
     rgba=np.zeros((16,16,4),dtype)
     rgba[3:13,3:13,3]=100*scale;rgba[4:12,4:12,3]=255*scale
     # Last alpha in the excluded bin and first alpha in the included bin.
     first=(int(threshold)+1)*(256 if dtype==np.uint16 else 1)
     rgba[4,3:5,3]=[first-1,first]
     source=self.root/'render.png';out=self.root/f'mask-{self.seq}.png'
     self.assertTrue(cv2.imwrite(str(source),rgba));before=sha(source)
     args=dict(source=source.name,mask_output=out.name)
     if threshold!=127:args['alpha_threshold']=threshold
     result=self.run_op('render_mask',args)
     self.assertEqual(result['coverage'],.25)
     self.assertEqual(result['source_sha256'],before);self.assertEqual(sha(source),before)
     self.assertEqual(result['mask'],dict(file=out.name,sha256=sha(out)))
     actual=cv2.imread(str(out),cv2.IMREAD_UNCHANGED)
     expected=np.zeros((16,16),np.uint8);expected[4:12,4:12]=255
     self.assertEqual(actual.dtype,np.uint8);np.testing.assert_array_equal(actual,expected)
 def test_render_fidelity_alpha_depth_and_faint_halo(self):
  sha=lambda path:hashlib.sha256(path.read_bytes()).hexdigest()
  args,manifest=self.render_fidelity_fixture()
  side=manifest['views'][1];render=self.root/side['file'];ref=self.root/args['views'][1]['reference']
  for dtype,scale in [(np.uint8,1),(np.uint16,257)]:
   rgba=np.zeros((16,16,4),dtype)
   rgba[3:13,3:13,3]=100*scale;rgba[4:12,4:12,3]=255*scale
   self.assertTrue(cv2.imwrite(str(render),rgba));side['sha256']=sha(render)
   (self.root/'manifest.json').write_text(json.dumps(manifest),encoding='utf-8')
   for match,start in [(True,4),(False,3)]:
    with self.subTest(dtype=dtype,match=match):
     mask=np.zeros((16,16),np.uint8);mask[start:16-start,start:16-start]=255
     self.assertTrue(cv2.imwrite(str(ref),mask))
     front,held=self.run_op('render_fidelity',args,match)['views']
     self.assertTrue(front['pass']);self.assertTrue(held['holdout']);self.assertIs(held['pass'],match)
     self.assertEqual((held['render_sha256'],held['reference_sha256']),(sha(render),sha(ref)))
     self.assertEqual((held['iou'],held['missing_pixels'],held['extra_pixels']),(1.,0,0) if match else (.64,36,0))
     if match:self.assertEqual(held['edge_p95_px'],0.)
 def test_render_fidelity_unique_views(self):
  args,manifest=self.render_fidelity_fixture()
  (self.root/'manifest.json').write_text(json.dumps(manifest),encoding='utf-8')
  report=self.run_op('render_fidelity',args)
  self.assertEqual(report['source_sha256'],manifest['source_sha256'])
  self.assertEqual([(v['id'],v['holdout'],v['iou'],v['edge_p95_px']) for v in report['views']],
                   [('front',False,1.0,0.0),('side',True,1.0,0.0)])
  self.assertEqual([v['render_sha256'] for v in report['views']],[v['sha256'] for v in manifest['views']])
 def test_render_fidelity_rejects_duplicate_manifest_view(self):
  args,manifest=self.render_fidelity_fixture()
  # The duplicate must be rejected before either record can win by its position.
  front,side=manifest['views'];duplicate={**side,'file':'not-produced.png'}
  for i,pair in enumerate([(duplicate,side),(side,duplicate)]):
   with self.subTest(order=i):
    (self.root/'manifest.json').write_text(json.dumps({**manifest,'views':[front,*pair]}),encoding='utf-8')
    out=f'duplicate-{i}.json'
    with self.assertRaisesRegex(ValueError,'duplicate render manifest view id: side'):
     a.run({'operation':'render_fidelity','args':args,'output':out},self.root)
    self.assertFalse((self.root/out).exists())
 def test_sculpt_strokes(self):
  args=dict(vertices=[[0,0,0],[.1,0,0],[0,.1,0]],normals=[[0,0,1]]*3,edges=[[0,1],[1,2],[2,0]],strokes=[dict(brush='clay',radius=.05,strength=.01,path=[[0,0,0]])])
  r=self.run_op('sculpt_strokes',args);self.assertAlmostEqual(r['vertices'][0][2],.01)
  with self.assertRaises(ValueError):self.run_op('sculpt_strokes',{**args,'max_displacement':.001})
 def test_reference_segment(self):
  self.images()
  r=self.run_op('reference_segment',dict(source='ref.png',rect=[12,12,40,40],mask_output='seg.png'))
  self.assertAlmostEqual(r['coverage'],.25,delta=.03)
  with self.assertRaises(ValueError):self.run_op('reference_segment',dict(source='ref.png',rect=[0,0,64,64],mask_output='badseg.png'))
 def test_fit_ellipsoid_mesh_format_preflight_and_retry(self):
  # Known orthographic ellipses: each pixel is 1/8 m, with axes 2, 1.5, 1 m.
  y,x=np.ogrid[:48,:64];views=[]
  for plane,ry in [('XY',12),('XZ',8)]:
   mask=((x-32)**2*ry**2+(y-24)**2*16**2 <= (16*ry)**2).astype(np.uint8)*255
   ref=f'{plane}-ref.png';candidate=f'{plane}-fit.png'
   self.assertTrue(cv2.imwrite(str(self.root/ref),mask))
   views.append(dict(plane=plane,reference=ref,center_px=[32,24],pixels_per_m=8,candidate_output=candidate))
  args=dict(views=views,initial_axes=[2,1.5,1],bounds=[[1,3],[1,2],[.5,1.5]],max_evaluations=30,mesh_output='fit.obj')
  job=dict(operation='fit_ellipsoid_views',args=args,output='fit-report.json')
  with self.assertRaisesRegex(ValueError,'new ply required'):
   a.run(job,self.root)
  self.assertEqual({p.name for p in self.root.iterdir()},{v['reference'] for v in views})

  # Correct only the mesh filename; no cleanup or renamed candidate outputs.
  args['mesh_output']='fit.ply'
  report=a.run(job,self.root)
  self.assertIs(report['pass'],True)
  self.assertEqual(json.loads((self.root/job['output']).read_text()),report)
  self.assertEqual([(v['id'],v['iou'],v['edge_p95_px']) for v in report['views']],
                   [('XY',1.0,0.0),('XZ',1.0,0.0)])
  for v in views:
   np.testing.assert_array_equal(cv2.imread(str(self.root/v['candidate_output']),0),cv2.imread(str(self.root/v['reference']),0))
  mesh=self.root/'fit.ply'
  self.assertEqual(report['mesh']['sha256'],hashlib.sha256(mesh.read_bytes()).hexdigest())
  np.testing.assert_allclose(trimesh.load_mesh(mesh).extents,[4,3,2],rtol=1e-6)
 def test_surface_distance(self):
  m=trimesh.creation.box();m.export(self.root/'a.ply');m.export(self.root/'b.ply')
  # sampling-based nearest-surface distance, not point-to-point identity.
  self.run_op('surface_distance',dict(reference='a.ply',candidate='b.ply',count=500,tolerance=.3))
  m.apply_translation([10,0,0]);m.export(self.root/'c.ply')
  self.run_op('surface_distance',dict(reference='a.ply',candidate='c.ply',count=500,tolerance=.3),False)
if __name__=='__main__':unittest.main()
