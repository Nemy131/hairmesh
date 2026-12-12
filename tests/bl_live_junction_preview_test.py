# SPDX-License-Identifier: GPL-3.0-or-later
"""Junction Preview with a live wall. Blender 5.3.0, tests/run_live.ps1."""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy

from hm_live import check, commit, ev, m, ov, press, redo, redraw, reopen, run, saved, state, undo


def test():
    root, P = state()
    edit = m('core.edit')
    live = m('blender.live')
    groups = m('core.groups')
    V3 = m('core.vec3').V3
    group = groups.createGroup(P, None, 'Junction')
    groups.setGroupConv(P, group, 'step', 0.06)
    gid = group.id

    def curve(*points):
        c = edit.makeCurve(P, gid)
        c.anchors = [edit.newAnchor(P, V3(*p)) if isinstance(p, tuple) else p for p in points]
        return c

    edge = curve((0.15, 0.0, 0.02), (0.33, 0.55, 0.12), (0.26, 1.15, 0.05))
    joint = edge.anchors[0]
    aid = joint.id
    curve((-0.48, -0.32, 0.2), joint, (0.55, -0.41, -0.23))
    opposite = curve((0.9, 0.0, 0.02), (0.95, 1.15, 0.05))
    wid = edit.addItem(P, 'surface', gid, {'a': edge.id, 'b': opposite.id, 'dirty': True,
                                            'p': {'segs': 4, 'bulge': 0}}).id
    commit(root, P, anchors=[aid])
    yield from redraw()

    def geometry():
        root, P = state()
        ob = live.live_objects(root).get(gid)
        mesh = tuple(tuple(v.co) for v in ob.data.vertices) if ob else ()
        grid = live.grids(root, P)[0].get(wid)
        return mesh, tuple(tuple(p.toArray()) for p in grid.pos) if grid else ()

    def text():
        return bpy.data.texts[state()[0]['hairmesh_text']].as_string()

    baseline = geometry()
    original = text()
    check('Automatic junction has a live wall and grid', all(baseline) and joint.pass_ is None)
    with ov():
        items = m('blender.ops_weld').junction_items(bpy.context)
        operators = {it[1] for it in items if it[0] == 'op'}
        check('Rotate Junction offers preview and direct choices',
              {'hairmesh.junction_preview', 'hairmesh.rotate_junction'} <= operators, operators)

    def preview():
        with ov():
            result = bpy.ops.hairmesh.junction_preview('INVOKE_DEFAULT', anchor=aid)
        check('Preview starts', result == {'RUNNING_MODAL'}, result)
        yield from redraw()
        # An explicit pair along the host can reproduce the automatic tangent.
        # Cycle until reaching a candidate that actually moves the wall.
        for _ in range(3):
            previous = state()[1].anchors[aid].pass_
            ev('WHEELUPMOUSE', 'PRESS')
            yield from redraw()
            pair = state()[1].anchors[aid].pass_
            check('Wheel changes junction choice', pair != previous, pair)
            check('Preview leaves project text unchanged', text() == original and saved().anchors[aid].pass_ is None)
            current = geometry()
            if pair and all(current) and all(a != b for a, b in zip(current, baseline)):
                check('Candidate updates live mesh and wall grid', True, pair)
                return list(pair), current
        raise AssertionError('No wheel candidate updated both mesh and grid')

    yield from preview()
    press('ESC')
    yield from redraw()
    check('Esc restores automatic junction and both geometries',
          state()[1].anchors[aid].pass_ is None and geometry() == baseline and text() == original)
    pair, chosen = yield from preview()
    press('LEFTMOUSE')
    yield from redraw()
    check('Click commits only the chosen pair', saved().anchors[aid].pass_ == pair and geometry() == chosen)
    root, P = yield from undo()
    check('One undo restores automatic junction', P.anchors[aid].pass_ is None
          and saved().anchors[aid].pass_ is None and geometry() == baseline)
    root, P = yield from redo()
    check('Redo restores chosen pair and wall', P.anchors[aid].pass_ == pair and geometry() == chosen)
    root, P = yield from reopen()
    check('Chosen junction survives reopening', P.anchors[aid].pass_ == pair
          and saved().anchors[aid].pass_ == pair and geometry() == chosen)

    def automatic():
        with ov():
            result = bpy.ops.hairmesh.junction_preview('INVOKE_DEFAULT')
        check('Last selected junction starts preview', result == {'RUNNING_MODAL'}, result)
        yield from redraw()
        ev('WHEELDOWNMOUSE', 'PRESS')
        yield from redraw()
        check('Reverse wheel previews Automatic without saving it', state()[1].anchors[aid].pass_ is None
              and saved().anchors[aid].pass_ == pair and geometry() == baseline)

    yield from automatic()
    press('RIGHTMOUSE')
    yield from redraw()
    check('Right click restores manual junction and removes overlay', state()[1].anchors[aid].pass_ == pair
          and saved().anchors[aid].pass_ == pair and geometry() == chosen
          and not m('blender.state').has(m('blender.junction_preview').DRAW))

    yield from automatic()
    root, P = state()
    # An unrelated save during preview must keep the edit, without persisting the transient pair.
    P.items[wid].name = 'External wall edit'
    P.rev += 1
    m('blender.session').save_project(root, P)
    press('ESC')
    yield from redraw()
    root, P = state()
    disk = saved()
    check('Cancel preserves external wall edit while restoring manual pair',
          P.items[wid].name == disk.items[wid].name == 'External wall edit'
          and P.anchors[aid].pass_ == disk.anchors[aid].pass_ == pair and geometry() == chosen
          and not m('blender.state').has(m('blender.junction_preview').DRAW))


run(test)
