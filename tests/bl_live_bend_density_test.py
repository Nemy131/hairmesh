# SPDX-License-Identifier: GPL-3.0-or-later
"""fork.37: Bend Angle live Blender 5.3.0 UI test (sheet, preview/Convert parity, caching/drag policy, undo/reopen).

Run via tests/run_live.ps1 with HM_UI_SCALE=1 or 1.5.
Set HM_SHOTS=<folder> to capture bend_sheet_<scale>.png, bend_off_<scale>.png, bend_on_<scale>.png.
"""
import copy
import json
import os
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch

import bpy
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hm_live import (check, commit, ev, m, ov, press, redraw, redo, reopen, run, saved, state, undo,
                     view3d, wait, wait_settings)

PX = 0.0417 / 165
SCREEN_PTS = [(-1500, 420), (-900, 200), (0, 158), (780, 327), (1327, 1020), (1180, 1100)]


def ui():
    return bpy.context.preferences.system.ui_scale


def set_scale():
    target = float(os.environ.get('HM_UI_SCALE', '1').rstrip('%'))
    if target >= 100:
        target /= 100
    for _ in range(5):
        if abs(ui() - target) < 0.001:
            break
        bpy.context.preferences.view.ui_scale *= target / ui()
        yield from redraw(10)
    check('System UI scale', abs(ui() - target) < 0.001, ui())


def shot(name):
    folder = os.environ.get('HM_SHOTS')
    if not folder:
        return
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f'bend_{name}_{round(100 * ui())}.png')
    yield from redraw()
    with ov():
        result = bpy.ops.screen.screenshot(filepath=path, check_existing=False)
    check(name + ' screenshot', result == {'FINISHED'} and os.path.isfile(path) and os.path.getsize(path), path)


def rv():
    return view3d()[0].spaces.active.region_3d


def world(p):
    return state()[0].matrix_world @ Vector(m('blender.coords').to_blender(p))


def project(p):
    fn = m('blender.pick').region_projector(view3d()[1], rv(), state()[0].matrix_world)
    return Vector(fn(p)[:2])


def move(p, **mods):
    ev('MOUSEMOVE', 'NOTHING', *p, **mods)
    yield from wait(3)


def screen_points(pts=SCREEN_PTS):
    V3 = m('core.vec3').V3
    return [V3(0.3 + x * PX, 1.2 - y * PX, 0.2) for x, y in pts]


def face(f):
    with ov():
        bpy.ops.view3d.view_axis(type='FRONT')
    rv().view_perspective = 'ORTHO'
    P = state()[1]
    pts = [a.pos for a in P.items[f.cid].anchors]
    V3 = m('core.vec3').V3
    center = V3(
        0.5 * (min(p.x for p in pts) + max(p.x for p in pts)),
        0.5 * (min(p.y for p in pts) + max(p.y for p in pts)),
        0.5 * (min(p.z for p in pts) + max(p.z for p in pts)),
    )
    rv().view_location = world(center)
    rv().view_distance = 1.6 * m('blender.coords').root_scale(state()[0])
    yield from redraw()
    pts2 = [project(p) for p in pts]
    w = max(p.x for p in pts2) - min(p.x for p in pts2)
    h = max(p.y for p in pts2) - min(p.y for p in pts2)
    region = view3d()[1]
    factor = max(w / (0.72 * region.width), h / (0.62 * region.height))
    if factor > 0:
        rv().view_distance *= factor
    yield from redraw()


def live_object(f):
    return m('blender.live').live_objects(state()[0])[f.gid]


def live_tube_counts(f):
    """Return (verts, faces, profile_n) belonging to modifier f.tid on its group's live mesh."""
    live = m('blender.live')
    me = live_object(f).data
    spots = json.loads(me[live.TUBES_KEY])
    _, _base, count, n = next(s for s in spots if s[0] == f.tid)
    attr = me.attributes.get(live.FACE_ATTR)
    if attr is not None and len(attr.data) == len(me.polygons):
        n_faces = sum(1 for item in attr.data if item.value == f.tid)
    else:
        n_faces = len(me.polygons)
    return count, n_faces, n


def fixture():
    root, P = state()
    edit, TB = m('core.edit'), m('core.tube')
    for item in P.items.values():
        if item.type == 'group' and item.parent is None:
            item.visible = False
    group = m('core.groups').createGroup(P, None, 'Bend Angle')
    c = edit.makeCurve(P, group.id)
    c.anchors = [edit.newAnchor(P, q) for q in screen_points()]
    P.gen += 1
    m('core.curves').rebuild_dirty(P)
    t = TB.newTube(P, c, TB.builtinProfile('Circle'))
    r = 45 * PX
    # Leave 'bend' absent so the default-15° path is exercised first.
    t.p.update(r0=r, r1=r, r2=r, rRef=r, tipLen=0.35)
    f = SimpleNamespace(gid=group.id, cid=c.id, tid=t.id)
    with ov():
        ctx = bpy.context
        tool = m('blender.tool')
        if not tool.is_active(ctx):
            bpy.ops.wm.tool_set_by_id(name=tool.TOOL_ID)
        ctx.scene.hairmesh.subtool = 'SELECT'
        ctx.scene.hairmesh.gizmo_mode = 'NONE'
        ctx.scene.hairmesh.live_preview = True
        ctx.space_data.show_region_ui = False
    commit(root, P, items=[t.id])
    yield from face(f)
    check('Fixture modifier starts without bend key', 'bend' not in saved().items[f.tid].p)
    return f


def _field_label(row):
    for it in row:
        if it[0] == 'cols' and it[1]:
            items = it[1][0][1]
            if items and items[0][0] == 'label':
                return items[0][1].rstrip(':')
    return None


def sheet_and_toggle(f):
    ops_profile = m('blender.ops_profile')
    tool = m('blender.tool')
    _root, P = state()
    t = P.items[f.tid]
    with ov():
        trows = ops_profile.tube_rows(bpy.context, P, t, tool.ROOM)
    labels = [_field_label(r) for r in trows]
    step_idx = labels.index('Loop Step') if 'Loop Step' in labels else -1
    check('Bend Angle row immediately follows Loop Step in tube_rows',
          step_idx >= 0 and step_idx + 1 < len(labels) and labels[step_idx + 1] == 'Bend Angle',
          labels)
    bend_items = tool.flat_items([trows[step_idx + 1]]) if step_idx >= 0 and step_idx + 1 < len(trows) else []
    check('Bend Angle row holds tube_bend property',
          any(it[0] == 'prop' and it[1] == 'tube_bend' for it in bend_items), bend_items)

    wm_tube = bpy.context.window_manager.hairmesh_tube
    check('Missing bend key displays 15.0 in tube_bend', abs(wm_tube.tube_bend - 15.0) < 1e-6, wm_tube.tube_bend)

    # Open the D popup sheet on Selection with Start/Middle/End collapsed so Bend Angle is clearly visible.
    with ov():
        tool.prefs.get(bpy.context).menu_tab = 'SELECTION'
        for key in ('tube_part_0', 'tube_part_1', 'tube_part_2'):
            tool.set_block_open(bpy.context, key, False)
    region = view3d()[1]
    p = region.width * 0.4, region.height * 0.8
    yield from move(p)
    seen = set()
    orig_draw = tool.draw_item

    def observe(layout, hm, item, width=None):
        orig_draw(layout, hm, item, width)
        if item[0] == 'prop':
            seen.add(item[1])

    with patch.object(tool, 'draw_item', observe):
        press('D', *p)
        yield from redraw(10)
        yield from shot('sheet')
    check('D popup sheet drew tube_bend', 'tube_bend' in seen, sorted(seen))
    press('ESC', *p)
    yield from redraw()

    # Set Bend Angle to 0 -> stored explicitly as 0 and reduces live preview density.
    with ov():
        bpy.ops.ed.undo_push(message='Before Bend Angle 0')
        wm_tube.tube_bend = 0.0
    yield from wait_settings()
    p_saved = saved().items[f.tid].p
    p_mem = state()[1].items[f.tid].p
    check('Setting tube_bend=0 saves explicit bend==0',
          'bend' in p_saved and p_saved['bend'] == 0 and p_mem.get('bend') == 0,
          (p_saved.get('bend'), p_mem.get('bend')))
    verts_off, faces_off, n_off = live_tube_counts(f)
    yield from shot('off')

    # Set Bend Angle back to 15 -> higher vertex and face counts than bend 0.
    with ov():
        bpy.ops.ed.undo_push(message='Before Bend Angle 15')
        wm_tube.tube_bend = 15.0
    yield from wait_settings()
    check('Setting tube_bend=15 saves bend==15',
          abs(saved().items[f.tid].p.get('bend', -1) - 15.0) < 1e-6,
          saved().items[f.tid].p.get('bend'))
    verts_on, faces_on, n_on = live_tube_counts(f)
    check('Bend 15 live mesh has more vertices and faces than bend 0',
          n_on == n_off == 8 and verts_on > verts_off and faces_on > faces_off,
          ((verts_off, faces_off), (verts_on, faces_on)))
    yield from shot('on')


def modifier_history_and_reopen(f):
    yield from undo()
    check('Undo restores modifier bend==0',
          saved().items[f.tid].p.get('bend') == 0 and state()[1].items[f.tid].p.get('bend') == 0,
          saved().items[f.tid].p.get('bend'))
    yield from redo()
    check('Redo restores modifier bend==15',
          abs(saved().items[f.tid].p.get('bend', -1) - 15.0) < 1e-6
          and abs(state()[1].items[f.tid].p.get('bend', -1) - 15.0) < 1e-6,
          saved().items[f.tid].p.get('bend'))
    _root, P = yield from reopen()
    check('Reopen preserves modifier bend==15',
          abs(P.items[f.tid].p.get('bend', -1) - 15.0) < 1e-6
          and abs(saved().items[f.tid].p.get('bend', -1) - 15.0) < 1e-6,
          P.items[f.tid].p.get('bend'))
    yield from face(f)


def performance(f):
    live = m('blender.live')
    session = m('blender.session')
    TB = m('core.tube')
    edit = m('core.edit')

    root, P = state()
    # Warm the preview once after reopen, then verify a repeated rebuild does 0 work.
    with ov():
        live.rebuild(bpy.context, root)
    pb0 = live.TUBE_STATS['plan_builds']
    pc0 = TB.PLAN_STATS['computed']
    t0 = time.perf_counter()
    with ov():
        live.rebuild(bpy.context, root)
    dt_hit = time.perf_counter() - t0
    print(f'[LIVE] TIME cache_hit_rebuild {dt_hit * 1000:.2f} ms', flush=True)
    check('Same-input live.rebuild does 0 plan builds and 0 plan computations',
          live.TUBE_STATS['plan_builds'] == pb0 and TB.PLAN_STATS['computed'] == pc0,
          (live.TUBE_STATS['plan_builds'] - pb0, TB.PLAN_STATS['computed'] - pc0))

    # Measure a cold rebuild of the screen strand.
    TB._PLAN_CACHE.clear()
    session.state(root, P).setdefault('tube_prev', {}).clear()
    t0 = time.perf_counter()
    with ov():
        live.rebuild(bpy.context, root)
    dt_cold = time.perf_counter() - t0
    print(f'[LIVE] TIME cold_screen_rebuild {dt_cold * 1000:.2f} ms', flush=True)

    # Heavy Curls strand (> live.EXPENSIVE = 0.3 s): pause timer must skip confirmed build; release builds once.
    g_heavy = m('core.groups').createGroup(P, None, 'Heavy Curls')
    c_heavy = edit.makeCurve(P, g_heavy.id)
    c_heavy.anchors = [edit.newAnchor(P, q) for q in screen_points([(0, 0), (0, 2000), (0, 4000)])]
    P.gen += 1
    m('core.curves').rebuild_dirty(P)
    t_heavy = TB.newTube(P, c_heavy, TB.builtinProfile('Circle'))
    r = 45 * PX
    t_heavy.p.update(r0=r, r1=r, r2=r, rRef=r, step=0.002, bend=15.0)
    curl = TB.newExtra(P, t_heavy, 'curl')
    curl.p.update(d0=5, d1=5, d2=5, d3=5)
    g_heavy_id, c_heavy_id, t_heavy_id = g_heavy.id, c_heavy.id, t_heavy.id

    t0 = time.perf_counter()
    commit(root, P, items=[f.tid], push=False)
    dt_heavy = time.perf_counter() - t0
    if live.tube_costs(P).get(t_heavy_id, 0.0) <= live.EXPENSIVE:   # fork.37:
        # On a very fast CPU, tighten step and increase curl turns so the measured cost genuinely exceeds 0.3 s.
        root, P = state()
        t_h = P.items[t_heavy_id]
        t_h.p = {**t_h.p, 'step': 0.001}
        c_x = next(x for x in TB.extrasOf(P, t_h) if x.kind == 'curl')
        c_x.p.update(d0=8, d1=8, d2=8, d3=8)
        t_h.dirty = True
        live.tube_costs(P).pop(t_heavy_id, None)                    # fork.37:
        t0 = time.perf_counter()
        commit(root, P, items=[f.tid], push=False)
        dt_heavy = time.perf_counter() - t0
    cost_heavy = live.tube_costs(P).get(t_heavy_id, 0.0)            # fork.37:
    print(f'[LIVE] TIME heavy_first_build {dt_heavy * 1000:.1f} ms (tube_cost={cost_heavy * 1000:.1f} ms)', flush=True)
    check('Heavy strand measured cost exceeds EXPENSIVE (0.3 s)', cost_heavy > live.EXPENSIVE, cost_heavy)

    root, P = state()
    pb_drag = live.TUBE_STATS['plan_builds']
    pc_drag = TB.PLAN_STATS['computed']
    c_h = P.items[c_heavy_id]
    t_h = P.items[t_heavy_id]
    c_h.anchors[1].pos.x += 0.03
    c_h.dirty = True
    t_h.dirty = True
    P.rev += 1
    est_n, est_sec = live.estimate(root, P)
    check('live.estimate exceeds EXPENSIVE during heavy drag', est_sec > live.EXPENSIVE, (est_n, est_sec))

    t0 = time.perf_counter()
    live.schedule(root.name)
    deadline = time.monotonic() + live.DEBOUNCE + 1.0
    while root.name in live._pending and time.monotonic() < deadline:
        yield from wait(1)
    yield from redraw(4)
    dt_pause = time.perf_counter() - t0
    print(f'[LIVE] TIME heavy_drag_pause {dt_pause * 1000:.1f} ms', flush=True)
    check('Heavy drag pause timer fired without confirmed build',
          root.name not in live._pending
          and live.TUBE_STATS['plan_builds'] == pb_drag
          and TB.PLAN_STATS['computed'] == pc_drag,
          (root.name in live._pending,
           live.TUBE_STATS['plan_builds'] - pb_drag,
           TB.PLAN_STATS['computed'] - pc_drag))

    t0 = time.perf_counter()
    with ov():
        live.update(bpy.context, root)
    dt_release = time.perf_counter() - t0
    print(f'[LIVE] TIME heavy_drag_release {dt_release * 1000:.1f} ms', flush=True)
    check('Heavy drag release builds once',
          live.TUBE_STATS['plan_builds'] == pb_drag + 1
          and TB.PLAN_STATS['computed'] == pc_drag + 1,
          (live.TUBE_STATS['plan_builds'] - pb_drag,
           TB.PLAN_STATS['computed'] - pc_drag))

    # Remove the temporary heavy group so Convert checks only the screen strand.
    root, P = state()
    edit.deleteItem(P, g_heavy_id)
    live.tube_costs(P).pop(t_heavy_id, None)                        # fork.37:
    commit(root, P, items=[f.tid], push=True)
    yield from redraw()


def cost_scope_and_fallback(f):
    live = m('blender.live')
    session = m('blender.session')
    TB = m('core.tube')

    root, P = state()
    t = P.items[f.tid]
    st = session.state(root, P)

    # a) Item 7: preview cost timings are isolated per root so another project with the same tube id
    # does not pollute this root's estimate.
    st.setdefault('tube_prev', {}).pop(f.tid, None)
    live.tube_previews(root, P)
    was_dirty = t.dirty
    t.dirty = True
    est_before = live.estimate(root, P)[1]
    t.dirty = was_dirty

    P2 = copy.deepcopy(P)
    t2 = P2.items[f.tid]
    r0_base = t2.p['r0']
    rootB = SimpleNamespace(name='HM other root')
    try:
        for k in range(5):
            session.state(rootB, P2).setdefault('tube_prev', {}).clear()
            t2.p = {**t2.p, 'r0': r0_base * (1.0 + 0.01 * (k + 1))}
            live.tube_previews(rootB, P2)
        t.dirty = True
        est_after = live.estimate(root, P)[1]
    finally:
        t.dirty = was_dirty
        session._state.pop(rootB.name, None)
        P2._memo.pop('tube_cost', None)                             # fork.37:
    check('Other root tube preview does not pollute this root estimate',
          est_before > 0 and abs(est_after - est_before) < 1e-12,
          (est_before, est_after, est_after - est_before))

    # fork.37: same root name on a different Project instance must not reuse P's tube_cost.
    P3 = copy.deepcopy(P)
    P3._memo.clear()
    rootX = SimpleNamespace(name=root.name)
    est_n3, est_sec3 = live.estimate(rootX, P3)
    want_sec3 = len(P3.curves()) * live._cost['per_curve']
    check('Same root name with another Project does not inherit tube_cost',
          live.tube_costs(P).get(f.tid, 0.0) > 0
          and 'tube_cost' not in P3._memo
          and est_n3 == len(P3.curves())
          and abs(est_sec3 - want_sec3) < 1e-12,
          (est_n3, est_sec3, want_sec3, 'tube_cost' in P3._memo))

    # b) Item 12: when tubePlan returns None for a bend > 0 modifier, the fallback mesh uses TUBE_NR rings.
    n_prof = len(t.profile)
    st.setdefault('tube_prev', {}).pop(f.tid, None)
    try:
        with patch.object(TB, 'tubePlan', return_value=None):
            out_fb = live.tube_previews(root, P)
        fb = out_fb[f.tid][1]
        check('Bend > 0 fallback mesh uses TUBE_NR rings when tubePlan is None',
              fb is not None and fb.get('rows') == TB.TUBE_NR and len(fb.get('pos', ())) == TB.TUBE_NR * n_prof,
              (fb.get('rows') if fb else None, len(fb.get('pos', ())) if fb else None, TB.TUBE_NR, n_prof))
    finally:
        st.setdefault('tube_prev', {}).pop(f.tid, None)
        live.tube_previews(root, P)

    # c) Item 14: bend 0 modifier does not record preview cost and preserves dirty=True on cache hit (fork.36 parity).
    orig_p = dict(t.p)
    try:
        live.tube_costs(P).pop(f.tid, None)                         # fork.37:
        t.p = {**orig_p, 'bend': 0}
        st.setdefault('tube_prev', {}).pop(f.tid, None)
        live.tube_previews(root, P)
        no_cost = f.tid not in live.tube_costs(P)                   # fork.37:
        check('Bend 0 preview does not record tube cost', no_cost, live.tube_costs(P))

        t.dirty = True
        live.tube_previews(root, P)
        check('Bend 0 cache hit preserves t.dirty (fork.36 behavior)', t.dirty is True, t.dirty)
    finally:
        t.p = orig_p
        t.dirty = False
        st.setdefault('tube_prev', {}).pop(f.tid, None)
        live.tube_previews(root, P)
    yield from redraw()


def convert_parity_and_history(f):
    live = m('blender.live')
    root, P = state()
    with ov():
        live.rebuild(bpy.context, root)
    verts_live, faces_live, n_live = live_tube_counts(f)
    old_ids = set(P.items)

    with ov():
        bpy.ops.ed.undo_push(message='Before convert Bend Angle')
        result = bpy.ops.hairmesh.convert_tube('EXEC_DEFAULT', True)
    yield from redraw()

    root, P = state()
    Ps = saved()
    edges = [c for c in P.curves() if c.id not in old_ids]
    edge_ids = [e.id for e in edges]
    check('Convert creates 8 Circle edges with bend==15',
          result == {'FINISHED'} and f.tid not in P.items and f.cid not in P.items
          and len(edges) == n_live == 8
          and all(abs(e.bend - 15.0) < 1e-6 for e in edges)
          and all(abs(Ps.items[eid].bend - 15.0) < 1e-6 for eid in edge_ids),
          (result, len(edges), [e.bend for e in edges]))

    ctx_rows = live.row_tables(root, P)
    row_counts = [len(ctx_rows.T[eid].rows) for eid in edge_ids]
    k_conv = row_counts[0]
    conv_faces = len(live_object(f).data.polygons)
    check('Preview vertices == Convert rows * profile corners and faces match',
          len(set(row_counts)) == 1 and verts_live == k_conv * n_live and conv_faces == faces_live,
          (verts_live, k_conv * n_live, faces_live, conv_faces, row_counts))
    check('Converted edges report BEND_STATE on',
          all(ctx_rows.BEND_STATE.get(eid) == 'on' for eid in edge_ids),
          {eid: ctx_rows.BEND_STATE.get(eid) for eid in edge_ids})

    # Undo / Redo / Reopen keep converted edge bend.
    yield from undo()
    check('Undo Convert restores modifier with bend==15',
          f.tid in state()[1].items and abs(state()[1].items[f.tid].p.get('bend', -1) - 15.0) < 1e-6
          and all(eid not in state()[1].items for eid in edge_ids))
    yield from redo()
    check('Redo Convert restores edges with bend==15',
          all(eid in state()[1].items and abs(state()[1].items[eid].bend - 15.0) < 1e-6 for eid in edge_ids)
          and all(eid in saved().items and abs(saved().items[eid].bend - 15.0) < 1e-6 for eid in edge_ids))
    root, P = yield from reopen()
    ctx_reopen = live.row_tables(root, P)
    check('Reopen preserves converted edge bend==15 and BEND_STATE on',
          all(eid in P.items and abs(P.items[eid].bend - 15.0) < 1e-6 for eid in edge_ids)
          and all(eid in saved().items and abs(saved().items[eid].bend - 15.0) < 1e-6 for eid in edge_ids)
          and all(ctx_reopen.BEND_STATE.get(eid) == 'on' for eid in edge_ids))


def test():
    yield from set_scale()
    f = yield from fixture()
    for case in (sheet_and_toggle, modifier_history_and_reopen, performance, cost_scope_and_fallback, convert_parity_and_history):
        print('[LIVE] group', case.__name__, flush=True)
        yield from case(f)


run(test)
