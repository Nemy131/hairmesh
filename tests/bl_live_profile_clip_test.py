# SPDX-License-Identifier: GPL-3.0-or-later
"""Independent profile-only and whole-modifier clipboards. Isolated Blender 5.3.0."""
import json
import os
import sys
from copy import deepcopy

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy

from hm_live import check, commit, m, ov, redraw, redo, reopen, run, saved, state, undo


def test():
    root, P = state()
    edit = m('core.edit')
    tube = m('core.tube')
    live = m('blender.live')
    V3 = m('core.vec3').V3
    gid = m('core.groups').createGroup(P, None, 'Profile clipboard').id
    curves = []
    for i in range(5):
        c = edit.makeCurve(P, gid)
        c.anchors = [edit.newAnchor(P, V3(0.4 * i + x, y, z)) for x, y, z in
                     ((0, 0, 0), (0.05, 0.55, 0.13), (0.02, 1.2 + 0.1 * i, 0.19))]
        curves.append(c.id)
    m('core.curves').rebuild_dirty(P)
    made, _ = tube.applyModifier(P, curves[:3], tube.builtinProfile('Quad'))
    source, first, second = made
    source.profs = [tube.builtinProfile('Trapezoid'), tube.builtinProfile('Quad'),
                    [[-0.62, -0.1], [0.62, -0.1], [0.45, 0.24], [-0.45, 0.24]]]
    source.profile = source.profs[0]
    source.p.update(r0=0.11, r1=0.09, r2=0.07, rot0=20, rot1=35, rot2=70, tipLen=0.52)
    first.p.update(r0=0.063, r1=0.041, r2=0.027, rot0=-13, rot1=6, rot2=45, collapse=False, tipLen=0.31)
    second.p.update(r0=0.05, r1=0.075, r2=0.02, rot0=5, rot1=-22, rot2=39, tipLen=0.14)
    sid, one, two = [t.id for t in made]
    profiles = deepcopy(source.profs)
    old_profile = deepcopy(first.profile)
    params = {t.id: dict(t.p) for t in made}
    radius = tube.autoTubeRadius(P, P.items[curves[3]])
    defaults = dict(r0=radius, r1=radius, r2=radius, rRef=radius, rot0=0, rot1=0, rot2=0,
                    collapse=True, tipLen=0.25)

    def meshes():
        ob = live.live_objects(state()[0])[gid]
        me = ob.data
        return {tid: tuple(tuple(me.vertices[i].co) for i in range(start, start + count))
                for tid, start, count, _ in json.loads(me[live.TUBES_KEY])}

    def select(ids):
        m('blender.select').store(bpy.context.scene.hairmesh, m('core.selection').Selection(ids, []))

    commit(root, P, items=[one])
    yield from redraw()
    before = meshes()
    check('Three existing tube meshes visible', all(before.get(i) for i in (sid, one, two)))
    with ov():
        check('Copy whole modifier first', bpy.ops.hairmesh.copy_modifier() == {'FINISHED'})
        select([sid])
        raw = bpy.data.texts[root['hairmesh_text']].as_string()
        check('Copy profile only', bpy.ops.hairmesh.copy_modifier(profile_only=True) == {'FINISHED'})
        check('Copy preserves project text', raw == bpy.data.texts[root['hairmesh_text']].as_string())

    # A selected curve and its modifier identify the same destination only once.
    commit(root, P, items=[curves[1], one, two, curves[3]])
    with ov():
        result = bpy.ops.hairmesh.paste_modifier('EXEC_DEFAULT', True, profile_only=True)
        check('Paste onto curves and modifiers', result == {'FINISHED'}, result)
    yield from redraw()
    root, P = state()
    added, = [t.id for t in P.tubes() if t.src == curves[3]]
    targets = [one, two, added]
    check('Each destination selected once', len(P.tubes()) == 4 and
          m('blender.select').load(bpy.context.scene.hairmesh).items == targets)
    check('Three sections are independent copies', all(P.items[i].profile is P.items[i].profs[0] for i in targets)
          and len({id(P.items[i].profs[j][0]) for i in [sid, *targets] for j in range(3)}) == 12)

    def verify(project, label):
        check(label + ' start, middle and end', all(project.items[i].profs == profiles
              and project.items[i].profile == profiles[0] for i in [sid, *targets]))
        check(label + ' source and destination parameters preserved',
              all(project.items[i].p == params[i] for i in (sid, one, two)))
        check(label + ' fresh modifier has automatic radius and Apply defaults',
              project.items[added].p == defaults, project.items[added].p)

    verify(saved(), 'Saved')
    after = meshes()
    check('Each existing destination changes its own Live vertices',
          all(after[i] != before[i] for i in (one, two)) and after[sid] == before[sid] and after[added])
    root, P = yield from undo()
    check('Undo restores previous shapes and removes only the new modifier',
          added not in P.items and all(P.items[i].profile == old_profile for i in (one, two)) and meshes() == before)
    root, P = yield from redo()
    verify(P, 'Redo')
    check('Redo restores Live geometry', meshes() == after)

    with ov():
        select([curves[4]])
        result = bpy.ops.hairmesh.paste_modifier('EXEC_DEFAULT', True)
        check('Default Paste Modifier still available', result == {'FINISHED'}, result)
    yield from redraw()
    full, = [t for t in saved().tubes() if t.src == curves[4]]
    check('Original whole clipboard kept its own settings and shape',
          full.p == params[one] and full.profile == old_profile and full.profile != profiles[0])
    root, P = yield from reopen()
    verify(P, 'Reopen')
    check('Reopen keeps pasted Live geometry', all(meshes()[i] == after[i] for i in targets))


run(test)
