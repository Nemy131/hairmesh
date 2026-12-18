# SPDX-License-Identifier: GPL-3.0-or-later
"""fork.36: run with tests/run_live.ps1 -Test tests/bl_live_strand_transform_test.py, HM_UI_SCALE=1 or 1.5."""
import math
import os
import sys
from unittest.mock import patch

import bpy
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hm_live import check, commit, ev, m, ov, press, redo, redraw, run, saved, state, undo, view3d, wait


def ui():
    return bpy.context.preferences.system.ui_scale


def set_scale():
    # HM_UI_SCALE=1 or 1.5 (or 150): system.ui_scale includes the display's DPI, the writable control is on view.
    target = float(os.environ.get('HM_UI_SCALE', '1').rstrip('%'))
    if target >= 100:
        target /= 100
    for _ in range(5):
        if abs(ui() - target) < .001:
            break
        bpy.context.preferences.view.ui_scale *= target / ui()
        yield from redraw(10)
    check('System UI scale', abs(ui() - target) < .001, ui())


def fixture():
    root, P = state()
    edit, TB, SUB = m('core.edit'), m('core.tube'), m('core.tubesub')
    V3 = m('core.vec3').V3
    c = edit.makeCurve(P, None)
    points = ((.2, 0, 0), (.3, .5, .1), (.5, 1, 0), (.4, 1.5, -.2))
    c.anchors = [edit.newAnchor(P, V3(*p)) for p in points]
    host = edit.makeCurve(P, None)
    host.anchors = [edit.newAnchor(P, V3(x, 0, 0)) for x in (0, .4)]
    P.gen += 1
    m('core.attach').attachTip(P, c.anchors[0], host, .5)
    m('core.handleedit').freeze(P, c.anchors[1])
    m('core.curves').rebuild_dirty(P)
    TB.newTube(P, host, TB.builtinProfile('Diamond'))
    t = TB.newTube(P, c, TB.builtinProfile('Diamond'))
    commit(root, P, items=[t.id])
    if 'strand_add' in dir(bpy.ops.hairmesh):
        with ov():
            r = bpy.ops.hairmesh.strand_add()
        check('Add Strand Curve', r == {'FINISHED'}, r)
    else:
        t.p = SUB.made(P, t)
        t.dirty = True
        commit(root, P, items=[t.id])
    yield from redraw()
    ids = [r[0] for r in SUB.rows(saved().items[t.id].p)]
    check('Strand has two or more anchors', len(ids) >= 2, ids)
    return t.id, [ids[-1], ids[0]], c.anchors[2].id


def select_strand(tid, ids):
    with ov():
        hm = bpy.context.scene.hairmesh
        hm.gizmo_mode = 'NONE'
        m('blender.select').store(hm, m('core.selection').Selection([tid], []))
        for i in ids:
            r = bpy.ops.hairmesh.select(strand=tid, strand_anchor=i, extend=True)
            check('Select strand anchor ' + str(i), r == {'FINISHED'}, r)
        sel = m('blender.select').current(bpy.context)[2]
        check('Strand selection in pick order', getattr(sel, 'strand', None) == (tid, ids)
              and sel.items == [tid] and not sel.anchors, sel)
    yield from redraw()


def snapshot(tid):
    d = m('core.hairmesh_io').project_to_dict(saved())
    tube = next(it for it in d['items'] if it['id'] == tid)
    return d, tube['p'].pop('sub')


def strand(tid):
    P = state()[1]
    m('core.curves').rebuild_dirty(P)
    t = P.items[tid]
    return m('core.tube').strand(P, t, P.items[t.src])


def midpoint(s, ids):
    return s.at[ids[0]].clone().lerp(s.at[ids[1]], .5)


def expected(s, ids, op, kw):
    # Check the displayed points independently of the transform's proxy and offset projection.
    mat = m('core.mat4')
    V3 = m('core.vec3').V3
    at = {i: p.clone() for i, p in s.at.items()}
    p = midpoint(s, ids)
    for i in ids:
        if op == 'rotate_anchors':
            q = mat.Quat().setFromAxisAngle(V3(0, 1, 0), math.radians(30))
            mat.applyQuaternion(at[i].sub(p), q).add(p)
        elif op == 'scale_anchors':
            at[i].sub(p).multiplyScalar(1.5).add(p)
        elif kw.get('local'):
            at[i].addScaledVector(s.frame[ids[-1]][0], .05)
        elif 'delta' in kw:
            at[i].add(V3(*kw['delta']))
        else:
            at[i].x += .1
    return at


def start_grab():
    ev('MOUSEMOVE', 'NOTHING')
    yield from wait()
    with ov():
        r = bpy.ops.hairmesh.grab_anchors('INVOKE_DEFAULT', True)
    check('Start modal G', r == {'RUNNING_MODAL'}, r)
    yield from wait()


def change(tid, ids, label, op, **kw):
    before = snapshot(tid)
    want = expected(strand(tid), ids, op, kw)
    with ov():
        bpy.ops.ed.undo_push(message='Before ' + label)
    if op == 'modal':
        yield from start_grab()
        for key in ('X', 'ZERO', 'PERIOD', 'ONE', 'RET'):
            press(key)
            yield from wait(2)
    else:
        with ov():
            r = getattr(bpy.ops.hairmesh, op)('EXEC_DEFAULT', True, **kw)
        check(label + ' finished', r == {'FINISHED'}, r)
    yield from redraw(10)
    after = snapshot(tid)
    actual = strand(tid).at
    errors = {i: actual[i].distanceTo(p) for i, p in want.items()}
    check(label + ' anchor positions', max(errors.values()) < 1e-6, errors)
    check(label + ' only sub changed', before[0] == after[0] and before[1] != after[1]
          and after[1] == state()[1].items[tid].p['sub'])
    _, P = yield from undo()
    check(label + ' one undo', snapshot(tid) == before and P.items[tid].p['sub'] == before[1])
    _, P = yield from redo()
    check(label + ' redo', snapshot(tid) == after and P.items[tid].p['sub'] == after[1])


def cancel_grab(tid):
    before = snapshot(tid)
    p0 = state()[1].items[tid].p
    yield from start_grab()
    _, region = view3d()
    x, y = region.width // 2 + 44, region.height // 2 + 19
    ev('MOUSEMOVE', 'NOTHING', x, y)
    yield from wait()
    check('G preview changes only memory', state()[1].items[tid].p != p0 and snapshot(tid) == before)
    press('ESC', x, y)
    yield from redraw()
    check('G Esc restores the same parameters object and text',
          state()[1].items[tid].p is p0 and snapshot(tid) == before)


def refused(tid, op, message, **kw):
    before = snapshot(tid)
    p0 = state()[1].items[tid].p
    reports = []
    strands = m('blender.strands')
    real = strands.say

    # bpy resolves Operator.report before a patched class attribute: the strand refusals go through strands.say.
    def capture(op, text, level='INFO'):
        reports.append((level, text))
        real(op, text, level)

    with ov(), patch.object(strands, 'say', capture):
        r = getattr(bpy.ops.hairmesh, op)(**kw)
    check(op + ' cancelled with INFO', r == {'CANCELLED'} and reports == [('INFO', message)], (r, reports))
    check(op + ' unchanged', snapshot(tid) == before and state()[1].items[tid].p is p0)


def test():
    yield from set_scale()
    tid, ids, aid = yield from fixture()
    yield from select_strand(tid, ids)
    original = snapshot(tid)[0]
    yield from change(tid, ids, 'G delta', 'grab_anchors', delta=(.05, 0, 0))
    yield from change(tid, ids, 'G X', 'grab_anchors', axis='X', value=.1)
    yield from change(tid, ids, 'Modal G X 0.1', 'modal')
    yield from cancel_grab(tid)
    yield from change(tid, ids, 'R Z 30', 'rotate_anchors', axis='Z', value=30)
    yield from select_strand(tid, ids[:1])
    gz = m('blender.ops_gizmo')
    refused(tid, 'rotate_anchors', gz.ONE_ANCHOR, axis='Z', value=30)
    refused(tid, 'scale_anchors', gz.SCALE_ONE_ANCHOR, scale=(1.5, 1.5, 1.5))
    yield from select_strand(tid, ids)
    yield from change(tid, ids, 'S 1.5', 'scale_anchors', scale=(1.5, 1.5, 1.5))
    # fork.36: Adjust Last Operation (G delta -> undo -> re-EXEC with new delta) moves only strand anchors.
    before = snapshot(tid)
    want_y = expected(strand(tid), ids, 'grab_anchors', {'delta': (0, .05, 0)})
    with ov():
        bpy.ops.ed.undo_push(message='Before G adjust last op')
        r1 = bpy.ops.hairmesh.grab_anchors('EXEC_DEFAULT', True, delta=(.05, 0, 0))
    yield from redraw(10)
    check('G before adjust finished', r1 == {'FINISHED'}, r1)
    yield from undo()
    with ov():
        r2 = bpy.ops.hairmesh.grab_anchors('EXEC_DEFAULT', True, delta=(0, .05, 0))
    yield from redraw(10)
    after = snapshot(tid)
    actual = strand(tid).at
    errors = {i: actual[i].distanceTo(p) for i, p in want_y.items()}
    sel = m('blender.select').current(bpy.context)[2]
    check('G adjust last op finished', r2 == {'FINISHED'}, r2)
    check('G adjust last op anchor positions', max(errors.values()) < 1e-6, errors)
    check('G adjust last op main curve unchanged', after[0] == before[0] and after[1] != before[1])
    check('G adjust last op keeps strand selection', getattr(sel, 'strand', None) == (tid, ids), sel)
    yield from change(tid, ids, 'G local X', 'grab_anchors', axis='X', local=True, value=.05)
    yield from change(tid, ids, 'Gizmo move', 'gizmo_drag', mode='TRANSLATE', delta=(0, .05, 0))
    key = ('TRANSLATE', 'X')
    gz.DRAWN.pop(key, None)
    bpy.context.scene.hairmesh.gizmo_mode = 'TRANSLATE'
    yield from redraw(10)
    root, P = state()
    p = root.matrix_world @ Vector(m('blender.coords').to_blender(midpoint(strand(tid), ids)))
    check('Gizmo drawn at median', key in gz.DRAWN and (gz.DRAWN[key].translation - p).length < 1e-5, p)
    bpy.context.scene.hairmesh.gizmo_mode = 'NONE'
    t = P.items[tid]
    t.p = m('core.tubesub').switched(t.p, False)
    t.dirty = True
    commit(root, P, items=[tid])
    yield from select_strand(tid, ids)
    refused(tid, 'grab_anchors', m('blender.strand_edit').OFF, delta=(.05, 0, 0))
    check('Main anchors, handles, attachments and other modifiers unchanged', snapshot(tid)[0] == original)

    before = snapshot(tid)
    want = saved().anchors[aid].pos.clone()
    want.x += .05
    with ov():
        bpy.ops.hairmesh.select(anchor=aid)
        bpy.ops.ed.undo_push(message='Before main anchor G')
        r = bpy.ops.hairmesh.grab_anchors('EXEC_DEFAULT', True, delta=(.05, 0, 0))
    yield from redraw()
    after = snapshot(tid)
    check('Ordinary G moves a main anchor', r == {'FINISHED'} and saved().anchors[aid].pos.distanceTo(want) < 1e-6
          and after[1] == before[1], r)
    yield from undo()
    check('Ordinary G one undo', snapshot(tid) == before)
    yield from redo()
    check('Ordinary G redo', snapshot(tid) == after)


run(test)
