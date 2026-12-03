"""Read-only regression of an existing asset; do not save to its .blend."""
import bpy,sys,json,pathlib,hashlib,math
from mathutils.bvhtree import BVHTree
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
from ark_blender import audit
out=pathlib.Path(sys.argv[sys.argv.index("--")+1])
if out.exists():raise FileExistsError(out)
s=bpy.context.scene
assert s.name=="VAZ 2107 | V002"
obs={n:bpy.data.objects[n] for n in ["Hood stamped skin","Valve cover","Door outer RF","Door outer RR"]}
# The previously missed known defect; compare every frame of the hood clip.
r=audit(s,obs,list(range(231,312)),[["Hood stamped skin","Valve cover"],["Door outer RF","Door outer RR"]])
assert not r["pass"] and any(x["pair"]==["Hood stamped skin","Valve cover"] for x in r["collision_hits"])
out.write_text(json.dumps({"ok":True,"pass":False,"errors":["known hood/engine intersection"],"warnings":[],"audit":r},indent=2),encoding="utf8")
print("VAZ_REGRESSION_REJECTED",len(r["collision_hits"]),"frames with forbidden intersections",flush=True)
