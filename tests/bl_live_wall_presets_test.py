# SPDX-License-Identifier: GPL-3.0-or-later
"""Scene-local wall presets on real Live grids in isolated Blender 5.3.0."""
import os
import sys
from collections import Counter
from types import SimpleNamespace

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy

from hm_live import check, commit, m, ov, press, redraw, redo, reopen, run, saved, state, undo


NAME = '앞머리'


def save(name=NAME, overwrite=False, expected='FINISHED'):
    with ov():
        result = bpy.ops.hairmesh.save_wall_preset('EXEC_DEFAULT', True, name=name, overwrite=overwrite)
    check(f'Save {name!r}, overwrite={overwrite} returns {expected}', result == {expected}, result)


def apply(name=NAME, expected='FINISHED'):
    with ov():
        result = bpy.ops.hairmesh.apply_wall_preset('EXEC_DEFAULT', True, name=name)
    check(f'Apply {name!r} returns {expected}', result == {expected}, result)


def presets():
    with ov():
        return m('blender.ops_walls').wall_presets(bpy.context)


def test():
    root, P = state()
    edit = m('core.edit')
    groups = m('core.groups')
    walls = m('core.walls')
    live = m('blender.live')
    V3 = m('core.vec3').V3
    group = groups.createGroup(P, None, 'Wall presets')
    gid = group.id
    groups.setGroupConv(P, group, 'step', 0.15)

    def wall(offset):
        curves = []
        for x in (offset, offset + 0.45):
            c = edit.makeCurve(P, gid)
            c.anchors = [edit.newAnchor(P, V3(x, y, 0.15)) for y in (0.0, 1.2)]
            curves.append(c)
        return walls.makeSurface(P, *curves)

    src, ordinary, junction, untouched = [wall(x) for x in (0.25, 1.0, 1.75, 2.5)]
    src.p.update(segs=4, segOff=0.12, segSpread=-0.27, bulge=0.32, flip=True,
                 bfade=0.42, jfade=0.36, tfade=0.24, toff=0.25, clean=True,
                 b2on=True, b2segs=3, b2bulge=0.16, b2flip=False)
    ordinary.p.update(segs=2, bulge=0.07, clean=False)
    junction.p.update(segs=1, bulge=0.09, jfade=0.72)
    sid, oid, jid, uid = [s.id for s in (src, ordinary, junction, untouched)]
    curve_id = ordinary.a
    original = {s.id: dict(s.p) for s in P.surfaces()}
    style = original[sid]
    ordinary_style = {k: v for k, v in style.items() if k != 'jfade'}

    def relations(project):
        return {s.id: (s.a, s.b, s.parent, s.name, s.visible) for s in project.surfaces()}

    def mesh():
        data = live.live_objects(state()[0])[gid].data
        return Counter(d.value for d in data.attributes[live.FACE_ATTR].data), tuple(tuple(v.co) for v in data.vertices)

    def verify(project, label):
        check(label + ' normal wall gets style without acquiring a junction',
              all(project.items[oid].p.get(k) == v for k, v in ordinary_style.items())
              and 'jfade' not in project.items[oid].p, project.items[oid].p)
        check(label + ' junction retains type and receives fade',
              all(project.items[jid].p.get(k) == v for k, v in style.items()), project.items[jid].p)
        check(label + ' relationships and unselected walls unchanged', relations(project) == links
              and all(project.items[i].p == original[i] for i in (sid, uid)))

    links = relations(P)
    commit(root, P, items=[oid, sid, curve_id])
    yield from redraw()
    baseline = mesh()
    raw = bpy.data.texts[root['hairmesh_text']].as_string()
    with ov():
        result = bpy.ops.hairmesh.save_wall_preset('INVOKE_DEFAULT', name='Cancel this preset')
    check('Save opens a dialog', result == {'RUNNING_MODAL'}, result)
    yield from redraw()
    press('ESC')
    yield from redraw()
    check('Esc closes the dialog without creating a preset', not presets() and mesh() == baseline
          and bpy.data.texts[root['hairmesh_text']].as_string() == raw)
    save()
    check('Last wall in mixed selection supplies the preset', presets().get(NAME) == style, presets())
    check('Saving a preset leaves project text and Live mesh alone',
          bpy.data.texts[root['hairmesh_text']].as_string() == raw and mesh() == baseline)
    other = bpy.data.scenes.new('Secondary test scene')
    check('A different scene has no presets',
          not m('blender.ops_walls').wall_presets(SimpleNamespace(scene=other)))
    commit(root, P, items=[oid])
    save(expected='CANCELLED')
    save(name='   ', expected='CANCELLED')
    apply(name='없는 프리셋', expected='CANCELLED')
    check('Rejected operations preserve preset and walls', presets() == {NAME: style} and mesh() == baseline)
    save(overwrite=True)
    check('Overwrite explicitly replaces style', presets()[NAME]['segs'] == 2 and 'jfade' not in presets()[NAME])
    root, P = yield from undo()
    check('Undo overwrite restores original preset', presets() == {NAME: style})

    commit(root, P, items=[oid, curve_id, jid])
    apply()
    yield from redraw()
    verify(saved(), 'Applied')
    after = mesh()
    counts = after[0]
    rows = live.row_tables(root, P).T
    check('Live primary and second surface match source face counts',
          all(counts[i] == 7 * (len(rows[P.items[i].a].rows) - 1) > 0 for i in (oid, jid, sid))
          and counts[oid] > baseline[0][oid] and counts[jid] > baseline[0][jid], counts)
    check('Apply keeps mixed selection order',
          m('blender.select').load(bpy.context.scene.hairmesh).items == [oid, curve_id, jid])
    root, P = yield from undo()
    check('Undo restores all settings and Live mesh in one step',
          {s.id: s.p for s in P.surfaces()} == original and mesh() == baseline and presets() == {NAME: style})
    root, P = yield from redo()
    verify(P, 'Redo')
    check('Redo restores Live geometry', mesh() == after)
    root, P = yield from reopen()
    check('Scene preset and Live geometry survive reopening', presets() == {NAME: style} and mesh() == after)
    verify(P, 'Reopen')
    commit(root, P, items=[uid])
    save(name='옆머리')
    apply()
    yield from redraw()
    disk = saved()
    check('Reopened preset works on a new destination',
          all(disk.items[uid].p.get(k) == v for k, v in ordinary_style.items())
          and 'jfade' not in disk.items[uid].p and relations(disk) == links
          and mesh()[0][uid] == 7 * (len(live.row_tables(root, P).T[P.items[uid].a].rows) - 1))
    commit(root, P, items=[jid])
    apply(name='옆머리')
    yield from redraw()
    p = saved().items[jid].p
    check('Ordinary preset retains junction fade and disables second surface',
          p.get('jfade') == style['jfade'] and not p.get('b2on') and not p.get('clean')
          and mesh()[0][jid] == len(live.row_tables(root, P).T[P.items[jid].a].rows) - 1, p)


run(test)
