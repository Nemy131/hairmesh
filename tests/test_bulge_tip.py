# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.15: unit tests of Bulge Fade (Tip) (p['tfade']) in
# core/surfaces.py (surfaceData, twinWall), core/effects.py (fadeActs), core/walls.py (segmentsToCurves),
# and .hairmesh round-trip IO.
#   "<Blender 5.3>/5.3/python/bin/python.exe" -X utf8 tests/test_bulge_tip.py
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import edit, effects as E, hairmesh_io as IO, rows, surfaces as SF, union as UN, walls as WL   # noqa: E402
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


def make_wall_project(segs=4, bulge=0.5, tfade=None):
    P = edit.new_project()
    A = edit.makeCurve(P, None)
    B = edit.makeCurve(P, None)
    A.anchors = [edit.newAnchor(P, V3(0.0, float(y), 0.0)) for y in range(4)]
    B.anchors = [edit.newAnchor(P, V3(1.0, float(y), 0.0)) for y in range(4)]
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


# ---- 1. tfade 없음 / 0 / None: 정점 좌표 완전 동일 ----
P, A, B, sf = make_wall_project(segs=4, bulge=0.5)
T = rebuild_tables(P)
d_absent = SF.surfaceData(P, sf, T)
Mw = sf.p['segs'] + 1
R = len(d_absent.pos) // Mw
check('기본 벽 생성 (R > 3)', R > 3, f'R={R}, Mw={Mw}')

sf.p['tfade'] = 0
d_zero = SF.surfaceData(P, sf, T)
sf.p['tfade'] = None
d_none = SF.surfaceData(P, sf, T)
check('tfade 없음 == tfade=0 (비트 동일)', coords(d_absent) == coords(d_zero))
check('tfade 없음 == tfade=None (비트 동일)', coords(d_absent) == coords(d_none))

# ---- 2. tfade=0.5: 끝 행 bulge 0, 뿌리 행 동일, 중간 행 감소 ----
sf.p['tfade'] = 0.5
d_fade = SF.surfaceData(P, sf, T)
kTip = tip_row_index(T, A, B)
kRoot = 0 if kTip == R - 1 else R - 1
# A row inside the fade region (between kTip and kTip +- Lf2)
kMid = max(1, min(R - 2, kTip - (R // 4) if kTip == R - 1 else kTip + (R // 4)))

tip_b = row_bulge(d_fade.pos, kTip, Mw)
check('tfade=0.5: 끝 행 모든 정점이 직선 A-B 위 (bulge=0)', tip_b < 1e-9, f'kTip={kTip}, max_dist={tip_b}')

root_absent = coords(d_absent)[kRoot * Mw:(kRoot + 1) * Mw]
root_fade = coords(d_fade)[kRoot * Mw:(kRoot + 1) * Mw]
check('tfade=0.5: 뿌리 행은 tfade 없음과 완전 동일', root_absent == root_fade, f'kRoot={kRoot}')

mid_absent_b = row_bulge(d_absent.pos, kMid, Mw)
mid_fade_b = row_bulge(d_fade.pos, kMid, Mw)
check('tfade=0.5: 중간 행의 bulge가 감소함', 0 < mid_fade_b < mid_absent_b,
      f'kMid={kMid}, fade={mid_fade_b:.6f} < base={mid_absent_b:.6f}')

# ---- 3. reverseCurves 후 끝(bulge=0) 행이 반대쪽으로 전환 ----
edit.reverseCurves(P, [A, B])
T_rev = rebuild_tables(P)
d_rev = SF.surfaceData(P, sf, T_rev)
R_rev = len(d_rev.pos) // Mw
kTip_rev = tip_row_index(T_rev, A, B)
kRoot_rev = 0 if kTip_rev == R_rev - 1 else R_rev - 1
b_zero_end = row_bulge(d_rev.pos, kTip_rev, Mw)
b_other_end = row_bulge(d_rev.pos, kRoot_rev, Mw)
y_before = T[A.id].rows[kTip].y
y_after = T_rev[A.id].rows[kTip_rev].y
check('reverseCurves 후 끝 행이 물리적으로 반대쪽 끝으로 바뀌고 bulge=0',
      abs(y_before - y_after) > 1.0 and b_zero_end < 1e-9 and b_other_end > 1e-3,
      f'before y={y_before:.2f}, after y={y_after:.2f}, tip_b={b_zero_end:.3e}, root_b={b_other_end:.6f}')

# ---- 4. Second surface (twinWall) ----
sf.p['b2on'] = True
sf.p['b2segs'] = 4
sf.p['b2bulge'] = 0.5
check('hasTwin(sf) == True', SF.hasTwin(sf))
tw = SF.twinWall(sf)
check('twinWall이 tfade를 복사함', tw.p.get('tfade') == 0.5, f"tw.p['tfade']={tw.p.get('tfade')}")
d_tw = SF.surfaceData(P, tw, T_rev)
Mw_tw = tw.p['segs'] + 1
R_tw = len(d_tw.pos) // Mw_tw
kTip_tw = tip_row_index(T_rev, B, A)
tw_tip_b = row_bulge(d_tw.pos, kTip_tw, Mw_tw)
check('twinWall surfaceData 끝 행 bulge=0', tw_tip_b < 1e-9, f'kTip_tw={kTip_tw}, max_dist={tw_tip_b}')

# ---- 5. effects.fadeActs(P, sf, 'tfade') ----
P_eff, _A2, _B2, sf_eff = make_wall_project(segs=4, bulge=0.5, tfade=0.5)
check("fadeActs('tfade'): segs=4, bulge=0.5 -> True", E.fadeActs(P_eff, sf_eff, 'tfade') is True)
sf_eff.p['segs'] = 1
sf_eff.p['bulge'] = 0
check("fadeActs('tfade'): segs=1, bulge=0, no twin -> False", E.fadeActs(P_eff, sf_eff, 'tfade') is False)
sf_eff.p['segs'] = 4
sf_eff.p['bulge'] = 0
check("fadeActs('tfade'): segs=4, bulge=0 -> False", E.fadeActs(P_eff, sf_eff, 'tfade') is False)
sf_eff.p['segs'] = 1
sf_eff.p['bulge'] = 0.5
sf_eff.p['b2on'] = True
sf_eff.p['b2segs'] = 1
check("fadeActs('tfade'): segs=1, hasTwin, b2segs=1 -> False", E.fadeActs(P_eff, sf_eff, 'tfade') is False)
sf_eff.p['b2segs'] = 4
sf_eff.p['b2bulge'] = 0
check("fadeActs('tfade'): segs=1, hasTwin, b2segs=4, b2bulge=0 -> False", E.fadeActs(P_eff, sf_eff, 'tfade') is False)
sf_eff.p.pop('b2bulge', None)
check("fadeActs('tfade'): segs=1, bulge=0.5, hasTwin, b2segs=4 -> True", E.fadeActs(P_eff, sf_eff, 'tfade') is True)

# ---- 6. .hairmesh 저장/로드 라운드트립 ----
P_io, _Ai, _Bi, sf_io = make_wall_project(segs=4, bulge=0.5, tfade=0.35)
txt = IO.project_file_text(P_io)
P_io2 = IO.load_project_text(txt)
surfs2 = P_io2.surfaces()
check('라운드트립 후 tfade 유지', len(surfs2) == 1 and surfs2[0].p.get('tfade') == 0.35,
      f"loaded={surfs2[0].p.get('tfade') if surfs2 else None}")

# ---- 7. Segments -> Curves에서 tfade 복사 ----
P_sc, _As, _Bs, sf_sc = make_wall_project(segs=4, bulge=0.5, tfade=0.4)
sf_sc.p['b2on'] = True
sf_sc.p['b2segs'] = 4
sf_sc.p['b2bulge'] = 0.5
madeC, madeS, msg = WL.segmentsToCurves(P_sc, [sf_sc])
check('Segments->Curves가 새 벽과 twin 벽에 tfade를 복사함',
      msg is None and len(madeS) == 5 and all(w.p.get('tfade') == 0.4 for w in madeS),
      f'msg={msg}, count={len(madeS)}, tfades={[w.p.get("tfade") for w in madeS]}')

# ---- 8. Opposite-direction curves: a/b swap symmetry & twin consistency ----
P_opp, A_opp, B_opp, sf_opp = make_wall_project(segs=4, bulge=0.5, tfade=0.5)
B_opp.anchors.reverse()
B_opp.dirty = True
T_opp = rebuild_tables(P_opp)
Mw_opp = sf_opp.p['segs'] + 1
d_ab = SF.surfaceData(P_opp, sf_opp, T_opp)
R_opp = len(d_ab.pos) // Mw_opp
sf_opp.a, sf_opp.b = sf_opp.b, sf_opp.a
d_ba = SF.surfaceData(P_opp, sf_opp, T_opp)
sf_opp.a, sf_opp.b = A_opp.id, B_opp.id
b_ab_end = row_bulge(d_ab.pos, R_opp - 1, Mw_opp)
b_ab_start = row_bulge(d_ab.pos, 0, Mw_opp)
b_ba_end = row_bulge(d_ba.pos, R_opp - 1, Mw_opp)
b_ba_start = row_bulge(d_ba.pos, 0, Mw_opp)
check('opposite-direction curves: swapping a/b fades at the same end row (R-1)',
      b_ab_end < 1e-9 and b_ba_end < 1e-9 and b_ab_start > 1e-3 and b_ba_start > 1e-3,
      f'ab=({b_ab_start:.4f}..{b_ab_end:.2e}), ba=({b_ba_start:.4f}..{b_ba_end:.2e})')

sf_opp.p['b2on'] = True
sf_opp.p['b2segs'] = 4
sf_opp.p['b2bulge'] = 0.5
tw_opp = SF.twinWall(sf_opp)
d_tw_opp = SF.surfaceData(P_opp, tw_opp, T_opp)
b_tw_end = row_bulge(d_tw_opp.pos, R_opp - 1, Mw_opp)
b_tw_start = row_bulge(d_tw_opp.pos, 0, Mw_opp)
check('opposite-direction curves: twinWall fades at the same end row (R-1)',
      b_tw_end < 1e-9 and b_tw_start > 1e-3,
      f'tw=({b_tw_start:.4f}..{b_tw_end:.2e})')

# ---- 9. Non-numeric tfade (string '0.5') ignored without error ----
P_str, _As2, _Bs2, sf_str = make_wall_project(segs=4, bulge=0.5)
T_str = rebuild_tables(P_str)
d_str_base = SF.surfaceData(P_str, sf_str, T_str)
sf_str.p['tfade'] = '0.5'
d_str_val = SF.surfaceData(P_str, sf_str, T_str)
check("tfade='0.5' (string): no exception and positions equal to no-tfade wall",
      coords(d_str_val) == coords(d_str_base))

# ---- 10. Unite Locks (closeJunction) keeps tfade on new junction walls ----
P_un, A_un, B_un, sf_un = make_wall_project(segs=4, bulge=0.5, tfade=0.45)
made_un = UN.closeJunction(P_un, sf_un, A_un, B_un, 0, 1, 0, 1)
new_walls_un = [it for it in made_un if it.type == 'surface']
check('Unite Locks (closeJunction) keeps tfade on new junction walls',
      len(new_walls_un) >= 1 and all(w.p.get('tfade') == 0.45 for w in new_walls_un),
      f'count={len(new_walls_un)}, tfades={[w.p.get("tfade") for w in new_walls_un]}')

# ---- 11. Crown-rooted wall: kTip is opposite the root ----
P_cr, A_cr, B_cr, sf_cr = make_wall_project(segs=4, bulge=0.5, tfade=0.0)
low_cr = edit.makeCurve(P_cr, None)
low_cr.conn = 'low'
low_cr.anchors = [A_cr.anchors[-1], B_cr.anchors[-1]]
low_cr.dirty = True
edit.addItem(P_cr, 'crown', None, {'low': low_cr.id})
T_cr = rebuild_tables(P_cr)
cr_info = SF.wallCrownRoot(P_cr, sf_cr)
Mw_cr = sf_cr.p['segs'] + 1
d_cr_base = SF.surfaceData(P_cr, sf_cr, T_cr)
R_cr = len(d_cr_base.pos) // Mw_cr
kRoot_cr = 0 if T_cr[A_cr.id].rows[0].distanceTo(cr_info['ea'].pos) <= T_cr[A_cr.id].rows[R_cr - 1].distanceTo(cr_info['ea'].pos) else R_cr - 1
kTip_cr = (R_cr - 1) - kRoot_cr
sf_cr.p['tfade'] = 0.5
d_cr_fade = SF.surfaceData(P_cr, sf_cr, T_cr)
b_cr_base_tip = row_bulge(d_cr_base.pos, kTip_cr, Mw_cr)
b_cr_fade_tip = row_bulge(d_cr_fade.pos, kTip_cr, Mw_cr)
check('crown-rooted wall: kTip is opposite the root (bulge fades to 0 there)',
      cr_info is not None and b_cr_base_tip > 1e-3 and b_cr_fade_tip < 1e-9,
      f'kRoot={kRoot_cr}, kTip={kTip_cr}, base={b_cr_base_tip:.4f}, fade={b_cr_fade_tip:.2e}')

bad = [n for ok, n in RESULTS if not ok]
print(f'SUMMARY 통과 {len(RESULTS) - len(bad)} / 실패 {len(bad)}')
sys.exit(1 if bad else 0)
