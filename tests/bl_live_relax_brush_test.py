# SPDX-License-Identifier: GPL-3.0-or-later
"""Paint Relax through the Even Loops brush in an isolated Blender 5.3.0 window."""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
from mathutils import Vector

from hm_live import check, commit, ev, m, ov, press, redraw, redo, reopen, run, saved, state, undo, wait, wait_settings


WIDTH = 5


def spacing_error(grid):
    column = grid[WIDTH // 2::WIDTH]
    lengths = [(b - a).length for a, b in zip(column, column[1:])]
    mean = sum(lengths) / len(lengths)
    return sum((d - mean) ** 2 for d in lengths)


def same(a, b):
    return len(a) == len(b) and all((p - q).length < 1e-6 for p, q in zip(a, b))


def test():
    root, P = state()
    edit = m('core.edit')
    groups = m('core.groups')
    live = m('blender.live')
    brush = m('blender.brush')
    V3 = m('core.vec3').V3
    group = groups.createGroup(P, None, 'Relax')
    gid = group.id
    groups.setGroupConv(P, group, 'step', 0.14)
    sides = []
    for x in (0.0, 1.0):
        c = edit.makeCurve(P, gid)
        c.anchors = [edit.newAnchor(P, V3(x, y, z)) for y, z in
                     ((0, 0), (0.3, 0), (0.5, 0.3), (1.4, 0.1), (2.0, 0))]
        sides.append(c.id)
    wall = edit.addItem(P, 'surface', gid, {'a': sides[0], 'b': sides[1], 'dirty': True,
                                            'p': {'segs': WIDTH - 1, 'bulge': 0}})
    wid = wall.id
    root.scale = (1, 1, 1)
    bpy.context.view_layer.update()
    commit(root, P, items=[gid])
    with ov():
        ctx = bpy.context
        rv = ctx.region_data
        rv.view_perspective = 'ORTHO'
        rv.view_location = root.matrix_world @ Vector((0.5, -0.1, 1.0))
        rv.view_distance = 8.0
        bp = brush.props(ctx)
        bp.brush_radius = 800
        bp.brush_hardness = 1.0
        bp.brush_even_strength = 1.0
        bp.brush_even_through = True
        defaults = ctx.scene.hairmesh_topo
        defaults.even_def_relax = True
        defaults.even_def_str = 1.0
        check('Create Relax modifier', bpy.ops.hairmesh.add_evens('EXEC_DEFAULT', True) == {'FINISHED'})
    yield from redraw()
    root, P = state()
    k, = P.of_type('even')
    kid = k.id
    check('Relax default copied, mask empty', k.p.get('relax') and not k.mask)
    with ov():
        check('Selected sheet shows Relax mode', bpy.context.window_manager.hairmesh_topo.even_relax)

    def snapshot():
        root, P = state()
        mesh = live.live_objects(root)[gid].data
        coords = [v.co.copy() for v in mesh.vertices]
        grid = [Vector(p.toArray()) for p in live.grid_of(root, P, wid).pos]
        return grid, coords

    def anchors(project):
        return {i: tuple(a.pos.toArray()) for i, a in project.anchors.items()}

    def stroke(cancel, external_save=False):
        if brush.running('EVEN') is None:
            with ov():
                check('Start Even Loops brush', bpy.ops.hairmesh.brush('INVOKE_DEFAULT', kind='EVEN') == {'RUNNING_MODAL'})
            yield from redraw()
        ev('MOUSEMOVE', 'NOTHING')
        yield from wait()
        ev('LEFTMOUSE', 'PRESS', ctrl=external_save)
        yield from wait()
        with ov():
            region = bpy.context.region
            x = region.width // 2
        for dx in (32, -32, 32):
            ev('MOUSEMOVE', 'NOTHING', x + dx)
            yield from wait(2)
        check('Stroke changes working mask', bool(state()[1].items[kid].mask))
        if external_save:
            # Erase an already painted mask so cancellation must restore nonempty weights.
            active_root, working = state()
            check('Erase alters the existing mask before external save', working.items[kid].mask != mask)
            working.items[wid].name = 'Externally renamed wall'
            working.rev += 1
            m('blender.session').save_project(active_root, working)
            disk = saved()
            check('External save includes unfinished stroke and new wall name',
                  disk.items[kid].mask != mask and disk.items[wid].name == 'Externally renamed wall')
        if cancel:
            press('ESC')
            yield from wait()
        ev('LEFTMOUSE', 'RELEASE')
        yield from redraw()
        if brush.running('EVEN') is not None:
            press('ESC')
            yield from redraw()

    points = anchors(P)
    base, initial_mesh = snapshot()
    check('Curved wall has uneven interior spacing', len(base) >= WIDTH * 4 and spacing_error(base) > 1e-12,
          spacing_error(base))
    yield from stroke(True)
    grid, mesh = snapshot()
    check('Esc restores mask, saved project and original Live wall', not state()[1].items[kid].mask
          and not saved().items[kid].mask and same(grid, base) and same(mesh, initial_mesh))
    yield from stroke(False)
    relaxed, painted_mesh = snapshot()
    mask = saved().items[kid].mask
    check('Real stroke saved both curve masks', mask and all(max(mask.get(cid, [0])) > 0 for cid in sides))
    check('Live vertices and interior spacing change', not same(painted_mesh, initial_mesh)
          and spacing_error(relaxed) < spacing_error(base), (spacing_error(base), spacing_error(relaxed)))
    border = [i for i in range(len(base)) if i < WIDTH or i >= len(base) - WIDTH or i % WIDTH in (0, WIDTH - 1)]
    check('All four borders and anchors remain fixed', len(base) == len(relaxed)
          and all((base[i] - relaxed[i]).length < 1e-6 for i in border) and anchors(saved()) == points)
    root, P = yield from undo()
    check('Undo paint restores mask and Live wall', not P.items[kid].mask and same(snapshot()[1], initial_mesh))
    root, P = yield from redo()
    check('Redo paint restores mask and Live wall', P.items[kid].mask == mask and same(snapshot()[1], painted_mesh))

    with ov():
        bpy.context.window_manager.hairmesh_topo.even_str = 0.0
    yield from wait_settings()
    check('Zero strength restores original grid without deleting mask',
          same(snapshot()[0], base) and saved().items[kid].mask == mask)
    with ov():
        bpy.context.window_manager.hairmesh_topo.even_str = 1.0
    yield from wait_settings()
    check('Full strength restores relaxed mesh', same(snapshot()[1], painted_mesh))
    with ov():
        bpy.context.window_manager.hairmesh_topo.even_relax = False
    yield from wait_settings()
    check('Switch to ordinary Even Loops retains mask', not saved().items[kid].p.get('relax')
          and saved().items[kid].mask == mask)
    with ov():
        bpy.context.window_manager.hairmesh_topo.even_relax = True
    yield from wait_settings()
    check('Switch back to Relax restores geometry', same(snapshot()[0], relaxed))
    yield from stroke(True, external_save=True)
    root, P = state()
    disk = saved()
    check('Esc restores pre-erase mask in memory and saved text', P.items[kid].mask == disk.items[kid].mask == mask)
    check('Esc preserves external wall rename in both projects',
          P.items[wid].name == disk.items[wid].name == 'Externally renamed wall')
    check('Esc restores painted Live geometry after external save', same(snapshot()[1], painted_mesh))
    root, P = yield from reopen()
    check('Reopen restores Relax, mask, geometry and anchors', P.items[kid].p.get('relax')
          and P.items[kid].mask == mask and same(snapshot()[1], painted_mesh) and anchors(P) == points)


run(test)
