# SPDX-License-Identifier: GPL-3.0-or-later
"""Apply Symmetry with Profile extras in Blender 5.3.0. Run via tests/run_live.ps1."""
import json
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
from mathutils.kdtree import KDTree

from hm_live import check, commit, m, ov, redraw, redo, reopen, run, state, undo, wait_settings


def vertices(t, preview=False):
    live = m('blender.live')
    obj = live.live_objects(state()[0])[t.parent]
    mesh = obj.data
    spots = [s for s in json.loads(mesh[live.TUBES_KEY]) if s[0] == t.id]
    check('preview has two halves' if preview else 'clone has one half', len(spots) == (2 if preview else 1))
    _, start, count, _ = spots[-1]
    return [obj.matrix_world @ mesh.vertices[i].co for i in range(start, start + count)]


def distance(a, b):
    tree = KDTree(len(b))
    for i, v in enumerate(b):
        tree.insert(v, i)
    tree.balance()
    return max(tree.find(v)[2] for v in a)


def choose(i):
    with ov():
        m('blender.select').store(bpy.context.scene.hairmesh, m('core.selection').Selection([i], []))
    yield from redraw()


def test():
    root, P = state()
    edit, TB, V3 = m('core.edit'), m('core.tube'), m('core.vec3').V3
    P.S.center.x = 0.
    g = m('core.groups').createGroup(P, None, 'Mirror extras')
    g.sym = {'on': True, 'axis': 'x'}
    c = edit.makeCurve(P, g.id)
    c.anchors = [edit.newAnchor(P, V3(*p)) for p in ((.7, 2., 0.), (1., 1.6, .3), (1.1, 1., .2), (.8, .5, -.1))]
    P.gen += 1
    m('core.curves').rebuild_dirty(P)
    t = TB.newTube(P, c, TB.builtinProfile('Quad'))
    t.p.update(r0=.06, r1=.05, r2=.04, rRef=.06, collapse=False)
    curl = TB.newExtra(P, t, 'curl')
    curl.p.update(follow=True, phase=35, spin=-20)
    TB.newExtra(P, t, 'noise').p.update(rot1=35, sy=.75)
    twist = TB.newExtra(P, t, 'twist')
    twist.p['deg'] = 125
    twist.mask = [.25 * (i % 4 - 1) for i in range(len(twist.mask))]
    mask = TB.newExtra(P, t, 'mask')
    mask.p['only'] = [curl.id]
    mask.mask = [.25 + .125 * (i % 4) for i in range(len(mask.mask))]
    commit(root, P, items=[g.id])
    yield from redraw()
    preview = vertices(t, True)
    with ov():
        result = bpy.ops.hairmesh.apply_symmetry('EXEC_DEFAULT', True)
    check('Apply Symmetry', result == {'FINISHED'})
    yield from redraw()
    _, P = state()
    clone, = [n for n in P.tubes() if n.id != t.id]
    got = vertices(clone)
    check('same vertex count', len(got) == len(preview) > 0)
    error = max(distance(got, preview), distance(preview, got))
    check('applied mesh matches preview', error < 1e-4, error)
    ids = {x.kind: x.id for x in TB.extrasOf(P, clone)}
    check('mask follows clone curl', P.items[ids['mask']].p['only'] == [ids['curl']])
    _, P = yield from undo()
    check('undo removes clone', clone.id not in P.items and P.items[g.id].sym['on'])
    _, P = yield from redo()
    check('redo restores clone', clone.id in P.items)
    check('redo keeps curl sign', P.items[ids['curl']].p['d0'] < 0, P.items[ids['curl']].p['d0'])
    check('redo keeps noise sign', P.items[ids['noise']].p['sy'] < 0, P.items[ids['noise']].p['sy'])

    yield from choose(ids['noise'])
    with ov():
        props = bpy.context.window_manager.hairmesh_xmod
        check('positive spread', props.x_sy == .75)
        props.x_sy = 0
    yield from wait_settings()
    with ov():
        props = bpy.context.window_manager.hairmesh_xmod
        props.x_sy = .5
    yield from wait_settings()
    check('stored spread', state()[1].items[ids['noise']].p['sy'] == -.5, state()[1].items[ids['noise']].p['sy'])
    yield from choose(ids['twist'])
    with ov():
        props = bpy.context.window_manager.hairmesh_xmod
        check('positive twist', props.x_deg == 125, props.x_deg)
        props.x_deg = 90
    yield from wait_settings()
    check('stored twist', state()[1].items[ids['twist']].p['deg'] == -90, state()[1].items[ids['twist']].p['deg'])
    for i, want in ((ids['curl'], -2), (curl.id, 2)):
        yield from choose(i)
        with ov():
            props = bpy.context.window_manager.hairmesh_xmod
            check('positive turns', props.x_d0 == 1.5)
            props.x_d0 = 2
        yield from wait_settings()
        check('stored turns', state()[1].items[i].p['d0'] == want, want)
    _, P = yield from reopen()
    check('reopened turns', (P.items[ids['curl']].p['d0'], P.items[curl.id].p['d0']) == (-2, 2))
    check('reopened spread', P.items[ids['noise']].p['sy'] == -.5)
    check('reopened twist', P.items[ids['twist']].p['deg'] == -90)
    check('reopened mask', P.items[ids['mask']].p['only'] == [ids['curl']])
    root, P = state()                                               # mixed signs keep their own direction
    P.items[curl.id].p = {**P.items[curl.id].p, 'd0': 2, 'd1': -1}
    commit(root, P, items=[curl.id])
    yield from choose(curl.id)
    with ov():
        props = bpy.context.window_manager.hairmesh_xmod
        props.x_d0 = 2.5
        props.x_d1 = .5
    yield from wait_settings()
    p = state()[1].items[curl.id].p
    check('mixed signs kept', (p['d0'], p['d1']) == (2.5, -.5), (p['d0'], p['d1']))


run(test)
