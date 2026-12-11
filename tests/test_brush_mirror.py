# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.14: unit tests of the anchor Brush's Mirror (core/anchorbrush.py mirrorMap,
# partnerOf, mirrorFollow, mirrorCursor; startStroke / moveStroke / smoothStep with a MirrorMap). Pure Python, no bpy:
#   "<Blender 5.3>/5.3/python/bin/python.exe" -X utf8 tests/test_brush_mirror.py
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import anchorbrush as AB, curves as CM, edit      # noqa: E402
from hairmesh.core.raycast import Ray                               # noqa: E402
from hairmesh.core.vec3 import V3                                   # noqa: E402
from hairmesh.core.walls import makeSurface                         # noqa: E402

RESULTS = []
EPS = 1e-9


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('PASS' if ok else 'FAIL', name, '|', detail, flush=True)


# a front orthographic view: 10 px per unit, the origin at (200, 200), the camera looking down -Z
K = 10.0; O = 200.0


def screen(p):
    return (O + K * p.x, O + K * p.y, 0.5)


def ray(m):
    return Ray(V3((m[0] - O) / K, (m[1] - O) / K, 100), V3(0, 0, -1))


VIEW = AB.BrushView(screen, ray, V3(0, 0, -1), V3(0, 0, 100), 400, None, 40.0)


def px(x, y):
    return (O + K * x, O + K * y)


def curve(P, pts):
    c = edit.makeCurve(P, None)
    for p in pts:
        c.anchors.append(edit.newAnchor(P, V3(*p)))
    c.dirty = True; P.gen += 1
    return c


def pos(a):
    return (a.pos.x, a.pos.y, a.pos.z)


def close(p, q, eps=1e-6):
    return all(abs(u - v) <= eps for u, v in zip(p, q))


def mirrored(a, b, eps=1e-6):
    return abs(a.pos.x + b.pos.x) <= eps and abs(a.pos.y - b.pos.y) <= eps and abs(a.pos.z - b.pos.z) <= eps


def scene():
    P = edit.new_project()
    P.S.scale = 100.0; P.S.center = V3(0, 0, 0)
    R = curve(P, [(5, 0, 0), (5.3, 1, 0), (5, 2, 0)])
    L = curve(P, [(-5, 0, 0), (-5.3, 1, 0), (-5, 2, 0)])
    M = curve(P, [(0, 0, 0), (0.1, 1, 0), (0, 2, 0)])                # (0.1 off the plane: its image 0.2 away, within the tolerance 0.5)
    lone = curve(P, [(8, 10, 0), (8, 11, 0)])
    near = curve(P, [(12, 20, 0)]); nearm = curve(P, [(-12.4, 20, 0)])   # (0.4 off the mirror spot: a partner)
    far = curve(P, [(15, 30, 0)]); farm = curve(P, [(-15.6, 30, 0)])     # (0.6 off: none)
    return P, R, L, M, lone, near, nearm, far, farm


# ---- the partners ----
P, R, L, M, lone, near, nearm, far, farm = scene()
check('mirrorTol = S.scale * 0.005', abs(AB.mirrorTol(P) - 0.5) < EPS, AB.mirrorTol(P))
mm = AB.mirrorMap(P, 'x')
check('R ↔ L 짝', all(AB.partnerOf(mm, a) is b and AB.partnerOf(mm, b) is a for a, b in zip(R.anchors, L.anchors)))
check('대칭면 위 앵커(0.1 벗어남 포함)는 자기 자신', all(AB.partnerOf(mm, a) is a for a in M.anchors))
check('짝 없는 앵커는 None', all(AB.partnerOf(mm, a) is None for a in lone.anchors))
check('허용 거리(0.5) 안 0.4 어긋남은 짝', AB.partnerOf(mm, near.anchors[0]) is nearm.anchors[0])
check('허용 거리 밖 0.6 어긋남은 짝 아님', AB.partnerOf(mm, far.anchors[0]) is None and AB.partnerOf(mm, farm.anchors[0]) is None)
ring = curve(P, [(-8, 10, 0), (-8, 11, 0)]); ring.ring = 'disc'
mm2 = AB.mirrorMap(P, 'x')
check('NURBS 디스크 링 앵커는 짝 후보 아님', all(AB.partnerOf(mm2, a) is None for a in lone.anchors) and all(AB.partnerOf(mm2, a) is None for a in ring.anchors))
Py = edit.new_project(); Py.S.scale = 100.0; Py.S.center = V3(0, 50, 0)
up = curve(Py, [(1, 60, 2)]); dn = curve(Py, [(1, 40, 2)])
mmy = AB.mirrorMap(Py, 'y')
check('축 Y: 중심(50) 기준 위아래 짝', AB.partnerOf(mmy, up.anchors[0]) is dn.anchors[0] and abs(mmy.c0 - 50) < EPS)
check('축 Y: X 기준이면 짝 아님', AB.partnerOf(AB.mirrorMap(Py, 'x'), up.anchors[0]) is None)


# ---- near the plane (review C1-C3): two anchors just either side are a pair; a plane anchor is nobody's partner;
# pairs are mutual ----
Pn = edit.new_project(); Pn.S.scale = 100.0; Pn.S.center = V3(0, 0, 0)
r0 = curve(Pn, [(0.2, 0, 0)]).anchors[0]; l0 = curve(Pn, [(-0.2, 0, 0)]).anchors[0]
on = curve(Pn, [(0, 10, 0)]).anchors[0]; off = curve(Pn, [(0.3, 10, 0)]).anchors[0]
a1 = curve(Pn, [(5, 20, 0)]).anchors[0]; a2 = curve(Pn, [(5.2, 20, 0)]).anchors[0]; bb = curve(Pn, [(-5.1, 20, 0)]).anchors[0]
mmn = AB.mirrorMap(Pn, 'x')
check('면에서 ±0.2 두 앵커는 서로 짝(면 위 아님)', AB.partnerOf(mmn, r0) is l0 and AB.partnerOf(mmn, l0) is r0)
check('면 위 앵커는 자기 자신, 옆 0.3 앵커의 짝 아님', AB.partnerOf(mmn, on) is on and AB.partnerOf(mmn, off) is None, AB.partnerOf(mmn, off))
check('같은 짝 후보 둘: 서로 가장 가까운 하나만 짝', [AB.partnerOf(mmn, x) for x in (a1, a2)].count(bb) == 1 and AB.partnerOf(mmn, bb) in (a1, a2))
st = AB.startStroke(Pn, VIEW, px(0.2, 0), 'move', 3, 1.0, AB.SCREEN, [r0], set(), Pn.S.scale, 1, AB.mirrorMap(Pn, 'x'))
AB.moveStroke(Pn, VIEW, px(0.2, 3), st)
check('면 근처 쌍: R0 위로 3 → L0도 위로 3', close(pos(l0), (-0.2, 3, 0)), pos(l0))
st = AB.startStroke(Pn, VIEW, px(0.3, 10), 'move', 3, 1.0, AB.SCREEN, [off], set(), Pn.S.scale, 1, AB.mirrorMap(Pn, 'x'))
AB.moveStroke(Pn, VIEW, px(2.3, 10), st)
check('짝 없는 면 근처 앵커를 옮겨도 면 위 앵커 그대로', close(pos(on), (0, 10, 0)), pos(on))


# ---- a plain drag: the partner follows, mirrored ----
def drag(P, anchors, m0, d, R=5, hard=1.0, mirror=True, op='move', steps=4):
    mmap = AB.mirrorMap(P, 'x') if mirror else None
    st = AB.startStroke(P, VIEW, m0, op, R, hard, AB.SCREEN, anchors, set(), P.S.scale, 1, mmap)
    for k in range(1, steps + 1):
        AB.moveStroke(P, VIEW, (m0[0] + d[0] * k / steps, m0[1] + d[1] * k / steps), st)
    return st


P, R, L, M, lone, near, nearm, far, farm = scene()
before = {a: pos(a) for c in P.curves() for a in c.anchors}
for c in P.curves():
    c.dirty = False
st = drag(P, list(R.anchors), px(5.3, 1), (20, 10))                # (Affect: R alone; the circle catches R's middle anchor)
r1 = R.anchors[1]; l1 = L.anchors[1]
check('브러시 이동: R 가운데 +2, +1', close(pos(r1), (7.3, 2, 0)), pos(r1))
check('미러: L 가운데 -2, +1 (Affect 밖이어도)', close(pos(l1), (-7.3, 2, 0)), pos(l1))
check('나머지 앵커 그대로', all(close(pos(a), before[a]) for a in before if a not in (r1, l1)))
check('짝 커브가 dirty', L.dirty and R.dirty)
P, R, L, M, lone, near, nearm, far, farm = scene()
drag(P, list(R.anchors), px(5.3, 1), (20, 10), mirror=False)
check('Mirror 끔: L 그대로', close(pos(L.anchors[1]), (-5.3, 1, 0)), pos(L.anchors[1]))

# ---- both sides under the circle: a symmetric pair stays symmetric; the plane's anchors stay on the axis ----
P, R, L, M, lone, near, nearm, far, farm = scene()
everything = [a for c in (R, L, M) for a in c.anchors]
drag(P, everything, px(0, 1), (20, 15), R=100)
check('양쪽 모두 원 안: 쌍이 계속 대칭', all(mirrored(a, b) for a, b in zip(R.anchors, L.anchors)), [pos(a) for a in R.anchors + L.anchors])
check('양쪽 모두 원 안: 가로 이동은 상쇄, 세로 +1.5', close(pos(R.anchors[1]), (5.3, 2.5, 0)), pos(R.anchors[1]))
check('대칭면 위 앵커: X 그대로, Y만 이동', close(pos(M.anchors[1]), (0.1, 2.5, 0)) and close(pos(M.anchors[0]), (0, 1.5, 0)), [pos(a) for a in M.anchors])
P, R, L, M, lone, near, nearm, far, farm = scene()
drag(P, everything := [a for c in (R, L, M) for a in c.anchors], px(0, 1), (20, 15), R=100, mirror=False)
check('Mirror 끔: 모두 +2, +1.5 (기존 동작)', close(pos(M.anchors[0]), (2, 1.5, 0)) and close(pos(L.anchors[0]), (-3, 1.5, 0)))

# soft brush, one side: the partner gets the same weight's step
P, R, L, M, lone, near, nearm, far, farm = scene()
drag(P, list(R.anchors), px(5.3, 1), (0, 20), R=15, hard=0.0)
check('부드러운 브러시: 쌍마다 대칭', all(mirrored(a, b) for a, b in zip(R.anchors, L.anchors)), [pos(a) for a in R.anchors + L.anchors])
check('부드러운 브러시: 짝 없는 앵커 그대로', all(close(pos(a), p) for a, p in zip(lone.anchors, [(8, 10, 0), (8, 11, 0)])))

# ---- Shift+Alt smoothing ----
P, R, L, M, lone, near, nearm, far, farm = scene()
st = AB.startStroke(P, VIEW, px(5.3, 1), 'smooth', 30, 1.0, AB.SCREEN, list(R.anchors), set(), P.S.scale, 1, AB.mirrorMap(P, 'x'))
for _ in range(5):
    AB.moveStroke(P, VIEW, px(5.3, 1), st)
check('스무드: R 가운데가 이웃 쪽으로', R.anchors[1].pos.x < 5.3 - 1e-3, pos(R.anchors[1]))
check('스무드: L이 R의 거울', all(mirrored(a, b) for a, b in zip(R.anchors, L.anchors)), [pos(a) for a in L.anchors])

# ---- Shift+Ctrl inflate: a lock on each side ----
P = edit.new_project(); P.S.scale = 100.0; P.S.center = V3(0, 0, 0)
R1 = curve(P, [(5, 0, 0), (5, 1, 0), (5, 2, 0)]); R2 = curve(P, [(6, 0, 0), (6, 1, 0), (6, 2, 0)])
L1 = curve(P, [(-5, 0, 0), (-5, 1, 0), (-5, 2, 0)]); L2 = curve(P, [(-6, 0, 0), (-6, 1, 0), (-6, 2, 0)])
makeSurface(P, R1, R2); makeSurface(P, L1, L2)
CM.rebuild_dirty(P)
st = AB.startStroke(P, VIEW, px(5, 1), 'inflate', 5, 1.0, AB.SCREEN, list(R1.anchors) + list(R2.anchors), set(), P.S.scale, 1, AB.mirrorMap(P, 'x'))
for k in range(1, 5):
    AB.moveStroke(P, VIEW, (px(5, 1)[0] + 25 * k, px(5, 1)[1]), st)
check('부풀리기: R1 가운데가 바깥으로', R1.anchors[1].pos.x < 5 - 1e-3, pos(R1.anchors[1]))
check('부풀리기: L이 R의 거울', all(mirrored(a, b) for a, b in zip(R1.anchors + R2.anchors, L1.anchors + L2.anchors)), [pos(a) for a in L1.anchors])

# ---- the mirrored circle ----
check('미러 원: 커서 (5, 1) → 화면 (-5, 1)', AB.mirrorCursor(VIEW, px(5, 1), V3(0, 0, 0), 'x') == px(-5, 1), AB.mirrorCursor(VIEW, px(5, 1), V3(0, 0, 0), 'x'))
check('미러 원: 커서가 면 위면 None', AB.mirrorCursor(VIEW, px(0, 3), V3(0, 0, 0), 'x') is None)
check('미러 원: Z축(화면 깊이)은 같은 자리라 None', AB.mirrorCursor(VIEW, px(5, 1), V3(0, 0, 0), 'z') is None)

failed = [n for ok, n in RESULTS if not ok]
print(f'SUMMARY 통과 {len(RESULTS) - len(failed)} / 실패 {len(failed)}')
for n in failed:
    print('  failed:', n)
sys.exit(1 if failed else 0)
