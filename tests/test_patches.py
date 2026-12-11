# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.13: unit tests of the Patch item, phase 1 (core/patches.py; model.Patch,
# edit.addItem / deleteItem, hairmesh_io save / load, walls.findLoop shared with fillHole).
#   "<Blender 5.3>/5.3/python/bin/python.exe" -X utf8 tests/test_patches.py
import json
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import math                                                         # noqa: E402

from hairmesh.core import edit, hairmesh_io as IO, migrate as MG, patches as PT, walls as WL   # noqa: E402
from hairmesh.core.curves import rebuildCurve                       # noqa: E402
from hairmesh.core.geom import faceNormal                           # noqa: E402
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


def windingOk(d):
    """every directed edge at most once; an edge two faces share runs both ways (consistent winding)"""
    seen = {}
    for f in d.faces:
        for k in range(len(f)):
            e = (f[k], f[(k + 1) % len(f)])
            seen[e] = seen.get(e, 0) + 1
    if any(n > 1 for n in seen.values()):
        return False, 'directed edge twice'
    inner = sum(1 for (a, b) in seen if (b, a) in seen)
    return True, f'{inner // 2} inner edges'


def minArea(d):
    return min(faceNormal(d.pos, f).length() for f in d.faces)


def outward(P, d):
    tot = V3(); cen = V3()
    for f in d.faces:
        tot.add(faceNormal(d.pos, f))
    for p in d.pos:
        cen.add(p)
    cen.divideScalar(len(d.pos))
    return tot.dot(cen.sub(P.S.center))


def onPolyline(poly, arc, p):
    """(distance from p to the polyline, the arc length of its nearest point) — computed here, not by the code under test"""
    best = (math.inf, 0.0)
    for j in range(len(poly) - 1):
        u = poly[j]; v = poly[j + 1]
        dv = v.clone().sub(u); L2 = dv.lengthSq()
        t = 0.0 if L2 == 0 else max(0.0, min(1.0, p.clone().sub(u).dot(dv) / L2))
        q = u.clone().addScaledVector(dv, t); dd = q.distanceTo(p)
        if dd < best[0]:
            best = (dd, arc[j] + t * math.sqrt(L2))
    return best


def runLength(P, sd):
    """the arc length of a side on its curve's sample polyline, between the arc positions of its corner anchors"""
    c = P.items[sd['c']]
    if c.dirty:
        rebuildCurve(P, c)
    poly = [x.p for x in c.samples]
    arc = [0.0]
    for j in range(1, len(poly)):
        arc.append(arc[j - 1] + poly[j].distanceTo(poly[j - 1]))
    s0 = onPolyline(poly, arc, P.anchors[sd['a0']].pos)[1]; s1 = onPolyline(poly, arc, P.anchors[sd['a1']].pos)[1]
    return poly, arc, s0, s1


def boundaryChecks(P, pt, d, label):
    """independent expectations: every boundary vertex on its curve's sample polyline, evenly spaced by arc length from
    one corner anchor to the other, the corners exactly the anchors"""
    cnt = [pt.cols, pt.rows, pt.cols, pt.rows] if len(pt.sides) == 4 else [pt.rows, pt.rows, pt.cols]
    on = 0.0; spacing = 0.0; corners = True
    for i, sd in enumerate(pt.sides):
        poly, arc, s0, s1 = runLength(P, sd)
        for k in range(cnt[i] + 1):
            dd, sk = onPolyline(poly, arc, d.pos[d.bmap[(i, k)]])
            on = max(on, dd)
            spacing = max(spacing, abs(sk - (s0 + (s1 - s0) * k / cnt[i])))
        a0 = P.anchors[sd['a0']]; a1 = P.anchors[sd['a1']]
        if not (same(d.pos[d.bmap[(i, 0)]], a0.pos) and same(d.pos[d.bmap[(i, cnt[i])]], a1.pos)):
            corners = False
    check(f'{label}: 경계 정점이 커브 샘플 폴리라인 위', on < 1e-9, on)
    check(f'{label}: 경계 정점의 호 길이 간격이 같음', spacing < 1e-9, spacing)
    check(f'{label}: 모서리 정점 = 모서리 앵커 위치(정확히 같음)', corners)


def flatNormals(d):
    """(min, max) of the unit face normals' y on a patch lying in a plane y = const"""
    ys = [faceNormal(d.pos, f).normalize().y for f in d.faces]
    return min(ys), max(ys)


# ======================= 4 sides =======================
P = edit.new_project()
C0 = edit.newAnchor(P, V3(-1, 1.5, -1)); C1 = edit.newAnchor(P, V3(1, 1.5, -1))
C2 = edit.newAnchor(P, V3(1, 1.5, 1)); C3 = edit.newAnchor(P, V3(-1, 1.5, 1))
q0 = curve(P, [C0, mid(P, C0, C1, 0.3), C1])
q1 = curve(P, [C2, mid(P, C1, C2, 0.3), C1])                        # (runs the other way: a side is either direction)
q2 = curve(P, [C2, mid(P, C2, C3, 0.3), C3])
q3 = curve(P, [C3, mid(P, C3, C0, 0.3), C0])

loop = PT.findLoop(P, [q0, q1, q2, q3])
check('findLoop: 4개 곡선 닫힌 고리', loop is not None and len(loop[0]) == 8, len(loop[0]) if loop else None)
sides, msg = PT.sidesOf(P, loop)
check('sidesOf: 변 4개', sides is not None and len(sides) == 4, msg)
check('sidesOf: 이웃 변이 모서리 앵커를 공유', all(sides[i]['a1'] == sides[(i + 1) % 4]['a0'] for i in range(4)))

pt, msg = PT.makePatch(P, [q0, q1, q2, q3], rows=3, cols=5)
check('makePatch 4변 3x5', pt is not None and msg is None and pt.type == 'patch' and pt.name == 'Patch 1', msg)
check('makePatch: 변 0 = 첫 선택 곡선', pt.sides[0]['c'] == q0.id)
check('makePatch: 부모 = 첫 곡선의 부모, roots에 들어감', pt.parent == q0.parent and pt.id in P.roots)
d = PT.patchData(P, pt)
check('4변 3x5: 면 15개, 모두 사각형', len(d.faces) == 15 and all(len(f) == 4 for f in d.faces), len(d.faces))
check('4변 3x5: 정점 4x6 = 24', len(d.pos) == 24, len(d.pos))
boundaryChecks(P, pt, d, '4변')
w_ok, w_det = windingOk(d)
check('4변: 감김 방향 일관(공유 변은 반대 방향)', w_ok, w_det)
check('4변: 넓이 0인 면 없음', minArea(d) > 1e-9, minArea(d))
check('4변: 바깥(P.S.center 반대쪽)을 향함', outward(P, d) > 0, outward(P, d))
check('4변: 내부가 경계를 따라 볼록(Coons)', d.pos[2 * 6 + 2].y > 1.5 + 0.2, d.pos[2 * 6 + 2].y)

# bulge: the interior only
PT.setPatchProp(P, pt, 'bulge', 0.3)
db = PT.patchData(P, pt)
bset = set(db.bmap.values())
check('bulge: 경계 정점은 그대로', all(same(db.pos[v], d.pos[v]) for v in bset))
moved = [v for v in range(len(d.pos)) if v not in bset and db.pos[v].distanceTo(d.pos[v]) > 1e-6]
check('bulge: 내부 정점은 모두 이동', len(moved) == len(d.pos) - len(bset), f'{len(moved)} / {len(d.pos) - len(bset)}')
check('bulge > 0: 바깥쪽으로', all(db.pos[v].y > d.pos[v].y for v in moved))
check('bulge: 넓이 0인 면 없음', minArea(db) > 1e-9)
PT.setPatchProp(P, pt, 'bulge', 0.0)

# flip
PT.setPatchProp(P, pt, 'flip', True)
df = PT.patchData(P, pt)
check('flip: 면 순서가 반대', all(df.faces[i] == d.faces[i][::-1] for i in range(len(d.faces))) and outward(P, df) < 0)
PT.setPatchProp(P, pt, 'flip', False)

# defaults from the loop step
pd, msg = PT.makePatch(P, [q0, q1, q2, q3])
step = IO.defaultStep(P)
L0 = runLength(P, pd.sides[0]); L1 = runLength(P, pd.sides[1])
check('기본 개수: cols = js_round(변 0 길이 / step)', pd is not None and pd.cols == max(1, js_round(abs(L0[3] - L0[2]) / step)), (pd.cols, pd.rows) if pd else msg)
check('기본 개수: rows = js_round(변 1 길이 / step)', pd.rows == max(1, js_round(abs(L1[3] - L1[2]) / step)))
edit.deleteItem(P, pd.id)

# validation
check('setPatchProp rows 0 거부', PT.setPatchProp(P, pt, 'rows', 0) is not None and pt.rows == 3)
check('setPatchProp cols 2.5 거부', PT.setPatchProp(P, pt, 'cols', 2.5) is not None and pt.cols == 5)
check('setPatchProp bool 거부', PT.setPatchProp(P, pt, 'rows', True) is not None)
check('setPatchProp 모르는 키 거부', PT.setPatchProp(P, pt, 'segs', 3) is not None)
for v in ('yes', 2, 0.5, None):
    check(f'setPatchProp flip {v!r} 거부', PT.setPatchProp(P, pt, 'flip', v) == PT.BAD_FLIP and pt.flip is False)
check('setPatchProp flip 1 → True, 0 → False', PT.setPatchProp(P, pt, 'flip', 1) is None and pt.flip is True and PT.setPatchProp(P, pt, 'flip', 0) is None and pt.flip is False)
pt.dirty = False
check('setPatchProp rows 4 → dirty', PT.setPatchProp(P, pt, 'rows', 4) is None and pt.rows == 4 and pt.dirty)
check('4변 4x5: 면 20', len(PT.patchData(P, pt).faces) == 20)
PT.setPatchProp(P, pt, 'rows', 3)

# ======================= save / load =======================
PT.setPatchProp(P, pt, 'bulge', 0.25); PT.setPatchProp(P, pt, 'flip', True)
txt = json.dumps(IO.project_to_dict(P))
P2 = IO.load_project_text(txt)
p2 = P2.items.get(pt.id)
check('저장/불러오기: Patch 복원', p2 is not None and p2.type == 'patch' and type(p2).__name__ == 'Patch')
check('저장/불러오기: sides/rows/cols/bulge/flip 같음', p2.sides == pt.sides and p2.rows == pt.rows and p2.cols == pt.cols and p2.bulge == pt.bulge and p2.flip == pt.flip,
      (p2.sides, p2.rows, p2.cols, p2.bulge, p2.flip))
check('저장/불러오기: 다시 저장한 JSON이 같음', json.dumps(IO.project_to_dict(P2)) == txt)
d1 = PT.patchData(P, pt); d2 = PT.patchData(P2, p2)
check('저장/불러오기: 같은 메시', d1.faces == d2.faces and all(same(a, b) for a, b in zip(d1.pos, d2.pos)))
rec = next(o for o in json.loads(txt)['items'] if o['id'] == pt.id)
check('파일 키: sides, rows, cols, bulge, flip', all(k in rec for k in ('sides', 'rows', 'cols', 'bulge', 'flip')), sorted(rec))
check('새 프로젝트 counters에 patch 없음(원본 파일과 같음)', 'patch' not in edit.new_project().counters)
PT.setPatchProp(P, pt, 'bulge', 0.0); PT.setPatchProp(P, pt, 'flip', False)

# ======================= delete =======================
nq = len(P.items)
edit.deleteItem(P, q2.id)
check('곡선 삭제 → Patch도 삭제', pt.id not in P.items and pt.id not in P.roots and len(P.items) == nq - 2)
check('patchData: 곡선이 없으면 None', PT.patchData(P, pt) is None)

# ======================= 3 sides =======================
P = edit.new_project()
A = edit.newAnchor(P, V3(-1, 1.5, -1)); B = edit.newAnchor(P, V3(1, 1.5, -1)); Cc = edit.newAnchor(P, V3(0, 1.5, 1.2))
t0 = curve(P, [A, mid(P, A, B, 0.25), B])
t1 = curve(P, [B, mid(P, B, Cc, 0.25), Cc])
t2 = curve(P, [A, mid(P, A, Cc, 0.25), Cc])                         # (the other way round)
tp, msg = PT.makePatch(P, [t0, t1, t2], rows=8, cols=4)
check('makePatch 3변 rows 8 cols 4', tp is not None and len(tp.sides) == 3, msg)
d = PT.patchData(P, tp)
check('3변: 모두 사각형', d is not None and all(len(f) == 4 for f in d.faces), len(d.faces) if d else None)
# e = [cols/2, cols/2, rows - cols/2] = [2, 2, 6]: blocks e1*e0 + e2*e1 + e0*e2 = 4 + 12 + 12
check('3변: 면 28개 (블록 2x2, 6x2, 2x6)', len(d.faces) == 28, len(d.faces))
apex = P.anchors[tp.sides[0]['a1']].pos
napex = sum(1 for p in d.pos if p.distanceTo(apex) < 1e-9)
check('3변: 꼭짓점(변 0의 끝)에 정점 정확히 1개', napex == 1, napex)
edges = set()
for f in d.faces:
    for k in range(4):
        edges.add(frozenset((f[k], f[(k + 1) % 4])))
check('3변: 원판 위상 (V - E + F = 1)', len(d.pos) - len(edges) + len(d.faces) == 1, (len(d.pos), len(edges), len(d.faces)))
check('3변: 경계 정점 수 = rows + rows + cols', len(set(d.bmap.values())) == 8 + 8 + 4)
boundaryChecks(P, tp, d, '3변')
w_ok, w_det = windingOk(d)
check('3변: 감김 방향 일관', w_ok, w_det)
check('3변: 넓이 0인 면 없음', minArea(d) > 1e-9, minArea(d))
check('3변: 바깥을 향함', outward(P, d) > 0)
deg3 = {}
for f in d.faces:
    for v in f:
        deg3[v] = deg3.get(v, 0) + 1
inner3 = [v for v, c in deg3.items() if c == 3 and v not in set(d.bmap.values())]
check('3변: 안쪽 3가 정점(내부 점) 1개', len(inner3) == 1, inner3)
PT.setPatchProp(P, tp, 'bulge', 0.4)
db = PT.patchData(P, tp)
bset = set(d.bmap.values())
check('3변 bulge: 경계 그대로', all(same(db.pos[v], d.pos[v]) for v in bset))
check('3변 bulge: 내부 정점 이동', all(db.pos[v].distanceTo(d.pos[v]) > 1e-6 for v in range(len(d.pos)) if v not in bset))
check('3변 bulge: 넓이 0인 면 없음', minArea(db) > 1e-9)
PT.setPatchProp(P, tp, 'bulge', 0.0)

# no folded face (against the patch's mean normal) on long thin blocks, with and without bulge
for r, c in ((8, 14), (20, 6), (5, 8)):
    for bul in (0.0, 0.15, -0.15):
        tp.rows = r; tp.cols = c; tp.bulge = bul
        dd = PT.patchData(P, tp)
        tot = V3()
        for f in dd.faces:
            tot.add(faceNormal(dd.pos, f))
        nf = sum(1 for f in dd.faces if faceNormal(dd.pos, f).dot(tot) <= 0)
        check(f'3변 {r}x{c} bulge {bul}: 뒤집힌 면 없음, 감김 일관', nf == 0 and windingOk(dd)[0] and minArea(dd) > 1e-9, nf)
tp.rows = 8; tp.cols = 4; tp.bulge = 0.0
d1 = PT.patchData(P, tp); d2 = PT.patchData(P, tp)
check('3변: 같은 입력 → 같은 결과(비트 단위)', d1.faces == d2.faces and all(same(x, y) for x, y in zip(d1.pos, d2.pos)))

# invalid 3-sided counts
for r, c, why in ((8, 5, '홀수'), (8, 0, '0'), (8, 16, '>= 2*rows'), (3, 6, '>= 2*rows'), (1, 2, 'rows 1')):
    check(f'3변 잘못된 개수 거부: rows {r} cols {c} ({why})', PT.countsError(3, r, c) is not None)
check('3변 makePatch 잘못된 개수 → 메시지', PT.makePatch(P, [t0, t1, t2], rows=8, cols=5) == (None, PT.BAD_TRI))
check('3변 setPatchProp cols 5 거부, 그대로', PT.setPatchProp(P, tp, 'cols', 5) is not None and tp.cols == 4)
check('3변 setPatchProp rows 2 거부(cols 4 >= 4)', PT.setPatchProp(P, tp, 'rows', 2) is not None and tp.rows == 8)
check('3변 setPatchProp cols 6 허용', PT.setPatchProp(P, tp, 'cols', 6) is None and len(PT.patchData(P, tp).faces) == 3 * 3 + 5 * 3 + 3 * 5)
check('3변 rows 3 cols 4 (e = 2, 2, 1)', PT.countsError(3, 3, 4) is None)
tp.rows = 3; tp.cols = 4
d = PT.patchData(P, tp)
check('3변 3x4: 모두 사각형, 면 2*2 + 1*2 + 2*1', d is not None and len(d.faces) == 8 and all(len(f) == 4 for f in d.faces) and windingOk(d)[0])
tp.rows = 8; tp.cols = 4
td, msg = PT.makePatch(P, [t0, t1, t2])
check('3변 기본 개수: cols 짝수, 규칙 만족', td is not None and td.cols % 2 == 0 and PT.countsError(3, td.rows, td.cols) is None, (td.rows, td.cols) if td else msg)
# rows given, cols by default: the columns fit the rows (even, >= 2, < 2 * rows); rows 1 cannot be 3-sided
for r in (2, 3, 5):
    tr, msg = PT.makePatch(P, [t0, t1, t2], rows=r)
    check(f'3변 rows {r}만 지정 → 성공, cols 짝수, 2 <= cols <= 2*rows-2', tr is not None and tr.rows == r and tr.cols % 2 == 0 and 2 <= tr.cols <= 2 * r - 2,
          (tr.rows, tr.cols) if tr else msg)
    if tr is not None:
        edit.deleteItem(P, tr.id)
check('3변 rows 1만 지정 → BAD_TRI', PT.makePatch(P, [t0, t1, t2], rows=1) == (None, PT.BAD_TRI))

# ======================= messages =======================
check('곡선 1개 → FEW_CURVES', PT.makePatch(P, [t0]) == (None, PT.FEW_CURVES))
P3 = edit.new_project()
x0 = edit.newAnchor(P3, V3(0, 1, 0)); x1 = edit.newAnchor(P3, V3(1, 1, 0)); x2 = edit.newAnchor(P3, V3(2, 1, 0)); x3 = edit.newAnchor(P3, V3(3, 1, 1))
o0 = curve(P3, [x0, x1]); o1 = curve(P3, [x2, x3])
check('닫힌 고리 없음 → NO_LOOP', PT.makePatch(P3, [o0, o1]) == (None, WL.NO_LOOP))
P4 = edit.new_project()
pa = [edit.newAnchor(P4, V3(*xyz)) for xyz in ((0, 1, 0), (1, 1, 0), (2, 1, 1), (1, 1, 2), (0, 1, 1.5))]
pc = [curve(P4, [pa[i], pa[(i + 1) % 5]]) for i in range(5)]
r5 = PT.makePatch(P4, pc)
check('변 5개 → 메시지', r5[0] is None and r5[1] == PT.BAD_SIDES.format(n=5), r5[1])
o2 = curve(P3, [x1, x2])
r2 = PT.makePatch(P3, [o0, o2])
check('곡선 2개(고리 없음) → NO_LOOP', r2 == (None, WL.NO_LOOP))

# ======================= fillHole still finds the same loop =======================
P5 = edit.new_project()
h0 = edit.newAnchor(P5, V3(-1, 1.5, -1)); h1 = edit.newAnchor(P5, V3(1, 1.5, -1)); h2 = edit.newAnchor(P5, V3(0, 1.5, 1))
f0 = curve(P5, [h0, h1]); f1 = curve(P5, [h1, h2]); f2 = curve(P5, [h2, h0])
lp = WL.findLoop(P5, [f0, f1, f2])
s, corners, msg = WL.fillHole(P5, [f0, f1, f2])
check('fillHole: findLoop을 써도 그대로 채움(모서리 3)', s is not None and corners == 3 and msg is None, (corners, msg))
check('findLoop: 3개 곡선 고리 3앵커', lp is not None and len(lp[0]) == 3 and set(lp[1]) == {f0, f1, f2})

# ======================= flat patches: the expected normals directly =======================
# a patch in the plane y = 1.5 above P.S.center (y = 0.5): outward is +y. Sides bowed in the plane (not straight).
for nsd, corners_xz, rc in ((4, ((-1, -1), (1, -1), (1, 1), (-1, 1)), (4, 6)), (3, ((-1, -1), (1, -1), (0, 1.2)), (6, 4))):
    Pf = edit.new_project()
    A = [edit.newAnchor(Pf, V3(x, 1.5, z)) for x, z in corners_xz]
    cs = []
    for i in range(nsd):
        a0 = A[i]; a1 = A[(i + 1) % nsd]
        m = a0.pos.clone().add(a1.pos).multiplyScalar(0.5)
        dv = a1.pos.clone().sub(a0.pos); m.add(V3(dv.z, 0, -dv.x).multiplyScalar(0.15))   # (bowed sideways, still y = 1.5)
        cs.append(curve(Pf, [a0, edit.newAnchor(Pf, m), a1]))
    fp, msg = PT.makePatch(Pf, cs, rows=rc[0], cols=rc[1])
    lab = f'평면 {nsd}변'
    d = PT.patchData(Pf, fp)
    check(f'{lab}: 모든 정점이 y = 1.5 평면 위', all(abs(p.y - 1.5) < 1e-12 for p in d.pos))
    lo, hi = flatNormals(d)
    check(f'{lab}: 모든 면 법선이 +y (바깥)', lo > 0.999999, (lo, hi))
    boundaryChecks(Pf, fp, d, lab)
    PT.setPatchProp(Pf, fp, 'flip', True)
    lo, hi = flatNormals(PT.patchData(Pf, fp))
    check(f'{lab} flip: 모든 면 법선이 -y', hi < -0.999999, (lo, hi))
    PT.setPatchProp(Pf, fp, 'flip', False)
    PT.setPatchProp(Pf, fp, 'bulge', 0.2)
    db = PT.patchData(Pf, fp)
    bset = set(db.bmap.values())
    check(f'{lab} bulge 0.2: 경계는 그대로, 내부는 +y 방향으로만 이동',
          all(same(db.pos[v], d.pos[v]) for v in bset) and all(db.pos[v].y > 1.5 and abs(db.pos[v].x - d.pos[v].x) < 1e-12 and abs(db.pos[v].z - d.pos[v].z) < 1e-12
                                                         for v in range(len(d.pos)) if v not in bset))
    if nsd == 4:
        size = sum(abs(runLength(Pf, sd)[3] - runLength(Pf, sd)[2]) for sd in fp.sides) / 4
        W = fp.cols + 1; err = 0.0
        for r in range(fp.rows + 1):
            for c in range(fp.cols + 1):
                u = c / fp.cols; v = r / fp.rows
                err = max(err, abs(db.pos[r * W + c].y - 1.5 - 0.2 * size * 16 * u * (1 - u) * v * (1 - v)))
        check('평면 4변 bulge: 높이 = bulge * 평균 변 길이 * 16u(1-u)v(1-v)', err < 1e-9, err)

# ======================= reading a patch record =======================
Pr = edit.new_project()
A = [edit.newAnchor(Pr, V3(*xyz)) for xyz in ((-1, 1.5, -1), (1, 1.5, -1), (1, 1.5, 1), (-1, 1.5, 1))]
rc_ = [curve(Pr, [A[i], A[(i + 1) % 4]]) for i in range(4)]
rp, _ = PT.makePatch(Pr, rc_, rows=2, cols=3)
base = IO.project_to_dict(Pr)


def withPatch(**kw):
    d = json.loads(json.dumps(base))
    rec = next(o for o in d['items'] if o['type'] == 'patch')
    for k, v in kw.items():
        if v is KeyError:
            rec.pop(k, None)
        else:
            rec[k] = v
    return d


def loadErr(d):
    try:
        IO.project_from_dict(d)
    except IO.ProjectFormatError as e:
        return str(e)
    return None


for k, v in (('rows', KeyError), ('cols', KeyError), ('bulge', KeyError), ('rows', float('nan')), ('cols', -2), ('rows', 0), ('rows', 2.5), ('rows', '3'),
             ('bulge', float('inf')), ('rows', True), ('sides', KeyError), ('sides', [])):
    check(f'불러오기 거부: {k} = {v if v is not KeyError else "없음"}', loadErr(withPatch(**{k: v})) is not None)
bad_side = withPatch(); rec = next(o for o in bad_side['items'] if o['type'] == 'patch'); del rec['sides'][1]['a0']
check('불러오기 거부: side의 a0 없음', loadErr(bad_side) is not None)
ok = IO.project_from_dict(withPatch(rows=2.0, bulge=0, extra={'k': [1, 2]}))
op = next(it for it in ok.items.values() if it.type == 'patch')
check('불러오기: rows 2.0 → int, bulge 0 → float', type(op.rows) is int and op.rows == 2 and type(op.bulge) is float)
rec2 = next(o for o in IO.project_to_dict(ok)['items'] if o['type'] == 'patch')
check('저장: 모르는 키(extra) 보존', rec2.get('extra') == {'k': [1, 2]}, rec2.get('extra'))

# ======================= migrate (another project's patch comes in) =======================
Ps = edit.new_project()
A = [edit.newAnchor(Ps, V3(*xyz)) for xyz in ((-1, 1.5, -1), (1, 1.5, -1), (1, 1.5, 1), (-1, 1.5, 1))]
ms = [curve(Ps, [A[i], mid(Ps, A[i], A[(i + 1) % 4], 0.3), A[(i + 1) % 4]]) for i in range(4)]
sp_, _ = PT.makePatch(Ps, ms, rows=3, cols=4); sp_.bulge = 0.1
src = IO.project_to_dict(Ps); dsrc = PT.patchData(Ps, sp_)
Pd = edit.new_project()
B = [edit.newAnchor(Pd, V3(5, 0, 0)), edit.newAnchor(Pd, V3(6, 0, 0))]
for i in range(14):
    curve(Pd, B)                                                    # (ids 3-16: they overlap the source's curve and anchor ids)
check('migrate 전: 원본 Patch의 커브 id가 대상에도 있음', all(sd['c'] in Pd.items for sd in sp_.sides))
r = MG.migrateData(Pd, json.loads(json.dumps(src)), 'src')
mp = [it for it in Pd.items.values() if it.type == 'patch']
check('migrate: Patch 1개가 들어옴', r.ok and len(mp) == 1, (r.ok, r.msg, len(mp)))
if mp:
    mp = mp[0]
    newc = [Pd.items.get(sd['c']) for sd in mp.sides]
    check('migrate: sides의 c가 새로 들어온 커브', all(c is not None and c.type == 'curve' and c.id in r.curves for c in newc), [sd['c'] for sd in mp.sides])
    check('migrate: a0/a1이 그 커브의 앵커', all(any(a.id == sd['a0'] for a in c.anchors) and any(a.id == sd['a1'] for a in c.anchors) for sd, c in zip(mp.sides, newc)))
    check('migrate: rows/cols/bulge 그대로', (mp.rows, mp.cols, mp.bulge) == (3, 4, 0.1))
    dm = PT.patchData(Pd, mp)
    check('migrate: patchData가 원본 형상과 같음', dm is not None and dm.faces == dsrc.faces and all(same(x, y) for x, y in zip(dm.pos, dsrc.pos)))
cut = json.loads(json.dumps(src))
gone = sp_.sides[2]['c']
cut['items'] = [o for o in cut['items'] if o['id'] != gone]; cut['roots'] = [x for x in cut['roots'] if x != gone]
Pd2 = edit.new_project()
r2 = MG.migrateData(Pd2, cut, 'cut')
check('migrate: 변 커브 하나가 없으면 Patch 제외', r2.ok and not any(it.type == 'patch' for it in Pd2.items.values()), (r2.ok, r2.msg))

bad = [n for ok, n in RESULTS if not ok]
print(f'SUMMARY 통과 {len(RESULTS) - len(bad)} / 실패 {len(bad)}')
sys.exit(1 if bad else 0)
