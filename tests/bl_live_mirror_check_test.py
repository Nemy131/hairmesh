# SPDX-License-Identifier: GPL-3.0-or-later
"""Pre-stroke Mirror checks and actual hidden-anchor motion in isolated Blender 5.3.0."""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
from mathutils import Vector

from hm_live import check, commit, ev, m, ov, press, redraw, redo, reopen, run, saved, state, undo, wait


def positions(P):
    return {aid: tuple(a.pos.toArray()) for aid, a in P.anchors.items()}


def test():
    root, P = state()
    edit = m('core.edit')
    groups = m('core.groups')
    brush = m('blender.brush')
    V3 = m('core.vec3').V3
    group = groups.createGroup(P, None, 'Mirror checks')
    groups.setGuidesMode(P, group, 'show')
    center = P.S.center

    def anchor(x, y, z):
        return edit.newAnchor(P, V3(center.x + x, center.y + y, center.z + z))

    source = anchor(0.45, 0.21, 0.16)
    partner = anchor(-0.45, 0.21, 0.16)
    missing = anchor(0.76, 0.73, -0.23)
    plane = anchor(0, -0.32, 0.08)
    front = edit.makeCurve(P, group.id)
    front.anchors = [plane, source, missing]
    back = edit.makeCurve(P, group.id)
    back.anchors = [plane, partner]
    back.visible = False
    aid, bid, cid, pid = source.id, partner.id, missing.id, plane.id
    back_id = back.id
    root.scale = (1, 1, 1)
    bpy.context.view_layer.update()
    commit(root, P, anchors=[aid])
    before = positions(P)
    with ov():
        ctx = bpy.context
        rv = ctx.region_data
        rv.view_perspective = 'ORTHO'
        rv.view_rotation = (1, 0, 0, 0)
        rv.view_distance = 6
        rv.view_location = root.matrix_world @ Vector(m('blender.coords').to_blender(source.pos))
        bp = brush.props(ctx)
        bp.brush_anchor_limit = 'ALL'
        bp.brush_mirror_axis = 'X'
        bp.brush_mirror = True
        bp.brush_hardness = 1.0
        bp.brush_radius = 60
        ctx.scene.hairmesh.subtool = 'BRUSH'
    yield from redraw(10)
    with ov():
        if brush.running('ANCHOR') is None:
            bpy.ops.hairmesh.brush('INVOKE_DEFAULT', kind='ANCHOR')
        bp.brush_anchor_mode = 'SCREEN'
    ev('MOUSEMOVE', 'NOTHING')
    yield from redraw()
    check('Anchor Brush active before paint', brush.running('ANCHOR') is not None)

    def warnings(label, expected):
        with ov():
            op = brush.running('ANCHOR')
            text = bpy.data.texts[root['hairmesh_text']]
            raw, rev, coords = text.as_string(), P.rev, positions(P)
            result = brush.mirror_warnings(bpy.context, root, P, op)
            actual = [(kind, a.id, b.id if b else None) for kind, a, b in result]
            check(label, len(actual) == len(expected) and set(actual) == expected, actual)
            check(label + ' leaves model and saved text unchanged',
                  rev == P.rev and coords == positions(P) and raw == text.as_string())

    hidden = ('HIDDEN', aid, bid)
    unpaired = ('MISSING', cid, None)
    warnings('Hidden mate and missing mate, no warning for plane anchor', {hidden, unpaired})
    marks = getattr(brush.running('ANCHOR'), '_mirror_marks', None)
    check('Viewport drew both warning types before the press',
          bool(marks and all(segments for segments, _color, _label in marks[1])))
    bp.brush_anchor_limit = 'ANCHORS'
    warnings('Affect selected anchors only', {hidden})
    bp.brush_anchor_limit = 'GROUP'
    warnings('Affect selected group via anchor', {hidden, unpaired})
    bp.brush_anchor_limit = 'SELECTION'
    warnings('Selection excludes unselected missing anchor', {hidden})
    for axis in ('Y', 'Z'):
        bp.brush_mirror_axis = axis
        warnings('Axis ' + axis + ' recomputes partners', {('MISSING', aid, None)})
    bp.brush_mirror_axis = 'X'
    bp.brush_mirror = False
    warnings('Mirror disabled clears warnings', set())
    bp.brush_mirror = True
    back.visible = True
    m('blender.session').save_project(root, P)
    yield from redraw()
    warnings('Visible mate outside Affect is not hidden', set())
    back.visible = False
    m('blender.session').save_project(root, P)
    yield from redraw()
    warnings('Hiding mate restores warning before press', {hidden})
    check('Preflight never moved an anchor', positions(saved()) == before == positions(P))

    with ov():
        ctx = bpy.context
        project = m('blender.pick').region_projector(ctx.region, ctx.region_data, root.matrix_world)
        x, y = project(source.pos)[:2]
    ev('MOUSEMOVE', 'NOTHING', x, y)
    yield from wait()
    ev('LEFTMOUSE', 'PRESS', x, y)
    yield from wait()
    for step in range(1, 5):
        ev('MOUSEMOVE', 'NOTHING', x + 9 * step, y + 4 * step)
        yield from wait(2)
    ev('LEFTMOUSE', 'RELEASE', x + 36, y + 16)
    yield from redraw(10)
    after = positions(saved())
    motion = Vector(after[aid]) - Vector(before[aid])
    mirrored = Vector(after[bid]) - Vector(before[bid])
    check('Hidden partner follows the actual stroke across X',
          abs(motion.x) > 1e-5 and (mirrored - Vector((-motion.x, motion.y, motion.z))).length < 1e-5,
          (tuple(motion), tuple(mirrored)))
    check('Unselected plane and unmatched point fixed', all(before[i] == after[i] for i in (pid, cid)))
    press('ESC')
    yield from redraw()
    root, P = yield from undo()
    check('One Undo restores both sides', positions(P) == before and not P.items[back_id].visible)
    root, P = yield from redo()
    check('Redo restores mirrored stroke', positions(P) == after and not P.items[back_id].visible)
    root, P = yield from reopen()
    check('Reopen preserves painted positions and hidden state', positions(P) == after
          and positions(saved()) == after and not P.items[back_id].visible)


run(test)
