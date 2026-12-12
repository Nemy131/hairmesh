# SPDX-License-Identifier: GPL-3.0-or-later
"""Topology Check against live wall grids. Blender 5.3.0, tests/run_live.ps1."""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
from mathutils import Vector

from hm_live import check, commit, m, ov, redo, redraw, reopen, run, saved, state, undo, view3d


def inspect_walls():
    with ov():
        result = bpy.ops.hairmesh.topology_check()
    check('Inspection runs', result == {'FINISHED'}, result)
    yield from redraw()
    report = m('blender.topology_check').current(*state())
    if report is None:
        raise AssertionError('No current topology report')
    return report


def selection():
    return m('blender.select').load(bpy.context.scene.hairmesh)


def patch_gap():
    root, P = state()
    edit = m('core.edit')
    V3 = m('core.vec3').V3
    groups = m('core.groups')
    patches = m('core.patches')
    group = groups.createGroup(P, None, 'Curved seam')
    groups.setGroupConv(P, group, 'step', 0.2)

    def curve(*anchors):
        c = edit.makeCurve(P, group.id)
        c.anchors = list(anchors)
        return c

    # The bent side and opposite wall edge use separate sampling when Match Walls is off.
    a, b, c, d = [edit.newAnchor(P, V3(x, 1.0, z)) for x, z in ((2, 0), (2, 2), (3.5, 2), (3.5, 0))]
    mid = edit.newAnchor(P, V3(2.0, 1.42, 0.87))
    sides = [curve(a, mid, b), curve(b, c), curve(c, d), curve(d, a)]
    far = curve(edit.newAnchor(P, V3(1, 1, 0)), edit.newAnchor(P, V3(1, 1, 2)))
    wall = m('core.walls').makeSurface(P, sides[0], far)
    wall.p['segs'] = 3
    m('core.curves').rebuild_dirty(P)
    patch, msg = patches.makePatch(P, sides, rows=4, cols=3)
    if not check('Curved seam fixture created', patch is not None, msg):
        return
    for match in (False, True):
        patches.setPatchProp(P, patch, 'match', match)
        commit(root, P, items=[patch.id])
        report = yield from inspect_walls()
        gaps = [i.owners for i in report.issues if i.kind == 'GAP']
        found = any({patch.id, wall.id} <= set(owners) for owners in gaps)
        check(f'Match Walls {match} gives expected seam status', found == (not match), gaps)


def skin_sources():
    edit = m('core.edit')
    V3 = m('core.vec3').V3
    P = edit.new_project()
    gid = m('core.groups').createGroup(P, None, 'Fill source').id
    skin = edit.addItem(P, 'skin', gid)
    a, b, c, d, e = [edit.newAnchor(P, V3(x, y, 0)) for x, y in ((0, 0), (1, 0), (1, 1), (0, 1), (-1, 0))]
    curves = []
    for ends in ((a, b), (c, b), (a, d), (d, c), (a, e)):
        curve = edit.makeCurve(P, gid)
        curve.anchors = list(ends)
        curves.append(curve)
    related = m('blender.topology_check')._related
    skin.cands = [{'kind': 'pair', 'ca': curves[0], 'cb': curves[3]}]
    check('Fill pair selects its two source curves',
          set(related(P, (skin.id,))) == {skin.id, curves[0].id, curves[3].id})
    skin.cands = [{'kind': 'hole', 'X': [a, b, c], 'Y': [a, d, c]}]
    check('Hole follows both boundary paths but excludes a branch at one corner',
          set(related(P, (skin.id,))) == {skin.id, *(curve.id for curve in curves[:4])})


def visibility_and_mirror(root, P, gid, wid):
    checker = m('blender.topology_check')
    live = m('blender.live')
    ob = live.live_objects(root)[gid]
    ob.hide_set(True)
    yield from redraw()
    check('Hiding the Live object invalidates results', checker.current(root, P) is None)
    ob.hide_set(False)
    yield from redraw()
    check('Unhiding does not revive stale results', checker.current(root, P) is None)
    yield from inspect_walls()
    with ov():
        if not m('blender.tool').is_active(bpy.context):
            bpy.ops.wm.tool_set_by_id(name=m('blender.tool').TOOL_ID)
        check('Isolate selected wall', bpy.ops.hairmesh.isolate() == {'FINISHED'})
    yield from redraw()
    check('Isolating one wall invalidates inspection', P.iso is not None and checker.current(root, P) is None)
    yield from inspect_walls()
    with ov():
        check('End wall isolation', bpy.ops.hairmesh.isolate() == {'FINISHED'})
    yield from redraw()
    check('Leaving isolation invalidates inspection', P.iso is None and checker.current(root, P) is None)

    group = P.items[gid]
    group.sym = {'on': True, 'axis': 'x'}
    P.rev += 1
    commit(root, P, items=[wid])
    yield from redraw()
    report = yield from inspect_walls()
    mesh = live.live_objects(root)[gid].data
    check('Live wall contains a matching reflected half',
          min(v.co.x for v in mesh.vertices) < P.S.center.x < max(v.co.x for v in mesh.vertices)
          and not any(i.kind == 'MIRROR' for i in report.issues))
    # Perturb a vertex on one generated half only. Never save this synthetic defect.
    owners = mesh.attributes[live.FACE_ATTR].data
    vertices = {i for face in mesh.polygons if owners[face.index].value == wid for i in face.vertices}
    index = min(vertices, key=lambda i: mesh.vertices[i].co.x)
    original = tuple(mesh.vertices[index].co)

    def details(report):
        return [(issue.kind, issue.owners, [tuple(p.toArray()) for p in issue.points])
                for issue in report.issues if issue.kind == 'MIRROR'][:3]

    try:
        mesh.vertices[index].co.y += 0.025
        mesh.update()
        report = yield from inspect_walls()
        check('Asymmetric Live vertex produces a mirror overlay',
              any(i.kind == 'MIRROR' and wid in i.owners and i.points for i in report.issues)
              and m('blender.state').has(checker.DRAW), details(report))
    finally:
        mesh = live.live_objects(state()[0])[gid].data
        disturbed = tuple(mesh.vertices[index].co)
        mesh.vertices[index].co = original
        mesh.update()
    report = yield from inspect_walls()
    restored = tuple(live.live_objects(state()[0])[gid].data.vertices[index].co)
    check('Reflected vertex restored after redraw', disturbed != original and restored == original,
          {'index': index, 'original': original, 'disturbed': disturbed, 'restored': restored})
    check('Restoring reflected vertex clears mirror issues', not any(i.kind == 'MIRROR' for i in report.issues),
          details(report))


def overlap():
    root, P = state()
    root.location = (2.1, -1.3, 0.7)
    root.rotation_euler = (0.2, -0.45, 0.6)
    root.scale = (1.4, 0.85, 1.2)
    bpy.context.view_layer.update()
    edit = m('core.edit')
    V3 = m('core.vec3').V3
    groups = m('core.groups')
    checker = m('blender.topology_check')
    group = groups.createGroup(P, None, 'Inspection')
    gid = group.id
    groups.setGroupConv(P, group, 'step', 0.15)

    def wall():
        sides = []
        for x in (0.2, 0.8):
            c = edit.makeCurve(P, gid)
            c.anchors = [edit.newAnchor(P, V3(x, y, 0.1)) for y in (0.0, 1.2)]
            sides.append(c.id)
        return edit.addItem(P, 'surface', gid, {'a': sides[0], 'b': sides[1], 'dirty': True,
                                                'p': {'segs': 4, 'bulge': 0}}).id

    first = wall()
    commit(root, P, items=[gid])
    report = yield from inspect_walls()
    check('Intended open boundaries are counted without warnings',
          bool(report.open_edges) and not report.issues, [i.kind for i in report.issues])
    with ov():
        check('Clear overlay', bpy.ops.hairmesh.topology_clear() == {'FINISHED'})
    check('Clear discards current report', checker.current(root, P) is None)

    second = wall()  # Same positions, distinct curves and anchors.
    commit(root, P, items=[gid])
    raw = bpy.data.texts[root['hairmesh_text']].as_string()
    report = yield from inspect_walls()
    match = next(((i, issue) for i, issue in enumerate(report.issues)
                  if issue.kind == 'OVERLAP' and {first, second} <= set(issue.owners)), None)
    if not check('Coincident faces identify both independent walls', match is not None,
                 [(i.kind, i.owners) for i in report.issues[:5]]):
        return
    index, issue = match
    points = [root.matrix_world @ Vector((p.x, -p.z, p.y)) for p in issue.points]
    check('Issue contains positions', bool(points))
    if len(points) > 1 and points[0] == points[-1]:
        points.pop()  # The closing segment repeats the first vertex, not its weight in the center.
    expected = {first, second}
    for wid in (first, second):
        expected.update((P.items[wid].a, P.items[wid].b))
    with ov():
        check('Focus issue', bpy.ops.hairmesh.topology_focus('EXEC_DEFAULT', True, index=index) == {'FINISHED'})
    yield from redraw()
    sel = selection()
    check('Focus selects both walls and their curves', set(sel.items) == expected and not sel.anchors, sel.items)
    center = view3d()[0].spaces.active.region_3d.view_location
    check('View centers on issue in transformed world space',
          points and (center - sum(points, Vector((0, 0, 0))) / len(points)).length < 1e-4, tuple(center))
    check('Inspection and focus preserve model text', bpy.data.texts[root['hairmesh_text']].as_string() == raw)
    root, P = yield from undo()
    check('Undo restores original selection', selection().items == [gid])
    root, P = yield from redo()
    check('Redo restores issue selection', set(selection().items) == expected)

    yield from inspect_walls()
    root, P = yield from reopen()
    check('Transient report omitted on reopen', checker.current(root, P) is None)
    check('Both walls and selection survive reopening', expected <= set(saved().items)
          and set(selection().items) == expected)
    report = yield from inspect_walls()
    check('Overlap reproducible after reload', any(i.kind == 'OVERLAP' for i in report.issues))
    moving = [a for cid in (P.items[second].a, P.items[second].b) for a in P.items[cid].anchors]
    check('Separate duplicated wall', m('core.anchorcoords').translate(P, moving, (1.2, 0, 0)))
    commit(root, P, items=[second])
    yield from redraw()
    check('Model edit invalidates old report', checker.current(*state()) is None)
    report = yield from inspect_walls()
    check('Fresh inspection clears corrected overlap', bool(report.open_edges) and not report.issues,
          [i.kind for i in report.issues])
    yield from visibility_and_mirror(root, P, gid, second)


def test():
    skin_sources()
    yield from overlap()
    yield from patch_gap()


run(test)
