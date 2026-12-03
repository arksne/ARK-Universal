import sys,unittest,tempfile,json
from pathlib import Path
import numpy as np,cv2
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'runtime'))
import ark_v20 as a,ark_anatomy21 as n
from ark_visual import digest
class AnatomyTests(unittest.TestCase):
 def test_pinned_models(self):
  for key in n.PINS:self.assertTrue(n.model(key).is_file())
 def test_negative_no_person(self):
  with self.assertRaises(ValueError):n.pose(np.zeros((256,256,3),np.uint8))
 def test_automatic_reports(self):
  p=ROOT/'anatomy-v001'
  for name in ['auto_body','auto_head']:
   j=json.loads((p/(name+'_report.json')).read_text())
   self.assertTrue(j['pass']);self.assertFalse(j['artistic_approval']);self.assertEqual(digest(p/j['scene']),j['source_sha256'])
   for v in j['views']:self.assertEqual(digest(p/v['file']),v['sha256'])
   f=json.loads((p/j['fit_report']).read_text());self.assertTrue(f['pass'])
   if name=='auto_body':
    self.assertGreater(f['final_iou'],f['base_pose_iou']);self.assertEqual(f['vertices'],10582);self.assertLess(f['edge_ratio_p01_p99'][1],2)
   else:self.assertLess(f['anchor_rms_after_m'],f['anchor_rms_before_m']*.25);self.assertEqual(f['correspondences'],468)
 def test_api(self):
  self.assertTrue(all(x in a.caps()['new_operations'] for x in ['anatomy_detect','fit_body_photo','fit_head_photo','face_sculpt']));self.assertIn('photo_sculpt_scene',a.caps()['workers'])
if __name__=='__main__':unittest.main()
