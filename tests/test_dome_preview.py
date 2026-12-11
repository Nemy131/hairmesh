# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh): unit tests of the Dome's preview under the cursor (crowndome.domeOutline): its lines lie on
# the dome a click there makes (walls off, where no stretch was raised out of the head), it follows Radius, Height and
# Curves, Symmetric's mirror, it changes nothing in the project, and it is quick enough for every move of the mouse.
# Pure Python, no bpy:
#   "<Blender 5.3>/5.3/python/bin/python.exe" -X utf8 tests/test_dome_preview.py
# HM_EXAMPLE = the Wolfcut .hairmesh (its head).
import os
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from hairmesh.core import crowndome as CD, crowntool as CT, edit, hairmesh_io as IO   # noqa: E402
from hairmesh.core.curves import rebuild_dirty                                            # noqa: E402
from hairmesh.core.raycast import Box3                                                    # noqa: E402
from hairmesh.core.selection import Selection                                             # noqa: E402
from hairmesh.core.vec3 import V3                                                         # noqa: E402

EXAMPLE = os.environ.get('HM_EXAMPLE') or r'D:\work\아무거나\ZN\Stylized HairMesh Creator HTML V1.0.2\Examples\ExampleProject-Wolfcut.hairmesh'
RESULTS = []
with open(EXAMPLE, encoding='utf-8') as f:
    TEXT = f.read()


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('PASS' if ok else 'FAIL', name, '|', detail, flush=True)
    return ok


def fresh():
    P = IO.load_project_text(TEXT, os.path.basename(EXAMPLE))
    rebuild_dirty(P)
    return P


def side_hit(P, fy, fz, side=1):
    B = Box3().setFromPoints(edit.head_trimesh(P).pos)
    y = B.max.y - (B.max.y - B.min.y) * fy; z = B.min.z + (B.max.z - B.min.z) * fz
    return CT.headHit(P, V3((B.max.x if side > 0 else B.min.x) + side * P.S.scale, y, z), V3(-side, 0, 0))


def top_hit(P):
    B = Box3().setFromPoints(edit.head_trimesh(P).pos)
    return CT.headHit(P, V3(P.S.center.x, B.max.y + P.S.scale, P.S.center.z), V3(0, -1, 0))


def snapshot(P):
    return (len(P.items), P.gen, sorted((a.id, a.pos.x, a.pos.y, a.pos.z) for a in P.anchors.values()))


def gap(line_pts, samples):
    """the farthest a sample of the made dome is from the preview's lines (a point to the nearest segment)"""
    def to_seg(p, a, b):
        ab = b.clone().sub(a); t = ab.lengthSq()
        u = 0.0 if t < 1e-18 else max(0.0, min(1.0, p.clone().sub(a).dot(ab) / t))
        return p.distanceTo(a.clone().addScaledVector(ab, u))
    segs = [(L[i], L[i + 1]) for L in line_pts for i in range(len(L) - 1)]
    return max(min(to_seg(s, a, b) for a, b in segs) for s in samples)


COMPARED = []
P0 = fresh()
SPOTS = {'귀 위': side_hit(P0, 0.30, 0.42), '관자놀이': side_hit(P0, 0.22, 0.62), '뒤쪽 옆': side_hit(P0, 0.28, 0.22), '정수리': top_hit(P0)}
check('클릭 지점 4곳을 찾음', all(SPOTS.values()))

for name, hit in SPOTS.items():
    for share, height, count in ((0.08, 1.0, 8), (0.12, 0.6, 12), (0.05, 1.6, 4)):
        P = fresh()
        r = CD.domeRadius(P, share)
        before = snapshot(P)
        t0 = time.perf_counter()
        L = CD.domeOutline(P, hit['point'].clone(), hit['normal'].clone().normalize(), r, height, count)
        dt = time.perf_counter() - t0
        label = f'{name} r{share:.0%} h{height} n{count}'
        check(f'[{label}] 선 {count + 1}개(커브 {count} + 닫힌 테두리), 테두리의 처음과 끝이 같음', len(L) == count + 1 and L[-1][0].distanceTo(L[-1][-1]) < 1e-9)
        check(f'[{label}] 프로젝트를 바꾸지 않음(항목·gen·앵커 위치)', snapshot(P) == before)
        check(f'[{label}] 계산이 0.1초 안', dt < 0.1, f'{dt * 1000:.1f} ms')
        pts = CD.domePoints(P, hit['point'].clone(), hit['normal'].clone().normalize(), r, height, count)
        g, _msg = CD.createDome(P, Selection([], []), hit['point'].clone(), hit['normal'].clone().normalize(), radius=r, height=height, count=count, walls=False)
        rebuild_dirty(P)
        cs = [c for c in P.curves() if c.parent == g.id]
        rad = [c for c in cs if not c.closed]; rim = [c for c in cs if c.closed][0]
        raised = max(a.pos.distanceTo(b) for a, b in zip([c.anchors[2] for c in rad], pts['rim']))
        check(f'[{label}] 미리보기의 테두리 앵커 = 만든 돔의 테두리 앵커(밀어내기 없을 때)', raised > r * 1e-6 or all(L[-1][i * CD.PREVIEW_STEPS].distanceTo(rad[i].anchors[2].pos) < r * 1e-6 for i in range(count)),
              f'밀어낸 거리 {raised / r:.2f} r')
        if raised <= r * 1e-6:
            COMPARED.append(label)
            made = [[s.p for s in c.samples] for c in (*rad, rim)]
            dev = max(gap([L[i]], made[i]) for i in range(count + 1))        # (each made curve against its own preview line, both ways)
            back = max(gap([M], L[i]) for i, M in enumerate(made))
            check(f"[{label}] 만든 돔의 커브마다 자기 미리보기 선과 겹침(양방향, 반지름의 0.5% 안)", dev < r * 0.005 and back < r * 0.005, f'{dev / r:.4f} r / {back / r:.4f} r')

check('실제 돔과 선을 비교한 경우가 12개 중 10개 이상(밀어낸 경우만 건너뜀)', len(COMPARED) >= 10, str(len(COMPARED)))
P = fresh(); hit = SPOTS['귀 위']; r = CD.domeRadius(P)
one = CD.domeOutline(P, hit['point'].clone(), hit['normal'].clone().normalize(), r)
two = CD.domeOutline(P, hit['point'].clone(), hit['normal'].clone().normalize(), r, sym=True)
cx = P.S.center.x
check('Symmetric: 머리 중앙에서 떨어진 돔은 반대편 거울상까지 그림', len(two) == 2 * len(one) and all(abs((2 * cx - a.x) - b.x) < 1e-9 and abs(a.y - b.y) < 1e-9 for a, b in zip(one[0], two[len(one)])))
top = top_hit(P)
mid = CD.domeOutline(P, top['point'].clone(), top['normal'].clone().normalize(), r, sym=True)
check('Symmetric: 정수리(머리 중앙에 닿는 돔)는 거울상 없음(만들 때처럼)', len(mid) == CD.COUNT + 1)
L = CD.domeOutline(P, hit['point'].clone(), V3(0, 0, 0), r)
check('법선이 0이어도 예외 없이 선을 돌려줌', len(L) == CD.COUNT + 1)

ok = sum(1 for o, _ in RESULTS if o)
print(f'SUMMARY 통과 {ok} / 실패 {len(RESULTS) - ok}')
sys.exit(0 if ok == len(RESULTS) else 1)
