---
name: ark-layered-materials
description: Use for procedural layered PBR material recipes, base coat, exposed metal wear, dirt and targeted assignment to saved Blender meshes.
---
# Layered materials
Read `<ARK_HOME>\engine\ark-universal-0.5.0\RUNTIME.md`; CPU `layer_recipe` validates bounds; `ark_material_layers.py` assigns a new procedural material to named mesh slots on a versioned saved copy. Base color in linear RGB; independent roughness and metallic masks, coat, wear (exposed metal) and dirt. Noise coverage is a target rather than measured, not semantic wear or inverse rendering. Verify actual render closeups under controlled lighting, UV and texture export separately. Never claim raster baking, texture files or photorealistic reference match unless produced and validated.
