---
name: ark-animation-dynamics
description: Compute stable spring secondary motion and use explicit Blender animation controllers.
---
# Animation dynamics
Use ark-master-router, ark-blender-production and ark-verification. Prefer 1.0 preview `<ARK_HOME>\engine\ark-universal-1.0.0\RUNTIME.md` for ark-procedural-animation (FABRIK, CCD, planar Jacobian, damped offsets, foot targets), ark-motion-retargeting, ark-biomechanics, ark-deep-rigging and ark-animation-verification. For secondary spring response the verified 0.3.0 operation `spring` remains available via legacy runtime. Use physical units, bounded integration, authored trajectories and Blender cloth/rigid body physics where appropriate. Spring is not a full physics solver. Use ark-continuous-collision for explicit moving primitive pairs. Inspect actual output, exit codes and images; no automatic full-body IK, learned motion or cinematic approval.
