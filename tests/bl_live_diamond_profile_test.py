# SPDX-License-Identifier: GPL-3.0-or-later
"""Diamond Profile menu, legacy user preset collision and Live sweep in Blender 5.3.0."""
import json
import os
import sys
from copy import deepcopy

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy

from hm_live import check, commit, m, ov, redraw, redo, reopen, run, saved, state, undo


DIAMOND = [[-1, 0], [0, -0.35], [1, 0], [0, 0.35]]
CUSTOM = [[-0.78, -0.21], [0.7, -0.32], [0.1, 0.48]]


def collision(context, profile):
    prefs = m('blender.prefs')
    pp = context.scene.hairmesh_profile
    original = prefs.user_profiles
    actual = deepcopy(original(context))
    sample = [{'name': 'Diamond', 'pts': deepcopy(CUSTOM)}]
    try:
        prefs.user_profiles = lambda context=None: sample
        pp['preset_name'] = 'Diamond'
        items = list(profile._preset_items(pp, context))
        choices = [row for row in items if 'Diamond' in row[1]]
        check('Both Diamond choices have distinct identifiers and labels',
              len(choices) == 2 and len({row[0] for row in choices}) == len({row[1] for row in choices}) == 2,
              choices)
        legacy = pp.mod_preset
        check('Legacy Diamond name resolves to original user points', profile.panel_profile(context) == CUSTOM)
        check('Legacy user enum keeps its identifier and number', legacy == 'Diamond'
              and any(row[0] == legacy and row[3:] == ('USER', 6) for row in choices))
        builtin, = [row[0] for row in choices if row[3] == 'MESH_DATA']
        pp.mod_preset = builtin
        check('Built-in still selectable beside user Diamond', profile.panel_profile(context) == DIAMOND
              and pp.get('preset_name') == profile.BUILTIN_DIAMOND)
        pp.mod_preset = legacy
        check('Switching back keeps user profile unchanged', profile.panel_profile(context) == CUSTOM
              and sample == [{'name': 'Diamond', 'pts': CUSTOM}])
    finally:
        prefs.user_profiles = original
        pp.mod_preset = 'Quad'
    check('User preset reader and real presets restored', prefs.user_profiles is original and original(context) == actual)


def test():
    root, P = state()
    edit = m('core.edit')
    V3 = m('core.vec3').V3
    profile = m('blender.ops_profile')
    live = m('blender.live')
    gid = m('core.groups').createGroup(P, None, 'Diamond').id
    c = edit.makeCurve(P, gid)
    c.anchors = [edit.newAnchor(P, V3(x, y, z)) for x, y, z in
                 ((0.35, 0.1, 0.2), (0.4, 0.6, 0.29), (0.31, 1.3, 0.19))]
    cid = c.id
    commit(root, P, items=[cid])
    yield from redraw()
    with ov():
        ctx = bpy.context
        collision(ctx, profile)
        pp = ctx.scene.hairmesh_profile
        pp.mod_preset = 'Diamond'
        check('Diamond available in ordinary Profile menu', pp.mod_preset == 'Diamond'
              and profile.panel_profile(ctx) == DIAMOND)
        check('Apply Diamond', bpy.ops.hairmesh.apply_modifier('EXEC_DEFAULT', True) == {'FINISHED'})
    yield from redraw()
    t, = saved().tubes()
    tid = t.id

    def verify(label, project):
        tube = project.items[tid]
        check(label + ' keeps all three sections', tube.src == cid and tube.profile == DIAMOND
              and tube.profs == [DIAMOND] * 3)
        mesh = live.live_objects(state()[0])[gid].data
        spot, = [row for row in json.loads(mesh[live.TUBES_KEY]) if row[0] == tid]
        _, start, count, width = spot
        a, b, c, d = [mesh.vertices[start + j].co.copy() for j in range(4)]
        r = tube.p['r0']
        check(label + ' Live ring has perpendicular centered diagonals of the correct lengths',
              width == 4 and count >= 8 and len(mesh.polygons) > 0 and r > 0
              and (a + c - b - d).length < 1e-5 and abs((a - c).dot(b - d)) < 1e-6
              and abs((a - c).length - 2 * r) < 1e-5 and abs((b - d).length - 0.7 * r) < 1e-5,
              (width, count, (a - c).length, (b - d).length, r))
        return tuple(tuple(v.co) for v in mesh.vertices)

    after = verify('Saved', saved())
    root, P = yield from undo()
    ob = live.live_objects(root).get(gid)
    check('Undo removes the new sweep but preserves its curve', not P.tubes() and cid in P.items
          and (ob is None or not ob.data.vertices))
    root, P = yield from redo()
    check('Redo restores identical Live vertices', verify('Redo', P) == after)
    root, P = yield from reopen()
    check('Reopen restores identical Live vertices', verify('Reopen', P) == after)
    with ov():
        pp = bpy.context.scene.hairmesh_profile
        check('Reopen preserves menu selection', pp.mod_preset == 'Diamond'
              and profile.panel_profile(bpy.context) == DIAMOND)


run(test)
