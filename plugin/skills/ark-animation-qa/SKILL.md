---
name: ark-animation-qa
description: Check framewise joint trajectories, contacts, loop continuity and mesh/collision QA.
---
# Animation QA
Load ark-master-router, ark-blender-production and ark-verification. Read `<ARK_HOME>\engine\ark-universal-1.0.0\RUNTIME.md` for ark-animation-verification, contact_audit, weight_audit, loop_audit, ark_scene_motion_audit.py and ark-continuous-collision. Legacy animation_qa and ark_blender.py remain available via 0.3.0. Sample every declared frame per action; specify contact intervals, loop intent, bone links and tolerances. Inspect extremes and intermediate poses. Verify weights, deformation, allowed contacts and forbidden collisions separately. Point anchors and explicitly supplied linear primitive pairs do not prove whole-mesh collision freedom. Check exit code, reports, hashes and actual images; technical success is not art acceptance.
