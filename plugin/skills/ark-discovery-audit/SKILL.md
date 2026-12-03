---
name: ark-discovery-audit
description: Use for automatic discovery of candidate mesh intersections, sampled evaluated BVH contacts, and base UV triangle checks.
---
# Discovery audit
Read `<ARK_HOME>\engine\ark-universal-0.5.0\RUNTIME.md`; run `ark_discovery_audit.py` on saved input via local Blender, with collection, explicit sampled frames and output path. Sweep-and-prune AABBs followed by actual triangle BVH overlap; report all unclassified contacts, no blanket same-bone exception. Allow individual contacts only with explicit reason after review. Unclassified contacts, truncated search or UV failure intentionally block the discovery gate. Not every overlap is a defect. UV gate checks missing maps, degenerate triangles and normalized bounds only. No containment, self-intersection, continuous swept collision, UV island overlap or texel-density claim. Supplement rather than replace all-declared-frame mechanics audit. Review actual visual evidence, preserve originals and rerun after fixes.
