# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.14: unit tests of Patch survival / cleanup across core edits, duplicate,
# applySymmetry, groups, looseCurveIds, and service-curve retention (pure Python, no bpy).
#   "<Blender 5.3>/5.3/python/bin/python.exe" -X utf8 tests/test_patch_edits.py
import json
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import (                                         # noqa: E402
    duplicate as DP,
    edit,
    groups as G,
    hairmesh_io as IO,
    patches as PT,
    symmetry as SYM,
    walls as WL,
    weld as WD,
)
from hairmesh.core.vec3 import V3                                   # noqa: E402

RESULTS = []


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('PASS' if ok else 'FAIL', name, '|', detail, flush=True)


def curve(P, anchors, parent=None):
    c = edit.makeCurve(P, parent); c.anchors = list(anchors); c.dirty = True
    return c


def mid(P, a, b, lift=0.25):
    return edit.newAnchor(P, a.pos.clone().add(b.pos).multiplyScalar(0.5).add(V3(0, lift, 0)))


def same(p, q, tol=1e-9):
    return p.distanceTo(q) <= tol


def quad_scene(parent=None, xoff=0.0, with_mid=True, rows=2, cols=3):
    P = edit.new_project()
    g = G.createGroup(P, None, parent) if parent is not None else None
    pid = g.id if g is not None else None
    corners = [
        edit.newAnchor(P, V3(-1 + xoff, 1.5, -1)),
        edit.newAnchor(P, V3(1 + xoff, 1.5, -1)),
        edit.newAnchor(P, V3(1 + xoff, 1.5, 1)),
        edit.newAnchor(P, V3(-1 + xoff, 1.5, 1)),
    ]
    cs = []
    for i in range(4):
        a0 = corners[i]; a1 = corners[(i + 1) % 4]
        anch = [a0, mid(P, a0, a1, 0.25), a1] if with_mid else [a0, a1]
        cs.append(curve(P, anch, pid))
    pt, msg = PT.makePatch(P, cs, rows=rows, cols=cols)
    assert pt is not None and msg is None, msg
    return P, g, corners, cs, pt


def tri_scene(parent=None, xoff=0.0, rows=4, cols=2):
    P = edit.new_project()
    g = G.createGroup(P, None, parent) if parent is not None else None
    pid = g.id if g is not None else None
    corners = [
        edit.newAnchor(P, V3(-1 + xoff, 1.5, -1)),
        edit.newAnchor(P, V3(1 + xoff, 1.5, -1)),
        edit.newAnchor(P, V3(0 + xoff, 1.5, 1.2)),
    ]
    cs = [curve(P, [corners[i], mid(P, corners[i], corners[(i + 1) % 3], 0.2), corners[(i + 1) % 3]], pid) for i in range(3)]
    pt, msg = PT.makePatch(P, cs, rows=rows, cols=cols)
    assert pt is not None and msg is None, msg
    return P, g, corners, cs, pt


def verify_scene(P, label, expect_count=None):
    """No-zombie invariant (validPatch & patchData for every patch) plus save/load round trip."""
    pts = P.patches()
    if expect_count is not None:
        check(f'{label}: 패치 수 = {expect_count}', len(pts) == expect_count, len(pts))
    ds = [PT.patchData(P, p) for p in pts]
    ok_live = all(PT.validPatch(P, p) for p in pts) and all(d is not None for d in ds)
    check(f'{label}: 좀비 패치 없음(validPatch & patchData)', ok_live,
          [(p.id, PT.validPatch(P, p), d is not None) for p, d in zip(pts, ds)])
    txt = json.dumps(IO.project_to_dict(P))
    P2 = IO.load_project_text(txt)
    pts2 = P2.patches()
    ds2 = [PT.patchData(P2, p) for p in pts2]
    same_meta = (len(pts2) == len(pts) and all(
        p2.id == p1.id and p2.sides == p1.sides
        and (p2.rows, p2.cols, p2.bulge, p2.flip) == (p1.rows, p1.cols, p1.bulge, p1.flip)
        and PT.validPatch(P2, p2) and d2 is not None
        and len(d2.pos) == len(d1.pos) and len(d2.faces) == len(d1.faces)
        and (p1.bulge != 0 or all(same(x, y, 1e-12) for x, y in zip(d1.pos, d2.pos)))
        for p1, p2, d1, d2 in zip(pts, pts2, ds, ds2)
    ))
    txt2 = json.dumps(IO.project_to_dict(P2))
    P3 = IO.load_project_text(txt2)
    check(f'{label}: 저장/불러오기 라운드트립 OK', same_meta and json.dumps(IO.project_to_dict(P3)) == txt2,
          f'n={len(pts2)}/{len(pts)}')
    return P2


# ======================= 0. helpers (validPatch / remapSides / fixPatches) =======================
P0 = edit.new_project()
check('빈 프로젝트: fixPatches=[] & patchCurveIds=set()', PT.fixPatches(P0) == [] and PT.patchCurveIds(P0) == set())

P, _, [C0, C1, C2, C3], cs, pt = quad_scene()
check('validPatch / usesCurve / patchCurveIds 기본',
      PT.validPatch(P, pt) and PT.usesCurve(pt, cs[0].id) and not PT.usesCurve(pt, 99999)
      and PT.patchCurveIds(P) == {c.id for c in cs})
check('fixPatches 멱등성', PT.fixPatches(P) == [])
# remapSides prefers the curve with fewest anchor steps between a0 and a1
c_long = curve(P, [C0, edit.newAnchor(P, V3(-0.3, 1.6, -1)), edit.newAnchor(P, V3(0.3, 1.6, -1)), C1])
c_short = curve(P, [C0, C1])
pt.dirty = False
edit.deleteItem(P, cs[0].id)
check('remapSides: 더 짧은 앵커 간격 커브 선택 및 dirty',
      pt.id in P.items and pt.sides[0]['c'] == c_short.id and pt.dirty is True,
      (pt.sides[0]['c'] if pt.id in P.items else None, c_short.id, c_long.id))
verify_scene(P, 'remapSides 최소 간격', expect_count=1)


# ======================= 1. weld / weldInto / unweld / mergeCoincident =======================
# 1a. free anchor of another curve welded onto a corner -> patch survives
P, _, [C0, C1, C2, C3], cs, pt = quad_scene()
f0 = edit.newAnchor(P, V3(-2, 1.5, -2)); f1 = edit.newAnchor(P, V3(-1.02, 1.5, -1))
extra = curve(P, [f0, f1])
WD.weld(P, f1, C0)
check('weld(자유 앵커 -> 모서리): 패치 생존', pt.id in P.items and extra.anchors[-1] is C0 and pt.sides[0]['a0'] == C0.id)
verify_scene(P, 'weld 자유->모서리', expect_count=1)

# 1b. corner anchor welded INTO another anchor -> sides remapped to b
P, _, [C0, C1, C2, C3], cs, pt = quad_scene()
other = edit.newAnchor(P, V3(-1.05, 1.5, -1.05))
extra = curve(P, [edit.newAnchor(P, V3(-2, 1.5, -2)), other])
pt.dirty = False
WD.weldInto(P, C0, other)
for c in P.curves():                                              # (weldInto alone: the caller (weld) marks the curves dirty)
    c.dirty = True
check('weldInto(모서리 -> 다른 앵커): sides 리맵 & dirty',
      pt.id in P.items and pt.dirty and C0.id not in P.anchors
      and pt.sides[0]['a0'] == other.id and pt.sides[3]['a1'] == other.id,
      [(sd['a0'], sd['a1']) for sd in pt.sides])
verify_scene(P, 'weldInto 모서리 리맵', expect_count=1)

# 1c. two corners of the same side welded together -> patch deleted
P, _, [C0, C1, C2, C3], cs, pt = quad_scene()
WD.weldInto(P, C0, C1)
check('weldInto(같은 변 두 모서리): 패치 삭제', pt.id not in P.items)
verify_scene(P, 'weldInto 같은 변 삭제', expect_count=0)

# 1d. two opposite corners of a quad welded together -> patch deleted
P, _, [C0, C1, C2, C3], cs, pt = quad_scene()
WD.weldInto(P, C0, C2)
check('weldInto(대각 모서리): 패치 삭제', pt.id not in P.items)
verify_scene(P, 'weldInto 대각 삭제', expect_count=0)

# 1e. 3-sided patch weldInto (survive then delete)
P, _, [A, B, C], cs, pt = tri_scene()
other = edit.newAnchor(P, V3(-1.05, 1.5, -1.05))
ex = curve(P, [edit.newAnchor(P, V3(-2, 1.5, -2)), other])
WD.weldInto(P, A, other)
for c in P.curves():
    c.dirty = True
check('3변 weldInto(모서리 -> 다른 앵커): 생존 & 리맵',
      pt.id in P.items and any(sd['a0'] == other.id for sd in pt.sides))
verify_scene(P, '3변 weldInto 리맵', expect_count=1)
WD.weldInto(P, other, B)
check('3변 weldInto(같은 변 두 모서리): 삭제', pt.id not in P.items)
verify_scene(P, '3변 weldInto 삭제', expect_count=0)

# 1f. unweldAnchor at a corner -> patch deleted
P, _, [C0, C1, C2, C3], cs, pt = quad_scene()
WD.unweldAnchor(P, C0, {cs[0].id})
check('unweldAnchor(모서리 분리): 패치 삭제', pt.id not in P.items)
verify_scene(P, 'unweldAnchor 삭제', expect_count=0)

# 1g. mergeCoincident merging corner into coincident anchor -> patch survives with remapped anchor
P, _, [C0, C1, C2, C3], cs, pt = quad_scene()
other = edit.newAnchor(P, C0.pos.clone())
ex = curve(P, [edit.newAnchor(P, V3(-2, 1.5, -2)), other])
n = WD.mergeCoincident(P, [ex, cs[0]], 1e-3)
check('mergeCoincident: 모서리 리맵 후 생존', n == 1 and pt.id in P.items and pt.sides[0]['a0'] == other.id, n)
verify_scene(P, 'mergeCoincident 리맵', expect_count=1)


# ======================= 2. joinCurves =======================
# Side 0 extends past C0 with free start anchor E; extra curve joins onto E so q0 is deleted and ex survives.
P = edit.new_project()
C0 = edit.newAnchor(P, V3(-1, 1.5, -1)); C1 = edit.newAnchor(P, V3(1, 1.5, -1))
C2 = edit.newAnchor(P, V3(1, 1.5, 1)); C3 = edit.newAnchor(P, V3(-1, 1.5, 1))
E = edit.newAnchor(P, V3(-2, 1.5, -1))
q0 = curve(P, [E, C0, C1])                                          # collinear free tail before C0
q1 = curve(P, [C1, C2]); q2 = curve(P, [C2, C3]); q3 = curve(P, [C3, C0])
pt, msg = PT.makePatch(P, [q0, q1, q2, q3], rows=2, cols=3)
assert pt is not None and msg is None, msg
d_before = PT.patchData(P, pt)
b_before = [d_before.pos[d_before.bmap[(i, k)]].clone() for i, cnt in enumerate((3, 2, 3, 2)) for k in range(cnt + 1)]
old_q0 = q0.id
ex_a = edit.newAnchor(P, V3(-3, 1.5, -1)); ex_b = edit.newAnchor(P, V3(-2, 1.5, -1))
ex = curve(P, [ex_a, ex_b])
joined = WD.joinCurves(P, E, ex_b)
check('joinCurves: 원본 변 커브 삭제, 합쳐진 커브로 sd["c"] 갱신',
      joined is ex and old_q0 not in P.items and pt.id in P.items and pt.sides[0]['c'] == joined.id,
      (joined.id if joined else None, pt.sides[0]['c'] if pt.id in P.items else None))
d_after = PT.patchData(P, pt)
b_after = [d_after.pos[d_after.bmap[(i, k)]] for i, cnt in enumerate((3, 2, 3, 2)) for k in range(cnt + 1)]
check('joinCurves: patchData 경계 불변', all(same(a, b, 1e-9) for a, b in zip(b_before, b_after)))
verify_scene(P, 'joinCurves 변 합치기', expect_count=1)


# ======================= 3. splitAtAnchor =======================
# 3a. split strictly inside a side's run -> patch deleted
P, _, [C0, C1, C2, C3], cs, pt = quad_scene(with_mid=True)
m0 = cs[0].anchors[1]
WD.splitAtAnchor(P, m0)
check('splitAtAnchor(변 내부 앵커): 패치 삭제', pt.id not in P.items)
verify_scene(P, 'splitAtAnchor 변 내부 삭제', expect_count=0)

# 3b. split a longer curve at a corner where the longer tail keeps the original curve id (side remaps to new piece)
P = edit.new_project()
C0 = edit.newAnchor(P, V3(-1, 1.5, -1)); C1 = edit.newAnchor(P, V3(1, 1.5, -1))
C2 = edit.newAnchor(P, V3(1, 1.5, 1)); C3 = edit.newAnchor(P, V3(-1, 1.5, 1))
x1 = edit.newAnchor(P, V3(-4, 1.5, -1)); x2 = edit.newAnchor(P, V3(-3, 1.5, -1)); x3 = edit.newAnchor(P, V3(-2, 1.5, -1))
q0 = curve(P, [x1, x2, x3, C0, C1])                                 # len(p1)=4 >= len(p2)=2 -> q0 keeps tail, new curve gets [C0, C1]
q1 = curve(P, [C1, C2]); q2 = curve(P, [C2, C3]); q3 = curve(P, [C3, C0])
pt, msg = PT.makePatch(P, [q0, q1, q2, q3], rows=2, cols=3)
assert pt is not None and msg is None, msg
old_c = pt.sides[0]['c']
pt.dirty = False
WD.splitAtAnchor(P, C0)
check('splitAtAnchor(모서리, 새 조각으로 리맵): 패치 유지',
      pt.id in P.items and pt.sides[0]['c'] != old_c and pt.dirty,
      (old_c, pt.sides[0]['c'] if pt.id in P.items else None))
verify_scene(P, 'splitAtAnchor 모서리 리맵', expect_count=1)

# 3c. split a longer curve at a corner where original curve keeps the side piece
P = edit.new_project()
C0 = edit.newAnchor(P, V3(-1, 1.5, -1)); C1 = edit.newAnchor(P, V3(1, 1.5, -1))
C2 = edit.newAnchor(P, V3(1, 1.5, 1)); C3 = edit.newAnchor(P, V3(-1, 1.5, 1))
x1 = edit.newAnchor(P, V3(-2, 1.5, -1))
q0 = curve(P, [x1, C0, mid(P, C0, C1, 0.2), C1])                    # len(p1)=2 < len(p2)=3 -> q0 keeps [C0, m, C1]
q1 = curve(P, [C1, C2]); q2 = curve(P, [C2, C3]); q3 = curve(P, [C3, C0])
pt, msg = PT.makePatch(P, [q0, q1, q2, q3], rows=2, cols=3)
assert pt is not None and msg is None, msg
WD.splitAtAnchor(P, C0)
check('splitAtAnchor(모서리, 기존 커브 유지): 패치 유지', pt.id in P.items and pt.sides[0]['c'] == q0.id)
verify_scene(P, 'splitAtAnchor 모서리 유지', expect_count=1)


# ======================= 4. deleteAnchors =======================
# 4a. interior (non-corner) anchor -> kept
P, _, [C0, C1, C2, C3], cs, pt = quad_scene(with_mid=True)
edit.deleteAnchors(P, [cs[0].anchors[1]], False)
check('deleteAnchors(변 내부 앵커): 패치 유지', pt.id in P.items and len(cs[0].anchors) == 2)
verify_scene(P, 'deleteAnchors 내부 유지', expect_count=1)

# 4b. corner anchor (curves still have 2 anchors so curves stay, patch must go) -> deleted
P, _, [C0, C1, C2, C3], cs, pt = quad_scene(with_mid=True)
edit.deleteAnchors(P, [C0], False)
check('deleteAnchors(모서리 앵커): 커브는 남아도 패치는 삭제',
      cs[0].id in P.items and cs[3].id in P.items and pt.id not in P.items)
verify_scene(P, 'deleteAnchors 모서리 삭제', expect_count=0)

# 4c. 3-sided patch corner anchor -> deleted
P, _, [A, B, C], cs, pt = tri_scene()
edit.deleteAnchors(P, [A], False)
check('3변 deleteAnchors(모서리 앵커): 패치 삭제', pt.id not in P.items)
verify_scene(P, '3변 deleteAnchors 모서리 삭제', expect_count=0)


# ======================= 5. duplicateSelection =======================
# 5a. duplicate the four curves -> second valid patch on the new curves
P, _, corners, cs, pt = quad_scene(rows=3, cols=4)
PT.setPatchProp(P, pt, 'bulge', 0.15); PT.setPatchProp(P, pt, 'flip', True)
made, new_sel, new_asel = DP.duplicateSelection(P, [c.id for c in cs], [])
pts = P.patches()
pt2 = next((p for p in pts if p is not pt), None)
check('duplicateSelection(4커브 선택): 새 유효 패치 생성',
      len(pts) == 2 and pt2 is not None and pt2.id in new_sel
      and (pt2.rows, pt2.cols, pt2.bulge, pt2.flip) == (pt.rows, pt.cols, pt.bulge, pt.flip)
      and {sd['c'] for sd in pt2.sides}.isdisjoint({sd['c'] for sd in pt.sides})
      and {sd['a0'] for sd in pt2.sides}.isdisjoint({sd['a0'] for sd in pt.sides}))
verify_scene(P, 'duplicateSelection 4커브', expect_count=2)

# 5b. duplicate the patch alone -> brings its curves and creates a second valid patch
P, _, corners, cs, pt = quad_scene(rows=2, cols=3)
made, new_sel, new_asel = DP.duplicateSelection(P, [pt.id], [])
pts = P.patches()
pt2 = next((p for p in pts if p is not pt), None)
check('duplicateSelection(패치 단독 선택): 커브 동반 & 새 패치 생성',
      len(pts) == 2 and len(P.curves()) == 8 and pt2 is not None and pt2.id in new_sel
      and {sd['c'] for sd in pt2.sides}.isdisjoint({sd['c'] for sd in pt.sides}))
verify_scene(P, 'duplicateSelection 패치 단독', expect_count=2)

# 5c. duplicate a group containing a 3-sided patch
P, g, corners, cs, pt = tri_scene(parent='TriG', rows=4, cols=2)
made, new_sel, new_asel = DP.duplicateSelection(P, [g.id], [])
pts = P.patches()
pt2 = next((p for p in pts if p is not pt), None)
check('duplicateSelection(3변 그룹): 새 그룹에 패치 1개 복사',
      len(pts) == 2 and len(P.curves()) == 6 and pt2 is not None and pt2.parent != g.id)
verify_scene(P, 'duplicateSelection 3변 그룹', expect_count=2)

# 5d. duplicate only 3 of the 4 curves -> patch is not copied
P, _, corners, cs, pt = quad_scene()
DP.duplicateSelection(P, [cs[0].id, cs[1].id, cs[2].id], [])
check('duplicateSelection(3/4 커브만): 패치 미복사', len(P.patches()) == 1)
verify_scene(P, 'duplicateSelection 3/4 커브', expect_count=1)


# ======================= 6. applySymmetry =======================
# 6a. quad patch off the symmetry plane
P, g, corners, cs, pt = quad_scene(parent='Left', xoff=2.0, rows=3, cols=4)
PT.setPatchProp(P, pt, 'bulge', 0.2); PT.setPatchProp(P, pt, 'flip', True)
G.setSym(P, g, on=True, axis='x')
mg, toast = SYM.applySymmetry(P, g)
pts = P.patches()
mp = next((p for p in pts if p is not pt), None)
check('applySymmetry(4변): 미러 패치 생성 & 속성/부모 일치',
      mg is not None and len(pts) == 2 and mp is not None
      and mp.parent == mg.id and mp.name == pt.name + ' mirror'
      and (mp.rows, mp.cols, mp.bulge, mp.flip) == (pt.rows, pt.cols, pt.bulge, pt.flip)
      and all(P.items[sd['c']].parent == mg.id for sd in mp.sides)
      and all(P.anchors[sd['a0']].pos.x < 0 for sd in mp.sides))
verify_scene(P, 'applySymmetry 4변', expect_count=2)

# 6b. quad patch touching the mirror plane along one side (plane curve shared)
P, g, [C0, C1, C2, C3], [q0, q1, q2, q3], pt = quad_scene(parent='Half', xoff=1.0, with_mid=False, rows=2, cols=3)
G.setSym(P, g, on=True, axis='x')
mg, toast = SYM.applySymmetry(P, g)
pts = P.patches()
mp = next((p for p in pts if p is not pt), None)
check('applySymmetry(대칭면 변 공유): 미러 패치가 대칭면 커브 공유',
      mg is not None and len(pts) == 2 and mp is not None
      and any(sd['c'] == q3.id for sd in mp.sides)
      and {C0.id, C3.id} <= {sd['a0'] for sd in mp.sides})
verify_scene(P, 'applySymmetry 대칭면 공유', expect_count=2)

# 6c. 3-sided patch applySymmetry
P, g, corners, cs, pt = tri_scene(parent='TriL', xoff=2.5, rows=4, cols=2)
G.setSym(P, g, on=True, axis='x')
mg, toast = SYM.applySymmetry(P, g)
check('applySymmetry(3변): 미러 패치 생성', mg is not None and len(P.patches()) == 2)
verify_scene(P, 'applySymmetry 3변', expect_count=2)


# ======================= 7. groups.itemsToMoveTogether + moveItems + detachGroup =======================
P, g1, corners, cs, pt = quad_scene(parent='G1')
g2 = G.createGroup(P, None, 'G2')
mv = G.itemsToMoveTogether(P, [c.id for c in cs], g2.id, 'into')
check('itemsToMoveTogether(커브 4개): 패치 포함 및 순서', mv == [c.id for c in cs] + [pt.id], mv)
G.moveItems(P, mv, g2.id, 'into')
check('moveItems(커브 4개 -> G2): 패치도 G2로 이동', pt.parent == g2.id and all(c.parent == g2.id for c in cs))
verify_scene(P, 'moveItems 커브->패치 동반', expect_count=1)

mv2 = G.itemsToMoveTogether(P, [pt.id], g1.id, 'into')
check('itemsToMoveTogether(패치 단독): 변 커브 동반 및 순서', mv2[0] == pt.id and set(mv2[1:]) == {c.id for c in cs}, mv2)
G.moveItems(P, mv2, g1.id, 'into')
check('moveItems(패치 -> G1): 변 커브도 G1로 이동', pt.parent == g1.id and all(c.parent == g1.id for c in cs))
verify_scene(P, 'moveItems 패치->커브 동반', expect_count=1)

# 3 curves already in g2 + moving the 4th curve brings both a wall and the patch in order: input, walls, patches
G.moveItems(P, [cs[0].id, cs[1].id, cs[2].id], g2.id, 'into')
w = WL.makeSurface(P, cs[0], cs[3])
mv3 = G.itemsToMoveTogether(P, [cs[3].id], g2.id, 'into')
check('itemsToMoveTogether(순서: 입력 -> 벽 -> 패치)', mv3 == [cs[3].id, w.id, pt.id], mv3)
G.moveItems(P, mv3, g2.id, 'into')
check('moveItems(나머지 커브 -> G2): 벽과 패치 모두 이동', pt.parent == g2.id and w.parent == g2.id)
verify_scene(P, 'moveItems 순서/동반', expect_count=1)

# detachGroup keeps an inside patch valid on the detached anchor
P, g1, [C0, C1, C2, C3], cs, pt = quad_scene(parent='G1')
g2 = G.createGroup(P, None, 'G2')
ext = curve(P, [edit.newAnchor(P, V3(-2, 1.5, -2)), C0], g2.id)
res = G.detachGroup(P, g1)
check('detachGroup: 그룹 내부 패치 리맵 후 유지',
      res is not None and pt.id in P.items and pt.sides[0]['a0'] != C0.id and pt.sides[0]['a0'] == cs[0].anchors[0].id)
verify_scene(P, 'detachGroup 내부 패치', expect_count=1)


# ======================= 8. groups.looseCurveIds =======================
P, _, corners, cs, pt = quad_scene()
free_c = curve(P, [edit.newAnchor(P, V3(5, 1.5, 0)), edit.newAnchor(P, V3(6, 1.5, 0))])
loose = G.looseCurveIds(P)
check('looseCurveIds: 패치 변 커브 제외, 자유 커브 포함',
      free_c.id in loose and all(c.id not in loose for c in cs), (loose, [c.id for c in cs]))
edit.deleteItem(P, pt.id)
loose2 = G.looseCurveIds(P)
check('looseCurveIds: 패치 삭제 후 커브들이 자유 커브로 복귀', all(c.id in loose2 for c in cs))
verify_scene(P, 'looseCurveIds', expect_count=0)


# ======================= 9. service curves (junc) used by a patch =======================
# 9a. junc side curve shared with a wall: deleting the wall keeps both curve and patch; dropOrphanServiceCurves keeps it
P, _, [C0, C1, C2, C3], [q0, q1, q2, q3], pt = quad_scene()
q0.junc = True; q0.dirty = True                                   # (a service curve samples differently: rebuilt as one)
h = curve(P, [edit.newAnchor(P, V3(-1, 2.5, -1)), edit.newAnchor(P, V3(1, 2.5, -1))])
w = WL.makeSurface(P, q0, h)
edit.deleteItem(P, w.id)
check('벽 삭제: 패치가 쓰는 junc 커브와 패치 유지', w.id not in P.items and q0.id in P.items and pt.id in P.items)
dropped = edit.dropOrphanServiceCurves(P)
check('dropOrphanServiceCurves: 패치가 쓰는 junc 커브 유지', dropped == 0 and q0.id in P.items and pt.id in P.items)
verify_scene(P, 'junc 커브 벽 삭제', expect_count=1)
edit.deleteItem(P, pt.id)
dropped2 = edit.dropOrphanServiceCurves(P)
check('패치 삭제 후 dropOrphanServiceCurves: junc 커브 정리', dropped2 == 1 and q0.id not in P.items)
verify_scene(P, 'junc 정리 후', expect_count=0)

# 9b. fillHole wall sharing one HC service curve with a patch: deleting the wall keeps the patch's HC and drops the other
P = edit.new_project()
h0 = edit.newAnchor(P, V3(-1, 1.5, 0)); h1 = edit.newAnchor(P, V3(1, 1.5, 0)); h2 = edit.newAnchor(P, V3(0, 1.5, 1.5))
f0 = curve(P, [h0, h1]); f1 = curve(P, [h1, h2]); f2 = curve(P, [h2, h0])
s_hole, _, msg = WL.fillHole(P, [f0, f1, f2])
assert s_hole is not None and msg is None, msg
hc_a = P.items[s_hole.a]; hc_b = P.items[s_hole.b]
u0 = hc_a.anchors[0]; u1 = hc_a.anchors[-1]
v0 = edit.newAnchor(P, u0.pos.clone().add(V3(0, 0, -2))); v1 = edit.newAnchor(P, u1.pos.clone().add(V3(0, 0, -2)))
e1 = curve(P, [u1, v1]); e2 = curve(P, [v1, v0]); e3 = curve(P, [v0, u0])
pt_h, msg = PT.makePatch(P, [hc_a, e1, e2, e3], rows=2, cols=2)
assert pt_h is not None and msg is None, msg
edit.deleteItem(P, s_hole.id)
check('fillHole 벽 삭제: 패치가 쓰는 HC 유지, 안 쓰는 HC 삭제',
      s_hole.id not in P.items and hc_a.id in P.items and hc_b.id not in P.items and pt_h.id in P.items)
verify_scene(P, 'fillHole HC 공유', expect_count=1)


bad = [n for ok, n in RESULTS if not ok]
print(f'SUMMARY 통과 {len(RESULTS) - len(bad)} / 실패 {len(bad)}')
sys.exit(1 if bad else 0)
