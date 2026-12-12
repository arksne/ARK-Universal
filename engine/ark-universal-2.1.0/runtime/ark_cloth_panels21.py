"""JSON panel assembly for the native cloth worker; no Blender dependency."""

def assemble_panels(panels):
    verts, faces, uv, pins, offset = [], [], [], [], {}
    for panel in panels:
        initial, pattern = panel['initial'], panel['pattern']
        if not isinstance(initial, list) or not isinstance(pattern, list) or len(initial) != len(pattern):
            raise ValueError('panel vertex count')
        size = len(initial)
        local = panel.get('pins', [])
        # A globally valid index can still bind a neighboring piece of cloth.
        if not isinstance(local, list) or any(type(i) is not int or not 0 <= i < size for i in local):
            raise ValueError('panel pin index')
        start = len(verts)
        offset[panel['id']] = (start, size)
        verts.extend(initial)
        uv.extend(pattern)
        faces.extend(tuple(start + i for i in face) for face in panel['faces'])
        pins.extend(start + i for i in local)
    return verts, faces, uv, pins, offset
