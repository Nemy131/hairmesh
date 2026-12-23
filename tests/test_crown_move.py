# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.44: a symmetric crown moved, turned or scaled as a whole stays connected and takes its
# mirror plane along (core/crowntool.py: symPlane, _carryPlane, _settle). Pure Python, no bpy (the operators:
# test_crown_move_live.py):
#   "<Blender 5.3>/5.3/python/bin/python.exe" tests/test_crown_move.py
# HM_EXAMPLE = the Wolfcut .hairmesh (its crown, made symmetric here); without it the reference crown alone.
# HM_BASE = a folder with fork.43 (git archive be157f7): edits of some anchors, and moves along the plane, must give the
# same model there, bit for bit; without it that part is skipped.
import json
import os
import random
import subprocess
import sys
from math import radians

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
DUMP = len(sys.argv) > 2 and sys.argv[1] == '--dump'
sys.path.insert(0, sys.argv[2] if DUMP else os.path.dirname(HERE))

import numpy as np                                                  # noqa: E402

from hairmesh.core import conversion, crown as CR, crowntool as CT, duplicate, edit, handleedit as HE, hairmesh_io as IO, migrate, symmetry, weld   # noqa: E402
from hairmesh.core.curves import markAnchorsDirty, rebuild_dirty    # noqa: E402
from hairmesh.core.mat4 import Quat                                 # noqa: E402
from hairmesh.core.selection import Selection                       # noqa: E402
from hairmesh.core.vec3 import V3                                   # noqa: E402

EXAMPLE = os.environ.get('HM_EXAMPLE') or r'D:\work\아무거나\ZN\Stylized HairMesh Creator HTML V1.0.2\Examples\ExampleProject-Wolfcut.hairmesh'
BASE = os.environ.get('HM_BASE')
RESULTS = []
X, Y, Z = (1, 0, 0), (0, 1, 0), (0, 0, 1)


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('PASS' if ok else 'FAIL', name, '|', detail, flush=True)


# ---------------- the scenes ----------------

def sync(P, said=None):
    r = CT.frameSync(P)
    rebuild_dirty(P)
    if said is not None:
        said.extend(x for x in r[1] if x != CT.NO_MIRROR)           # (the added curve has no mirror: said on any move of it, as before)


def ref(head=True):
    """the reference crown, symmetric, in a project with a head's frame (or without a head)"""
    P = edit.new_project()
    k, _msg = CT.createCrown(P, Selection([], []), sym=True)
    P.S = IO.fit_to_hair(P)
    if head:
        P.S.center.x = 0.0
    P.items[k.parent].conv = {**(P.items[k.parent].conv or {}), 'step': 1.0}
    CT.crownMakeSymmetric(P, Selection([], []), k, 1); rebuild_dirty(P)
    sync(P)
    return P, k


def wolf():
    P = IO.read_project(EXAMPLE); k = P.crowns()[0]
    rebuild_dirty(P)
    CT.crownMakeSymmetric(P, Selection([], []), k, 1); rebuild_dirty(P)
    sync(P)
    return P, k


def spare():
    """the reference crown with a crown curve added after (no mirror) and a frozen handle on both sides"""
    P, k = ref()
    CT.addCrownCurve(P, Selection([], []), k); rebuild_dirty(P); sync(P)
    c, a, _b = inner(P, k)
    hd = next(h for h in HE.handles_of(P, a))
    st = HE.begin(P, hd); HE.drag(P, st, hd.pos.clone().add(V3(0.3, 0.5, 0.2))); rebuild_dirty(P); sync(P)
    return P, k


SCENES = {'기준 크라운': ref, '추가 커브·고정 핸들': spare}
if os.path.exists(EXAMPLE):
    SCENES['Wolfcut'] = wolf
elif not DUMP:
    print('SKIP Wolfcut: 예제 없음', EXAMPLE)


def all_anchors(P, k):
    return list({a.id: a for c in P.curves() if c.parent == k.parent or c.id in (k.low, k.part) for a in c.anchors}.values())


def held(P):
    return sum(a.att is not None for c in P.curves() for a in {id(a): a for a in c.anchors}.values())


def plane_key(k):
    return (k.p.get('sym') or {}).get('plane')


def inner(P, k):
    """(crown curve, an anchor inside it with a pair, its pair)"""
    A = {a.id: a for a in all_anchors(P, k)}; pm = {}
    for x, y in k.p['sym']['pairs']:
        pm[x] = y; pm[y] = x
    for r in CR.crownCurves(P, k):
        for a in r['c'].anchors[1:-1]:
            if pm.get(a.id) in A and HE.can_edit(P, a):
                return r['c'], a, A[pm[a.id]]


def symmetric(P, k):
    """how far the pairs and the middle anchors are from being symmetric across the crown's plane"""
    pl = CT.symPlane(P, k); A = {a.id: a for a in all_anchors(P, k)}; sy = k.p['sym']
    return max([CT.mirrorIn(pl, A[x].pos).distanceTo(A[y].pos) for x, y in sy['pairs'] if x in A and y in A]
               + [abs(CT.planeDist(pl, A[i].pos)) for i in sy['mid'] if i in A])


def drag(P, k, mode, n=1, t=(0, 0, 0), axis=Y, deg=0.0, s=(1, 1, 1), anchors=None, said=None, pivot=None):
    """the gizmo over the crown's anchors (or `anchors`) in n moves, the frame step after each; the whole change (4 x 4)"""
    A = all_anchors(P, k) if anchors is None else anchors
    g = edit.startGizmo(P, A, mode)
    if pivot is not None:
        g.pos = V3(*pivot)
    for i in range(1, n + 1):
        f = i / n
        q = Quat().setFromAxisAngle(V3(*axis), radians(deg * f)) if mode == 'rotate' else g.quat.clone()
        M = edit.gizmoMatrix(g, g.pos.clone().add(V3(*(x * f for x in t))), q, V3(*(1 + (x - 1) * f for x in s)))
        edit.gizmoStep(P, g, M); edit.gizmoMoved(P, g); sync(P, said)
    return np.array(M.e).reshape(4, 4).T


def points(ps):
    return np.array([p.toArray() for p in ps])


def positions(P, k):
    return {a.id: np.array(a.pos.toArray()) for a in all_anchors(P, k)}


def through(M, ps):
    return ps @ M[:3, :3].T + M[:3, 3]


def off(P, k, was, M):
    """how far the anchors are from where the move M takes them"""
    return max(np.abs(through(M, was[i][None])[0] - p).max() for i, p in positions(P, k).items())


def same_mesh(P, k, d0, M):
    d = CR.crownData(P, k)
    if d is None or [list(f) for f in d.faces] != [list(f) for f in d0.faces]:
        return float('inf')
    return float(np.abs(through(M, points(d0.pos)) - points(d.pos)).max())


# ---------------- fork.43, bit for bit ----------------

def state_text(P, k):
    A = sorted(all_anchors(P, k), key=lambda a: a.id)
    return repr([[a.id, a.pos.toArray(), [a.att.c, a.att.t] if a.att is not None else None] for a in A]) + repr(k.p) + repr(
        [[c.id, [s.p.toArray() for s in c.samples[::7]]] for c in P.curves() if c.parent == k.parent])


def partial_edits(make, seed):
    """one random edit of a few kinds on a fresh crown: some anchors dragged, or all of them along the plane"""
    P, k = make(); rnd = random.Random(seed); A = all_anchors(P, k); size = 0.1 * P.items[k.low].arc[-1]
    mid = set(k.p['sym']['mid']); free = [a for a in A if a.att is None]
    kind = seed % 8; v = [rnd.uniform(-1, 1) * size for _ in range(3)]; n = rnd.choice((1, 4)); said = []
    if kind == 0:                                                   # one anchor
        drag(P, k, 'translate', n, v, anchors=[rnd.choice(free)], said=said)
    elif kind == 1:                                                 # one middle anchor, sideways
        drag(P, k, 'translate', n, (v[0], 0, 0), anchors=[rnd.choice([a for a in free if a.id in mid])], said=said)
    elif kind == 2:                                                 # many anchors, none in the middle
        side = [a for a in A if a.id not in mid and a.att is None]
        drag(P, k, 'rotate', n, axis=rnd.choice((X, Y, Z)), deg=rnd.uniform(-20, 20), anchors=rnd.sample(side, rnd.randint(2, len(side) - 1)), said=said)
    elif kind == 3:                                                 # all the middle ones, sideways (the ends held on them do not move)
        drag(P, k, 'translate', n, (v[0] * 0.1, 0, 0), anchors=[a for a in free if a.id in mid], said=said)
    elif kind == 4:                                                 # along the plane: moved
        drag(P, k, 'translate', n, (0, v[1], v[2]), said=said)
    elif kind == 5:                                                 # along the plane: turned
        drag(P, k, 'rotate', n, axis=X, deg=rnd.uniform(-180, 180), said=said)
    elif kind == 6:                                                 # both sides of some pairs, each its own way
        pr = rnd.sample(k.p['sym']['pairs'], 3); B = {a.id: a for a in A}
        for i in (i for p in pr for i in p):
            if i in B:
                B[i].pos.add(V3(*(rnd.uniform(-1, 1) * size for _ in range(3)))); markAnchorsDirty(P, [B[i]])
        sync(P, said)
    else:                                                           # one side whole, with some of the middle
        cx = P.S.center.x
        drag(P, k, 'translate', n, v, anchors=[a for a in free if a.pos.x - cx > 1e-6] + [a for a in free if a.id in mid][:1], said=said)
    a = rnd.choice(free); a.pos.y += size * 0.3; markAnchorsDirty(P, [a]); sync(P, said)   # and one more edit after it
    return state_text(P, k) + repr(said)


def dumps():
    return {f'{name} {seed}': partial_edits(make, seed) for name, make in SCENES.items() for seed in range(16 if name == 'Wolfcut' else 80)}


# ---------------- tests ----------------

def test_rigid():
    for name, make in SCENES.items():
        for what, kw in [*((f'X {t:+g}', {'mode': 'translate', 't': (t, 0, 0)}) for t in (0.05, -0.05, 0.5, 5.0)),
                         ('X·Y·Z', {'mode': 'translate', 't': (0.7, -0.4, 1.1)}),
                         *((f'{ax} {d:+d}°', {'mode': 'rotate', 'axis': v, 'deg': d}) for ax, v in (('X', X), ('Y', Y), ('Z', Z)) for d in (1, -1, 5, 45, 90)),
                         ('비스듬한 축 33°', {'mode': 'rotate', 'axis': (0.6, 0.48, 0.64), 'deg': 33.0}),
                         ('Y 5°, 먼 피벗', {'mode': 'rotate', 'axis': Y, 'deg': 5.0, 'pivot': (300.0, 0.0, -200.0)})]:
            for n in (1, 6):
                P, k = make(); was = positions(P, k); n0 = held(P); d0 = CR.crownData(P, k); said = []
                M = drag(P, k, n=n, said=said, **kw)
                e = same_mesh(P, k, d0, M); o = off(P, k, was, M)
                check(f'{name}: {what}, {n}단계', held(P) == n0 and e < 1e-6 and o < 1e-6 and symmetric(P, k) < 1e-6 and not said,
                      f'붙은 끝 {held(P)}/{n0}, 메시 {e:.1e}, 앵커 {o:.1e}, 면 {len(d0.faces)}, plane {plane_key(k)} {said}')
                if what.startswith('X') and 'Y' not in what and '°' in what and n == 1:
                    check(f'{name}: {what}: 저장된 면 없음', plane_key(k) is None)


def test_scale():
    for name, make in SCENES.items():
        for s in (0.5, 1.1, 2.0):
            P, k = make(); g = P.items[k.parent]; n0 = held(P); step = CR.crownStep(P, k); was = positions(P, k)
            g.conv = {**(g.conv or {}), 'step': step}; d0 = CR.crownData(P, k)
            M = drag(P, k, 'scale', 5, s=(s, s, s), pivot=(3.0, 1.0, 2.0)); g.conv = {**g.conv, 'step': step * s}
            e = same_mesh(P, k, d0, M)
            check(f'{name}: 균일 스케일 {s}', held(P) == n0 and e < 1e-6 * max(1, P.S.scale) and off(P, k, was, M) < 1e-6 and symmetric(P, k) < 1e-6, f'붙은 끝 {held(P)}/{n0}, 메시 {e:.1e}, plane {plane_key(k)}')
        for s in ((1.5, 1, 1), (1, 0.6, 1), (1, 1, 1.4), (0.7, 1.2, 1.3), (-1, 1, 1)):
            P, k = make(); n0 = held(P); was = positions(P, k); far = P.S.scale * 0.1
            M = drag(P, k, 'scale', 5, s=s, pivot=(P.S.center.x + far, 1.0, 2.0)); loose = {a.id for a in all_anchors(P, k) if a.att is None}
            o = max(np.abs(through(M, was[i][None])[0] - p).max() for i, p in positions(P, k).items() if i in loose)
            check(f'{name}: 비균일 스케일 {s}', held(P) == n0 and o < 1e-6 and symmetric(P, k) < 1e-6 and CR.crownData(P, k) is not None, f'붙은 끝 {held(P)}/{n0}, 앵커 {o:.1e}, plane {plane_key(k)}')
    # turned, then stretched along a world axis: no longer symmetric; it stays connected
    for n in (1, 6):
        P, k = ref(); n0 = held(P); drag(P, k, 'rotate', deg=30); drag(P, k, 'scale', n, s=(1.4, 1, 1))
        check(f'돌린 뒤 월드 X로만 스케일, {n}단계: 연결 유지', held(P) == n0 and CR.crownData(P, k) is not None and len(CR.crownCurves(P, k)) == 9, f'{held(P)}/{n0}')


def test_there_and_back():
    for name, make in SCENES.items():
        P, k = make(); was = positions(P, k); n0 = held(P); d0 = CR.crownData(P, k); T = np.eye(4); undo = []
        rnd = random.Random(3); piv = tuple(all_anchors(P, k)[0].pos.toArray())
        for i in range(12):
            if i % 3 == 0:
                t = tuple(rnd.uniform(-2, 2) for _ in range(3)); T = drag(P, k, 'translate', 3, t=t) @ T; undo.append(('translate', {'t': tuple(-x for x in t)}))
            elif i % 3 == 1:
                ax = rnd.choice((X, Y, Z)); d = rnd.uniform(-60, 60); T = drag(P, k, 'rotate', 3, axis=ax, deg=d, pivot=piv) @ T; undo.append(('rotate', {'axis': ax, 'deg': -d, 'pivot': piv}))
            else:
                s = rnd.uniform(0.8, 1.25); T = drag(P, k, 'scale', 3, s=(s,) * 3, pivot=piv) @ T; undo.append(('scale', {'s': (1 / s,) * 3, 'pivot': piv}))
        check(f'{name}: 12번 이어서 변환', held(P) == n0 and off(P, k, was, T) < 1e-6 and symmetric(P, k) < 1e-6 and plane_key(k) is not None, f'{held(P)}/{n0}, {off(P, k, was, T):.1e}')
        for mode, kw in reversed(undo):
            drag(P, k, mode, 3, **kw)
        e = same_mesh(P, k, d0, np.eye(4))
        check(f'{name}: 거꾸로 되돌림: 처음 크라운, 저장된 면 없음', held(P) == n0 and e < 1e-6 and plane_key(k) is None, f'{held(P)}/{n0}, 메시 {e:.1e}, plane {plane_key(k)}')


MOVES = (('X 0.5', 'translate', {'t': (0.5, 0, 0)}), ('Y 40°', 'rotate', {'axis': Y, 'deg': 40}), ('Z 90°', 'rotate', {'axis': Z, 'deg': 90}))


def test_edits_after():
    for name, make in SCENES.items():
        for what, mode, kw in MOVES:
            P, k = make(); drag(P, k, mode, 3, **kw); label = f'{name}, {what} 뒤'; pl = plane_key(k)
            _c, a, b = inner(P, k); still = positions(P, k)
            for x, y in ((a, b), (b, a)):
                x.pos.add(V3(0.2, 0.3, -0.1)); markAnchorsDirty(P, [x]); sync(P)
                want = CT.mirrorIn(CT.symPlane(P, k), x.pos)
                check(f'{label}: 앵커 이동에 짝이 따라옴', y.pos.distanceTo(want) < 1e-9 and plane_key(k) == pl, f'{y.pos.distanceTo(want):.1e}')
            moved = [i for i, p in positions(P, k).items() if np.abs(p - still[i]).max() > 1e-6]
            check(f'{label}: 다른 앵커는 그대로', set(moved) <= {a.id, b.id}, moved)
            m = next(x for x in P.items[k.part].anchors if x.att is None); p = m.pos.clone(); nrm = V3(*CT.symPlane(P, k)[:3])
            m.pos.addScaledVector(nrm, 0.4); markAnchorsDirty(P, [m]); sync(P)
            check(f'{label}: 가운데 앵커를 옆으로 끌면 크라운의 면으로 돌아옴', m.pos.distanceTo(p) < 1e-9 and plane_key(k) == pl, f'{m.pos.distanceTo(p):.1e}')
            hd = next(h for h in HE.handles_of(P, a)); st = HE.begin(P, hd)
            HE.drag(P, st, hd.pos.clone().add(V3(0.2, 0.4, 0.1))); rebuild_dirty(P); sync(P)
            ha = [h.pos for h in HE.handles_of(P, a)]; hb = [CT.mirrorIn(CT.symPlane(P, k), h.pos) for h in HE.handles_of(P, b)]
            e = max(min(p.distanceTo(q) for q in ha) for p in hb)
            check(f'{label}: 핸들 편집이 그 면으로 반사', st.pair is not None and len(ha) == len(hb) and e < 1e-6 * max(1, P.S.scale), f'{e:.1e}')
            both = [x for q in CT.symDeletePartners(P, [a])[0] for x in q]
            edit.deleteAnchors(P, both, False); rebuild_dirty(P); sync(P)
            check(f'{label}: 앵커 삭제에 짝도 삭제', {x.id for x in both} == {a.id, b.id} and symmetric(P, k) < 1e-6 and plane_key(k) == pl)


def test_mirror_again():
    for name, make in SCENES.items():
        for what, mode, kw in MOVES:
            for master in (1, -1):
                P, k = make(); n0 = held(P); faces = len(CR.crownData(P, k).faces); drag(P, k, mode, 3, **kw); pl = plane_key(k); label = f'{name}, {what} 뒤 Mirror Again {master:+d}'
                here = points(P.items[k.part].samples[i].p for i in (0, -1))
                CT.crownMakeSymmetric(P, Selection([], []), k, master); rebuild_dirty(P); sync(P)
                d = CR.crownData(P, k); there = points(P.items[k.part].samples[i].p for i in (0, -1))
                check(label, d is not None and symmetric(P, k) < 1e-6 and plane_key(k) == pl and np.abs(there - here).max() < 1e-6
                      and (name != '기준 크라운' or (held(P) == n0 and len(d.faces) == faces)), f'붙은 끝 {held(P)}/{n0}, 면 {d and len(d.faces)}/{faces}, {symmetric(P, k):.1e}')
    for what, mode, kw in MOVES:
        P, k = ref(); drag(P, k, mode, **kw); pl = plane_key(k); n0 = held(P); was = positions(P, k); part = [a.id for a in P.items[k.part].anchors]
        CT.crownSymOff(P, k)
        check(f'{what} 뒤 Symmetric 끔: 면만 남김', k.p['sym'] == {'on': False, 'plane': pl} and not CR.symOn(k) and not CT._symCrowns(P))
        sync(P); CT.crownMakeSymmetric(P, Selection([], []), k, 1); rebuild_dirty(P); sync(P); now = positions(P, k)
        check(f'{what} 뒤 끄고 켜기: 제자리', plane_key(k) == pl and held(P) == n0 and all(np.abs(now[i] - was[i]).max() < 1e-9 for i in part))
        CT.crownSymOff(P, k); drag(P, k, 'translate', t=tuple(pl[:3])); check(f'{what} 뒤 끈 채 이동: 앵커만 이동', plane_key(k) == pl and held(P) == n0)
        CT.crownMakeSymmetric(P, Selection([], []), k, 1); sync(P)
        check(f'{what} 뒤 끈 채 이동하고 켜면 머리 중심', plane_key(k) is None and symmetric(P, k) < 1e-6)
    P, k = ref(); CT.crownSymOff(P, k)
    check('옮기지 않은 크라운을 끄면 전과 같이 null', k.p['sym'] is None)


def test_esc():
    for name, make in SCENES.items():
        for first in (False, True):
            for what, mode, kw in MOVES:
                P, k = make()
                if first:
                    drag(P, k, 'rotate', axis=Z, deg=10)
                was = state_text(P, k); p0 = k.p['sym']; A = all_anchors(P, k); pos = [a.pos.clone() for a in A]
                ovr = [(o, o.in_.clone() if o.in_ else None, o.out.clone() if o.out else None) for c in P.curves() for o in c.ovr.values()]
                snap = CT.syncSnapshot(P); drag(P, k, mode, 5, **kw); there = plane_key(k)
                for a, p in zip(A, pos):                            # (ops_gizmo._Undo)
                    a.pos.copy(p)
                for o, i, u in ovr:
                    if i is not None:
                        o.in_.copy(i)
                    if u is not None:
                        o.out.copy(u)
                CT.syncRestore(P, snap); rebuild_dirty(P)
                ok = state_text(P, k) == was and k.p['sym'] is p0 and there is not None
                sync(P)
                check(f'{name}: {what} 드래그 뒤 Esc{", 이미 돌린 크라운" if first else ""}', ok and state_text(P, k) == was)


def read_again(P):
    Q = IO.project_from_dict(json.loads(json.dumps(IO.project_to_dict(P))), strip=(), load=False); Q.S = P.S.__class__(**vars(P.S)); Q.S.center = P.S.center.clone()
    CT.recordSym(Q); rebuild_dirty(Q)
    return Q, Q.crowns()[0]


def test_file():
    for name, make in SCENES.items():
        for what, mode, kw in MOVES:
            P, k = make(); drag(P, k, mode, **kw); n0 = held(P); pl = plane_key(k)
            Q, j = read_again(P); was = positions(Q, j); sync(Q)
            check(f'{name}: {what} 뒤 다시 읽기: 그대로', plane_key(j) == pl and held(Q) == n0 and off(Q, j, was, np.eye(4)) < 1e-9)
            _c, a, b = inner(Q, j); a.pos.y += 0.3; markAnchorsDirty(Q, [a]); sync(Q)
            check(f'{name}: {what} 뒤 다시 읽고 편집', b.pos.distanceTo(CT.mirrorIn(CT.symPlane(Q, j), a.pos)) < 1e-9 and plane_key(j) == pl)
    # the head's center is another one: a project without a head opened again, another head
    for how in ('다시 읽기', '세션 안에서'):
        for own in (False, True):
            P, k = ref(head=False); n0 = held(P)
            if own:
                drag(P, k, 'rotate', axis=Z, deg=20)
            was = positions(P, k); P.S.center.x += 0.7
            if how == '다시 읽기':
                P, k = read_again(P); check(f'머리 중심이 바뀐 뒤 읽자마자 크라운의 면{", 돌린 크라운" if own else ""}', symmetric(P, k) < 1e-9, plane_key(k))
            _c, a, b = inner(P, k); a.pos.y += 0.3; was[a.id][1] += 0.3; markAnchorsDirty(P, [a]); sync(P)
            was[b.id] = np.array(CT.mirrorIn(CT.symPlane(P, k), a.pos).toArray())
            check(f'머리 중심이 바뀜, {how}{", 돌린 크라운" if own else ""}: 크라운은 그대로', held(P) == n0 and off(P, k, was, np.eye(4)) < 1e-6 and plane_key(k) is not None, f'{held(P)}/{n0}, {off(P, k, was, np.eye(4)):.1e}, {plane_key(k)}')


def test_bad_plane():
    for bad in (None, 'x', 3, [], [1, 0, 0], [1, 0, 0, 0, 0], [0, 0, 0, 1], [1, 0, 0, None], ['1', 0, 0, 0], [float('nan'), 0, 0, 1], [1, 0, 0, float('inf')], [1e308, 1e308, 0, 0], [10 ** 400, 0, 0, 0], [True, 0, 0, 0], {'a': 1}):
        P, k = ref(); k.p = {**k.p, 'sym': {**k.p['sym'], 'plane': bad}}; n0 = held(P); was = positions(P, k)
        try:
            CT.recordSym(P); sync(P); ok = CT.symPlane(P, k) == (1.0, 0.0, 0.0, P.S.center.x) and off(P, k, was, np.eye(4)) == 0
            drag(P, k, 'rotate', deg=20); CT.crownSymOff(P, k); CT.crownMakeSymmetric(P, Selection([], []), k, 1)
        except Exception as e:
            ok = False; bad = f'{bad} {e!r}'
        check(f'잘못된 면 {str(bad)[:40]}: 머리 중심', ok and held(P) == n0)
    P, k = ref(); k.p = {**k.p, 'sym': {**k.p['sym'], 'plane': [-2.0, 0, 0, -2 * P.S.center.x]}}
    check('길이·방향이 다른 면은 같은 면으로 읽음', CT.symPlane(P, k)[:3] == (1.0, 0.0, 0.0))


def test_partial():
    for name, make in SCENES.items():
        # the parting line and some curves, not the lower connector
        P, k = make(); n0 = held(P); part = P.items[k.part]
        some = list({a.id: a for c in [part] + [r['c'] for r in CR.crownCurves(P, k)][:4] for a in c.anchors}.values())
        size = 0.05 * P.items[k.low].arc[-1]; said = []
        drag(P, k, 'translate', 4, (size, 0, 0), anchors=some, said=said)
        check(f'{name}: Parting line과 커브 일부만 X로: 끝이 붙어 있음', held(P) == n0 and plane_key(k) is None and not said, f'{held(P)}/{n0} {said}')
        # a middle anchor dragged sideways by almost nothing, again and again
        P, k = make(); m = next(a for a in part.anchors if a.att is None); m = P.anchors[m.id]
        for _ in range(200):
            m.pos.x += P.S.scale * 3e-8; markAnchorsDirty(P, [m]); sync(P)
        _c, a, _b = inner(P, k); q = a.pos.clone()
        for _ in range(200):
            a.pos.z += P.S.scale * 3e-8; markAnchorsDirty(P, [a]); sync(P)
        check(f'{name}: 아주 느린 드래그에도 면은 그대로', plane_key(k) is None and symmetric(P, k) < 1e-9 and a.pos.distanceTo(q) > P.S.scale * 5e-6)


def some_cases(P, k):
    """a selection of the crown's free anchors that is not the whole crown"""
    free = [a for a in all_anchors(P, k) if a.att is None]; mid = set(k.p['sym']['mid']); part = P.items[k.part].anchors
    m = next(a for a in part if a.att is None); x = next(a for a in free if a.id not in mid)
    return {'가운데를 모두 뺌': [a for a in free if a.id not in mid], '가운데 1개만 뺌': [a for a in free if a is not m],
            '짝 1개만 뺌': [a for a in free if a is not x], '앵커 2개': [x, next(a for a in free if a.id not in mid and a is not x and [x.id, a.id] not in k.p['sym']['pairs'] and [a.id, x.id] not in k.p['sym']['pairs'])]}


def test_slow_partial():
    """some anchors dragged: the plane and the anchors left behind stay, whatever the length of one step is"""
    for own in (False, True):
        P, k = ref()
        for what in some_cases(P, k):
            bad = []
            for step in (2e-5, 4.5e-5, 6e-5, 8e-5, 9.5e-5, 1.2e-4, 3e-4, 1e-3):
                for mode in ('translate', 'rotate'):
                    P, k = ref()
                    if own:
                        drag(P, k, 'rotate', axis=Z, deg=20)
                    pl = plane_key(k); A = some_cases(P, k)[what]; took = {a.id for a in A}; was = positions(P, k); f = P.S.scale * step * 40
                    pm = {x: y for p in k.p['sym']['pairs'] for x, y in (p, p[::-1])}
                    drag(P, k, mode, 40, t=(f, 0, 0), axis=Y, deg=np.degrees(step * 40), anchors=A)
                    left = max((np.abs(p - was[i]).max() for i, p in positions(P, k).items() if i not in took and pm.get(i) not in took and P.anchors[i].att is None), default=0.0)
                    if plane_key(k) != pl or left > 1e-9:
                        bad.append((mode, step, plane_key(k), left))
            check(f'느린 일부 드래그, {what}{", 돌린 크라운" if own else ""}: 면과 남은 앵커는 그대로', not bad, bad[:3])


def crown_item(P, k):
    """what the gizmo moves with the crown item selected (not its group)"""
    return list(edit.gizmoTargets(P, [k.id]).anchors)


def test_crown_item():
    """the crown item moved, with something of its group left behind: a curve detached from it, or a lock"""
    def detached(P, k, both):
        mid = set(k.p['sym']['mid']); r = [x['c'] for x in CR.crownCurves(P, k)]; c = next(c for c in r if all(a.id not in mid for a in c.anchors)); cs = [c]
        if both:
            _k, pm, m = CT._symCrowns(P)[0]; cs.append(CT._mirrorCurve(P, k, pm, m, c, r))
        for c in cs:
            a = next(a for a in c.anchors if a.att); CT.detachFromConnector(P, Selection([], []), a); a.pos.y += 2; markAnchorsDirty(P, [a])
        P.gen += 1; rebuild_dirty(P); sync(P)

    def uneven(P, k, _both):                                        # both of a pair moved, no longer each other's mirror; and a lock in the crown's group
        A = {a.id: a for a in all_anchors(P, k)}; low = {a.id for a in P.items[k.low].anchors}; x, y = next(p for p in k.p['sym']['pairs'] if p[0] not in low)
        drag(P, k, 'translate', t=(2, 0.5, 0), anchors=[A[x], A[y]])
        c = edit.makeCurve(P, k.parent); c.anchors = [edit.newAnchor(P, V3(5 + i, 120 - i, 20)) for i in range(4)]; c.dirty = True; P.gen += 1; rebuild_dirty(P); sync(P)
    for name, change, both in (('커브 하나를 뗌', detached, False), ('커브와 그 짝을 뗌', detached, True), ('비대칭 + 그룹 안의 락', uneven, False)):
        for what, mode, kw in (('X 0.5', 'translate', {'t': (0.5, 0, 0)}), ('Y 30°', 'rotate', {'axis': Y, 'deg': 30}), ('Z 5°', 'rotate', {'axis': Z, 'deg': 5}), ('Y 이동', 'translate', {'t': (0, 2, 0)}), ('균일 1.2', 'scale', {'s': (1.2,) * 3})):
            for n in (1, 5):
                P, k = ref(); change(P, k, both); n0 = held(P); A = crown_item(P, k); was = {a.id: np.array(a.pos.toArray()) for a in A}; step = CR.crownStep(P, k); g = P.items[k.parent]
                g.conv = {**(g.conv or {}), 'step': step}; d0 = CR.crownData(P, k); M = drag(P, k, mode, n, anchors=A, pivot=(3.0, 1.0, 2.0), **kw)
                if mode == 'scale':
                    g.conv = {**g.conv, 'step': step * 1.2}
                o = max(np.abs(through(M, p[None])[0] - np.array(P.anchors[i].pos.toArray())).max() for i, p in was.items()); e = same_mesh(P, k, d0, M)
                check(f'크라운 아이템 이동, {name}: {what}, {n}단계', held(P) == n0 and o < 1e-6 and e < 1e-6 and len(A) < len(edit.gizmoTargets(P, [k.parent]).anchors) and (plane_key(k) is None) == (what == 'Y 이동'), f'붙은 끝 {held(P)}/{n0}, 앵커 {o:.1e}, 메시 {e:.1e}, plane {plane_key(k)}')
    P, k = ref(); detached(P, k, False); was = positions(P, k); A = crown_item(P, k); m = next(a for a in P.items[k.part].anchors if a.att is None)
    drag(P, k, 'translate', 40, (P.S.scale * 3e-3, 0, 0), anchors=[a for a in A if a is not m])
    check('크라운 아이템에서 가운데 1개를 뺀 드래그: 면은 그대로', plane_key(k) is None and np.abs(positions(P, k)[m.id] - was[m.id]).max() < 1e-9)


def test_detached_root():
    """a crown curve taken off both connectors, the root of its mirror moved, then the whole crown: its old root, on the
    lower connector only, is that root's pair still"""
    def scene():
        P, k = ref(); mid = set(k.p['sym']['mid']); pm = {x: y for p in k.p['sym']['pairs'] for x, y in (p, p[::-1])}; s = Selection([], [])
        c, a = next((r['c'], a) for r in CR.crownCurves(P, k) for a in [r['c'].anchors[-1 if r['rev'] else 0]] if a.id in pm and not mid.intersection(x.id for x in r['c'].anchors))
        for x in (next(x for x in c.anchors if x.att), a):
            CT.detachFromConnector(P, s, x); rebuild_dirty(P); sync(P)
        return P, k, c, a, P.anchors[pm[a.id]]
    P, k, c, a, b = scene(); alone = [h for h in P.curves() if any(x is a for x in h.anchors)]; said = []
    b.pos.add(V3(0.6, -0.4, 0.3)); markAnchorsDirty(P, [b]); CT.crownSymSync(P, said)
    check('뗀 커브의 뿌리(아래 커넥터에만 있음)는 짝을 따라옴', [h.id for h in alone] == [k.low] and a.pos.distanceTo(CT.mirrorIn(CT.symPlane(P, k), b.pos)) < 1e-9 and not said, f'{[h.name for h in alone]} {said}')
    # an anchor whose pair is gone, or that never had one, still says so
    edit.deleteItem(P, c.id); rebuild_dirty(P); CT.crownSymSync(P); r = next(r['c'] for r in CR.crownCurves(P, k) if any(x is b for x in r['c'].anchors))
    x = next(x for x in r.anchors if x is not b and x.att is None); said = []; x.pos.y += 1; markAnchorsDirty(P, [x]); CT.crownSymSync(P, said)
    check('짝 커브를 지운 커브의 앵커: 짝이 없다는 알림', said == [CT.NO_MIRROR], said)
    P, k = spare(); pm = {i for p in k.p['sym']['pairs'] for i in p} | set(k.p['sym']['mid']); x = next(a for a in all_anchors(P, k) if a.att is None and a.id not in pm); said = []
    x.pos.y += 1; markAnchorsDirty(P, [x]); CT.crownSymSync(P, said); check('추가한 커브의 앵커: 짝이 없다는 알림', said == [CT.NO_MIRROR], said)
    for how in ('그룹', '크라운 아이템'):
        for what, mode, kw in (('X 1', 'translate', {'t': (1, 0, 0)}), ('Y 이동', 'translate', {'t': (0, 1, 0)}), ('Z 10°', 'rotate', {'axis': Z, 'deg': 10})):
            for n in (1, 5, 10):
                P, k, _c, _a, b = scene(); drag(P, k, 'translate', 3, (0.6, -0.4, 0.3), anchors=[b]); n0 = held(P); d0 = CR.crownData(P, k)
                A = crown_item(P, k) if how == '크라운 아이템' else all_anchors(P, k); was = {a.id: np.array(a.pos.toArray()) for a in A}; M = drag(P, k, mode, n, anchors=A, **kw)
                o = max(np.abs(through(M, p[None])[0] - np.array(P.anchors[i].pos.toArray())).max() for i, p in was.items()); e = same_mesh(P, k, d0, M)
                check(f'커브 하나를 완전히 떼고 짝의 뿌리를 옮긴 크라운, {how}: {what}, {n}단계', held(P) == n0 and o < 1e-6 and e < 1e-6 and symmetric(P, k) < 1e-6 and (plane_key(k) is None) == (what == 'Y 이동'), f'붙은 끝 {held(P)}/{n0}, 앵커 {o:.1e}, 메시 {e:.1e}, plane {plane_key(k)}')


def test_shared_middle():
    """two crowns with a middle anchor in common (an end of one parting line welded to the other's, then Mirror Again)"""
    for what, mode, kw in (('Y 20°', 'rotate', {'axis': Y, 'deg': 20}), ('Z 5°', 'rotate', {'axis': Z, 'deg': 5}), ('X 1', 'translate', {'t': (1, 0, 0)})):
        for who in ('첫 크라운만', '둘 다'):
            P, k = ref(); k2, _msg = CT.createCrown(P, Selection([], []), sym=True); rebuild_dirty(P); B = all_anchors(P, k2)
            for a in B:
                a.pos.add(V3(0, -3, -12))
            markAnchorsDirty(P, B); CT.crownMakeSymmetric(P, Selection([], []), k2, 1); rebuild_dirty(P); sync(P)
            a, b = min(((x, y) for x in (P.items[k.part].anchors[i] for i in (0, -1)) for y in (P.items[k2.part].anchors[i] for i in (0, -1))), key=lambda q: q[0].pos.distanceTo(q[1].pos))
            weld.weld(P, a, b); rebuild_dirty(P); sync(P); CT.crownMakeSymmetric(P, Selection([], []), k, 1); rebuild_dirty(P); sync(P)
            both = all(b.id in j.p['sym']['mid'] for j in (k, k2)); A = list(edit.gizmoTargets(P, [k.parent] if who == '첫 크라운만' else [k.parent, k2.parent]).anchors); n0 = held(P); was = {x.id: np.array(x.pos.toArray()) for x in A}
            M = drag(P, k, mode, 5, anchors=A, **kw); c = edit.makeCurve(P, None); c.anchors = [edit.newAnchor(P, V3(60, 10 * i, 0)) for i in range(3)]; c.dirty = True; rebuild_dirty(P); sync(P)
            o = max(np.abs(through(M, p[None])[0] - np.array(P.anchors[i].pos.toArray())).max() for i, p in was.items()); q = {**positions(P, k), **positions(P, k2)}
            for _ in range(30):
                c.anchors[1].pos.x += 0.01; markAnchorsDirty(P, [c.anchors[1]]); sync(P)
            e = max(np.abs(p - q[i]).max() for i, p in {**positions(P, k), **positions(P, k2)}.items())
            check(f'가운데 앵커를 함께 쓰는 두 크라운, {who} {what}: 그 뒤 관계없는 편집 30번에 그대로', both and held(P) == n0 and o < 1e-6 and e == 0 and symmetric(P, k) < 1e-6, f'이동 {o:.1e}, 그 뒤 {e:.1e}, 붙은 끝 {held(P)}/{n0}, plane {plane_key(k)} {plane_key(k2)}')


def test_not_quite_even():
    """the crown item of a very slightly asymmetric crown moved again and again, a lock of its group left behind: the
    plane goes by the move itself, not by the average of the pairs"""
    for d in (1e-4, 5e-4, 5e-3):
        P, k = ref(); A = {a.id: a for a in all_anchors(P, k)}; low = {a.id for a in P.items[k.low].anchors}; x, y = next(p for p in k.p['sym']['pairs'] if p[0] not in low)
        drag(P, k, 'translate', t=(d, d / 2, 0), anchors=[A[x], A[y]]); c = edit.makeCurve(P, k.parent); c.anchors = [edit.newAnchor(P, V3(5 + i, 120 - i, 20)) for i in range(4)]; c.dirty = True; P.gen += 1; rebuild_dirty(P); sync(P)
        C = crown_item(P, k); was = {a.id: np.array(a.pos.toArray()) for a in C}; T = np.eye(4); worst = 0.0
        for j in range(30):
            T = drag(P, k, *(('translate', 5, (1 - j % 2 * 2, 0, 0)) if j % 3 else ('rotate', 5)), axis=Z, deg=10 - j % 2 * 20, anchors=C) @ T
            worst = max(worst, max(np.abs(through(T, p[None])[0] - np.array(P.anchors[i].pos.toArray())).max() for i, p in was.items()))
        check(f'{d:g}만큼 비대칭인 크라운 아이템, 30번 이동: 어긋나지 않음', worst < 1e-9 * P.S.scale, f'{worst:.1e}')
    # a selection that leaves out only what has no pair: the crown is moved whole (CHANGELOG)
    P, k = spare(); pm = {i for p in k.p['sym']['pairs'] for i in p} | set(k.p['sym']['mid']); A = all_anchors(P, k); lone = [a for a in A if a.att is None and a.id not in pm]; n0 = held(P)
    drag(P, k, 'translate', 5, (1, 0, 0), anchors=[a for a in A if a is not lone[0]])
    check('짝 없는 앵커 하나만 뺀 드래그: 면이 함께 감', lone and plane_key(k) == [1.0, 0.0, 0.0, P.S.center.x + 1] and held(P) == n0, plane_key(k))


def test_small_steps():
    """a slow move of the whole crown: each step well under a millionth of the model"""
    for mode, kw in (('translate', {'t': (1e-7, 0, 0)}), ('rotate', {'axis': Z, 'deg': 1e-7}), ('scale', {'s': (1 + 1e-7,) * 3})):
        P, k = ref(); was = positions(P, k); A = all_anchors(P, k); piv = (P.S.center.x + 0.5 * P.S.scale, 0, 0); T = np.eye(4); pair = next(p for p in k.p['sym']['pairs'] if p[0] in was)
        drag(P, k, 'translate', anchors=[a for a in A if a.id in pair], t=(0.2, 0.1, 0)); was = positions(P, k)   # (not quite symmetric: only the move as one body tells)
        for _ in range(100):
            T = drag(P, k, mode, pivot=piv, **{key: tuple(x * P.S.scale for x in v) if key == 't' else v for key, v in kw.items()}) @ T
        check(f'아주 느린 전체 이동 ({mode}): 뒤처지지 않음', off(P, k, was, T) < 1e-9 * P.S.scale and plane_key(k) is not None, f'{off(P, k, was, T):.1e} {plane_key(k)}')


def test_not_finite():
    for bad in (float('nan'), float('inf'), 1e200):
        for some in (False, True):
            P, k = ref(); A = all_anchors(P, k)
            for a in A[:3] if some else A:
                a.pos.x = bad
            markAnchorsDirty(P, A)
            try:
                CT.crownSymSync(P, []); ok = plane_key(k) is None; why = plane_key(k)
            except Exception as e:
                ok = False; why = repr(e)
            check(f'좌표 {bad}{", 앵커 셋" if some else ""}: 오류 없고 면은 그대로', ok, why)


def test_near_home():
    """Mirror Again and Symmetric: a crown all but at the head's center mirrors across it, one further off across its own plane"""
    for how in ('Mirror Again', '끄고 켜기'):
        for f, home in ((0.0, True), (0.9e-3, True), (1.2e-3, False), (0.05, False)):
            P, k = ref(); L = P.items[k.low].arc[-1]; n0 = held(P); drag(P, k, 'translate', t=(0.5 * L, 0, 0)); drag(P, k, 'translate', 3, t=((f - 0.5) * L + 1e-5, 0, 0)); had = plane_key(k)
            if how != 'Mirror Again':
                CT.crownSymOff(P, k)
            CT.crownMakeSymmetric(P, Selection([], []), k, 1); rebuild_dirty(P); sync(P); x = [a.pos.x for a in P.items[k.part].anchors if a.att is None]
            check(f'{how}, 머리 중심에서 커넥터 길이의 {f:.2%}: {"머리 중심" if home else "크라운의 면"}', had and (plane_key(k) is None) == home and held(P) == n0 and symmetric(P, k) < 1e-9
                  and (not home or all(v == P.S.center.x for v in x)), f'{had} -> {plane_key(k)}')
    P, k = ref(); drag(P, k, 'rotate', axis=Z, deg=3); pl = plane_key(k); CT.crownMakeSymmetric(P, Selection([], []), k, 1)
    check('Mirror Again, Z 3° 돌린 크라운: 크라운의 면', plane_key(k) == pl and pl)
    # further off, back to the head's center: Symmetry Off, moved back, on again (docs/tools.md)
    P, k = ref(); L = P.items[k.low].arc[-1]; n0 = held(P); drag(P, k, 'rotate', axis=Z, deg=8); drag(P, k, 'translate', t=(0.2 * L, 0, 0)); CT.crownSymOff(P, k)
    drag(P, k, 'rotate', axis=Z, deg=-7.8); drag(P, k, 'translate', t=(P.S.center.x + 0.003 * L - np.mean([a.pos.x for a in P.items[k.part].anchors]), 0, 0)); CT.crownMakeSymmetric(P, Selection([], []), k, 1); rebuild_dirty(P); sync(P)
    check('멀리 옮긴 크라운: 끄고 가운데로 옮긴 뒤 켜면 머리 중심', plane_key(k) is None and symmetric(P, k) < 1e-9 and held(P) == n0 and all(a.pos.x == P.S.center.x for a in P.items[k.part].anchors if a.att is None), f'{plane_key(k)} {held(P)}/{n0}')


def test_mid_in_a_pair():
    """an anchor both in a pair and in the middle (a weld onto a middle curve): recorded as fork.43 does, before the pull"""
    P, k = ref(); x, y = k.p['sym']['pairs'][2]; k.p = {**k.p, 'sym': {**k.p['sym'], 'mid': [*k.p['sym']['mid'], x]}}; k.sym_last = None; A = {a.id: a for a in all_anchors(P, k)}
    sync(P); before = k.sym_last[x].x
    check('짝이면서 가운데인 앵커: 당기기 전 위치를 기록', A[x].pos.x == P.S.center.x and abs(before - P.S.center.x) > 1e-3)
    sync(P); check('짝이면서 가운데인 앵커: 다음 동기화에 짝이 따라옴', abs(A[y].pos.x - P.S.center.x) < 1e-9 and plane_key(k) is None, A[y].pos.x)


def test_migrate():
    """Migrate Hair: the pairs and the middle anchors under their new ids, so that the crown is symmetric there too"""
    fits = {'맞춤 없음': None, '맞춤 2.5배': {'k': 2.5, 'from': V3(0, 2, 3), 'to': V3(-4, 5, 0.5)}}
    for name, make in SCENES.items():
        for what, mode, kw in (('제자리', None, {}), *MOVES):
            for fname, fit in fits.items():
                for uid in (1, 40, 5000):                           # (new ids over the old ones, or clear of them)
                    P, k = make()
                    if mode:
                        drag(P, k, mode, **kw)
                    n0 = held(P); D = json.loads(json.dumps(IO.project_to_dict(P))); D0 = json.dumps(D); label = f'{name}, {what}, {fname}, uid {uid}: Migrate Hair'
                    T = edit.new_project(); T.uid = max(T.uid, uid); r = migrate.migrateData(T, D, 'src', fit=fit); j = T.crowns()[0]; rebuild_dirty(T)
                    f = (lambda p: p) if fit is None else lambda p: V3(*((x - a) * fit['k'] + b for x, a, b in zip(p.toArray(), fit['from'].toArray(), fit['to'].toArray())))
                    rows = lambda Q, c: [a for h in [Q.items[c.part], Q.items[c.low]] + [Q.items[i] for i in Q.items[c.parent].children if Q.items[i].type == 'curve' and i not in (c.part, c.low)] for a in h.anchors]
                    want = [f(a.pos) for a in rows(P, k)]; sync(T); got = rows(T, j); ids = {a.id for a in got}; back = {a.id: b.id for a, b in zip(rows(P, k), got)}; sy = j.p['sym']; there = {a.id for a in rows(P, k)}
                    e = max(p.distanceTo(a.pos) for p, a in zip(want, got))
                    check(f'{label}: 쌍·가운데·모양', r.ok and json.dumps(D) == D0 and sy['pairs'] == [[back[x], back[y]] for x, y in k.p['sym']['pairs'] if x in there and y in there] and sy['mid'] == [back[i] for i in k.p['sym']['mid'] if i in there]
                          and len(sy['pairs']) > 2 and len(sy['mid']) > 2 and ids.issuperset(i for p in sy['pairs'] for i in p) and e < 1e-9 * max(1, T.S.scale) and held(T) == n0 and symmetric(T, j) < 1e-9 * max(1, T.S.scale), f'쌍 {len(sy["pairs"])}, 가운데 {len(sy["mid"])}, 모양 {e:.1e}, 붙은 끝 {held(T)}/{n0}, 대칭 {symmetric(T, j):.1e}')
                    _c, a, b = inner(T, j); a.pos.add(V3(0.2, 0.3, -0.1)); markAnchorsDirty(T, [a]); sync(T); e = b.pos.distanceTo(CT.mirrorIn(CT.symPlane(T, j), a.pos))
                    was = positions(T, j); M = drag(T, j, 'rotate', 3, axis=Z, deg=10); o = off(T, j, was, M)
                    check(f'{label}: 한쪽 편집에 짝이 따라오고, 전체 이동에 면이 따라옴', e < 1e-9 * max(1, T.S.scale) and o < 1e-6 and symmetric(T, j) < 1e-6 and held(T) == n0, f'{e:.1e} {o:.1e}')
                    CT.crownMakeSymmetric(T, Selection([], []), j, 1); rebuild_dirty(T); sync(T); part = {a.id for a in T.items[j.part].anchors}; now = positions(T, j)
                    check(f'{label}: 그 뒤 Mirror Again에 Parting line은 제자리', max(np.abs(now[i] - through(M, was[i][None])[0]).max() for i in part) < 1e-6)
    # not quite symmetric, into a project with another center
    P, k = ref(); drag(P, k, 'translate', t=(2, 0.5, 0), anchors=[a for a in all_anchors(P, k) if a.id in k.p['sym']['pairs'][2]]); D = json.loads(json.dumps(IO.project_to_dict(P)))
    T, _t = ref(head=False); T.S.center.x += 7; T.head = P; was = [a.pos.clone() for a in all_anchors(P, k)]
    r = migrate.migrateData(T, D, 'src'); j = T.crowns()[-1]; T.head = None; rebuild_dirty(T); sync(T)
    check('Migrate Hair: 비대칭 크라운, 다른 머리 중심: 모양 유지', r.ok and max(p.distanceTo(a.pos) for p, a in zip(was, all_anchors(T, j))) < 1e-9 and plane_key(j) == [1.0, 0.0, 0.0, 0.0], plane_key(j))
    # an anchor that did not come in, and values that are no pairs
    for pairs, mid in (([[1, 10 ** 9]], [10 ** 9]), ([[1], 3, None, [[1], 2], {'a': 1}], [[1], None, {}]), ('x', 5), (None, None)):
        P, k = ref(); D = json.loads(json.dumps(IO.project_to_dict(P))); o = next(o for o in D['items'] if o.get('type') == 'crown'); keep = o['p']['sym']['pairs'][0]
        o['p']['sym']['pairs'] = [*pairs, keep] if isinstance(pairs, list) else pairs; o['p']['sym']['mid'] = mid; T = edit.new_project(); r = migrate.migrateData(T, D, 'src'); ids = {a.id for a in all_anchors(T, T.crowns()[0])} if r.ok else set(); sy = T.crowns()[0].p['sym'] if r.ok else {}
        check(f'Migrate Hair: 잘못된 쌍 {str(pairs)[:30]}: 빼고 읽음', r.ok and len(sy['pairs']) == isinstance(pairs, list) and all(ids.issuperset(p) for p in sy['pairs']) and sy['mid'] == [], r.msg)


def test_other_readers():
    P, k = ref(); mesh = conversion.crownSignature(P, k)
    k.p = {**k.p, 'sym': {**k.p['sym'], 'plane': [0.0, 1.0, 0.0, 3.0]}}
    check('메시 서명은 면을 보지 않음', conversion.crownSignature(P, k) == mesh)
    P, k = ref(); drag(P, k, 'rotate', axis=(0.6, 0.48, 0.64), deg=33.0); A = positions(P, k); own = CT.symPlane(P, k)
    D = json.loads(json.dumps(IO.project_to_dict(P))); T = edit.new_project()
    r = migrate.migrateData(T, D, 'src', fit={'k': 2.5, 'from': V3(1, 2, 3), 'to': V3(-4, 5, 0.5)}); j = T.crowns()[0]
    mids = [V3(*((A[i] - (1, 2, 3)) * 2.5 + (-4, 5, 0.5))) for i in k.p['sym']['mid']]
    got = CT.symPlane(T, j); there = [min(all_anchors(T, j), key=lambda a: a.pos.distanceTo(p)).pos for p in mids]
    check('Migrate Hair: 면도 같은 맞춤으로 옮김', r.ok and max(p.distanceTo(q) for p, q in zip(mids, there)) < 1e-9 and max(abs(CT.planeDist(got, p)) for p in there) < 1e-6
          and max(abs(x - y) for x, y in zip(got[:3], own[:3])) < 1e-12, f'{max(p.distanceTo(q) for p, q in zip(mids, there)):.1e} {max(abs(CT.planeDist(got, p)) for p in there):.1e} {got} {own}')
    text = symmetry.crownLooseText(2, 1, symmetric=True, own=True)
    check('Apply Symmetry 문구: 크라운의 면이 왜 다른지 단정하지 않음', 'mirror plane of its own' in text and 'moved' not in text and 'turned' not in text, text)
    P, k = ref(); drag(P, k, 'rotate', deg=20); pl = plane_key(k); n0 = held(P); duplicate.duplicateSelection(P, [k.parent], []); rebuild_dirty(P); sync(P); two = P.crowns()
    check('Shift+D: 복사본은 전과 같이 대칭 없음, 원본은 면 유지', len(two) == 2 and plane_key(k) == pl and [x.p.get('sym') for x in two if x is not k] == [None] and held(P) == 2 * n0, f'{held(P)}/{2 * n0}')
    P, k = ref(); drag(P, k, 'rotate', deg=180); check('Y 180°: 저장된 면 없음', plane_key(k) is None)
    P, k = ref(); drag(P, k, 'rotate', 12, axis=Z, deg=120)
    A = {a.id: a for a in all_anchors(P, k)}; sy = k.p['sym']
    check('Z 120°: 법선은 +X 쪽, 이름은 본이 된 쪽', sy['plane'][0] > 0 and sy['master'] == (1 if CT.planeDist(CT.symPlane(P, k), A[sy['pairs'][0][0]].pos) > 0 else -1) == -1)
    P, k = ref(); drag(P, k, 'rotate', deg=20); k.p = json.loads(json.dumps(k.p)); from_file = CT.symPlane(P, k)
    check('JSON을 거쳐도 같은 면', list(from_file) == k.p['sym']['plane'])


def test_same_as_43():
    if not BASE:
        print('SKIP fork.43과 비교: HM_BASE 없음')
        return
    r = subprocess.run([sys.executable, '-X', 'utf8', os.path.abspath(__file__), '--dump', BASE], capture_output=True, text=True, encoding='utf-8')
    base = json.loads(r.stdout) if r.returncode == 0 else {}
    now = dumps(); diff = [n for n in now if now[n] != base.get(n)]
    check(f'일부 편집·면 안 이동 {len(now)}개: fork.43과 비트까지 같음', now and not diff, f'{diff[:6]} {r.stderr[-300:]}')


if DUMP:
    print(json.dumps(dumps()))
    sys.exit(0)
for fn in (test_rigid, test_scale, test_there_and_back, test_edits_after, test_mirror_again, test_esc, test_file, test_bad_plane, test_partial, test_slow_partial, test_crown_item, test_detached_root, test_shared_middle, test_not_quite_even, test_small_steps, test_not_finite, test_near_home, test_mid_in_a_pair, test_migrate, test_other_readers, test_same_as_43):
    try:
        fn()
    except Exception:
        import traceback
        check(f'{fn.__name__} 실행', False, traceback.format_exc())
fails = [n for ok, n in RESULTS if not ok]
print(f'SUMMARY 통과 {len(RESULTS) - len(fails)} / 실패 {len(fails)}', fails[:20])
sys.exit(1 if fails or not RESULTS else 0)
