# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender 5.3.0 regression for PatchConversion.curved_corner across Save, Convert and Cancel."""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
from mathutils import Vector
from hm_live import check, commit, m, ov, redraw, reopen, run, saved, state, wait


def curved_corner(P):
    edit, walls, V3 = m('core.edit'), m('core.walls'), m('core.vec3').V3
    P.settings.step = 0.5
    gid = m('core.groups').createGroup(P, None, 'Match').id

    def point(x, z):
        return edit.newAnchor(P, V3(x, 1, z))

    def curve(*anchors):
        c = edit.makeCurve(P, gid)
        c.anchors = list(anchors)
        c.dirty = True
        return c

    a, b, c, d = [point(x, z) for x, z in ((0, 0), (0, 2), (2, 2), (2, 0))]
    cs = [curve(a, b), curve(b, c), curve(c, d), curve(d, a)]
    first = walls.makeSurface(P, cs[0], curve(point(-1, 0), point(-1, 2)))
    first.p['segs'] = 2
    m('core.curves').rebuild_dirty(P)
    patch, err = m('core.patches').makePatch(P, cs, rows=3, cols=4)
    if err:
        raise RuntimeError(err)
    lo, hi = point(0.6, 0.8), point(2, 0.8)
    cs[0].anchors = [a, lo, b]
    cs[0].dirty = True
    mid, right = curve(lo, hi), curve(hi, d)
    second = walls.makeSurface(P, mid, curve(point(0.6, 1.6), point(2, 1.6)))
    patch.sides = [{'c': side.id, 'a0': u.id, 'a1': v.id} for side, u, v in
                   ((cs[0], a, lo), (mid, lo, hi), (right, hi, d), (cs[3], d, a))]
    return gid, patch.id, first.id, second.id, lo.id


def live_corner(label, ids):
    gid, pid, first, second, aid = ids
    root, P = state()
    live = m('blender.live')
    obj = live.live_objects(root).get(gid)
    if not check(label + ' live mesh', obj is not None and obj.visible_get()):
        return
    me = obj.data
    owners = me.attributes[live.FACE_ATTR].data
    corner = Vector(m('blender.coords').to_blender(P.anchors[aid].pos))
    at = {owners[f.index].value for f in me.polygons
          if any((me.vertices[i].co - corner).length < 1e-6 for i in f.vertices)}
    # The first wall has a partial cut inside a row interval. Its vertex is added at Convert.
    check(label + ' patch and adjacent wall meet at the anchor', {pid, second} <= at, at)
    rows, cols, fixed, _ = live.patch_match_info(root, P, P.items[pid])
    data = live.patch_previews(root, P)[pid][1]
    check(label + ' sheet matches the grid', fixed == {'rows', 'cols'} and (rows, cols) == data.counts)
    check(label + ' both sides matched and patch faces shown',
          P.items[pid].match and set(data.matched) == {0, 1}
          and sum(o.value == pid for o in owners) == len(data.faces) > 0
          and any(o.value == first for o in owners), data.matched)


def converted_corner(data, target):
    vertices = [i for i, p in enumerate(data.pos) if p.distanceTo(target) < 1e-7]
    if not check('One converted corner', len(vertices) == 1, vertices):
        return
    v = vertices[0]
    # Identify the two walls by their outer extent independently of face order and debug stats.
    adjacent = {}
    for face in data.faces:
        if v not in face:
            continue
        i = face.index(v)
        kind = ('left' if any(data.pos[j].x < 0 for j in face) else
                'upper' if any(data.pos[j].z > 1.5 for j in face) else 'patch')
        adjacent.setdefault(kind, []).append({face[i - 1], face[(i + 1) % len(face)]})
    if not check('One face of each wall and patch touches the corner',
                 {k: len(a) for k, a in adjacent.items()} == {'left': 1, 'upper': 1, 'patch': 1}, adjacent):
        return
    patch = adjacent['patch'][0]
    left, upper = (patch & adjacent[k][0] for k in ('left', 'upper'))
    check('Two distinct shared edges at the patch corner', len(left) == len(upper) == 1 and left != upper, adjacent)


def test():
    root, P = state()
    ids = curved_corner(P)
    gid, pid, first, second, aid = ids
    commit(root, P, items=[pid])
    yield from redraw()
    live_corner('Initial', ids)
    root, P = yield from reopen()
    live_corner('Reopened', ids)
    if P.settings.convChecked != [gid]:
        with ov():
            result = bpy.ops.hairmesh.tick_group(group=gid, only=True)
        check('Tick conversion group', result == {'FINISHED'}, result)
    checked = state()[1].settings.convChecked
    check('Select conversion group', checked == [gid], checked)
    with ov():
        result = bpy.ops.hairmesh.convert('INVOKE_DEFAULT')
    if not check('Invoke Convert', result in ({'RUNNING_MODAL'}, {'FINISHED'}), result):
        return
    for _ in range(200):
        yield from wait(2)
        if state()[1].conv:
            break
    yield from redraw()
    root, P = state()
    entries = (P.conv or {}).get('entries', [])
    if not check('One pending converted mesh', len(entries) == 1, entries):
        return
    mesh = P.items[entries[0]]
    check('Converted both walls and patch', mesh.parent == gid and set(mesh.srcSurfs) == {first, second}
          and mesh.srcPatches == [pid] and mesh.pending)
    converted_corner(mesh.data, P.anchors[aid].pos)
    with ov():
        result = bpy.ops.hairmesh.cancel_conversion()
    yield from redraw()
    root, P = state()
    check('Cancel removes pending mesh', result == {'FINISHED'} and not P.conv and entries[0] not in P.items
          and entries[0] not in saved().items)
    live_corner('Cancelled', ids)


run(test)
