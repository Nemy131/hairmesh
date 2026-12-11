# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.12: unit tests of the group Symmetry's Weld Seam (core/convert.py seamWeldDist,
# mirrorData's weld; core/groups.py setSym weld / weldDist): the two halves joined on the mirror plane without Apply Symmetry.
#   "<Blender 5.3>/5.3/python/bin/python.exe" -X utf8 tests/test_sym_weld.py
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import convert as CV, edit, groups as G, model as M   # noqa: E402
from hairmesh.core.vec3 import V3                                   # noqa: E402

RESULTS = []


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('PASS' if ok else 'FAIL', name, '|', detail, flush=True)


P = edit.new_project()
c0 = P.S.center.x
eps = CV.planeEps(P)
auto = CV.seamWeldDefault(P)
check('자동 거리 > planeEps', auto > eps, f'{auto} / {eps}')

# ---- seamWeldDist ----
check('Symmetry 없음 = None', CV.seamWeldDist(P, None) is None)
check('weld 키 없음(이전 프로젝트) = 켜짐, 자동 거리', CV.seamWeldDist(P, {'on': True, 'axis': 'x'}) == auto)
check('weld False = None', CV.seamWeldDist(P, {'on': True, 'axis': 'x', 'weld': False}) is None)
check('weldDist 지정', CV.seamWeldDist(P, {'on': True, 'axis': 'x', 'weldDist': 0.5}) == 0.5)
check('weldDist 0 = 자동', CV.seamWeldDist(P, {'on': True, 'axis': 'x', 'weldDist': 0}) == auto)
check('weldDist가 planeEps보다 작으면 planeEps', CV.seamWeldDist(P, {'on': True, 'axis': 'x', 'weldDist': eps / 10}) == eps)

# ---- mirrorData ----
d = 0.3 * auto                                                      # (within the auto distance, well above planeEps)
quad = M.MeshData(pos=[V3(c0 + d, 0, 0), V3(c0 + 1, 0, 0), V3(c0 + d, 1, 0), V3(c0 + 1, 1, 0)], faces=[[0, 1, 3, 2]])
old = CV.mirrorData(P, quad, 'x')
check('weld 없음: 이전과 같음(정점 8, 면 2)', len(old.pos) == 8 and len(old.faces) == 2)
check('weld None 인자 = 이전과 같음', [p.toArray() for p in CV.mirrorData(P, quad, 'x', None).pos] == [p.toArray() for p in old.pos])
w = CV.mirrorData(P, quad, 'x', auto)
check('weld: 정점 6 (가운데 2개 공유), 면 2', len(w.pos) == 6 and len(w.faces) == 2, f'{len(w.pos)} {len(w.faces)}')
check('weld: 가운데 정점이 대칭면 위로', abs(w.pos[0].x - c0) < 1e-9 and abs(w.pos[2].x - c0) < 1e-9)
check('weld: 미러 면이 원본 가운데 정점(0, 2)을 씀', {0, 2} <= set(w.faces[1]), w.faces[1])
check('weld: 미러 바깥 정점은 반대쪽', all(abs(w.pos[i].x - (c0 - 1)) < 1e-9 for i in (4, 5)))
check('weld: 미러 면은 뒤집힌 순서', w.faces[1] == [0, 5, 4, 2][::-1][::-1] or w.faces[1][::-1][0] == 0, w.faces[1])
check('원본 데이터는 그대로', abs(quad.pos[0].x - (c0 + d)) < 1e-12)
far = M.MeshData(pos=[V3(c0 + 2 * auto, 0, 0), V3(c0 + 1, 0, 0), V3(c0 + 2 * auto, 1, 0), V3(c0 + 1, 1, 0)], faces=[[0, 1, 3, 2]])
wf = CV.mirrorData(P, far, 'x', auto)
check('weld: 거리 밖이면 합치지 않음(정점 8)', len(wf.pos) == 8)
flat = M.MeshData(pos=[V3(c0 + d, 0, 0), V3(c0 - d, 0, 1), V3(c0 + d, 1, 0), V3(c0 - d, 1, 1)], faces=[[0, 1, 3, 2]])
wl = CV.mirrorData(P, flat, 'x', auto)
check('weld: 모든 정점이 가까운 면은 미러하지 않음', len(wl.faces) == 1 and len(wl.pos) == 4, f'{len(wl.pos)} {len(wl.faces)}')
yq = M.MeshData(pos=[V3(0, P.S.center.y + d, 0), V3(0, P.S.center.y + 1, 0), V3(1, P.S.center.y + d, 0)], faces=[[0, 1, 2]])
wy = CV.mirrorData(P, yq, 'y', auto)
check('weld: Y축도 동작(정점 4)', len(wy.pos) == 4, len(wy.pos))

# ---- setSym ----
g = G.createGroup(P, None, 'G')
G.setSym(P, g, on=True)
check('setSym: weld 키 없이 켜짐', 'weld' not in g.sym and CV.seamWeldDist(P, g.sym) == auto)
G.setSym(P, g, weld=False)
check('setSym weld=False', g.sym['weld'] is False and CV.seamWeldDist(P, g.sym) is None and g.sym['on'] is True)
G.setSym(P, g, weld=True, weldDist=0.25)
check('setSym weld=True, weldDist=0.25', g.sym['weld'] is True and CV.seamWeldDist(P, g.sym) == 0.25)
G.setSym(P, g, weldDist=0)
check('setSym weldDist=0 = 자동', g.sym['weldDist'] is None and CV.seamWeldDist(P, g.sym) == auto)
G.setSym(P, g, axis='y')
check('축을 바꿔도 weld 유지', g.sym['axis'] == 'y' and g.sym['weld'] is True)

bad = [n for ok, n in RESULTS if not ok]
print(f'SUMMARY 통과 {len(RESULTS) - len(bad)} / 실패 {len(bad)}')
sys.exit(1 if bad else 0)
