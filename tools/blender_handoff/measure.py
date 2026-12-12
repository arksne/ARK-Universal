"""Read the skin and evaluated world-space trajectories, not object transforms alone."""


def validate_frames(frames):
    if (not isinstance(frames, (list, tuple)) or not 3 <= len(frames) <= 64
            or any(type(f) is not int or not 0 <= f <= 1048574 for f in frames)
            or any(a >= b for a, b in zip(frames, frames[1:]))
            or frames[-1] - frames[0] >= 4096):
        raise ValueError("expected 3–64 ascending sample frames spanning at most 4096 frames")


def measure(mesh, rig, frames):
    import bpy

    if mesh.type != "MESH" or rig.type != "ARMATURE":
        raise ValueError("expected a mesh and an armature")
    modifiers = [m for m in mesh.modifiers if m.type == "ARMATURE" and m.show_viewport]
    if len(modifiers) != 1 or modifiers[0].object != rig or not modifiers[0].use_vertex_groups:
        raise ValueError("expected one active armature binding using vertex groups")
    data = mesh.data
    if len(data.uv_layers) != 1:
        raise ValueError("expected one UV map")
    uv = data.uv_layers[0].data
    bones = {b.name: b.parent.name if b.parent else None for b in rig.data.bones}
    groups = {g.index: g.name for g in mesh.vertex_groups if g.name in bones}
    scene = bpy.context.scene
    # Blender 4.3.2 exports incorrect key times for non-unit FPS bases.
    if scene.render.fps_base != 1.0:
        raise ValueError("expected unit FPS base for GLB handoff")
    previous = (scene.frame_current, scene.frame_subframe)
    try:
        scene.frame_set(frames[0])
        rest_world = mesh.matrix_world.copy()
        data.calc_loop_triangles()
        vertices, faces, indices = [], [], {}
        for triangle in data.loop_triangles:
            material = mesh.material_slots[triangle.material_index].material if mesh.material_slots else None
            if not material:
                raise ValueError("every triangle needs a named material")
            face = [material.name]
            for loop in triangle.loops:
                index = data.loops[loop].vertex_index
                coords = tuple(uv[loop].uv)
                if (index, coords) not in indices:
                    vertex = data.vertices[index]
                    weights = {groups[g.group]: g.weight for g in vertex.groups
                               if g.group in groups and g.weight > 0}
                    indices[index, coords] = len(vertices)
                    vertices.append({"rest": list(rest_world @ vertex.co), "uv": list(coords),
                                     "weights": weights, "positions": []})
                face.append(indices[index, coords])
            faces.append(face)
        if not faces or len({i for i, _ in indices}) != len(data.vertices):
            raise ValueError("expected a nonempty surface with no loose vertices")

        for frame in frames:
            scene.frame_set(frame)
            evaluated = mesh.evaluated_get(bpy.context.evaluated_depsgraph_get())
            geometry = evaluated.data.vertices
            if len(geometry) != len(data.vertices):
                raise ValueError("modifiers must preserve mesh indexing")
            world = evaluated.matrix_world
            for (index, _), target in indices.items():
                vertices[target]["positions"].append(list(world @ geometry[index].co))
        return {"fps": scene.render.fps, "bones": bones,
                "triangles": len(faces), "materials": sorted({f[0] for f in faces}),
                "vertices": vertices, "faces": faces}
    finally:
        scene.frame_set(previous[0], subframe=previous[1])
