# SPDX-License-Identifier: GPL-3.0-or-later
# Fork.22: Tip Fade Offset. Run with python -X utf8 tests/test_tip_fade_offset.py
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import edit, effects as E, hairmesh_io as IO, rows, surfaces as SF, union as UN, walls as WL   # noqa: E402
from hairmesh.core import thicken as TH, wall_presets as WP
from hairmesh.core.curves import rebuildCurve                                                       # noqa: E402
from hairmesh.core.vec3 import V3                                                                   # noqa: E402

RESULTS = []


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('PASS' if ok else 'FAIL', name, '|', detail, flush=True)


def rebuild_tables(P):
    for c in P.curves():
        if c.dirty:
            rebuildCurve(P, c)
    return rows.buildRowTables(P).T


def make_wall_project(segs=4, bulge=0.5, tfade=None, count=4):
    P = edit.new_project()
    A = edit.makeCurve(P, None)
    B = edit.makeCurve(P, None)
    A.anchors = [edit.newAnchor(P, V3(0.0, float(y), 0.0)) for y in range(count)]
    B.anchors = [edit.newAnchor(P, V3(1.0, float(y), 0.0)) for y in range(count)]
    A.dirty = True
    B.dirty = True
    p = {'segs': segs, 'bulge': bulge}
    if tfade is not None:
        p['tfade'] = tfade
    sf = edit.addItem(P, 'surface', None, {'a': A.id, 'b': B.id, 'dirty': True, 'p': p})
    return P, A, B, sf


def coords(d):
    return [(v.x, v.y, v.z) for v in d.pos]


def row_bulge(pos, k, Mw):
    row = pos[k * Mw:(k + 1) * Mw]
    p0, p1 = row[0], row[-1]
    ab = p1.clone().sub(p0)
    L = ab.length()
    if L < 1e-12:
        return max(p.distanceTo(p0) for p in row)
    ab.divideScalar(L)
    return max(V3().crossVectors(p.clone().sub(p0), ab).length() for p in row)


def tip_row_index(T, A, B):
    ra, rb = T[A.id].rows, T[B.id].rows
    R = len(ra)
    la, lb = A.anchors[-1].pos, B.anchors[-1].pos
    d0 = ra[0].distanceTo(la) + rb[0].distanceTo(lb)
    dR = ra[R - 1].distanceTo(la) + rb[R - 1].distanceTo(lb)
    return R - 1 if dR <= d0 else 0


def offset_wall():
    P, A, B, sf = make_wall_project(tfade=0.3)
    sf.p['toff'] = 0.4
    return P, A, B, sf


P, A, B, sf = make_wall_project(count=21)
T = rebuild_tables(P)
base = SF.surfaceData(P, sf, T)
Mw = sf.p['segs'] + 1
R = len(base.pos) // Mw
tip = tip_row_index(T, A, B)
Off = (R - 1) * 0.4
Lf2 = max(1, (R - 1) * 0.3)
flat = [k for k in range(R) if abs(k - tip) <= Off]
middle = [k for k in range(R) if Off < abs(k - tip) < Off + Lf2]
full = [k for k in range(R) if abs(k - tip) >= Off + Lf2]
check('세 구간 모두 비교할 행이 충분함', min(map(len, (flat, middle, full))) >= 2,
      f'R={R}, Off={Off}, Lf2={Lf2}')

sf.p['tfade'] = 0.3
fade_only = coords(SF.surfaceData(P, sf, T))
check('오프셋 없이 팁 감쇠만 적용됨', fade_only != coords(base))
for value in (0, None, '0.4', True, -0.1):
    sf.p['toff'] = value
    check(f'오프셋 {value!r} 무시 시 기존 팁 감쇠 좌표와 완전 동일',
          coords(SF.surfaceData(P, sf, T)) == fade_only)

sf.p['toff'] = 0.4
d = SF.surfaceData(P, sf, T)
xyz, original = coords(d), coords(base)
check('팁부터 오프셋까지 모든 행이 A-B 직선 위에 있음',
      all(row_bulge(d.pos, k, Mw) < 1e-9 for k in flat))
check('감쇠 구간 안의 돌출량은 0과 원래 값 사이임',
      all(0 < row_bulge(d.pos, k, Mw) < row_bulge(base.pos, k, Mw) for k in middle))
check('감쇠 구간 이후에는 원래 좌표와 완전 동일',
      all(xyz[k * Mw:(k + 1) * Mw] == original[k * Mw:(k + 1) * Mw] for k in full))

for value in (1, 1.5):
    sf.p['toff'] = value
    d = SF.surfaceData(P, sf, T)
    check(f'오프셋 {value}이면 전체 벽이 평평함',
          all(row_bulge(d.pos, k, Mw) < 1e-9 for k in range(R)))
for fade in (None, 0):
    sf.p.pop('tfade', None)
    if fade is not None:
        sf.p['tfade'] = fade
    for value in (0, 0.4, 1, 1.5, True, '0.4'):
        sf.p['toff'] = value
        check(f'팁 감쇠 {fade!r}에서 오프셋 {value!r} 무효',
              coords(SF.surfaceData(P, sf, T)) == original)

sf.p.update(tfade=0.3, toff=0.4, b2on=True, b2segs=4, b2bulge=0.5)
tw = SF.twinWall(sf)
second = SF.surfaceData(P, tw, T)
check('보조 벽에도 같은 길이의 평평한 구간이 생김',
      tw.p.get('toff') == 0.4 and all(row_bulge(second.pos, k, Mw) < 1e-9 for k in flat)
      and all(row_bulge(second.pos, k, Mw) > 0 for k in middle + full))

P, A, B, sf = make_wall_project(segs=2)
check('팁 감쇠가 없으면 오프셋 비활성', not E.fadeActs(P, sf, 'toff'))
for value in (0, None, -0.1, True, '0.3'):
    sf.p['tfade'] = value
    check(f'팁 감쇠 {value!r}이면 오프셋 비활성', not E.fadeActs(P, sf, 'toff'))
sf.p['tfade'] = 0.3
check('돌출과 팁 감쇠가 있으면 오프셋 활성', E.fadeActs(P, sf, 'toff'))
sf.p['bulge'] = 0
check('돌출이 없으면 오프셋 비활성', not E.fadeActs(P, sf, 'toff'))
sf.p.update(segs=1, bulge=0.5)
check('폭이 한 구간이면 오프셋 비활성', not E.fadeActs(P, sf, 'toff'))
sf.p.update(b2on=True, b2segs=4, b2bulge=0.5)
check('보조 벽에만 돌출이 있어도 오프셋 활성', E.fadeActs(P, sf, 'toff'))

P, A, B, sf = offset_wall()
loaded = IO.load_project_text(IO.project_file_text(P)).surfaces()
check('저장 후 불러오면 오프셋 유지', len(loaded) == 1 and loaded[0].p.get('toff') == 0.4)
sf.p.update(b2on=True, b2segs=4, b2bulge=0.5)
_, made, msg = WL.segmentsToCurves(P, [sf])
check('곡선 변환 후 새 벽과 보조 벽에 오프셋 복사',
      msg is None and len(made) == 5 and all(w.p.get('toff') == 0.4 for w in made), msg)

P, A, B, sf = offset_wall()
rebuild_tables(P)
ids = TH.thicken(P, sf)['walls']
check('두께 생성 시 새 벽에 오프셋 복사',
      len(ids) == 3 and all(P.items[i].p.get('toff') == 0.4 for i in ids))

P, A, B, sf = offset_wall()
joined = [w for w in UN.closeJunction(P, sf, A, B, 0, 1, 0, 1) if w.type == 'surface']
check('락 결합 시 접합 벽에 오프셋 복사', len(joined) > 0 and all(w.p.get('toff') == 0.4 for w in joined))

P, A, B, sf = offset_wall()
saved = WP.capture(sf)
legacy = {k: v for k, v in saved.items() if k != 'toff'}
check('오프셋 없는 기존 프리셋 허용', WP.validate(legacy) == legacy)
check('기존 프리셋 적용 시 현재 오프셋 유지', WP.apply(P, [sf], legacy) == [] and sf.p['toff'] == 0.4)
sf.p.pop('toff')
check('프리셋 저장 시 기본 오프셋은 0', WP.capture(sf).get('toff') == 0.0)
check('프리셋 적용 후 다시 저장해도 오프셋 유지',
      saved.get('toff') == 0.4 and WP.apply(P, [sf], saved) == [sf] and WP.capture(sf) == saved)
check('같은 프리셋 재적용 시 변경 없음', WP.apply(P, [sf], saved) == [])
for value in (-0.1, 1.5, True, '0.3'):
    try:
        WP.validate(dict(saved, toff=value))
    except ValueError:
        rejected = True
    else:
        rejected = False
    check(f'프리셋의 잘못된 오프셋 {value!r} 거부', rejected)

bad = [n for ok, n in RESULTS if not ok]
print(f'SUMMARY 통과 {len(RESULTS) - len(bad)} / 실패 {len(bad)}')
sys.exit(1 if bad else 0)
