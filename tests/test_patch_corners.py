# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.16: unit tests of Patch corner selection and toggling (core/patches.py, phase 3a:
# loopInfo, patchLoop, toggleCornerIds, sidesOf(corners=...), defaultCounts, makePatch(corners=...), toggleCorner).
#   "<Blender 5.3>/5.3/python/bin/python.exe" -X utf8 tests/test_patch_corners.py
import json
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import duplicate, edit, groups, hairmesh_io as IO, patches as PT, symmetry, walls as WL   # noqa: E402
from hairmesh.core.js import js_round                               # noqa: E402
from hairmesh.core.vec3 import V3                                   # noqa: E402

RESULTS = []


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('PASS' if ok else 'FAIL', name, '|', detail, flush=True)


def curve(P, anchors):
    c = edit.makeCurve(P, None); c.anchors = list(anchors); c.dirty = True
    return c


def mid(P, a, b, lift):
    return edit.newAnchor(P, a.pos.clone().add(b.pos).multiplyScalar(0.5).add(V3(0, lift, 0)))


def same(p, q):
    return p.x == q.x and p.y == q.y and p.z == q.z


# ======================= 1. 4-curve closed loop (compatibility) =======================
P = edit.new_project()
C0 = edit.newAnchor(P, V3(-1, 1.5, -1)); C1 = edit.newAnchor(P, V3(1, 1.5, -1))
C2 = edit.newAnchor(P, V3(1, 1.5, 1)); C3 = edit.newAnchor(P, V3(-1, 1.5, 1))
m0 = mid(P, C0, C1, 0.3); m1 = mid(P, C1, C2, 0.3); m2 = mid(P, C2, C3, 0.3); m3 = mid(P, C3, C0, 0.3)
q0 = curve(P, [C0, m0, C1])
q1 = curve(P, [C2, m1, C1])                                         # (reversed: sides work in either direction)
q2 = curve(P, [C2, m2, C3])
q3 = curve(P, [C3, m3, C0])

loop = PT.findLoop(P, [q0, q1, q2, q3])
info, msg = PT.loopInfo(P, [q0, q1, q2, q3])
check('4곡선 loopInfo: 루프 8앵커, 교차 모서리 4개',
      info is not None and msg is None and len(info[0]) == 8 and len(info[1]) == 4
      and set(info[1]) == {C0.id, C1.id, C2.id, C3.id},
      (info, msg))
loop_ids, junc_ids = info

s_def, m_def = PT.sidesOf(P, loop)
s_exp, m_exp = PT.sidesOf(P, loop, corners=junc_ids)
s_rev, m_rev = PT.sidesOf(P, loop, corners=list(reversed(junc_ids)))
check('4곡선 sidesOf: corners=None == corners=4개 교차점',
      m_def is None and m_exp is None and m_rev is None and s_def == s_exp == s_rev,
      (s_def, s_exp))

stray = edit.newAnchor(P, V3(5, 1.5, 5))
check('sidesOf: 루프 밖 모서리 → NOT_ON_LOOP',
      PT.sidesOf(P, loop, corners=(*junc_ids[:3], stray.id)) == (None, PT.NOT_ON_LOOP))
check('sidesOf: 교차점 누락 → JUNCTION_CORNER',
      PT.sidesOf(P, loop, corners=junc_ids[:3]) == (None, PT.JUNCTION_CORNER))
check('sidesOf: 모서리 5개 → CORNER_COUNT',
      PT.sidesOf(P, loop, corners=(*junc_ids, m0.id)) == (None, PT.CORNER_COUNT))

exp_sides = [
    {'c': q0.id, 'a0': C0.id, 'a1': C1.id},
    {'c': q1.id, 'a0': C1.id, 'a1': C2.id},
    {'c': q2.id, 'a0': C2.id, 'a1': C3.id},
    {'c': q3.id, 'a0': C3.id, 'a1': C0.id},
]
pt4, msg4 = PT.makePatch(P, [q0, q1, q2, q3], rows=3, cols=5, corners=None)
check('4곡선 makePatch(corners=None, 3x5): 기존과 동일한 sides/rows/cols',
      pt4 is not None and msg4 is None and pt4.sides == exp_sides and (pt4.rows, pt4.cols) == (3, 5),
      (pt4.sides, pt4.rows, pt4.cols) if pt4 else msg4)

step = IO.defaultStep(P)
exp_cols = max(1, js_round(PT.sideLength(P, exp_sides[0]) / step))
exp_rows = max(1, js_round(PT.sideLength(P, exp_sides[1]) / step))
check('defaultCounts: 4변 기본 행/열 일치',
      PT.defaultCounts(P, exp_sides) == (exp_rows, exp_cols),
      (PT.defaultCounts(P, exp_sides), (exp_rows, exp_cols)))
pd4, msg_d4 = PT.makePatch(P, [q0, q1, q2, q3])
check('4곡선 makePatch 기본 개수: 기존 규칙과 동일',
      pd4 is not None and msg_d4 is None and pd4.sides == exp_sides and (pd4.rows, pd4.cols) == (exp_rows, exp_cols),
      (pd4.rows, pd4.cols) if pd4 else msg_d4)
check('4곡선 patchLoop: loopInfo와 동일한 루프/교차점 복원',
      PT.patchLoop(P, pt4) == (loop_ids, junc_ids),
      (PT.patchLoop(P, pt4), (loop_ids, junc_ids)))
check('loopInfo: 곡선 1개 → FEW_CURVES', PT.loopInfo(P, [q0]) == (None, PT.FEW_CURVES))


# ======================= 2. 2-curve loop (arch over base, 5 anchors each) =======================
# (exact dyadic edge lengths 0.75 / 0.5 -> total 5.0 with zero rounding error regardless of findLoop's start anchor)
P2 = edit.new_project()
J0 = edit.newAnchor(P2, V3(-1.0, 1.5, 0.0))
J1 = edit.newAnchor(P2, V3(1.0, 1.5, 0.0))
a1 = edit.newAnchor(P2, V3(-0.5, 1.75, 0.5))
a2 = edit.newAnchor(P2, V3(0.0, 1.75, 0.5))
a3 = edit.newAnchor(P2, V3(0.5, 1.75, 0.5))
arch = curve(P2, [J0, a1, a2, a3, J1])
b1 = edit.newAnchor(P2, V3(-0.5, 1.75, -0.5))
b2 = edit.newAnchor(P2, V3(0.0, 1.75, -0.5))
b3 = edit.newAnchor(P2, V3(0.5, 1.75, -0.5))
base = curve(P2, [J0, b1, b2, b3, J1])

check('2곡선 기본 makePatch(corners=None) → BAD_SIDES(2)',
      PT.makePatch(P2, [arch, base]) == (None, PT.BAD_SIDES.format(n=2)),
      PT.makePatch(P2, [arch, base]))

info2, msg2 = PT.loopInfo(P2, [arch, base])
check('2곡선 loopInfo: 루프 8앵커, 교차점 2개',
      info2 is not None and msg2 is None and len(info2[0]) == 8 and len(info2[1]) == 2
      and set(info2[1]) == {J0.id, J1.id},
      (info2, msg2))
loop2, junc2 = info2

pt2, msg2p = PT.makePatch(P2, [arch, base], corners=(*junc2, a2.id, b2.id))
check('2곡선 makePatch(교차점 2 + 중간 앵커 2): 4변 패치 생성',
      pt2 is not None and msg2p is None and len(pt2.sides) == 4,
      (len(pt2.sides) if pt2 else None, msg2p))
check('2곡선 4변: 각 곡선마다 변 2개, 변 0은 첫 선택 곡선',
      sum(1 for sd in pt2.sides if sd['c'] == arch.id) == 2
      and sum(1 for sd in pt2.sides if sd['c'] == base.id) == 2
      and pt2.sides[0]['c'] == arch.id,
      pt2.sides)
check('2곡선 4변: 이웃 변 모서리 용접(a1 == 다음 a0)',
      all(pt2.sides[i]['a1'] == pt2.sides[(i + 1) % 4]['a0'] for i in range(4)),
      pt2.sides)
d2 = PT.patchData(P2, pt2)
check('2곡선 4변: patchData 유효, 면 수 == rows * cols',
      d2 is not None and len(d2.faces) == pt2.rows * pt2.cols and all(len(f) == 4 for f in d2.faces),
      (len(d2.faces) if d2 else None, pt2.rows * pt2.cols))
check('2곡선 4변 patchLoop: 교차점 2개만 교차점으로 판별',
      PT.patchLoop(P2, pt2) == (loop2, junc2),
      (PT.patchLoop(P2, pt2), (loop2, junc2)))


# ======================= 3. toggleCorner on the 2-curve patch =======================
sides_snap = [dict(sd) for sd in pt2.sides]
rc_snap = (pt2.rows, pt2.cols)
rev_snap = P2.rev
ok, msg = PT.toggleCorner(P2, pt2, J0.id)
check('toggleCorner: 교차점 제거 거부 → JUNCTION_CORNER, 변 불변',
      ok is False and msg == PT.JUNCTION_CORNER
      and pt2.sides == sides_snap and (pt2.rows, pt2.cols) == rc_snap and P2.rev == rev_snap,
      (ok, msg))

pt2.dirty = False
rev_snap = P2.rev
ok, msg = PT.toggleCorner(P2, pt2, a2.id)
check('toggleCorner: 중간 모서리 제거 → 3변, 유효한 행/열, 변 0 시작 유지',
      ok is True and msg is None and len(pt2.sides) == 3
      and PT.countsError(3, pt2.rows, pt2.cols) is None
      and pt2.sides[0]['a0'] == J0.id
      and all(pt2.sides[i]['a1'] == pt2.sides[(i + 1) % 3]['a0'] for i in range(3))
      and pt2.dirty is True and P2.rev == rev_snap + 1,
      (ok, msg, pt2.sides, pt2.rows, pt2.cols))
d2_tri = PT.patchData(P2, pt2)
check('toggleCorner 3변 전환 후: validPatch & patchData 유효',
      PT.validPatch(P2, pt2) and d2_tri is not None and all(len(f) == 4 for f in d2_tri.faces),
      len(d2_tri.faces) if d2_tri else None)

sides_3 = [dict(sd) for sd in pt2.sides]
rc_3 = (pt2.rows, pt2.cols)
rev_3 = P2.rev
ok, msg = PT.toggleCorner(P2, pt2, b2.id)
check('toggleCorner: 3변에서 중간 모서리 또 제거(2개) → CORNER_COUNT, 불변',
      ok is False and msg == PT.CORNER_COUNT
      and pt2.sides == sides_3 and (pt2.rows, pt2.cols) == rc_3 and P2.rev == rev_3,
      (ok, msg))

ok, msg = PT.toggleCorner(P2, pt2, a2.id)
check('toggleCorner: 중간 앵커 다시 추가 → 4변, 유효한 행/열',
      ok is True and msg is None and len(pt2.sides) == 4
      and PT.countsError(4, pt2.rows, pt2.cols) is None
      and pt2.sides[0]['a0'] == J0.id
      and all(pt2.sides[i]['a1'] == pt2.sides[(i + 1) % 4]['a0'] for i in range(4)),
      (ok, msg, pt2.sides, pt2.rows, pt2.cols))
d2_back = PT.patchData(P2, pt2)
check('toggleCorner 4변 복원 후: patchData 유효, 면 수 == rows * cols',
      d2_back is not None and len(d2_back.faces) == pt2.rows * pt2.cols,
      (len(d2_back.faces) if d2_back else None, pt2.rows * pt2.cols))

sides_4 = [dict(sd) for sd in pt2.sides]
rev_4 = P2.rev
ok, msg = PT.toggleCorner(P2, pt2, a1.id)
check('toggleCorner: 5번째 모서리 추가 거부 → CORNER_COUNT, 불변',
      ok is False and msg == PT.CORNER_COUNT and pt2.sides == sides_4 and P2.rev == rev_4,
      (ok, msg))

outside = edit.newAnchor(P2, V3(3.0, 1.5, 3.0))
ok, msg = PT.toggleCorner(P2, pt2, outside.id)
check('toggleCorner: 루프 밖 앵커 거부 → NOT_ON_LOOP, 불변',
      ok is False and msg == PT.NOT_ON_LOOP and pt2.sides == sides_4 and P2.rev == rev_4,
      (ok, msg))

# Removing old side 0's a0 rotates side 0 to the first corner after it in loop order
pt_rot, _ = PT.makePatch(P2, [arch, base], corners=(*junc2, a2.id, b2.id))
pt_rot.sides = pt_rot.sides[1:] + pt_rot.sides[:1]                  # side 0 now starts at middle corner a2 -> J1
ok, msg = PT.toggleCorner(P2, pt_rot, a2.id)
check('toggleCorner: 기존 변 0 시작 모서리 제거 시 다음 모서리로 회전',
      ok is True and msg is None and len(pt_rot.sides) == 3 and pt_rot.sides[0]['a0'] == J1.id
      and PT.validPatch(P2, pt_rot) and PT.patchData(P2, pt_rot) is not None,
      (ok, msg, pt_rot.sides))
edit.deleteItem(P2, pt_rot.id)


# ======================= 4. 3-curve loop + 1 middle corner -> 4 sides =======================
P3 = edit.new_project()
T0 = edit.newAnchor(P3, V3(-1.0, 1.5, -1.0))
T1 = edit.newAnchor(P3, V3(1.0, 1.5, -1.0))
T2 = edit.newAnchor(P3, V3(0.0, 1.5, 1.2))
tm0 = mid(P3, T0, T1, 0.25); tm1 = mid(P3, T1, T2, 0.25); tm2 = mid(P3, T2, T0, 0.25)
tc0 = curve(P3, [T0, tm0, T1]); tc1 = curve(P3, [T1, tm1, T2]); tc2 = curve(P3, [T2, tm2, T0])

info3, msg3 = PT.loopInfo(P3, [tc0, tc1, tc2])
check('3곡선 loopInfo: 교차점 3개', info3 is not None and msg3 is None and len(info3[1]) == 3, (info3, msg3))
pt3, msg3p = PT.makePatch(P3, [tc0, tc1, tc2], corners=(*info3[1], tm0.id))
d3 = PT.patchData(P3, pt3) if pt3 else None
check('3곡선 + 중간 모서리 1개 → 4변 패치, 유효 메시',
      pt3 is not None and msg3p is None and len(pt3.sides) == 4
      and sum(1 for sd in pt3.sides if sd['c'] == tc0.id) == 2
      and d3 is not None and len(d3.faces) == pt3.rows * pt3.cols,
      (len(pt3.sides) if pt3 else None, msg3p))

pt3b, _ = PT.makePatch(P3, [tc0, tc1, tc2])
ok3b, msg3b = PT.toggleCorner(P3, pt3b, tm1.id)
check('3곡선 기본 3변에서 toggleCorner(중간 앵커) → 4변',
      ok3b is True and msg3b is None and len(pt3b.sides) == 4
      and PT.validPatch(P3, pt3b) and PT.patchData(P3, pt3b) is not None,
      (ok3b, msg3b, pt3b.sides))


# ======================= 5. toggleCornerIds with need=False =======================
c3, m3_ = PT.toggleCornerIds(loop2, junc2, junc2, a2.id, need=False)
check('toggleCornerIds(need=False): 2개 → 1개 추가 → 3개(루프 순서)',
      m3_ is None and c3 == (J0.id, a2.id, J1.id), (c3, m3_))
c4, m4_ = PT.toggleCornerIds(loop2, junc2, c3, b2.id, need=False)
check('toggleCornerIds(need=False): 3개 → 1개 추가 → 4개(루프 순서)',
      m4_ is None and c4 == (J0.id, a2.id, J1.id, b2.id), (c4, m4_))
check('toggleCornerIds(need=False): 4개 → 1개 추가(5개) → CORNER_COUNT',
      PT.toggleCornerIds(loop2, junc2, c4, a1.id, need=False) == (None, PT.CORNER_COUNT))
c2_back, m2_back = PT.toggleCornerIds(loop2, junc2, c3, a2.id, need=False)
check('toggleCornerIds(need=False): 3개 → 중간 모서리 제거 → 2개 허용',
      m2_back is None and c2_back == junc2, (c2_back, m2_back))
check('toggleCornerIds(need=False): 2개 교차점 집합에서 교차점 제거 → JUNCTION_CORNER',
      PT.toggleCornerIds(loop2, junc2, junc2, J0.id, need=False) == (None, PT.JUNCTION_CORNER))
check('toggleCornerIds(need=False): 루프 밖 앵커 → NOT_ON_LOOP',
      PT.toggleCornerIds(loop2, junc2, junc2, outside.id, need=False) == (None, PT.NOT_ON_LOOP))


# ======================= 6. save / load round trip with middle-corner sides =======================
d_before = PT.patchData(P2, pt2)
txt = json.dumps(IO.project_to_dict(P2))
P2_loaded = IO.load_project_text(txt)
pt2_loaded = P2_loaded.items.get(pt2.id)
check('저장/불러오기: 중간 모서리 패치 복원 & sides/rows/cols 일치',
      pt2_loaded is not None and pt2_loaded.type == 'patch'
      and pt2_loaded.sides == pt2.sides and (pt2_loaded.rows, pt2_loaded.cols) == (pt2.rows, pt2.cols),
      (pt2_loaded.sides, pt2_loaded.rows, pt2_loaded.cols) if pt2_loaded else None)
check('저장/불러오기: validPatch True', pt2_loaded is not None and PT.validPatch(P2_loaded, pt2_loaded))
d_after = PT.patchData(P2_loaded, pt2_loaded) if pt2_loaded else None
check('저장/불러오기: patchData 동일(faces & pos)',
      d_after is not None and d_after.faces == d_before.faces
      and len(d_after.pos) == len(d_before.pos)
      and all(same(p, q) for p, q in zip(d_before.pos, d_after.pos)))
check('저장/불러오기: patchLoop 동일',
      pt2_loaded is not None and PT.patchLoop(P2_loaded, pt2_loaded) == PT.patchLoop(P2, pt2))

# Broken side -> patchLoop returns None
P_brk = edit.new_project()
B0 = edit.newAnchor(P_brk, V3(-1, 1.5, -1)); B1 = edit.newAnchor(P_brk, V3(1, 1.5, -1))
B2 = edit.newAnchor(P_brk, V3(1, 1.5, 1)); B3 = edit.newAnchor(P_brk, V3(-1, 1.5, 1))
bc = [curve(P_brk, [B0, B1]), curve(P_brk, [B1, B2]), curve(P_brk, [B2, B3]), curve(P_brk, [B3, B0])]
pt_brk, _ = PT.makePatch(P_brk, bc, rows=2, cols=2)
del P_brk.items[bc[1].id]
check('patchLoop: 깨진 변 → None', PT.patchLoop(P_brk, pt_brk) is None)
check('toggleCorner: 깨진 패치 → (False, NO_LOOP)', PT.toggleCorner(P_brk, pt_brk, B0.id) == (False, WL.NO_LOOP))

# ---- fork.16 review C2: a closed curve (its first anchor repeated at the end) whose seam lies inside a side ----
import math                                                         # noqa: E402
Pr = edit.new_project()
R = [edit.newAnchor(Pr, V3(math.cos(t), 1.5, math.sin(t))) for t in [i * math.pi / 3 for i in range(6)]]
ring = edit.makeCurve(Pr, None); ring.anchors = R + [R[0]]; ring.closed = True; ring.dirty = True
cm = edit.newAnchor(Pr, V3(0.6, 1.5, 0.0))
chord = curve(Pr, [R[5], cm, R[1]])
info, msg = PT.loopInfo(Pr, [ring, chord])
check('닫힌 커브: loopInfo가 이음매 쪽 짧은 호로 루프를 찾음', msg is None and info[0] == (R[0].id, R[1].id, cm.id, R[5].id), info)
loop_ids, junc = info
# the seam anchor as a corner: the ring's side R[5] -> R[0] must be the one-step arc, not the long way back
nc, msg = PT.toggleCornerIds(loop_ids, junc, junc, R[0].id, need=False)
ptA, msg = PT.makePatch(Pr, [ring, chord], corners=nc)
check('닫힌 커브: 이음매 앵커 코너 -> 3변 Patch', ptA is not None and len(ptA.sides) == 3, msg)
if ptA is not None:
    runs = [PT._runIds(*PT._run(Pr, sd)) for sd in ptA.sides]
    check('닫힌 커브: 각 변의 run이 루프 순서와 같음(긴 호 아님)', all(len(r) <= 3 for r in runs) and PT._followsLoop(Pr, ptA.sides, loop_ids), runs)
    check('닫힌 커브: patchLoop가 루프를 다시 만듦', PT.patchLoop(Pr, ptA) == (loop_ids, junc), PT.patchLoop(Pr, ptA))
    dA = PT.patchData(Pr, ptA)
    check('닫힌 커브: patchData 유효', dA is not None and len(dA.faces) > 0)
    edit.deleteItem(Pr, ptA.id)
# the seam strictly inside a side: corners R[1], R[5] (junctions) and the chord's middle -> the ring side R[5] -> R[1]
# runs across the seam (R[5], R[0], R[1])
nc2, msg = PT.toggleCornerIds(loop_ids, junc, junc, cm.id, need=False)
ptB, msg = PT.makePatch(Pr, [ring, chord], corners=nc2)
check('닫힌 커브: 이음매가 변 안에 있는 3변 Patch', ptB is not None and len(ptB.sides) == 3, msg)
if ptB is not None:
    ringSide = next(sd for sd in ptB.sides if sd['c'] == ring.id)
    check('닫힌 커브: 이음매를 지나는 변의 run = R5, R0, R1', PT._runIds(*PT._run(Pr, ringSide)) == (R[5].id, R[0].id, R[1].id), PT._runIds(*PT._run(Pr, ringSide)))
    L = PT.sideLength(Pr, ringSide)
    check('닫힌 커브: 그 변의 길이가 짧은 호(< 2.5)', 0 < L < 2.5, L)
    dB = PT.patchData(Pr, ptB)
    check('닫힌 커브: 이음매 변 Patch patchData 유효', dB is not None, ptB.sides)
    ok, msg = PT.toggleCorner(Pr, ptB, R[0].id)
    check('닫힌 커브: 이음매 앵커를 코너로 추가 -> 4변', ok and len(ptB.sides) == 4 and PT.validPatch(Pr, ptB), (ok, msg))
    d2 = IO.project_to_dict(Pr)
    P2 = IO.load_project_text(json.dumps(d2))
    if P2 is not None:
        q = P2.items.get(ptB.id)
        check('닫힌 커브: 저장/불러오기 후에도 같은 run', q is not None and [PT._runIds(*PT._run(P2, sd)) for sd in q.sides] == [PT._runIds(*PT._run(Pr, sd)) for sd in ptB.sides])
# a side forced the long way round is refused by the loop check
fake = [{'c': ring.id, 'a0': R[1].id, 'a1': R[5].id}]
check('닫힌 커브: 루프와 다른 방향의 변은 _followsLoop False', not PT._followsLoop(Pr, fake, (R[1].id, R[2].id, R[3].id, R[4].id, R[5].id, cm.id)))

# fork.18: the selected arc must survive becoming the longer one, then reversal and reload.
assert PT.toggleCorner(Pr, ptB, R[0].id)[0]
legacy = IO.project_to_dict(Pr)
for item in legacy['items']:
    if item['type'] == 'patch':
        for sd in item['sides']:
            sd.pop('dir', None)
Pr = IO.project_from_dict(legacy)
ring = Pr.items[ring.id]
ptB = Pr.items[ptB.id]
ringSide = next(sd for sd in ptB.sides if sd['c'] == ring.id)
extra = [edit.newAnchor(Pr, R[0].pos.clone().lerp(R[1].pos, t)) for t in (0.2, 0.4, 0.6, 0.8)]
ring.anchors[1:1] = extra
ring.dirty = True
want = (R[5].id, R[0].id, *(a.id for a in extra), R[1].id)
check('닫힌 커브: 구버전 로드 직후 삽입으로 길어진 호 유지', PT._runIds(*PT._run(Pr, ringSide)) == want)
edit.reverseCurves(Pr, [ring])
check('닫힌 커브: 뒤집기 후에도 같은 호', PT._runIds(*PT._run(Pr, ringSide)) == want and ringSide['dir'] == -1)
Pr = IO.load_project_text(IO.project_file_text(Pr))
ptB = Pr.items[ptB.id]
ringSide = next(sd for sd in ptB.sides if sd['c'] == ring.id)
check('닫힌 커브: 길어진 호 저장 후 복원', PT._runIds(*PT._run(Pr, ringSide)) == want)
assert PT.toggleCorner(Pr, ptB, R[0].id)[0]
assert PT.toggleCorner(Pr, ptB, R[0].id)[0]
check('닫힌 커브: 코너 추가·제거 후에도 긴 호 유지', PT._runIds(*PT._run(Pr, ptB.sides[0])) == want)
g = groups.createGroup(Pr, None, 'Closed arc')
for it in [*Pr.curves(), ptB]:
    Pr.roots.remove(it.id)
    it.parent = g.id
    g.children.append(it.id)
for a in Pr.anchors.values():
    a.pos.x += 3
groups.setSym(Pr, g, on=True, axis='x')
mg, _ = symmetry.applySymmetry(Pr, g)
mirrored = next(pt for pt in Pr.patches() if pt.parent == mg.id)
duplicate.duplicateSelection(Pr, [ptB.id], [])
copied = next(pt for pt in Pr.patches() if pt not in (ptB, mirrored))
for op, pt in [('대칭', mirrored), ('복제', copied)]:
    sd = pt.sides[0]
    check(f'닫힌 커브: {op} 후 긴 호 유지', sd['dir'] == -1 and len(PT._runIds(*PT._run(Pr, sd))) == len(want))

for key, value in [('rows', PT.MAX_COUNT + 1), ('cols', 10 ** 400), ('bulge', float('nan')), ('dir', True)]:
    raw = IO.project_to_dict(Pr)
    item = next(it for it in raw['items'] if it['type'] == 'patch')
    (item['sides'][0] if key == 'dir' else item)[key] = value
    try:
        IO.project_from_dict(raw)
    except IO.ProjectFormatError:
        check(f'파일의 비정상 {key} 거부', True)
    else:
        check(f'파일의 비정상 {key} 거부', False)

bad = [n for ok, n in RESULTS if not ok]
print(f'SUMMARY 통과 {len(RESULTS) - len(bad)} / 실패 {len(bad)}')
sys.exit(1 if bad else 0)
