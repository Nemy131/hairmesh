# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.44: a symmetric crown moved, turned or scaled as a whole through the operators, converted,
# undone, saved and opened again (the geometry itself: test_crown_move.py). Needs bpy, no window. Blender 5.3.0 only, with
# a temporary BLENDER_USER_RESOURCES:
#   "<Blender 5.3>/blender.exe" -b --factory-startup --python-exit-code 1 --python tests/test_crown_move_live.py
# HM_ZN = a .blend with a symmetric crown in a group "Crown 2" (206 faces, area 63.78), only read; without it that part is
# skipped.
import sys
sys.dont_write_bytecode = True
import importlib
import os
import shutil
import tempfile
import traceback

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('HM_SRC') or os.path.join(os.path.dirname(HERE), 'hairmesh')
ZN = os.environ.get('HM_ZN')
REPO = 'crown_move_test'
MODULE = f'bl_ext.{REPO}.hairmesh'
RESULTS = []


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('PASS' if ok else 'FAIL', name, '|', detail, flush=True)
    return ok


def m(name):
    return importlib.import_module(f'{MODULE}.{name}')


def state():
    root = m('blender.session').find_root(bpy.context)
    return root, m('blender.session').get_project(root)


def op(name, **kw):
    r = getattr(bpy.ops.hairmesh, name)(**kw)
    assert r == {'FINISHED'}, (name, r)


def again():
    op('convert'); op('confirm_conversion')


def pick(ids, anchors=()):
    m('blender.select').store(bpy.context.scene.hairmesh, m('core.selection').Selection(list(ids), list(anchors)))


def no_head():
    """the reference crown in a project without a head"""
    bpy.ops.wm.read_homefile(use_empty=True)
    P = m('core.edit').new_project(); Sel = m('core.selection').Selection
    k, _msg = m('core.crowntool').createCrown(P, Sel([], []), sym=True)
    P.items[k.parent].conv = {**(P.items[k.parent].conv or {}), 'step': 1.0}
    P.S = m('core.hairmesh_io').fit_to_hair(P)
    m('core.crowntool').crownMakeSymmetric(P, Sel([], []), k, 1)    # (across the center its frame has)
    m('core.curves').rebuild_dirty(P); m('core.crowntool').frameSync(P)
    root, _s = m('blender.scene_build').build_project(bpy.context, P, import_head=False, curve_objects=False)
    bpy.context.view_layer.objects.active = root
    m('blender.live').update(bpy.context, root)


def with_head():
    """a crown made by the tool on a ball, off the world's middle"""
    bpy.ops.wm.read_homefile(use_empty=True)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24, radius=1.0, location=(0.3, 0.1, 1.5))
    op('new_project', use_head=True); op('crown_create'); root, P = state(); k = P.crowns()[0]
    P.items[k.parent].conv = {**(P.items[k.parent].conv or {}), 'step': 0.12}; m('blender.session').save_project(root, P)


SCENES = (('머리 없음', no_head), ('머리 있음', with_head))


def crown():
    _r, P = state(); k = P.crowns()[0]
    return P, k


def anchors(P, k):
    return list({a.id: a for c in P.curves() if c.parent == k.parent or c.id in (k.low, k.part) for a in c.anchors}.values())


def held(P, k):
    return sum(a.att is not None for a in anchors(P, k)), len(m('core.crown').crownCurves(P, k))


def plane_key(k):
    return (k.p.get('sym') or {}).get('plane')


def group_mesh():
    """(the crown group's confirmed mesh item, its object)"""
    root, P = state(); k = P.crowns()[0]
    it = next(x for x in P.of_type('mesh') if not x.pending and x.parent == k.parent)
    return it, m('blender.meshes').mesh_objects(root, clean=False)[it.id]


def pts(ps):
    return np.array([p.toArray() for p in ps])


def table(q):
    return np.linalg.norm(q[:, None] - q[None], axis=2)


def shot():
    """the crown as it is: its anchors and mesh together (their distances from one another tell whether it kept its shape)"""
    P, k = crown(); it, _ob = group_mesh()
    return table(np.vstack([pts(a.pos for a in sorted(anchors(P, k), key=lambda a: a.id)), pts(it.data.pos)])), [tuple(f) for f in it.data.faces], held(P, k)


def same(a, b, s=1.0):
    e = float(np.abs(a[0] * s - b[0]).max()) / max(float(a[0].max()), 1e-9) if a[0].shape == b[0].shape else float('inf')
    return a[1] == b[1] and a[2] == b[2] and e < 1e-6, f'면 {len(a[1])} -> {len(b[1])}, (붙은 끝, 커브) {a[2]} -> {b[2]}, 모양 차 {e:.1e}'


def decorate(ob):
    me = ob.data
    uv = me.uv_layers.new(name='UVMap')
    for i, d in enumerate(uv.data):
        d.uv = (i / len(uv.data), i % 7 / 7)
    vg = ob.vertex_groups.new(name='VG')
    for v in me.vertices:
        vg.add([v.index], (v.index % 10 + 1) / 11, 'REPLACE')
    ob.shape_key_add(name='Basis'); key = ob.shape_key_add(name='Key')
    size = max(ob.dimensions) or 1.0
    for i, d in enumerate(key.data):
        d.co.z += 0.02 * size * (i % 3)


def work(ob):
    me = ob.data; keys = me.shape_keys.key_blocks if me.shape_keys else {}
    if 'UVMap' not in me.uv_layers or 'VG' not in ob.vertex_groups or 'Key' not in keys:
        return None
    co = lambda k: np.array([d.co[:] for d in k.data])
    return ([tuple(d.uv) for d in me.uv_layers['UVMap'].data], [round(v.groups[0].weight, 5) if v.groups else None for v in me.vertices], table(np.vstack([co(keys['Basis']), co(keys['Key'])])))


def same_work(a, b, s=1.0):
    if a is None or b is None or a[2].shape != b[2].shape:
        return False
    return a[0] == b[0] and a[1] == b[1] and float(np.abs(a[2] * s - b[2]).max()) < 1e-4 * float(a[2].max())


def start(make):
    make(); again(); _it, ob = group_mesh(); decorate(ob); P, k = crown(); pick([k.parent])
    return shot(), work(ob)


# ---------------- tests ----------------

def test_whole():
    for name, make in SCENES:
        make(); P, _k = crown(); size = P.S.scale
        for what, o, kw in [*((f'X {f:+g}', 'grab_anchors', {'delta': (f * size, 0, 0)}) for f in (0.05, -0.05, 0.5)),
                            *((f'{ax} {d:+d}°', 'rotate_anchors', {'axis': ax, 'value': float(d)}) for ax in 'XYZ' for d in (1, -1, 5, 45, 90))]:
            was, w = start(make); op(o, **kw); again(); ok, why = same(was, shot())
            check(f'{name}: {what} 뒤 Convert·Confirm', ok and same_work(w, work(group_mesh()[1])), f'{why}, 작업 유지 {same_work(w, work(group_mesh()[1]))}, plane {plane_key(crown()[1])}')
        for s in (0.8, 1.3):
            was, w = start(make); op('scale_anchors', scale=(s, s, s)); P, k = crown(); g = P.items[k.parent]
            g.conv = {**g.conv, 'step': g.conv['step'] * s}; m('blender.session').save_project(state()[0], P); again(); ok, why = same(was, shot(), s)
            check(f'{name}: 균일 스케일 {s}', ok, why)
        was, _w = start(make); op('scale_anchors', scale=(1.4, 1, 1)); again(); got = shot(); P, k = crown()
        check(f'{name}: X로만 1.4배: 연결 유지', got[2] == was[2] and got[1], f'{was[2]} -> {got[2]}, 면 {len(got[1])}')


def test_in_a_row():
    for name, make in SCENES:
        was, w = start(make); P, k = crown(); d = 0.3 * P.S.scale; home = {a.id: a.pos.clone() for a in anchors(P, k)}
        steps = [('grab_anchors', {'delta': (d, 0, 0)}), ('rotate_anchors', {'axis': 'Z', 'value': 25.0}), ('grab_anchors', {'delta': (0, d, -d)}), ('rotate_anchors', {'axis': 'Y', 'value': -40.0})]
        for i, (o, kw) in enumerate(steps):
            op(o, **kw)
            if i % 2:
                again()
        ok, why = same(was, shot()); check(f'{name}: 이어서 네 번', ok and same_work(w, work(group_mesh()[1])) and plane_key(crown()[1]), why)
        for o, kw in reversed(steps):
            op(o, **{**kw, **({'delta': tuple(-x for x in kw['delta'])} if 'delta' in kw else {'value': -kw['value']})})
        P, k = crown(); a = anchors(P, k)[0]; op('grab_anchors', delta=home[a.id].clone().sub(a.pos).toArray())   # (each turn is about the middle of the box then)
        again(); ok, why = same(was, shot()); P, k = crown(); pl = plane_key(k) or [1.0, 0.0, 0.0, P.S.center.x]
        check(f'{name}: 거꾸로 되돌림: 면도 제자리', ok and same_work(w, work(group_mesh()[1])) and abs(pl[3] - P.S.center.x) < 1e-6 * P.S.scale and max(map(abs, pl[1:3])) < 1e-9, f'{why} {plane_key(k)}')   # (the delta is single precision)
        pick([k.id]); op('crown_symmetric', master=1); P, k = crown(); check(f'{name}: 거꾸로 되돌린 뒤 Mirror Again: 저장된 면 없음', plane_key(k) is None and held(P, k) == was[2])
        pick([k.parent]); op('grab_anchors', delta=(d, 0, 0)); moved = plane_key(crown()[1]); op('grab_anchors', delta=(-d, 0, 0)); check(f'{name}: X로 갔다가 같은 값으로 되돌림: 저장된 면 없음', moved and plane_key(crown()[1]) is None)


def mirrored(P, k):
    CT = m('core.crowntool'); pl = CT.symPlane(P, k); A = {a.id: a for a in anchors(P, k)}
    return max(CT.mirrorIn(pl, A[x].pos).distanceTo(A[y].pos) for x, y in k.p['sym']['pairs'] if x in A and y in A) / P.S.scale


def test_then_edit():
    for name, make in SCENES:
        start(make); op('rotate_anchors', axis='Z', value=30.0); P, k = crown(); pl = plane_key(k); n = held(P, k)
        x, y = next(p for p in k.p['sym']['pairs'] if all(P.anchors[i].att is None and any(not c.conn for c in m('core.edit').curvesWith(P, P.anchors[i])) and not any(c.conn for c in m('core.edit').curvesWith(P, P.anchors[i])) for i in p))
        b = P.anchors[y].pos.clone(); pick([], [x]); op('grab_anchors', delta=(0.02 * P.S.scale, 0.03 * P.S.scale, 0)); P, k = crown()
        check(f'{name}: 돌린 뒤 한쪽 앵커 이동', P.anchors[y].pos.distanceTo(b) > 0.01 * P.S.scale and mirrored(P, k) < 1e-9 and plane_key(k) == pl and held(P, k) == n, f'{mirrored(P, k):.1e}')
        pick([], [x]); op('delete_selected'); P, k = crown()
        check(f'{name}: 돌린 뒤 한쪽 앵커 삭제', not any(a.id in (x, y) for a in anchors(P, k)) and mirrored(P, k) < 1e-9)
        text = next(r for r in m('blender.ops_crown').crown_rows(bpy.context, P, k, 100) if 'own mirror plane' in str(r))
        check(f'{name}: 시트에 크라운 자신의 면이라고 나옴', 'plane X' not in str(text))
        check(f'{name}: 시트 문구는 이유를 단정하지 않음', "not the head's center" in str(text) and not any(w in str(text) for w in ('moved', 'turned', 'scaled')))
        for master in (1, -1):
            pick([k.id]); op('crown_symmetric', master=master); P, k = crown()
            check(f'{name}: 돌린 뒤 Mirror Again {master:+d}', held(P, k) == n and mirrored(P, k) < 1e-9 and np.allclose(plane_key(k), pl, atol=1e-12), f'{held(P, k)}/{n} {plane_key(k)}')
        pick([k.id]); op('crown_sym_ask'); P, k = crown(); off = dict(k.p['sym']); op('crown_symmetric', master=1); P, k = crown()
        check(f'{name}: 돌린 뒤 Symmetric 끄고 켜기', off['on'] is False and held(P, k) == n and np.allclose(plane_key(k), pl, atol=1e-12) and mirrored(P, k) < 1e-9)
        again(); check(f'{name}: 그 뒤 Convert', len(group_mesh()[0].data.faces) > 0)


def drag(mode, steps, esc=False):
    """a drag of the gizmo, move by move, as ops_gizmo's modal runs it"""
    GZ, ED, V3 = m('blender.ops_gizmo'), m('core.edit'), m('core.vec3').V3; Quat = m('core.mat4').Quat
    root, P = state(); tg = GZ.targets(P, m('blender.select').load(bpy.context.scene.hairmesh)); g = ED.startGizmo(P, tg, mode)
    undo = GZ._Undo(P, tg.anchors); low = 99
    for v in steps:
        M = (ED.gizmoMatrix(g, g.pos.clone().add(V3(v, 0, 0)), g.quat.clone(), V3(1, 1, 1)) if mode == 'translate'
             else ED.gizmoMatrix(g, g.pos.clone(), Quat().setFromAxisAngle(V3(0, 0, 1), v), V3(1, 1, 1)))
        ED.gizmoStep(P, g, M); ED.gizmoMoved(P, g); m('blender.live')._drag_sync(root.name); low = min(low, held(P, P.crowns()[0])[0])
    if esc:
        undo.restore(); m('core.curves').markAnchorsDirty(P, tg.anchors); P.rev += 1; m('blender.live').update(bpy.context, root, commit=False)
    else:
        GZ.commit_release(bpy.context, root, P, ED.bakeMeshes(P, g, M))
    return low


def test_drag():
    for name, make in SCENES:
        for mode, steps in (('translate', [i * 0.01 for i in range(1, 60)]), ('rotate', [i * 0.02 for i in range(1, 60)])):
            was, w = start(make); size = crown()[0].S.scale; steps = [s * size for s in steps] if mode == 'translate' else steps
            low = drag(mode, steps); again(); ok, why = same(was, shot())
            check(f'{name}: {mode} 드래그 {len(steps)}단계', ok and low == was[2][0] and same_work(w, work(group_mesh()[1])) and plane_key(crown()[1]), why)
            was, w = start(make); root, _P = state(); txt = bpy.data.texts[root['hairmesh_text']].as_string()
            pos = {a.id: a.pos.toArray() for a in anchors(*crown())}; drag(mode, steps, esc=True); P, k = crown()
            ok = all(a.pos.toArray() == pos[a.id] for a in anchors(P, k)) and plane_key(k) is None and bpy.data.texts[root['hairmesh_text']].as_string() == txt
            again(); same_, why = same(was, shot()); check(f'{name}: {mode} 드래그 뒤 Esc', ok and same_ and same_work(w, work(group_mesh()[1])), why)


def test_part():
    """all but the parting line dragged, slow or fast: the parting line and the plane stay"""
    for name, make in SCENES:
        got = {}
        for step in (2e-5, 8e-5, 3e-4, 2e-3):
            start(make); P, k = crown(); size = P.S.scale; part = {a.id for a in P.items[k.part].anchors}; was = {i: P.anchors[i].pos.toArray() for i in part}
            pick([], [a.id for a in anchors(P, k) if a.id not in part]); n = round(0.01 / step); drag('translate', [0.01 * size * i / n for i in range(1, n + 1)]); P, k = crown()
            got[step] = plane_key(k) is None and all(np.abs(np.subtract(P.anchors[i].pos.toArray(), was[i])).max() < 1e-9 * size for i in part)
        check(f'{name}: Parting line을 뺀 드래그: 걸음 크기와 상관없이 Parting line은 그대로', all(got.values()), got)


def test_crown_item():
    """the crown item (not its group) moved, with one of its curves detached before"""
    for name, make in SCENES:
        for what, o, kw in (('X', 'grab_anchors', {'delta': (0.2, 0, 0)}), ('Y 30°', 'rotate_anchors', {'axis': 'Y', 'value': 30.0})):
            make(); again(); root, P = state(); k = P.crowns()[0]; mid = set(k.p['sym']['mid']); r = [x['c'] for x in m('core.crown').crownCurves(P, k)]
            a = next(a for c in r if not mid.intersection(x.id for x in c.anchors) for a in c.anchors if a.att)
            m('core.crowntool').detachFromConnector(P, m('core.selection').Selection([], []), a); m('blender.session').save_project(root, P); size = P.S.scale
            pick([], [a.id]); op('grab_anchors', delta=(0.05 * size, 0.05 * size, 0)); again(); P, k = crown(); pick([k.id]); ids = [x.id for x in P.items[k.part].anchors] + [x.id for x in P.items[k.low].anchors]
            shape = lambda: table(pts(state()[1].anchors[i].pos for i in ids)); was, n, faces = shape(), held(P, k), len(group_mesh()[0].data.faces)
            op(o, **({**kw, 'delta': tuple(x * size for x in kw['delta'])} if 'delta' in kw else kw)); again(); P, k = crown(); e = float(np.abs(shape() - was).max()) / size
            check(f'{name}: 커브 하나를 뗀 크라운 아이템 {what}', e < 1e-6 and held(P, k) == n and len(group_mesh()[0].data.faces) == faces and plane_key(k), f'모양 차 {e:.1e}, {n} -> {held(P, k)}, 면 {faces} -> {len(group_mesh()[0].data.faces)}')


def test_detached_root():
    """a crown curve taken off both connectors, the root of its mirror moved, then the whole crown dragged"""
    CT, CR, Sel = m('core.crowntool'), m('core.crown'), m('core.selection').Selection
    for name, make in SCENES:
        for item in (False, True):
            for n in (0, 1, 10):                                    # (0: the operator)
                make(); again(); root, P = state(); k = P.crowns()[0]; mid = set(k.p['sym']['mid']); pm = {x: y for p in k.p['sym']['pairs'] for x, y in (p, p[::-1])}; size = P.S.scale
                c, a = next((r['c'], a) for r in CR.crownCurves(P, k) for a in [r['c'].anchors[-1 if r['rev'] else 0]] if a.id in pm and not mid.intersection(x.id for x in r['c'].anchors))
                for i in (next(x.id for x in c.anchors if x.att), a.id):
                    root, P = state(); CT.detachFromConnector(P, Sel([], []), P.anchors[i]); m('blender.session').save_project(root, P)
                pick([], [pm[a.id]]); op('grab_anchors', delta=(0.05 * size, 0.04 * size, 0.03 * size)); P, k = crown(); follows = mirrored(P, k) < 1e-9
                again(); P, k = crown(); pick([k.id] if item else [k.parent]); ids = [x.id for h in (k.part, k.low) for x in P.items[h].anchors]
                shape = lambda: table(pts(state()[1].anchors[i].pos for i in ids)); was, h0, faces, x0 = shape(), held(P, k), len(group_mesh()[0].data.faces), P.anchors[ids[0]].pos.x
                if n:
                    drag('translate', [0.3 * size * i / n for i in range(1, n + 1)])
                else:
                    op('grab_anchors', delta=(0.3 * size, 0, 0))
                again(); P, k = crown(); e = float(np.abs(shape() - was).max()) / size; f1 = len(group_mesh()[0].data.faces)
                check(f'{name}: 커브 하나를 완전히 떼고 짝의 뿌리를 옮긴 크라운, {"크라운 아이템" if item else "그룹"} X, {f"{n}단계" if n else "연산자"}', follows and e < 1e-6 and abs(P.anchors[ids[0]].pos.x - x0 - 0.3 * size) < 1e-6 * size and held(P, k) == h0 and f1 == faces
                      and mirrored(P, k) < 1e-6, f'짝이 따라옴 {follows}, 모양 차 {e:.1e}, {h0} -> {held(P, k)}, 면 {faces} -> {f1}, plane {plane_key(k)}')


def test_shared_middle():
    """the parting lines of two crowns welded at their ends, Mirror Again, one crown turned: unrelated edits move neither"""
    with_head(); op('crown_create'); _r, P = state(); k, k2 = P.crowns(); size = P.S.scale; pick([k2.parent]); op('grab_anchors', delta=(0, -0.25 * size, -0.05 * size)); _r, P = state(); k, k2 = P.crowns()
    a, b = min(((x, y) for x in (P.items[k.part].anchors[i] for i in (0, -1)) for y in (P.items[k2.part].anchors[i] for i in (0, -1))), key=lambda q: q[0].pos.distanceTo(q[1].pos)); ids = (a.id, b.id)
    pick([], [a.id]); op('weld', a=a.id, b=b.id, mode='WELD'); pick([k.id]); op('crown_symmetric', master=1); _r, P = state(); k, k2 = P.crowns(); shared = next(i for i in ids if i in P.anchors)
    both = all(shared in [x.id for x in P.items[j.part].anchors] and shared in j.p['sym']['mid'] for j in (k, k2)); pick([k.parent]); op('rotate_anchors', axis='Y', value=20.0)
    root, P = state(); g = m('core.edit').addItem(P, 'group', None); c = m('core.edit').makeCurve(P, g.id); c.anchors = [m('core.edit').newAnchor(P, m('core.vec3').V3(1.5 * size, i * 0.1 * size, 0)) for i in range(3)]; c.dirty = True; m('blender.session').save_project(root, P); aid = c.anchors[2].id
    pick([], [aid]); op('grab_anchors', delta=(0.001, 0, 0)); _r, P = state(); was = {a.id: a.pos.toArray() for j in P.crowns() for a in anchors(P, j)}; n = [held(P, j) for j in P.crowns()]
    for _ in range(30):
        pick([], [aid]); op('grab_anchors', delta=(0.001, 0, 0))
    _r, P = state(); now = {a.id: a.pos.toArray() for j in P.crowns() for a in anchors(P, j)}; e = max(float(np.abs(np.subtract(now[i], was[i])).max()) for i in was) / size
    check('용접한 두 크라운, 하나만 돌린 뒤 관계없는 편집 30번: 두 크라운은 그대로', both and plane_key(P.crowns()[0]) and e < 1e-9 and [held(P, j) for j in P.crowns()] == n, f'공유 {both}, 이동 {e:.1e}, {n}')


def test_migrate(tmp):
    """Migrate Hair: the crown is symmetric in the other project too"""
    for i, (name, make) in enumerate(SCENES):
        for turned in (False, True):
            start(make); path = os.path.join(tmp, f'm{i}{turned}.hairmesh')
            if turned:
                op('rotate_anchors', axis='Z', value=35.0)
            was = shot()[0]; n = held(*crown()); na = len(anchors(*crown())); pairs = len(crown()[1].p['sym']['pairs']); op('export_project', filepath=path); label = f'{name}{", 돌린 크라운" if turned else ""}: Migrate Hair'
            bpy.ops.wm.read_homefile(use_empty=True); bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24, radius=2.0, location=(1.0, 0.4, 2.5)); op('new_project', use_head=True); op('migrate_project', filepath=path)
            root, P = state(); k = P.crowns()[0]; ids = {a.id for a in anchors(P, k)}; q = table(pts(a.pos for a in sorted(anchors(P, k), key=lambda a: a.id))); w = np.sort(was[:na, :na].ravel()); q = np.sort(q.ravel()); s = q[-1] / w[-1]
            ok = sum(x in ids and y in ids for x, y in k.p['sym']['pairs']); mids = sum(j in ids for j in k.p['sym']['mid'])
            check(f'{label}: 쌍·가운데·모양', ok == pairs == len(k.p['sym']['pairs']) and mids == len(k.p['sym']['mid']) > 0 and held(P, k) == n and np.abs(w * s - q).max() < 1e-6 * q[-1] and mirrored(P, k) < 1e-9, f'쌍 {ok}/{pairs}, 가운데 {mids}, 배율 {s:.3f}, 모양 차 {np.abs(w * s - q).max() / q[-1]:.1e}')
            x, y = next(p for p in k.p['sym']['pairs'] if all(P.anchors[j].att is None for j in p)); b = P.anchors[y].pos.clone(); pick([], [x]); op('grab_anchors', delta=(0, 0.03 * P.S.scale, 0)); P, k = crown()
            check(f'{label}: 한쪽 편집에 짝이 따라옴', P.anchors[y].pos.distanceTo(b) > 0.01 * P.S.scale and mirrored(P, k) < 1e-9 and held(P, k) == n)
            op('tick_all', on=True); again(); faces = len(group_mesh()[0].data.faces); P, k = crown(); part = [a.id for a in P.items[k.part].anchors]; d = 0.3 * P.S.scale; x0 = {j: P.anchors[j].pos.x for j in part}
            pick([k.parent]); op('grab_anchors', delta=(d, 0, 0)); again(); P, k = crown(); f1 = len(group_mesh()[0].data.faces); pick([k.id]); op('crown_symmetric', master=1); P, k = crown()
            check(f'{label}: 이동하고 Mirror Again: Parting line은 이동한 자리', f1 == faces and held(P, k) == n and max(abs(P.anchors[j].pos.x - x0[j] - d) for j in part) < 1e-6 * P.S.scale and mirrored(P, k) < 1e-9, f'면 {faces} -> {f1}, {held(P, k)}/{n}')


def test_undo():
    for name, make in SCENES:
        was, _w = start(make); bpy.ops.ed.undo_push(message='Start')
        op('rotate_anchors', axis='Y', value=30.0); bpy.ops.ed.undo_push(message='Turn'); pl = plane_key(crown()[1])
        op('grab_anchors', delta=(crown()[0].S.scale, 0, 0)); bpy.ops.ed.undo_push(message='Move'); p2 = plane_key(crown()[1])
        bpy.ops.ed.undo(); P, k = crown(); check(f'{name}: Undo 한 번', plane_key(k) == pl and held(P, k) == was[2] and pl != p2)
        bpy.ops.ed.undo(); P, k = crown(); check(f'{name}: Undo 두 번: 저장된 면 없음', plane_key(k) is None and held(P, k) == was[2])
        again(); ok, why = same(was, shot()); check(f'{name}: Undo 뒤 Convert', ok, why)
        make(); again(); _P, k = crown(); pick([k.parent]); bpy.ops.ed.undo_push(message='Start')
        op('rotate_anchors', axis='Y', value=30.0); bpy.ops.ed.undo_push(message='Turn'); bpy.ops.ed.undo(); bpy.ops.ed.redo(); P, k = crown()
        check(f'{name}: Redo', plane_key(k) and held(P, k) == was[2]); again(); ok, why = same(was, shot()); check(f'{name}: Redo 뒤 Convert', ok, why)


def test_files(tmp):
    for i, (name, make) in enumerate(SCENES):
        was, w = start(make); op('rotate_anchors', axis='Z', value=35.0); op('grab_anchors', delta=(0.4 * crown()[0].S.scale, 0, 0)); pl = plane_key(crown()[1])
        path = os.path.join(tmp, f'{i}.blend'); bpy.ops.wm.save_as_mainfile(filepath=path); m('blender.session').forget()
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False); root, P = state(); bpy.context.view_layer.objects.active = root; k = P.crowns()[0]
        ok = plane_key(k) == pl and held(P, k) == was[2]; m('blender.live').update(bpy.context, root); again(); ok2, why = same(was, shot())
        check(f'{name}: .blend 다시 열기', ok and ok2 and same_work(w, work(group_mesh()[1])), why)
        x, y = k.p['sym']['pairs'][2]; P, k = crown(); pick([], [x]); op('grab_anchors', delta=(0, 0.05 * P.S.scale, 0)); P, k = crown()
        check(f'{name}: 다시 연 뒤 한쪽 편집', mirrored(P, k) < 1e-9 and plane_key(k) == pl and held(P, k) == was[2])
        start(make); op('rotate_anchors', axis='Z', value=35.0); path = os.path.join(tmp, f'{i}.hairmesh'); pl = plane_key(crown()[1]); op('export_project', filepath=path)
        bpy.ops.wm.read_homefile(use_empty=True); op('import_project', filepath=path); P, k = crown(); again(); ok, why = same(was, shot())
        check(f'{name}: .hairmesh 다시 열기', ok and np.allclose(plane_key(crown()[1]), pl, atol=1e-12), why)
    # never moved, without a head: the frame of a project opened again has another center
    was, w = start(no_head); root, P = state(); V3 = m('core.vec3').V3
    c = m('core.edit').makeCurve(P, None); c.anchors = [m('core.edit').newAnchor(P, V3(30, 150, 0)), m('core.edit').newAnchor(P, V3(30, 140, 0))]
    c.dirty = True; m('blender.session').save_project(root, P); cx = P.S.center.x
    path = os.path.join(tmp, 'frame.blend'); bpy.ops.wm.save_as_mainfile(filepath=path); m('blender.session').forget()
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=False); root, P = state(); bpy.context.view_layer.objects.active = root
    pick([c.id]); op('grab_anchors', delta=(0, 1.0, 0)); again(); ok, why = same(was, shot())
    check('머리 없음, 다시 열어 중심이 바뀜: 크라운은 그대로', abs(P.S.center.x - cx) > 1 and ok, f'중심 {cx:.2f} -> {P.S.center.x:.2f}, {why}')


def test_new_head():
    """the head moved and set again: the crown stays where it is, whole"""
    was, _w = start(with_head); root, P = state(); cx = P.S.center.x; ob = m('blender.session').head_object(root)
    ob.location.x += 0.5; bpy.context.view_layer.update(); bpy.context.view_layer.objects.active = ob; op('set_head'); again(); P, k = crown()
    ok, why = same(was, shot()); check('머리를 옮겨 다시 지정', abs(P.S.center.x - cx) > 0.1 and ok and mirrored(P, k) < 1e-9, f'{why} {plane_key(k)}')


def test_zn():
    if not ZN:
        print('SKIP 실제 모델: HM_ZN 없음')
        return
    def area(it):
        q = pts(it.data.pos)                                        # (as Blender's polygon.area)
        return sum(float(np.linalg.norm(sum(np.cross(q[a] - q[f[0]], q[b] - q[f[0]]) for a, b in zip(f, f[1:])))) / 2 for f in it.data.faces)
    for what, o, kw in (('X 0.05', 'grab_anchors', {'delta': (0.05, 0, 0)}), ('X 1', 'grab_anchors', {'delta': (1.0, 0, 0)}), ('Y 5°', 'rotate_anchors', {'axis': 'Y', 'value': 5.0}),
                        ('Z 1°', 'rotate_anchors', {'axis': 'Z', 'value': 1.0}), ('Z 5°', 'rotate_anchors', {'axis': 'Z', 'value': 5.0}), ('Z 45°', 'rotate_anchors', {'axis': 'Z', 'value': 45.0})):
        m('blender.session').forget(); bpy.ops.wm.open_mainfile(filepath=ZN, load_ui=False); root, P = state(); bpy.context.view_layer.objects.active = root
        g = next(x for x in P.of_type('group') if x.name == 'Crown 2'); op('tick_all', on=True); again(); was = shot(); a0 = area(group_mesh()[0])
        pick([g.id]); op(o, **kw); again(); it, ob = group_mesh(); ok, why = same(was, shot())
        check(f'실제 모델 Crown 2: {what}', ok and len(it.data.faces) == len(ob.data.polygons) == 206 and abs(area(it) - 63.78) < 0.01 and abs(area(it) - a0) < 1e-6, f'{why}, 넓이 {a0:.4f} -> {area(it):.4f}')

    # put back by hand, or scaled where it is: Mirror Again is across the head's center again (as fork.43)
    for what, steps in (('X +0.5, -0.499', [('grab_anchors', {'delta': (0.5, 0, 0)}), ('grab_anchors', {'delta': (-0.499, 0, 0)})]), ('균일 1.2', [('scale_anchors', {'scale': (1.2,) * 3})])):
        for how in ('Mirror Again', '끄고 켜기'):
            m('blender.session').forget(); bpy.ops.wm.open_mainfile(filepath=ZN, load_ui=False); root, P = state(); bpy.context.view_layer.objects.active = root
            op('tick_all', on=True); again(); P = state()[1]; g = next(x for x in P.of_type('group') if x.name == 'Crown 2'); k = next(k for k in P.crowns() if k.parent == g.id); n = held(P, k); pick([g.id])
            for o, kw in steps:
                op(o, **kw)
            P = state()[1]; k = P.items[k.id]; had = plane_key(k); pick([k.id])
            if how != 'Mirror Again':
                op('crown_sym_ask')
            op('crown_symmetric', master=1); P = state()[1]; k = P.items[k.id]; x = [a.pos.x for a in P.items[k.part].anchors if a.att is None]
            check(f'실제 모델 Crown 2: {what} 뒤 {how}: 머리 중심', had is not None and plane_key(k) is None and x and all(v == P.S.center.x for v in x) and held(P, k) == n, f'{had} -> {plane_key(k)}, x {x[:3]}, 중심 {P.S.center.x}, {n} -> {held(P, k)}')


def main():
    tmp = tempfile.mkdtemp(prefix='hm_crown_')
    pr = bpy.context.preferences
    pr.use_preferences_save = False
    try:
        shutil.copytree(SRC, os.path.join(tmp, 'repo', 'hairmesh'), ignore=shutil.ignore_patterns('__pycache__'))
        repo = pr.extensions.repos.new(name=REPO, module=REPO, custom_directory=os.path.join(tmp, 'repo'), source='USER')
        repo.use_custom_directory = True
        bpy.ops.preferences.addon_enable(module=MODULE)
        for fn, *args in ((test_whole,), (test_in_a_row,), (test_then_edit,), (test_drag,), (test_part,), (test_crown_item,), (test_detached_root,), (test_shared_middle,), (test_undo,), (test_files, tmp), (test_migrate, tmp), (test_new_head,), (test_zn,)):
            try:
                fn(*args)
            except Exception:
                check(f'{fn.__name__} ran', False, traceback.format_exc())
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    bad = [n for ok, n in RESULTS if not ok]
    print(f'SUMMARY pass {len(RESULTS) - len(bad)} / fail {len(bad)}', bad, flush=True)
    if bad or not RESULTS:
        sys.exit(1)


if __name__ == '__main__':
    main()
