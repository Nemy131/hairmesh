# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh): live test of deleting under a group's live Symmetry (before Apply Symmetry), in a real
# Blender window with simulated events. Blender 5.3.0 only:
#   blender --factory-startup --enable-event-simulate --window-geometry 0 3240 1600 900 --python tests/bl_live_symdelete_test.py
# (tests/run_live.ps1 -Test tests/bl_live_symdelete_test.py keeps it off the primary monitor.)
# Environment: HM_SRC = the hairmesh add-on folder (default: ../hairmesh), HM_EXAMPLE = the Wolfcut .hairmesh,
# HM_SHOTS = a folder for before / after screenshots of the 3D View (optional).
# After each delete it checks that the live mirror follows: the overlay's mirrored curve lines (draw.py) are exactly the
# mirror of the curves left, and every live mesh of a group with Symmetry is symmetric face by face, with no face of a
# deleted wall on either side.
# Output: "[LIVE] PASS|FAIL <check> | detail", then "[LIVE] SUMMARY 통과 n / 실패 m"; exit code 0 only when all passed.
import sys
sys.dont_write_bytecode = True
import importlib
import os
import shutil
import tempfile
import traceback

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('HM_SRC') or os.path.join(os.path.dirname(HERE), 'hairmesh')
EXAMPLE = os.environ.get('HM_EXAMPLE') or r'D:\work\아무거나\ZN\Stylized HairMesh Creator HTML V1.0.2\Examples\ExampleProject-Wolfcut.hairmesh'
SHOTS = os.environ.get('HM_SHOTS')
REPO_MOD = 'symdelete_test'
OUR = f'bl_ext.{REPO_MOD}.hairmesh'

bpy.context.preferences.use_preferences_save = False
bpy.context.preferences.view.smooth_view = 0
RESULTS = []
ERRORS = []
TMP = None


def log(*a):
    print('[LIVE]', ' '.join(str(x) for x in a), flush=True)


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('[LIVE]', 'PASS' if ok else 'FAIL', name, '|', detail, flush=True)
    return ok


_hook0 = sys.excepthook


def _hook(t, v, tb):
    ERRORS.append(''.join(traceback.format_exception(t, v, tb)))
    _hook0(t, v, tb)


sys.excepthook = _hook

wm = bpy.context.window_manager
win = wm.windows[0]


def wait(n=3):
    for _ in range(n):
        yield


def view3d():
    areas = [a for a in win.screen.areas if a.type == 'VIEW_3D']
    area = max(areas, key=lambda a: a.width * a.height)
    return area, next(r for r in area.regions if r.type == 'WINDOW')


def ov(**kw):
    area, region = view3d()
    return bpy.context.temp_override(window=win, area=area, region=region, **kw)


def m(name):
    return importlib.import_module(f'{OUR}.{name}')


def ev(t, v, x, y, **k):
    """x, y: region pixels"""
    _a, r = view3d()
    win.event_simulate(type=t, value=v, x=int(round(r.x + x)), y=int(round(r.y + y)), **k)


def key(t, **k):
    _a, r = view3d()
    ev('MOUSEMOVE', 'NOTHING', r.width // 2, r.height // 2)
    ev(t, 'PRESS', r.width // 2, r.height // 2, **k); ev(t, 'RELEASE', r.width // 2, r.height // 2, **k)


def setup():
    global TMP
    TMP = tempfile.mkdtemp(prefix='symdelete_')
    shutil.copytree(SRC, os.path.join(TMP, 'hairmesh'), ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    repo = bpy.context.preferences.extensions.repos.new(name=REPO_MOD, module=REPO_MOD, custom_directory=TMP, source='USER')
    if hasattr(repo, 'use_custom_directory'):
        repo.use_custom_directory = True
    with ov():
        bpy.ops.preferences.addon_enable(module=OUR)
    return OUR in bpy.context.preferences.addons


def project_state():
    session = m('blender.session')
    with ov():
        root = session.find_root(bpy.context)
    if root is None:
        root = next(o for o in bpy.context.scene.objects if o.get('hairmesh_text'))
        bpy.context.view_layer.objects.active = root
    return root, session.get_project(root)


def shot(name):
    if not SHOTS:
        return
    os.makedirs(SHOTS, exist_ok=True)
    with ov():
        try:
            bpy.ops.screen.screenshot_area(filepath=os.path.join(SHOTS, name + '.png'))
        except Exception as e:
            log('screenshot failed', repr(e))


def redraw():
    area, _r = view3d()
    area.tag_redraw()
    yield from wait(6)


# ---------------- what the live mirror shows ----------------

def mirror_check(root, P, label):
    """(ok, detail): the overlay's mirrored lines and the live meshes of the groups with Symmetry follow the model"""
    draw = m('blender.draw'); live = m('blender.live'); CV = m('core.convert')
    bad = []
    c = draw._cache.get(root.name)
    if c is None:
        return False, 'no overlay geometry cached'
    g = c[1]
    mids = {}
    for iid in g.get('mirror_ids', [])[::2]:
        mids[iid] = mids.get(iid, 0) + 1
    gone = [i for i in mids if i not in P.items]
    if gone:
        bad.append(f'mirrored lines of deleted curves {gone[:5]}')
    for iid, n in mids.items():
        cv = P.items.get(iid)
        if cv is None:
            continue
        if n != len(cv.samples) - 1:
            bad.append(f'curve {iid}: {n} mirrored segments, {len(cv.samples) - 1} expected')
    # the mirrored points themselves: those of the curves left
    want = []
    mx = root.matrix_world
    from mathutils import Vector
    for iid in mids:
        cv = P.items.get(iid)
        mo = draw.mirror_of(P, cv) if cv is not None else None
        if mo is None:
            continue
        q = [tuple(mx @ Vector(t)) for t in live.mirrored([s.p for s in cv.samples], *mo)]
        for i in range(len(q) - 1):
            want += [q[i], q[i + 1]]
    have = [tuple(p) for p, i in zip(g['mirror_lines'], g['mirror_ids']) if i in P.items]
    if len(want) == len(have):
        dev = max((Vector(a) - Vector(b)).length for a, b in zip(sorted(want), sorted(have))) if want else 0.0
        if dev > 1e-3:
            bad.append(f'mirrored lines off by {dev:.4g}')
    else:
        bad.append(f'{len(have)} mirrored line points, {len(want)} expected')
    # the live meshes
    walls_by_group = {}
    for sf in P.surfaces():
        walls_by_group.setdefault(sf.parent, set()).add(sf.id)
    from mathutils import kdtree
    for gid, ob in live.live_objects(root).items():
        grp = P.items.get(gid)
        if grp is None:
            continue
        sym = CV.symOf(P, grp)
        me = ob.data
        attr = me.attributes.get(live.FACE_ATTR)
        if attr is None or not len(me.polygons):
            continue
        owners = [0] * len(me.polygons)
        attr.data.foreach_get('value', owners)
        dead = sorted({o for o in owners if o not in P.items})
        if dead:
            bad.append(f'group {grp.name}: faces of deleted items {dead[:5]}')
        if sym is None:
            continue
        ax = 'xyz'.index(sym.get('axis') or 'x')
        plane = getattr(P.S.center, sym.get('axis') or 'x')
        # Blender local coords: (x, -z, y) of the original's space — the plane's Blender axis and sign
        bax, sgn = [(0, 1), (2, 1), (1, -1)][ax]
        bplane = plane * sgn
        by = {}
        for k, p in enumerate(me.polygons):
            by.setdefault(owners[k], []).append(tuple(p.center))
        for o, cs in by.items():
            it = P.items.get(o)
            if it is None or (it.type == 'surface' and CV.wallOnPlane(P, it, sym.get('axis') or 'x')):
                continue
            tree = kdtree.KDTree(len(cs))
            for k, q in enumerate(cs):
                tree.insert(q, k)
            tree.balance()
            worst = 0.0
            for q in cs:
                r = list(q); r[bax] = 2 * bplane - r[bax]
                worst = max(worst, tree.find(r)[2])
            if worst > 1e-3 * max(1.0, P.S.scale):
                bad.append(f'group {grp.name}, {it.type} {o}: not symmetric ({worst:.4g})')
    # the pending meshes of Convert (meshes.py): one whose group follows a Symmetry holds its mirrored half (mirrorData)
    meshes = m('blender.meshes')
    for iid, ob in meshes.mesh_objects(root, clean=False).items():
        it = P.items.get(iid)
        if it is None or not getattr(it, 'symBaked', False) or ob.data is None or not len(ob.data.vertices):
            continue
        grp = P.items.get(it.parent)
        sym = CV.symOf(P, grp) if grp is not None else None
        if sym is None:
            bad.append(f'mesh {it.name}: mirrored though its group has no Symmetry now')
            continue
        ax = 'xyz'.index(sym.get('axis') or 'x')
        bax, sgn = [(0, 1), (2, 1), (1, -1)][ax]
        bplane = getattr(P.S.center, sym.get('axis') or 'x') * sgn
        vs = [tuple(v.co) for v in ob.data.vertices]
        tree = kdtree.KDTree(len(vs))
        for k, q in enumerate(vs):
            tree.insert(q, k)
        tree.balance()
        worst = 0.0
        for q in vs:
            r = list(q); r[bax] = 2 * bplane - r[bax]
            worst = max(worst, tree.find(r)[2])
        if worst > 1e-3 * max(1.0, P.S.scale):
            bad.append(f'mesh {it.name}: not symmetric ({worst:.4g})')
    return not bad, '; '.join(bad[:6]) or 'ok'


# ---------------- picking what to delete ----------------

def sym_groups(P):
    CV = m('core.convert')
    return [g for g in P.items.values() if g.type == 'group' and CV.symOf(P, g) is not None]


def candidates(P, gid):
    edit = m('core.edit'); CV = m('core.convert')
    plane = P.S.center.x
    out = {'interior': None, 'shared': None, 'end2': None, 'curve': None, 'near_plane': None}
    best_np = None
    for c in P.curves():
        if c.parent != gid or c.ring or c.junc or len(c.anchors) < 2 or not edit.isVisible(P, c):
            continue
        if CV.curveOnPlane(P, c, 'x'):
            continue
        if out['curve'] is None and any(s.a == c.id or s.b == c.id for s in P.surfaces()):
            out['curve'] = c.id
        for k, a in enumerate(c.anchors):
            if a.att or edit.isRingAnchor(P, a):
                continue
            n = len(edit.curvesWith(P, a))
            d = abs(a.pos.x - plane)
            if n == 1 and 0 < k < len(c.anchors) - 1 and d > 20 and out['interior'] is None and len(c.anchors) >= 4:
                out['interior'] = (c.id, a.id)
            if n >= 2 and d > 20 and out['shared'] is None:
                out['shared'] = (c.id, a.id)
            if n == 1 and d > 20 and len(c.anchors) == 2 and out['end2'] is None:
                out['end2'] = (c.id, a.id)
            if n == 1 and (k == 0 or k == len(c.anchors) - 1) and (best_np is None or d < best_np[0]):
                best_np = (d, c.id, a.id)
    if best_np is not None:
        out['near_plane'] = best_np[1:]
    return out


def select_store(items, anchors):
    sel_mod = m('blender.select'); Selection = m('core.selection').Selection
    sel_mod.store(bpy.context.scene.hairmesh, Selection(list(items), list(anchors)))


def undo_back():
    with ov():
        bpy.ops.ed.undo()


def gen_case(label, items, anchors, how, pre=None):
    """select, delete (how: 'BACKSPACE' | 'DEL' | 'KEEP'), check the live mirror, undo"""
    root, P = project_state()
    with ov():
        bpy.ops.ed.undo_push(message=f'symdelete: before {label}')
    if pre is not None:
        pre(root, P)
        root, P = project_state()
    select_store(items, anchors)
    if SHOTS:
        with ov():
            bpy.ops.hairmesh.frame_selection()
    yield from redraw()
    root, P = project_state()
    ok0, d0 = mirror_check(root, P, label)
    check(f'[{label}] 삭제 전 미러 일치', ok0, d0)
    shot(f'{label}_before')
    n_items = len(P.items); n_anchors = len(P.anchors)
    if how == 'KEEP':
        with ov():
            r = bpy.ops.hairmesh.delete_selected(keep_shape=True)
        log(label, 'delete_selected(keep_shape=True)', r)
    else:
        key('BACK_SPACE' if how == 'BACKSPACE' else 'DEL')
    yield from redraw()
    yield from redraw()
    root, P = project_state()
    gone_a = [a for a in anchors if a not in P.anchors or not any(P.anchors[a] in c.anchors for c in P.curves())]
    gone_i = [i for i in items if i not in P.items]
    deleted = (gone_a == list(anchors)) if anchors else (gone_i == list(items))
    check(f'[{label}] 선택한 것이 삭제됨', deleted, f'items {n_items}->{len(P.items)}, anchors {n_anchors}->{len(P.anchors)}')
    ok1, d1 = mirror_check(root, P, label)
    check(f'[{label}] 삭제 후 미러가 따라감', ok1, d1)
    shot(f'{label}_after')
    undo_back()
    yield from redraw()


def gen_main():
    ok = setup()
    if not check('애드온(포크 사본) 켜짐', ok):
        return
    yield from wait(5)
    _a, _r = view3d()
    for _ in range(2):
        ev('ESC', 'PRESS', _r.width // 2, _r.height // 2); ev('ESC', 'RELEASE', _r.width // 2, _r.height // 2)
        yield from wait(5)
    with ov():
        r = bpy.ops.hairmesh.import_project(filepath=EXAMPLE)
    check('Wolfcut 예제 불러오기', r == {'FINISHED'}, str(r))
    yield from wait(5)
    tool = m('blender.tool')
    with ov():
        bpy.ops.wm.tool_set_by_id(name=tool.TOOL_ID)
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_all()
    bpy.context.scene.hairmesh.subtool = 'SELECT'
    yield from wait(10)
    root, P = project_state()
    gs = sym_groups(P)
    log('groups with Symmetry:', [(g.id, g.name) for g in gs])
    if not check('Symmetry가 켜진 그룹 있음', gs):
        return
    by_name = {g.name: g for g in gs}
    g = by_name.get('Sideburns_01') or gs[0]
    cand = candidates(P, g.id)
    log('group', g.name, 'candidates', cand)
    if cand['interior']:
        c, a = cand['interior']
        yield from gen_case('내부 앵커 Backspace', [c], [a], 'BACKSPACE')
        yield from gen_case('내부 앵커 Delete', [c], [a], 'DEL')
        yield from gen_case('내부 앵커 Keep Shape', [c], [a], 'KEEP')
    if cand['shared']:
        c, a = cand['shared']
        yield from gen_case('공유(용접) 앵커', [c], [a], 'BACKSPACE')
    if cand['end2']:
        c, a = cand['end2']
        yield from gen_case('2점 커브의 끝 앵커(커브 삭제)', [c], [a], 'BACKSPACE')
    if cand['curve']:
        yield from gen_case('커브 삭제', [cand['curve']], [], 'BACKSPACE')
        wall = next((s.id for s in P.surfaces() if s.parent == g.id and cand['curve'] in (s.a, s.b)), None)
        if wall is not None:
            yield from gen_case('벽 삭제', [wall], [], 'BACKSPACE')
        cv = P.items[cand['curve']]
        multi = [a.id for a in cv.anchors[:-1] if not a.att and len(m('core.edit').curvesWith(P, a)) == 1]   # (its own anchors but the last: the curve goes)
        yield from gen_case('커브의 앵커 여러 개(커브가 사라짐)', [cv.id], multi, 'BACKSPACE')
    if cand['near_plane']:
        c, a = cand['near_plane']

        def snap(root, P):
            select_store([c], [a])
            with ov():
                r = bpy.ops.hairmesh.snap_mirror_plane()
            log('snap_mirror_plane', r)
        yield from gen_case('대칭면 위 앵커', [c], [a], 'BACKSPACE', pre=snap)
    # with a conversion pending (Convert): its meshes follow the edits (meshes.follow_conversion), the mirrored half too
    root, P = project_state()
    with ov():
        r = bpy.ops.hairmesh.convert()
        bpy.ops.ed.undo_push(message='symdelete: converted')
    yield from redraw()
    root, P = project_state()
    mo = m('blender.meshes').mesh_objects(root, clean=False)
    baked = [P.items[i].name for i in mo if i in P.items and getattr(P.items[i], 'symBaked', False)]
    log('convert', r, 'meshes', len(mo), 'mirrored', baked)
    check('Convert: 대칭 그룹 메시가 있음', baked, str(baked))
    cand = candidates(P, g.id)
    if cand['interior']:
        c, a = cand['interior']
        yield from gen_case('Convert 대기 중: 내부 앵커', [c], [a], 'BACKSPACE')
    if cand['curve']:
        yield from gen_case('Convert 대기 중: 커브 삭제', [cand['curve']], [], 'BACKSPACE')
    with ov():
        bpy.ops.hairmesh.cancel_conversion()
        bpy.ops.ed.undo_push(message='symdelete: conversion cancelled')
    yield from redraw()
    # a group whose Symmetry is switched on now (Base_03: every curve on one side)
    root, P = project_state()
    b3 = next((x for x in P.items.values() if x.type == 'group' and x.name == 'Base_03'), None)
    if b3 is not None:
        G = m('core.groups'); props = m('blender.props')
        G.setSym(P, b3, on=True); G.panelsRendered(P, b3.id)
        with ov():
            props._after_group(root, P)
            bpy.ops.ed.undo_push(message='symdelete: Base_03 Symmetry on')
        yield from redraw()
        root, P = project_state()
        cand = candidates(P, b3.id)
        log('group Base_03 candidates', cand)
        if cand['interior']:
            c, a = cand['interior']
            yield from gen_case('새로 켠 Symmetry: 내부 앵커', [c], [a], 'BACKSPACE')
        if cand['curve']:
            yield from gen_case('새로 켠 Symmetry: 커브 삭제', [cand['curve']], [], 'BACKSPACE')



def crown_state(P, k, held=()):
    """(pairs with one anchor left on the curves — but those whose kept anchor is in `held` —, the anchors with no
    pair, worst mirror error of the pairs left)"""
    CT = m('core.crowntool')
    A = {a.id: a for c in P.curves() for a in c.anchors}
    sy = k.p.get('sym') or {}
    half = [(x, y) for x, y in sy.get('pairs') or [] if (x in A) != (y in A) and not (x in held or y in held)]
    cx = P.S.center.x
    worst = max([abs(A[x].pos.x + A[y].pos.x - 2 * cx) + abs(A[x].pos.y - A[y].pos.y) + abs(A[x].pos.z - A[y].pos.z)
                 for x, y in sy.get('pairs') or [] if x in A and y in A] or [0.0])
    return half, [a.id for a in CT._unpaired(P, k, sy)], worst


def crown_owned(P, k):
    return {k.low, k.part} | {r['c'].id for r in m('core.crown').crownCurves(P, k)}


def snapshot(P):
    """every curve's anchor ids, and the crown's pairs: what an undo must give back"""
    k = P.crowns()[0]
    return {c.id: [a.id for a in c.anchors] for c in P.curves()}, [list(p) for p in (k.p.get('sym') or {}).get('pairs') or []]


def gen_crown_case(label, items, anchors, how='BACKSPACE', expect_held=0):
    """select, delete, check: the selection and its pairs gone (but the pairs held: roots of locks of other groups),
    no curve outside the crown touched but those the selected anchors were in, the pairs left mirrored; undo gives
    the state back"""
    CT = m('core.crowntool'); edit = m('core.edit')
    root, P = project_state()
    k = P.crowns()[0]
    on = {a.id for c in P.curves() for a in c.anchors}
    present = all(a in on for a in anchors) and all(i in P.items for i in items)
    half0, unp0, _w = crown_state(P, k)
    if not check(f'[{label}] 삭제 전: 대상이 있고 짝이 온전함', present and not half0 and not unp0, f'half {half0[:3]} unpaired {unp0[:3]}'):
        return
    A = {a.id: a for c in P.curves() for a in c.anchors}
    sel_anchors = [A[i] for i in anchors]
    add, held = CT.symDeletePartners(P, sel_anchors) if anchors else ([], [])
    add = [b for _a, b in add]
    mates = CT.symDeletePartnerCurves(P, items) if not anchors else []
    check(f'[{label}] 반대쪽 짝 판정', len(held) == expect_held and (add or held or mates), f'add {[x.id for x in add]} held {[x.id for x in held]} curves {mates}')
    owned = crown_owned(P, k)
    touched_out = {c.id for a in sel_anchors + add for c in edit.curvesWith(P, a)}
    # (a service curve (junc) left orphan in the file is dropped by any delete of items, dropOrphanServiceCurves: the
    # original's, not compared)
    before = {c.id: [a.id for a in c.anchors] for c in P.curves() if c.id not in owned and c.id not in touched_out and not c.junc}
    snap0 = snapshot(P)
    with ov():
        bpy.ops.ed.undo_push(message=f'symdelete: before {label}')
    select_store(items, anchors)
    if SHOTS:
        with ov():
            bpy.ops.hairmesh.frame_selection()
    yield from redraw()
    shot(f'{label}_before')
    if how == 'KEEP':
        with ov():
            bpy.ops.hairmesh.delete_selected(keep_shape=True)
    else:
        key('BACK_SPACE')
    yield from redraw()
    yield from redraw()
    root, P = project_state()
    k = P.crowns()[0]
    on = {a.id for c in P.curves() for a in c.anchors}
    gone = all(a not in on for a in anchors) if anchors else all(i not in P.items for i in items)
    check(f'[{label}] 선택한 것이 삭제됨', gone)
    if anchors:
        check(f'[{label}] 짝 앵커도 삭제됨', all(x.id not in on for x in add), str([x.id for x in add]))
        check(f'[{label}] 남긴 짝은 그대로 있음', all(x.id in on for x in held), str([x.id for x in held]))
    else:
        check(f'[{label}] 거울 크라운 커브도 삭제됨', all(i not in P.items for i in mates), str(mates))
    after = {c.id: [a.id for a in c.anchors] for c in P.curves()}
    changed = sorted(i for i in before if before[i] != after.get(i))
    check(f'[{label}] 고르지 않은 크라운 밖 커브는 그대로', not changed, str(changed[:5]))
    half, unp, worst = crown_state(P, k, {x.id for x in held})
    unp = [i for i in unp if i not in {x.id for x in held}]         # (a pair held is one with no mirror now: said in the status bar)
    check(f'[{label}] 한쪽만 남은 짝 없음(남긴 것 빼고)', not half, f'half {half[:4]}')
    check(f'[{label}] 짝 없는 크라운 커브 앵커 없음, 남은 짝은 거울상', not unp and worst < 1e-3, f'unpaired {unp[:4]}, worst {worst:.3g}')
    shot(f'{label}_after')
    undo_back()
    yield from redraw()
    root, P = project_state()
    check(f'[{label}] Undo로 그대로 돌아옴', snapshot(P) == snap0)


def gen_crown():
    """the crown of Wolfcut made symmetric (Mirror, the left onto the right), then deletes on it"""
    root, P = project_state()
    k = P.crowns()[0]
    select_store([k.id], [])
    with ov():
        r = bpy.ops.hairmesh.crown_symmetric(master=1)
        bpy.ops.ed.undo_push(message='symdelete: crown symmetric')
    yield from redraw()
    root, P = project_state()
    k = P.crowns()[0]
    sy = k.p.get('sym') or {}
    if not check('크라운을 대칭으로 만듦', r == {'FINISHED'} and sy.get('on'), f'{r}, pairs {len(sy.get("pairs") or [])}'):
        return
    half, unp, worst = crown_state(P, k)
    check('대칭 직후 짝이 모두 거울상', not half and not unp and worst < 1e-3, f'{half[:3]} {unp[:3]} {worst:.3g}')
    CR = m('core.crown'); edit = m('core.edit')
    pm = {}
    for x, y in sy['pairs']:
        pm[x] = y; pm[y] = x
    rads = [r_['c'] for r_ in CR.crownCurves(P, k)]
    inner = next(((c, a) for c in rads for a in c.anchors[1:-1] if a.id in pm and abs(a.pos.x - P.S.center.x) > 1), None)
    if not check('짝이 있는 크라운 커브 내부 앵커 찾음', inner is not None):
        return
    c, a = inner
    yield from gen_crown_case('크라운: 내부 앵커', [c.id], [a.id])
    yield from gen_crown_case('크라운: 내부 앵커 Keep Shape', [c.id], [a.id], 'KEEP')
    # the lower connector: a point whose pair roots locks of other groups (held), and one whose pair only the crown uses
    owned = crown_owned(P, k)
    low = P.items[k.low]
    A = {x.id: x for x in low.anchors}

    def outside_users(x):
        return [h for h in edit.curvesWith(P, x) if h.id not in owned]
    lh = next((x for x in low.anchors if x.id in pm and pm[x.id] in A and outside_users(A[pm[x.id]])), None)
    lf = next((x for x in low.anchors if x.id in pm and pm[x.id] in A and not outside_users(A[pm[x.id]])), None)
    check('연결선 앵커 두 경우를 찾음', lh is not None and lf is not None, f'{lh and lh.id} {lf and lf.id}')
    if lh is not None:
        yield from gen_crown_case('크라운: 연결선 앵커(짝이 락 뿌리, 남김)', [low.id], [lh.id], expect_held=1)
    if lf is not None:
        yield from gen_crown_case('크라운: 연결선 앵커(짝도 삭제)', [low.id], [lf.id])
    yield from gen_crown_case('크라운: 크라운 커브 삭제', [c.id], [])


def gen_all():
    try:
        yield from gen_main()
        yield from gen_crown()
    except Exception:
        check('예외 없음', False, traceback.format_exc().replace('\n', ' / '))
    check('처리되지 않은 예외 0건', not ERRORS, ' || '.join(e[-400:] for e in ERRORS))
    yield


G_ = gen_all()


def finish():
    failed = [n for ok, n in RESULTS if not ok]
    if not RESULTS:
        failed = ['no checks ran']
    print(f'[LIVE] SUMMARY 통과 {len(RESULTS) - len(failed)} / 실패 {len(failed)}', flush=True)
    for n in failed:
        print(f'[LIVE]   failed: {n}', flush=True)
    if TMP and os.path.isdir(TMP):
        shutil.rmtree(TMP, ignore_errors=True)
    sys.stdout.flush(); sys.stderr.flush()
    os._exit(1 if failed else 0)


BUSY = [False]


def tick():
    if BUSY[0]:
        return 0.05
    BUSY[0] = True
    try:
        next(G_)
        return 0.05
    except StopIteration:
        finish()
    except Exception:
        check('예외 없음(tick)', False, traceback.format_exc().replace('\n', ' / '))
        finish()
    finally:
        BUSY[0] = False
    return None


bpy.app.timers.register(tick, first_interval=1.0, persistent=True)
