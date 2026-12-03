---
name: ark-universal-rigging
description: Create arbitrary explicit bone trees with normalized proximity weights and inspect deformation.
---
# Universal rigging
Load ark-master-router, ark-blender-production and ark-verification. Read `<ARK_HOME>\engine\ark-universal-1.0.0\RUNTIME.md` and ark-deep-rigging for ark_rig_worker.py, segment_weights, normalize_weights and weight_audit; use ark-procedural-animation and ark-animation-verification as relevant. Legacy 0.3.0 ark_blender.py parts[].bones and clips remain available. Specify bone names, rest head/tail and parent order, authored local weights and action keys. Initial distance weights are not finished skinning. Inspect deformation and correct weights; use upstream rigging tools for IK, constraints, face and corrective shapes. Preserve originals and verify actual outputs. No automatic semantic anatomy or trained auto-rig model.
