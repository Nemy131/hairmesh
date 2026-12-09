# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh): unit tests of the Crown sub-tool's Dome (core/crowndome.py): where its anchors go, its
# structure, that no curve runs inside the head, its walls and their mesh, Symmetric, the file round trip; the closed
# rim through Apply Symmetry, Duplicate and an anchor put into its last stretch (the fork's fixes in core/symmetry,
# core/duplicate, core/edit); and that the reference crown (crowntool.createCrown) makes what it made before the dome
# (tests/data/crown_golden.json). Pure Python, no bpy:
#   "<Blender 5.3>/5.3/python/bin/python.exe" -X utf8 tests/test_crown_dome.py
# HM_EXAMPLE = the Wolfcut .hairmesh (its head).
import json
import math
import os
import sys
import time
from collections import Counter

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

from hairmesh.core import attach, convert as CV, crowndome as CD, crowntool as CT, duplicate, edit, groups as G  # noqa: E402
from hairmesh.core import hairmesh_io as IO, rows as RW, symmetry as SY                                         # noqa: E402
from hairmesh.core.curves import rebuild_dirty                                                                  # noqa: E402
from hairmesh.core.raycast import Box3, DoubleSide, Raycaster, TriMesh                                         # noqa: E402
from hairmesh.core.sections import lockSecs                                                                     # noqa: E402
from hairmesh.core.selection import Selection                                                                   # noqa: E402
from hairmesh.core.vec3 import V3                                                                               # noqa: E402

EXAMPLE = os.environ.get('HM_EXAMPLE') or r'D:\work\아무거나\ZN\Stylized HairMesh Creator HTML V1.0.2\Examples\ExampleProject-Wolfcut.hairmesh'
RESULTS = []
TEXT = None


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('PASS' if ok else 'FAIL', name, '|', detail, flush=True)
    return ok


def fresh():
    """the example, read from its text (once from the disk)"""
    global TEXT
    if TEXT is None:
        with open(EXAMPLE, encoding='utf-8') as f:
            TEXT = f.read()
    P = IO.load_project_text(TEXT, os.path.basename(EXAMPLE))
    rebuild_dirty(P)
    return P


_DOUBLE = {}


def depth_in(P, p, n):
    """how deep p is inside the head, found apart from crowndome's own test: a ray from p out along n through the
    head seen from both sides — the first face it meets is a back face when p is inside (its distance: how deep); 0
    when p is outside (a front face first, or nothing near)"""
    mesh = edit.head_trimesh(P)
    dbl = _DOUBLE.get(id(mesh))
    if dbl is None:
        dbl = _DOUBLE[id(mesh)] = TriMesh(mesh.pos, mesh.index, DoubleSide)
    rc = Raycaster(); rc.set(p.clone(), n.clone().normalize())
    h = rc.intersectObject(dbl)
    return h[0]['distance'] if h and h[0]['normal'].dot(n) > 0 and h[0]['distance'] < P.S.scale * 0.3 else 0.0


def head_box(P):
    return Box3().setFromPoints(edit.head_trimesh(P).pos)


def side_hit(P, fy, fz, side=1):
    """the head's side (+X: side 1) at the share fy of its height from the top and fz of its depth from the back"""
    B = head_box(P)
    y = B.max.y - (B.max.y - B.min.y) * fy; z = B.min.z + (B.max.z - B.min.z) * fz
    return CT.headHit(P, V3((B.max.x if side > 0 else B.min.x) + side * P.S.scale, y, z), V3(-side, 0, 0))


def top_hit(P, dx=0.0):
    B = head_box(P)
    return CT.headHit(P, V3(P.S.center.x + dx, B.max.y + P.S.scale, P.S.center.z), V3(0, -1, 0))


def dome(P, hit, **kw):
    sel = Selection([], [])
    g, msg = CD.createDome(P, sel, hit['point'].clone(), hit['normal'].clone().normalize(), **kw)
    rebuild_dirty(P)
    return g, msg, sel


def parts(P, g):
    cs = [c for c in P.curves() if c.parent == g.id]
    return [c for c in cs if not c.closed], [c for c in cs if c.closed], [s for s in P.surfaces() if s.parent == g.id]


def deg(x):
    return math.degrees(math.asin(max(-1.0, min(1.0, x))))


def shape(label, P, g, hit, count=8, radius=None, height=1.0, head_shown=True):
    """the structure and the place of a dome"""
    r = radius if radius is not None else CD.domeRadius(P)
    rad, rim, _w = parts(P, g)
    if not check(f'[{label}] 방사 커브 {count}개, 닫힌 테두리 1개', len(rad) == count and len(rim) == 1, f'{len(rad)} / {len(rim)}'):
        return None
    rim = rim[0]
    anchors = {a.id for c in rad + [rim] for a in c.anchors}
    check(f'[{label}] 커브마다 앵커 3개, 가운데 앵커 1개 공유, 테두리는 끝 앵커를 순서대로 공유, 앵커 합계 {2 * count + 1}개',
          all(len(c.anchors) == 3 for c in rad) and len({c.anchors[0].id for c in rad}) == 1
          and [a.id for a in rim.anchors] == [c.anchors[2].id for c in rad] and len(anchors) == 2 * count + 1, f'{len(anchors)}')
    check(f'[{label}] 이름: 그룹 Dome N, 커브 Dome curve i, 테두리 Dome rim',
          g.name.startswith('Dome ') and [c.name for c in rad] == [f'Dome curve {i + 1}' for i in range(count)] and rim.name == 'Dome rim', g.name)
    pts = CD.domePoints(P, hit['point'], hit['normal'].clone().normalize(), r, height, count, head_shown)
    n = pts['axis']; lift = pts['lift']; top = rad[0].anchors[0]
    d0 = top.pos.clone().sub(pts['top']); z0 = d0.dot(n)
    check(f'[{label}] 꼭대기가 클릭 지점의 축 위, 계획한 높이 이상', d0.addScaledVector(n, -z0).length() < 1e-9 * P.S.scale and z0 >= -1e-9 * P.S.scale,
          f'축과 면 법선 사이 {math.degrees(n.angleTo(hit["normal"])):.1f}도, 계획보다 {z0:.3f} 높음')
    ztop = top.pos.clone().sub(hit['point']).dot(n)
    zmid = max(c.anchors[1].pos.clone().sub(hit['point']).dot(n) for c in rad)
    check(f'[{label}] 꼭대기가 중간 앵커들보다 높음', ztop >= zmid - 1e-9 * P.S.scale, f'꼭대기 {ztop:.2f}, 가장 높은 중간 앵커 {zmid:.2f}')
    d = top.pos.clone().sub(hit['point']); z = d.dot(n)
    check(f'[{label}] 꼭대기 높이 >= 띄움 + 반지름 x 높이', z >= lift + r * height - 1e-9 * P.S.scale and d.addScaledVector(n, -z).length() < 1e-9 * P.S.scale,
          f'{z:.3f} (띄움 {lift:.3f} + {r * height:.3f})')
    rr = []
    for a in rim.anchors:
        d = a.pos.clone().sub(hit['point']); d.addScaledVector(n, -d.dot(n)); rr.append(d.length())
    check(f'[{label}] 테두리 앵커가 축에서 반지름만큼, 고르게 둘러 있음', max(abs(x - r) for x in rr) < 1e-9 * P.S.scale, f'{min(rr):.4f} ~ {max(rr):.4f}')
    # the directions: evenly spread, the first one up the head (or to the front on its top)
    e1, _e2 = CD.domeFrame(n)
    ang = []
    for i, c in enumerate(rad):
        d = c.anchors[2].pos.clone().sub(hit['point']); d.addScaledVector(n, -d.dot(n)).normalize()
        ang.append(math.degrees(math.acos(max(-1.0, min(1.0, d.dot(pts['dirs'][i]))))))
    check(f'[{label}] 커브가 {360 / count:.1f}도 간격, 첫 커브는 위쪽(정수리에서는 앞쪽)', max(ang) < 1e-4 and pts['dirs'][0].distanceTo(e1) < 1e-9,
          f'e1 = ({e1.x:.2f}, {e1.y:.2f}, {e1.z:.2f})')
    if head_shown:
        over = [CD.headOver(P, a.pos, n) for a in rim.anchors]
        found = [h for h in over if h is not None]
        check(f'[{label}] 테두리 앵커가 머리 겉면 바로 밖', len(found) == len(over) and all(-8 * lift <= h <= -0.2 * lift for h in found),
              f'겉면에서 {min(-h for h in found):.2f} ~ {max(-h for h in found):.2f} (띄움 {lift:.2f})')
        worst = max((CD.headOver(P, s.p, n) or -1e9) for c in rad + [rim] for s in c.samples)
        check(f'[{label}] 커브 표본이 모두 머리 밖', worst <= 1e-9 * P.S.scale, f'가장 깊은 표본 {worst:.3f} (음수 = 밖)')
        # (apart from headOver: a ray out of each sample through the head seen from both sides, depth_in)
        inside = sum(1 for c in rad + [rim] for s in c.samples if depth_in(P, s.p, n) > 1e-9 * P.S.scale)
        check(f'[{label}] 양면 판정(밖으로 쏜 레이가 뒷면을 먼저 만나는지)으로도 머리 속 표본 0개', inside == 0, str(inside))
    slope = []; hook = []
    for c, e in zip(rad, pts['dirs']):
        Q = [s.p for s in c.samples]
        slope.append(abs(deg(Q[1].clone().sub(Q[0]).normalize().dot(n))))
        hook.append(abs(deg(Q[-1].clone().sub(Q[-3]).normalize().dot(V3().crossVectors(n, e).normalize()))))
    check(f'[{label}] 꼭대기에서 수평으로 출발, 테두리에서 옆으로 꺾이지 않음(끝 핸들 고정)', max(slope) < 6 and max(hook) < 3 and all(len(c.ovr) == 2 for c in rad) and not rim.ovr,
          f'꼭대기 기울기 최대 {max(slope):.1f}도, 테두리 꺾임 최대 {max(hook):.1f}도')
    return rad, rim, n, pts


def mesh_of(P, g):
    rebuild_dirty(P)
    T = RW.buildRowTables(P).T
    data = CV.buildGroupMesh(P, [s for s in P.surfaces() if s.parent == g.id], T)
    E = Counter()
    for f in data.faces:
        for i in range(len(f)):
            a, b = f[i], f[(i + 1) % len(f)]; E[(min(a, b), max(a, b))] += 1
    return data, [e for e, k in E.items() if k == 1], [e for e, k in E.items() if k > 2]


def walls_check(label, P, g, n, count=8):
    rad, rim, walls = parts(P, g)
    pairs = {frozenset((s.a, s.b)) for s in walls}
    check(f'[{label}] 이웃 커브 사이 벽 {count}개(한 바퀴)', len(walls) == count and pairs == {frozenset((rad[i].id, rad[(i + 1) % count].id)) for i in range(count)}, str(len(walls)))
    check(f'[{label}] 방사 커브가 단면 방식(para), 단면 번호 0 / 1 / 2', all(c.para for c in rad) and all([a.sec for a in c.anchors] == [0, 1, 2] for c in rad)
          and lockSecs(rad) is not None and not rim[0].para)
    data, open_e, bad = mesh_of(P, g)
    top = rad[0].anchors[0]
    gaps = [min(q.distanceTo(c.anchors[2].pos) for q in data.pos) for c in rad]
    tri = sum(1 for f in data.faces if len(f) == 3)
    segs = 2 if count < CD.WALL_SEGS_UNDER else 1                   # (fewer curves: 2 width segments, the rim an opening of 8 edges or more)
    check(f'[{label}] 벽 너비 분할 {segs}', all(int(s.p.get('segs', 1)) == segs for s in walls), str([s.p.get('segs') for s in walls]))
    check(f'[{label}] 변환 메시: 꼭대기 삼각형 {count * segs}개, 열린 엣지 {count * segs}개(테두리가 열림), 비다양체 0',
          tri == count * segs and len(open_e) == count * segs and not bad,
          f'verts {len(data.pos)} faces {len(data.faces)} tris {tri} open {len(open_e)} nonmanifold {len(bad)}')
    check(f'[{label}] 메시의 행 끝이 꼭대기와 자기 테두리 앵커에 닿음(테두리 따라 연장 없음)', min(q.distanceTo(top.pos) for q in data.pos) < 1e-6 and max(gaps) < 1e-6,
          f'테두리 앵커와 가장 가까운 정점 거리 최대 {max(gaps):.2g}')
    worst = max((CD.headOver(P, q, n) or -1e9) for q in data.pos)
    check(f'[{label}] 메시 정점이 모두 머리 밖', worst <= 1e-9 * P.S.scale, f'가장 깊은 정점 {worst:.3f}')
    deep = 0.0
    for f in data.faces:                                            # (the faces between the vertices: their centres and the middles of their edges)
        c = V3()
        for i in f:
            c.add(data.pos[i])
        deep = max(deep, depth_in(P, c.multiplyScalar(1 / len(f)), n))
        for k in range(len(f)):
            deep = max(deep, depth_in(P, data.pos[f[k]].clone().lerp(data.pos[f[(k + 1) % len(f)]], 0.5), n))
    check(f'[{label}] 메시 면(중심, 엣지 가운데)이 머리를 뚫지 않음(양면 판정)', deep <= 1e-9 * P.S.scale, f'가장 깊은 곳 {deep:.3f}')
    return data


# ---------------- the places: over the ear, the temple, the back of the side, the top ----------------
P0 = fresh()
SPOTS = {'귀 위': side_hit(P0, 0.30, 0.42), '관자놀이': side_hit(P0, 0.22, 0.62), '뒤쪽 옆': side_hit(P0, 0.28, 0.22), '귀 위(왼쪽)': side_hit(P0, 0.30, 0.42, -1),
         '정수리': top_hit(P0)}
check('예제 머리에서 클릭 지점 5곳을 찾음', all(h is not None for h in SPOTS.values()),
      str({k: tuple(round(v, 1) for v in h['point'].toArray()) for k, h in SPOTS.items() if h}))
for name, hit in SPOTS.items():
    P = fresh()
    n_items = len(P.items); n_crowns = len(P.crowns())
    t0 = time.perf_counter()
    g, msg, sel = dome(P, hit, walls=True)
    dt = time.perf_counter() - t0
    got = shape(name, P, g, hit)
    check(f'[{name}] 새 그룹이 루트에 생기고 선택됨, 크라운 아이템은 그대로', g.parent is None and sel.items == [g.id] and not sel.anchors and len(P.crowns()) == n_crowns
          and len(P.items) == n_items + 1 + 9 + 8, f'{msg!r} ({dt:.2f}초)')
    check(f'[{name}] 안내문', msg == CD.DOME_MADE and CV.symOf(P, g) is None)
    if got:
        walls_check(name, P, g, got[2])

# ---------------- the sliders ----------------
hit = SPOTS['관자놀이']
for count, want in ((4, 4), (5, 5), (12, 12), (16, 16), (3, 4), (40, 16)):
    P = fresh()
    g, msg, _s = dome(P, hit, count=count, walls=True)
    got = shape(f'커브 {count} -> {want}', P, g, hit, count=want)
    if got:
        walls_check(f'커브 {count} -> {want}', P, g, got[2], count=want)
for pct, height in ((0.03, 1.0), (0.05, 0.5), (0.08, 2.0), (0.15, 1.0), (0.2, 0.3)):
    P = fresh()
    r = CD.domeRadius(P, pct)
    check(f'[반지름 {pct:.0%}] domeRadius = 모델 크기의 그 비율', abs(r - P.S.scale * pct) < 1e-12)
    g, msg, _s = dome(P, hit, radius=r, height=height, walls=True)
    got = shape(f'반지름 {pct:.0%} 높이 {height}', P, g, hit, radius=r, height=height)
    if got:
        walls_check(f'반지름 {pct:.0%} 높이 {height}', P, g, got[2])
for name in ('귀 위', '뒤쪽 옆'):
    P = fresh()
    r = CD.domeRadius(P, 0.15)
    g, msg, _s = dome(P, SPOTS[name], radius=r, walls=True)
    got = shape(f'{name} 반지름 15%', P, g, SPOTS[name], radius=r)
    if got:
        walls_check(f'{name} 반지름 15%', P, g, got[2])

# ---------------- without a head shown: on the plane across the normal ----------------
P = fresh()
g, msg, _s = dome(P, hit, head_shown=False)
got = shape('머리 숨김', P, g, hit, head_shown=False)
if got:
    rad, rim, n, pts = got
    lift = pts['lift']; r = CD.domeRadius(P)
    zs = [a.pos.clone().sub(hit['point']).dot(n) for a in rim.anchors]
    check('[머리 숨김] 축 = 클릭한 면의 법선, 테두리는 그 평면에서 띄움만큼, 꼭대기는 띄움 + 반지름', n.distanceTo(hit['normal'].clone().normalize()) < 1e-12
          and max(abs(z - lift) for z in zs) < 1e-9 and abs(rad[0].anchors[0].pos.clone().sub(hit['point']).dot(n) - lift - r) < 1e-9)
    check('[머리 숨김] Walls 끔(기본): 벽 없음', not parts(P, g)[2])
P = fresh(); P.head = None
g, msg, _s = dome(P, hit)
check('[머리 없음] 머리가 없는 프로젝트에서도 돔이 만들어짐', len(parts(P, g)[0]) == 8 and len(parts(P, g)[1]) == 1)

# ---------------- a hollow, an overhang: raised out, or said ----------------
P = fresh()
B = head_box(P)
HARD = {'눈 옆(오목)': side_hit(P, 0.5, 0.85),
        '턱 아래(위가 덮임)': CT.headHit(P, V3(B.max.x + P.S.scale, 823.9, -30.3), V3(-1, 0, 0))}
for name, h in HARD.items():
    if not check(f'[{name}] 클릭 지점', h is not None):
        continue
    for pct, height in ((0.08, 1.0), (0.15, 0.1), (0.05, 2.0)):
        P = fresh()
        r = CD.domeRadius(P, pct)
        g, msg, _s = dome(P, h, radius=r, height=height)
        rad, rim, _w = parts(P, g)
        n = CD.domePoints(P, h['point'], h['normal'].clone().normalize(), r, height)['axis']
        inside = sum(1 for c in rad + rim for s in c.samples if depth_in(P, s.p, n) > 1e-9 * P.S.scale)
        far = max(a.pos.distanceTo(h['point']) for c in rad for a in c.anchors) / r
        drops = [rad[0].anchors[0].pos.clone().sub(c.anchors[2].pos).dot(n) for c in rad]
        check(f'[{name} 반지름 {pct:.0%} 높이 {height}] 머리 속 표본 0개, 아니면 안내문', inside == 0 or msg == CD.DOME_INSIDE,
              f'머리 속 표본 {inside}, 안내 {msg == CD.DOME_INSIDE}')
        check(f'[{name} 반지름 {pct:.0%} 높이 {height}] 앵커가 클릭에서 반지름 4.5배 안, 꼭대기가 모든 테두리 앵커보다 위', far < 4.5 and min(drops) > 0,
              f'가장 먼 앵커 {far:.2f} 반지름, 꼭대기 - 테두리 최소 {min(drops):.1f}')
P = fresh()
h = SPOTS['관자놀이']; r = CD.domeRadius(P, 0.25)
plan = CD.domePoints(P, h['point'], h['normal'].clone().normalize(), r, 1.0, 8)
g, msg, _s = dome(P, h, radius=r, walls=True)
rad, rim, _w = parts(P, g)
moved = max(c.anchors[2].pos.distanceTo(q) for c, q in zip(rad, plan['rim']))
check('[관자놀이 반지름 25%] 벽이 머리를 가로지르던 곳: 앵커가 올라감', moved > plan['lift'] * 0.2 and msg == CD.DOME_MADE, f'테두리 앵커가 계획보다 최대 {moved:.2f} 올라감')
walls_check('관자놀이 반지름 25%', P, g, plan['axis'])

# ---------------- the axis: the head around the click, not the one face ----------------
P = fresh()
r = CD.domeRadius(P)
for name in ('귀 위', '관자놀이', '뒤쪽 옆', '정수리'):
    h = SPOTS[name]; n0 = h['normal'].clone().normalize()
    tilt = V3(n0.x + 0.5, n0.y - 0.3, n0.z + 0.4).normalize()        # a face normal some 35 degrees off
    a0 = CD.domeAxis(P, h['point'], n0, r); a1 = CD.domeAxis(P, h['point'], tilt, r)
    check(f'[축] {name}: 틀어진 면 법선에서 시작해도 같은 축으로 모임', math.degrees(a0.angleTo(a1)) < 6 and abs(a0.length() - 1) < 1e-9,
          f'면 법선 {math.degrees(n0.angleTo(tilt)):.0f}도 차이 -> 축 {math.degrees(a0.angleTo(a1)):.1f}도 차이')
check('[축] 머리 밖 먼 곳: 면 법선 그대로', CD.domeAxis(P, V3(P.S.center.x + P.S.scale * 3, P.S.center.y, 0), V3(1, 0, 0), r).distanceTo(V3(1, 0, 0)) < 1e-12)
e1, e2 = CD.domeFrame(V3(0, 1, 0))
check('[축] 정수리(축 = 위): 첫 방향은 앞(+Z)', e1.distanceTo(V3(0, 0, 1)) < 1e-12 and abs(e2.length() - 1) < 1e-12)
e1, e2 = CD.domeFrame(V3(1, 0, 0))
check('[축] 옆(축 = +X): 첫 방향은 위(+Y), 밖에서 볼 때 시계 방향으로 돎', e1.distanceTo(V3(0, 1, 0)) < 1e-12 and e2.distanceTo(V3(0, 0, -1)) < 1e-12)

# ---------------- Symmetric (New Domes) ----------------
for name, want in (('귀 위', True), ('관자놀이', True), ('뒤쪽 옆', True), ('귀 위(왼쪽)', True), ('정수리', False)):
    P = fresh()
    g, msg, _s = dome(P, SPOTS[name], sym=True, walls=True)
    on = CV.symOf(P, g)
    check(f'[Symmetric] {name}: 그룹 Symmetry {"켜짐(X)" if want else "꺼짐(대칭면에 걸침)"}', (on is not None and on.get('axis') == 'x') == want
          and msg == (CD.DOME_MIRRORED if want else CD.DOME_ON_PLANE), f'{g.sym} {msg!r}')
P = fresh()
r = CD.domeRadius(P)
h = top_hit(P, r * 0.9)                                              # the click a little off the plane: the dome reaches it
g, msg, _s = dome(P, h, sym=True)
check('[Symmetric] 대칭면에서 반지름보다 가까운 클릭: 켜지지 않음', CV.symOf(P, g) is None and msg == CD.DOME_ON_PLANE, f'클릭 x - 중심 = {h["point"].x - P.S.center.x:.1f}, 반지름 {r:.1f}')
h = top_hit(P, r * 1.6)
if check('[Symmetric] 대칭면에서 반지름의 1.6배 떨어진 정수리 지점', h is not None):
    P = fresh()
    g, msg, _s = dome(P, h, sym=True)
    rad, rim, _w = parts(P, g)
    xs = [s.p.x - P.S.center.x for c in rad + rim for s in c.samples]
    mx = [a.pos.x - P.S.center.x for c in rad for a in c.anchors]       # (the anchors, apart from the samples _offPlane reads)
    check('[Symmetric] 대칭면에서 충분히 떨어진 클릭: 켜지고, 앵커가 모두 한쪽에 있음', CV.symOf(P, g) is not None and min(mx) > 0 and min(xs) > P.S.scale * CD.LIFT,
          f'가장 가까운 앵커 {min(mx):.1f}, 표본 {min(xs):.1f}')
P = fresh()
g, msg, _s = dome(P, SPOTS['귀 위'], sym=False)
check('[Symmetric] 끔: 그룹 Symmetry 없음', CV.symOf(P, g) is None and msg == CD.DOME_MADE)

# ---------------- the names, a second dome ----------------
P = fresh()
g1, _m, _s = dome(P, SPOTS['귀 위'])
g2, _m, sel = dome(P, SPOTS['뒤쪽 옆'])
check('두 번째 돔은 Dome 2, 선택은 새 돔', (g1.name, g2.name) == ('Dome 1', 'Dome 2') and sel.items == [g2.id])
g1.name = 'Whorl'
check('이름을 바꾼 뒤의 다음 돔 번호', CD.domeName(P) == 'Dome 3', CD.domeName(P))

# ---------------- the file: saved and read again ----------------
P = fresh()
g, _m, _s = dome(P, SPOTS['관자놀이'], sym=True, walls=True)
rad, rim, walls = parts(P, g)
before = {c.name: ([a.id for a in c.anchors], c.closed, c.para, {k: (v.in_.toArray() if v.in_ else None, v.out.toArray() if v.out else None) for k, v in c.ovr.items()},
                   [a.sec for a in c.anchors], [s.p.toArray() for s in c.samples]) for c in rad + rim}
Q = IO.load_project_text(IO.project_file_text(P))
rebuild_dirty(Q)
g2 = next(x for x in Q.groups() if x.name == g.name)
rad2, rim2, walls2 = parts(Q, g2)
after = {c.name: ([a.id for a in c.anchors], c.closed, c.para, {k: (v.in_.toArray() if v.in_ else None, v.out.toArray() if v.out else None) for k, v in c.ovr.items()},
                  [a.sec for a in c.anchors], [s.p.toArray() for s in c.samples]) for c in rad2 + rim2}
check('[저장] 저장했다 읽으면 같은 돔: 앵커 공유, 닫힌 테두리, 단면, 고정 핸들, 표본', before == after and len(walls2) == len(walls) and CV.symOf(Q, g2) is not None
      and rad2[0].anchors[0] is rad2[5].anchors[0] and rim2[0].anchors[3] is rad2[3].anchors[2])

# ---------------- Apply Symmetry, Duplicate: the rim stays closed (the fork's fix) ----------------
P = fresh()
g, _m, _s = dome(P, SPOTS['관자놀이'], sym=True, walls=True)
rad, rim, walls = parts(P, g)
mg, msg = SY.applySymmetry(P, g)
rebuild_dirty(P)
if check('[Apply Symmetry] 거울 그룹이 생김', mg is not None, str(msg)):
    mrad, mrim, mwalls = parts(P, mg)
    cx = P.S.center.x
    ok = len(mrad) == 8 and len(mrim) == 1 and len(mwalls) == 8 and len({a.id for c in mrad + mrim for a in c.anchors}) == 17
    check('[Apply Symmetry] 거울 돔: 방사 8, 닫힌 테두리 1, 벽 8, 앵커 17', ok, f'{len(mrad)} / {len(mrim)} / {len(mwalls)}')
    if ok:
        worst = 0.0
        for c, mc in zip(rad + rim, mrad + mrim):
            for s, t in zip(c.samples, mc.samples):
                worst = max(worst, abs((s.p.x - cx) + (t.p.x - cx)), abs(s.p.y - t.p.y), abs(s.p.z - t.p.z))
        check('[Apply Symmetry] 거울 커브의 표본이 원본의 거울상(테두리의 마지막 구간 포함)', worst < 1e-6 and len(mrim[0].samples) == len(rim[0].samples), f'최대 차이 {worst:.2g}')
        data, open_e, bad = mesh_of(P, mg)
        check('[Apply Symmetry] 거울 돔의 변환 메시: 열린 엣지 8개, 비다양체 0', len(open_e) == 8 and not bad, f'faces {len(data.faces)} open {len(open_e)}')
P = fresh()
g, _m, _s = dome(P, SPOTS['관자놀이'], walls=True)
rad, rim, walls = parts(P, g)
made, new_items, _na = duplicate.duplicateSelection(P, [g.id], [])
rebuild_dirty(P)
if check('[Duplicate] 돔 그룹의 사본이 생김', bool(made) and made[0].type == 'group'):
    drad, drim, dwalls = parts(P, made[0])
    ok = len(drad) == 8 and len(drim) == 1 and len(dwalls) == 8
    check('[Duplicate] 사본: 방사 8, 닫힌 테두리 1, 벽 8, 원본과 앵커를 공유하지 않음', ok and not ({a.id for c in drad + drim for a in c.anchors} & {a.id for c in rad + rim for a in c.anchors}),
          f'{len(drad)} / {len(drim)} / {len(dwalls)}')
    if ok:
        worst = max(s.p.distanceTo(t.p) for c, d in zip(rad + rim, drad + drim) for s, t in zip(c.samples, d.samples))
        check('[Duplicate] 사본의 커브 모양이 원본과 같음(테두리의 마지막 구간 포함)', worst < 1e-9 and len(drim[0].samples) == len(rim[0].samples), f'{worst:.2g}')
rimc = rim[0]
single, _ni, _na = duplicate.duplicateSelection(P, [rimc.id], [])
check('[Duplicate] 닫힌 커브 하나만 복제해도 닫힌 채로', bool(single) and single[0].closed and len(single[0].anchors) == 8)

# ---------------- an anchor put into the rim's last stretch (the fork's fix) ----------------
P = fresh()
g, _m, _s = dome(P, SPOTS['관자놀이'], walls=True)
rad, rim, walls = parts(P, g)
rimc = rim[0]
seam = [s for s in rimc.samples if s.seg == len(rimc.anchors) - 1]
check('[삽입] 테두리의 마지막 구간(8 -> 1)이 표본에 있음', len(seam) > 4, str(len(seam)))
a = edit.insertAnchorAt(P, rimc, len(rimc.anchors) - 1, seam[len(seam) // 2].p.clone())
rebuild_dirty(P)
check('[삽입] 마지막 구간에 넣은 앵커가 테두리의 끝에 들어감(닫힌 채)', rimc.anchors[-1] is a and len(rimc.anchors) == 9 and rimc.closed and all(a is not x for c in rad for x in c.anchors))
b = edit.insertAnchorAt(P, rimc, 2, [s for s in rimc.samples if s.seg == 2][10].p.clone())
check('[삽입] 다른 구간은 전과 같이 그 자리에', rimc.anchors[3] is b and len(rimc.anchors) == 10)
c0 = rad[4]
m = edit.insertAnchorAt(P, c0, 0, [s for s in c0.samples if s.seg == 0][12].p.clone())
check('[삽입] 방사 커브에 넣은 앵커는 그 커브에만', c0.anchors[1] is m and len(c0.anchors) == 4 and all(m is not x for c in rad if c is not c0 for x in c.anchors))
# (an open curve whose two ends are the first and last anchor of a closed one: both get the anchor, as welded curves do)
P = fresh()
g, _m, _s = dome(P, SPOTS['관자놀이'])
rad, rim, _w = parts(P, g)
rimc = rim[0]
chord = edit.makeCurve(P, g.id); chord.anchors = [rimc.anchors[-1], rimc.anchors[0]]
rebuild_dirty(P)
a = edit.insertAnchorAt(P, chord, 0, chord.samples[12].p.clone())
check('[삽입] 이음매를 따라 용접된 커브에 넣으면 테두리에도 들어감', chord.anchors[1] is a and rimc.anchors[-1] is a and len(rimc.anchors) == 9)

# ---------------- paint selection across the rim's seam (edit.curvesOnSegment, as insertOnSegment) ----------------
def old_curvesOnSegment(P, c, seg):
    """the original's curvesOnSegment, as it was before the fork's fix (to compare the open curves with)"""
    from hairmesh.core.js import at, index_of
    p = at(c.anchors, seg); q = at(c.anchors, seg + 1); out = [c.id]
    if p is None or q is None:
        return out
    for h in edit.hairCurves(P):
        if h is c or not edit.isVisible(P, h):
            continue
        i = index_of(h.anchors, p); j = index_of(h.anchors, q)
        if i >= 0 and j >= 0 and abs(i - j) == 1:
            out.append(h.id)
    return out


P = fresh()
g, _m, _s = dome(P, SPOTS['관자놀이'])
rad, rim, _w = parts(P, g)
rimc = rim[0]
chord = edit.makeCurve(P, g.id); chord.anchors = [rimc.anchors[-1], rimc.anchors[0]]
rebuild_dirty(P)
last = len(rimc.anchors) - 1
check('[페인트] 테두리의 마지막 구간(8 -> 1)을 칠하면 그 구간을 공유하는 커브도', sorted(edit.curvesOnSegment(P, rimc, last)) == sorted([rimc.id, chord.id]), str(edit.curvesOnSegment(P, rimc, last)))
check('[페인트] 이음매를 공유하는 커브를 칠하면 테두리도', sorted(edit.curvesOnSegment(P, chord, 0)) == sorted([chord.id, rimc.id]), str(edit.curvesOnSegment(P, chord, 0)))
check('[페인트] 테두리의 다른 구간은 전과 같음', all(edit.curvesOnSegment(P, rimc, k) == old_curvesOnSegment(P, rimc, k) for k in range(last)))
check('[페인트] 마지막 구간을 넘는 번호는 그 커브만', edit.curvesOnSegment(P, rimc, last + 1) == [rimc.id])
# (both ways, as the insert: the segment painted is the one a right click would put an anchor into)
ends = edit.segmentEnds(rimc, last)
check('[페인트] 칠하는 구간과 삽입하는 구간이 같은 앵커(마지막 -> 처음)', ends == (rimc.anchors[-1], rimc.anchors[0]))
# (a disc's ring keeps the original's answer: no segment after its last point, and it is no neighbour of others)
rimc.ring = 999999
check('[페인트] 디스크 링이면 마지막 구간에 이음매 없음(원본대로)', edit.curvesOnSegment(P, rimc, last) == [rimc.id] and edit.segmentEnds(rimc, last)[1] is None)
check('[페인트] 디스크 링은 이음매 이웃으로 잡히지 않음', edit.curvesOnSegment(P, chord, 0) == [chord.id], str(edit.curvesOnSegment(P, chord, 0)))
check('[페인트] 디스크 링: segmentIn이 마지막·처음 앵커를 이웃으로 보지 않음', edit.segmentIn(rimc, rimc.anchors[-1], rimc.anchors[0]) is None and edit.segmentIn(rimc, rimc.anchors[0], rimc.anchors[1]) == 1)
n_ring = len(rimc.anchors)
a_ring = edit.insertAnchorAt(P, chord, 0, chord.samples[len(chord.samples) // 2].p.clone())
check('[삽입] 디스크 링이면 이음매를 공유하는 커브에 넣어도 링에는 들어가지 않음', len(rimc.anchors) == n_ring and chord.anchors[1] is a_ring and all(x is not a_ring for x in rimc.anchors))
rimc.ring = None
# (a closed curve passing the same anchor twice, [A, C, B, D, E, B], and an open one [B, A] along its seam: both ways)
P = fresh()
g, _m, _s = dome(P, SPOTS['관자놀이'])
rad, rim, _w = parts(P, g)
R = rim[0].anchors
A_, B_, C_, D_, E_ = R[0], R[2], R[1], R[3], R[4]
loop = edit.makeCurve(P, g.id); loop.closed = True; loop.anchors = [A_, C_, B_, D_, E_, B_]
bridge = edit.makeCurve(P, g.id); bridge.anchors = [B_, A_]
rebuild_dirty(P)
check('[반복 앵커] 닫힌 커브의 이음매(B -> A)를 칠하면 열린 커브도', set(edit.curvesOnSegment(P, loop, 5)) >= {loop.id, bridge.id}, str(edit.curvesOnSegment(P, loop, 5)))
check('[반복 앵커] 열린 커브(B -> A)를 칠하면 닫힌 커브도', set(edit.curvesOnSegment(P, bridge, 0)) >= {loop.id, bridge.id}, str(edit.curvesOnSegment(P, bridge, 0)))
x = edit.insertAnchorAt(P, bridge, 0, bridge.samples[len(bridge.samples) // 2].p.clone())
check('[반복 앵커] 열린 커브에 넣으면 닫힌 커브의 이음매(끝)에도 들어감', bridge.anchors[1] is x and loop.anchors[-1] is x and len(loop.anchors) == 7, str([R.index(a) if a in R else 'new' for a in loop.anchors]))
y = edit.insertAnchorAt(P, loop, 3, [s for s in loop.samples if s.seg == 3][5].p.clone())
check('[반복 앵커] 닫힌 커브의 가운데 구간(D -> E)에 넣으면 그 자리에', loop.anchors[4] is y and len(loop.anchors) == 8)

# (every open curve of the example, every segment: as before the fix)
P = fresh()
diff = [(c.name, k) for c in edit.hairCurves(P) if not c.closed for k in range(len(c.anchors) + 1)
        if edit.curvesOnSegment(P, c, k) != old_curvesOnSegment(P, c, k)]
n_open = sum(1 for c in edit.hairCurves(P) if not c.closed)
check(f'[페인트] 예제의 열린 커브 {n_open}개 모든 구간: 전과 같은 결과', n_open > 0 and not diff, str(diff[:5]))

# ---------------- a lock's end attaches to the rim ----------------
P = fresh()
g, _m, _s = dome(P, SPOTS['관자놀이'])
rad, rim, _w = parts(P, g)
rimc = rim[0]
lock = edit.makeCurve(P, g.id)
p0 = rimc.samples[30].p.clone()
lock.anchors = [edit.newAnchor(P, p0.clone().add(V3(2, 1, 0))), edit.newAnchor(P, p0.clone().add(V3(30, -40, 10)))]
rebuild_dirty(P)
end = lock.anchors[0]
check('[부착] 락의 끝을 테두리에 붙일 수 있음', attach.canReceive(P, rimc) and attach.refusal(P, end, rimc) is None, str(attach.refusal(P, end, rimc)))
attach.attachTip(P, end, rimc)
rebuild_dirty(P)
check('[부착] 붙인 끝이 테두리 위에 놓임', end.att is not None and end.att.c == rimc.id and min(s.p.distanceTo(end.pos) for s in rimc.samples) < P.S.scale * 0.01)

# ---------------- the reference crown: what it made before the dome ----------------
import crown_golden as CG  # noqa: E402
with open(CG.GOLDEN, encoding='utf-8') as f:
    want = json.load(f)
have = json.loads(json.dumps(CG.everything()))
bad = [k for k in sorted(set(want) | set(have)) if want.get(k) != have.get(k)]
check(f'[기존 크라운] Create Crown과 클릭(정수리·옆·뒤) x Symmetric 켬·끔 x 머리 보임·숨김 {len(want)}가지가 변경 전 코드의 결과와 비트 단위로 같음', not bad and len(want) == 16, str(bad))

failed = [n for ok, n in RESULTS if not ok]
print(f'SUMMARY 통과 {len(RESULTS) - len(failed)} / 실패 {len(failed)}')
for n in failed:
    print('  failed:', n)
sys.exit(1 if failed else 0)
