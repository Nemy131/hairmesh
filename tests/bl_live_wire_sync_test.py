# SPDX-License-Identifier: GPL-3.0-or-later
"""fork.38: the 3D View overlay's Wireframe followed by Anchors, Curves and the previews' wire, in Blender 5.3.0, and
the Brush's Alt+2 / Alt+4. Run with tests/run_live.ps1 -Test tests/bl_live_wire_sync_test.py in an isolated UI process."""
import os
import sys

import bpy

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hm_live import run, check, m, state, commit, redraw, wait, ov, view3d, undo, reopen

ROOT_KEY = 'hairmesh_live_wire'


def wall(P, name, x=0.0):
    edit, groups, V3 = m('core.edit'), m('core.groups'), m('core.vec3').V3
    g = groups.createGroup(P, None, name)
    groups.setGroupConv(P, g, 'step', 0.12)
    curves = []
    for dx in (x, x + 0.6):
        c = edit.makeCurve(P, g.id)
        c.anchors = [edit.newAnchor(P, V3(dx, y, 0)) for y in (0.0, 0.6, 1.2)]
        curves.append(c)
    m('core.walls').makeSurface(P, *curves)
    return g.id


def space():
    return view3d()[0].spaces.active


def previews():
    root, P = state()
    obs = m('blender.live').live_objects(root)
    if not obs:
        with ov():
            m('blender.live').rebuild(bpy.context, root, P)
        obs = m('blender.live').live_objects(root)
    return obs


def toggle():
    """the overlay's Wireframe flipped as the ` key of Max PolyTools does: wm.context_toggle on space_data. A failing
    operator is a FAIL (the property is then set directly so the rest still runs). On Screen data it returns
    {'CANCELLED'} after the change (bl_operators/wm.py operator_value_undo_return: no undo step), so the value decides"""
    before = space().overlay.show_wireframes
    error = ''
    try:
        with ov(space_data=space()):
            r = bpy.ops.wm.context_toggle(data_path='space_data.overlay.show_wireframes')
        if r not in ({'FINISHED'}, {'CANCELLED'}):
            error = str(r)
    except Exception as e:
        error = str(e)
    if error or space().overlay.show_wireframes == before:
        check('wm.context_toggle flips the overlay', False, error or 'unchanged')
        space().overlay.show_wireframes = not before
    yield from redraw(6)
    yield from wait(5)


def view():
    return state()[1].settings.view


def shown(key):
    return view().get(key) is not False


def live_wire():
    return state()[0].get(ROOT_KEY, True) is not False


def wires():
    return {k: ob.show_wire for k, ob in previews().items()}


def info():
    return (space().overlay.show_wireframes, shown('showAnchors'), shown('showCurves'), live_wire(), wires())


def follows(on):
    """HairMesh shows what the overlay says"""
    w = wires()
    return (space().overlay.show_wireframes == on and shown('showAnchors') == on and shown('showCurves') == on
            and live_wire() == on and w and all(v == on for v in w.values()))


def test():
    root, P = state()
    gid = wall(P, 'Fringe')
    commit(root, P, items=[gid])
    yield from redraw(10)
    check('Factory overlay wireframe is off, HairMesh stays shown until it changes', not space().overlay.show_wireframes
          and shown('showAnchors') and all(wires().values()), info())
    yield from toggle()                                             # (off -> on: everything already shown, nothing changes)
    check('Start: overlay wireframe on, anchors and curves shown, live wire on', follows(True), info())

    yield from toggle()
    check('Off hides anchors and curves, the root keeps the wire off, the live wire off', follows(False), info())
    check('The state is not in the project text', 'liveWire' not in view(), dict(view()))

    root, P = state()
    gid2 = wall(P, 'Second', x=3.0)
    commit(root, P, items=[gid2])
    yield from redraw(10)
    obs = previews()
    check('A live mesh made while off has no wire', gid2 in obs and not obs[gid2].show_wire, wires())

    yield from toggle()
    check('On shows everything again', follows(True) and len(wires()) == 2, info())

    m('blender.prefs').get().sync_viewport_wireframe = False
    yield from toggle()
    check('Preference off: overlay off changes nothing', not space().overlay.show_wireframes and shown('showAnchors')
          and shown('showCurves') and live_wire() and all(wires().values()), info())
    m('blender.prefs').get().sync_viewport_wireframe = True
    yield from redraw(6)
    check('Preference back on alone changes nothing', shown('showAnchors') and all(wires().values()), info())
    yield from toggle()
    check('Overlay on with the preference on: everything shown', follows(True), info())

    yield from shader_cases()
    yield from undo_case()
    yield from reopen_case()
    yield from keymap_case()
    yield from pending_case(gid)


def shader_cases():
    import bl_live_shader_test as S
    h = bpy.context.scene.hairmesh
    h.live_shader_source = S.source()
    h.live_shader_wire = True
    # A: the overlay off first, then Live Shader on
    yield from toggle()
    S.shader('on')
    yield from redraw(6)
    check('Shader ON while off: no wire though Wireframe is ticked', h.live_shader and not any(wires().values()), info())
    h.live_shader_wire = False
    h.live_shader_wire = True
    check('Wireframe ticked again while off: still no wire', not any(wires().values()), info())
    yield from toggle()
    check('Overlay on with the shader: the Wireframe tick shows', follows(True), info())
    h.live_shader_wire = False
    check('Wireframe unticked with the overlay on: no wire', not any(wires().values()), info())
    yield from toggle()
    yield from toggle()
    check('Overlay off and on with Wireframe unticked: the shader keeps no wire', live_wire() and not any(wires().values()), info())
    h.live_shader_wire = True
    S.shader('off')
    yield from redraw(6)
    check('Shader OFF after A: the wire is back', not h.live_shader and follows(True), info())
    # B: Live Shader on first, then the overlay off, the shader off while off, the overlay on
    S.shader('on')
    yield from redraw(6)
    check('B: shader ON with the overlay on: wire', all(wires().values()), info())
    yield from toggle()
    check('B: overlay off: no wire', follows(False), info())
    S.shader('off')
    yield from redraw(6)
    check('B: shader OFF while off: the restored wire stays off', not h.live_shader and follows(False), info())
    yield from toggle()
    check('B: overlay on: the wire is back', follows(True), info())


def undo_case():
    yield from toggle()
    check('Undo case: off', follows(False), info())
    root, P = state()
    gid = wall(P, 'Third', x=6.0)
    commit(root, P, items=[gid])
    yield from redraw(10)
    root, P = yield from undo()
    check('After an undo the overlay and HairMesh still agree (off)', gid not in P.items and follows(False), info())
    root, P = state()
    gid = wall(P, 'Fourth', x=9.0)
    commit(root, P, items=[gid])
    yield from redraw(10)
    obs = previews()
    check('A live mesh made after the undo has no wire', gid in obs and not obs[gid].show_wire, wires())


def reopen_case():
    root, P = yield from reopen()
    check('After reopening the off state is kept', follows(False), info())
    root, P = state()
    gid = wall(P, 'Fifth', x=12.0)
    commit(root, P, items=[gid])
    yield from redraw(10)
    obs = previews()
    check('A live mesh made after reopening has no wire', gid in obs and not obs[gid].show_wire, wires())
    yield from toggle()
    check('The overlay is followed after reopening (on)', follows(True), info())
    yield from toggle()
    check('The overlay is followed after reopening (off)', follows(False), info())
    yield from toggle()
    check('And on again', follows(True), info())


def keymap_case():
    keymaps = m('blender.keymaps')
    km = bpy.context.window_manager.keyconfigs.user.keymaps.get(keymaps.TOOL_KM)
    items = [k for k in (km.keymap_items if km else ()) if k.active]
    mirror = [k for k in items if k.idname == 'wm.context_toggle' and k.type == 'TWO' and k.alt and not k.ctrl and not k.shift
              and k.properties.data_path == 'window_manager.hairmesh_brush.brush_mirror']
    limit = [k for k in items if k.idname == 'wm.context_toggle_enum' and k.type == 'FOUR' and k.alt and not k.ctrl and not k.shift
             and k.properties.data_path == 'window_manager.hairmesh_brush.brush_anchor_limit'
             and (k.properties.value_1, k.properties.value_2) == ('SELECTION', 'ALL')]
    check('Alt+2 is the Brush Mirror toggle', len(mirror) == 1, [(k.idname, k.type, k.alt) for k in items if k.type in ('TWO', 'FOUR')])
    check('Alt+4 is the Brush Affect toggle', len(limit) == 1)
    b = bpy.context.window_manager.hairmesh_brush
    m0 = b.brush_mirror
    with ov():
        r = bpy.ops.wm.context_toggle(data_path='window_manager.hairmesh_brush.brush_mirror')
    check('Alt+2 operator flips Mirror', b.brush_mirror != m0, r)      # ({'CANCELLED'} on WindowManager data: no undo step)
    b.brush_mirror = m0
    got = {}
    for start in ('SELECTION', 'ALL', 'GROUP', 'ANCHORS'):
        b.brush_anchor_limit = start
        with ov():
            bpy.ops.wm.context_toggle_enum(data_path='window_manager.hairmesh_brush.brush_anchor_limit', value_1='SELECTION', value_2='ALL')
        got[start] = b.brush_anchor_limit
    check('Alt+4 operator: Selection -> All -> Selection, Selected Groups / Anchors -> All',
          got == {'SELECTION': 'ALL', 'ALL': 'SELECTION', 'GROUP': 'ALL', 'ANCHORS': 'ALL'}, got)
    b.brush_anchor_limit = 'SELECTION'
    yield from redraw(3)


def pending():
    root, P = state()
    return {k: ob for k, ob in m('blender.meshes').mesh_objects(root, clean=False).items()
            if k in P.items and P.items[k].pending}


def pending_case(gid):
    """a Convert's pending preview follows the overlay; the confirmed mesh is the user's and stays as it is"""
    yield from toggle()                                             # off before the Convert: the preview is made without wire
    with ov():
        r = bpy.ops.hairmesh.tick_group(group=gid, only=True)
    yield from redraw()
    with ov():
        r2 = bpy.ops.hairmesh.convert('INVOKE_DEFAULT')
    for _ in range(200):
        yield from wait(2)
        if state()[1].conv:
            break
    yield from redraw()
    obs = pending()
    if not check('Convert made a pending preview', r == {'FINISHED'} and r2 in ({'RUNNING_MODAL'}, {'FINISHED'}) and obs, (r, r2, list(obs))):
        return
    check('A pending preview made while off has no wire', not any(o.show_wire for o in obs.values()))
    yield from toggle()
    check('On turns the pending wire on', all(o.show_wire for o in pending().values()))
    yield from toggle()
    check('Off turns the pending wire off', not any(o.show_wire for o in pending().values()))
    names = [o.name for o in pending().values()]
    with ov():
        r = bpy.ops.hairmesh.confirm_conversion()
    yield from redraw()
    yield from toggle()
    done = [bpy.data.objects.get(n) for n in names]
    check('Confirmed meshes are not touched by the overlay', r == {'FINISHED'} and done and all(o is not None and not o.show_wire for o in done)
          and shown('showAnchors'), (r, [(o.name, o.show_wire) for o in done if o]))


if __name__ == '__main__':
    run(test)
