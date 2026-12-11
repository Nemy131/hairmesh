# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.16: unit tests of Patch conversion (phase 2b: model/IO srcPatches,
# convert.py joinPatch / patchJoinEps / conversionPlan / convert_groups / buildConvMesh, conversion.py
# startConversion / meshSignature / setView / cancelConversion). Pure Python, no bpy:
#   "<Blender 5.3>/5.3/python/bin/python.exe" -X utf8 tests/test_patch_convert.py
import json
import math
import os
import random
import sys
import time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import (                                         # noqa: E402
    conversion as CONV,
    convert as CV,
    edit,
    effects as E,
    groups as G,
    hairmesh_io as IO,
    model as M,
    patches as PT,
    rows as RW,
    walls as WL,
)
from hairmesh.core.curves import rebuild_dirty                      # noqa: E402
from hairmesh.core.geom import faceNormal                           # noqa: E402
from hairmesh.core.meshdata import mesh_problems                    # noqa: E402
from hairmesh.core.vec3 import V3                                   # noqa: E402

RESULTS = []


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('PASS' if ok else 'FAIL', name, '|', detail, flush=True)
    return ok


def curve(P, anchors, parent=None):
    c = edit.makeCurve(P, parent); c.anchors = list(anchors); c.dirty = True
    return c


def wall_patch_scene(xoff=2.0, rows=3, step=0.5, cols=None):
    """4 curves welded at 4 corners (quad loop) + a 5th curve making a wall with side 0 curve, all in one ticked group."""
    P = edit.new_project()
    P.settings.step = step
    g = G.createGroup(P, None, 'PatchWall')
    if g.id not in P.settings.convChecked:
        P.settings.convChecked.append(g.id)
    C0 = edit.newAnchor(P, V3(xoff, 1.0, 0.0))
    C1 = edit.newAnchor(P, V3(xoff, 1.0, 2.0))
    C2 = edit.newAnchor(P, V3(xoff + 1.5, 1.0, 2.0))
    C3 = edit.newAnchor(P, V3(xoff + 1.5, 1.0, 0.0))
    q0 = curve(P, [C0, C1], g.id)
    q1 = curve(P, [C1, C2], g.id)
    q2 = curve(P, [C2, C3], g.id)
    q3 = curve(P, [C3, C0], g.id)
    W0 = edit.newAnchor(P, V3(xoff - 1.0, 1.0, 0.0))
    W1 = edit.newAnchor(P, V3(xoff - 1.0, 1.0, 2.0))
    q4 = curve(P, [W0, W1], g.id)
    wall = WL.makeSurface(P, q0, q4)
    assert wall is not None
    rebuild_dirty(P)
    T = RW.buildRowTables(P).T
    if cols is None:
        cols = max(1, len(T[q0.id].rows) - 1)
    pt, msg = PT.makePatch(P, [q0, q1, q2, q3], rows=rows, cols=cols)
    assert pt is not None and msg is None, msg
    rebuild_dirty(P)
    return P, g, wall, pt, T


def min_pair_dist(pos):
    best = float('inf')
    n = len(pos)
    for i in range(n):
        pi = pos[i]
        for j in range(i + 1, n):
            d = pi.distanceTo(pos[j])
            if d < best:
                best = d
    return best


def problems(data):
    return mesh_problems([p.toArray() for p in data.pos], data.faces)


def dup_directed_edges(faces):
    """fork.16: directed edges (u, v) appearing more than once across `faces` (empty = consistent winding)."""
    seen = set()
    dups = []
    for f in faces:
        n = len(f)
        for k in range(n):
            e = (f[k], f[(k + 1) % n])
            if e in seen:
                dups.append(e)
            seen.add(e)
    return dups


# ======================= a) wall + patch sharing side 0 curve =======================
P, g, wall, pt, T = wall_patch_scene(xoff=2.0, rows=3, step=0.5)
eps = CV.patchJoinEps(P)
check('a: patchJoinEps = 1e-4 * defaultStep', abs(eps - 1e-4 * IO.defaultStep(P)) < 1e-18, eps)

wall_only = CV.buildGroupMesh(P, [wall], T)
pd = PT.patchData(P, pt)
wall_verts = len(wall_only.pos)
patch_verts = len(pd.pos)

dbg_map = {}
ms = CV.convert_groups(P, T, dbg_per_mesh=dbg_map)
check('a: convert_groups가 메시 1개 생성', len(ms) == 1 and ms[0].srcPatches == [pt.id] and ms[0].srcSurfs == [wall.id], len(ms))
m = ms[0]
pj = dbg_map[m.id].get('patchJoin')
check('a: dbg["patchJoin"] 통계 기록 (joined > 0)',
      pj is not None and pj['joined'] >= 2 and pj['joined'] + pj['open'] == len(set(pd.bmap.values())),
      f'joined={pj["joined"] if pj else None}, open={pj["open"] if pj else None}, bverts={len(set(pd.bmap.values()))}')
check('a: 정점 수 = 벽 정점 + 패치 정점 - joined',
      len(m.data.pos) == wall_verts + patch_verts - pj['joined'],
      f'got={len(m.data.pos)}, expected={wall_verts + patch_verts - pj["joined"]} (wall={wall_verts}, patch={patch_verts}, joined={pj["joined"]}, open={pj["open"]})')
check('a: 면 수 = 벽 면 + 패치 면',
      len(m.data.faces) == len(wall_only.faces) + len(pd.faces),
      f'{len(m.data.faces)} == {len(wall_only.faces)} + {len(pd.faces)}')
dmin = min_pair_dist(m.data.pos)
check('a: eps 이내 중복 정점 없음', dmin > eps, f'min_dist={dmin:.6g}, eps={eps:.6g}')
probs = problems(m.data)
check('a: clean faces (mesh_problems == [])', probs == [], probs)
dups_a = dup_directed_edges(m.data.faces)
check('a: 방향 중복 엣지 없음 (일관된 와인딩)', dups_a == [], dups_a)

# joinPatch does not mutate inputs
base_pos0 = [p.toArray() for p in wall_only.pos]
base_faces0 = [list(f) for f in wall_only.faces]
patch_pos0 = [p.toArray() for p in pd.pos]
patch_faces0 = [list(f) for f in pd.faces]
jp = CV.joinPatch(wall_only, pd, eps)
check('a: joinPatch 입력 미변경 & 통계 속성',
      [p.toArray() for p in wall_only.pos] == base_pos0 and wall_only.faces == base_faces0
      and [p.toArray() for p in pd.pos] == patch_pos0 and pd.faces == patch_faces0
      and jp.joined == pj['joined'] and jp.open == pj['open'] and jp.dropped == 0,
      f'joined={jp.joined}, open={jp.open}, dropped={jp.dropped}')


# ======================= b) Symmetry on, off the mirror plane =======================
P_sym, g_sym, wall_sym, pt_sym, T_sym = wall_patch_scene(xoff=2.0, rows=3, step=0.5)
G.setSym(P_sym, g_sym, on=True, axis='x')
ms_sym = CV.convert_groups(P_sym, T_sym)
m_sym = ms_sym[0]
check('b: Symmetry on (대칭면 밖) -> 면 2배, 정점 2배, symBaked=True',
      m_sym.symBaked is True
      and len(m_sym.data.faces) == 2 * len(m.data.faces)
      and len(m_sym.data.pos) == 2 * len(m.data.pos),
      f'verts={len(m_sym.data.pos)} (2x={2 * len(m.data.pos)}), faces={len(m_sym.data.faces)} (2x={2 * len(m.data.faces)})')
check('b: Symmetry 메시 clean faces', problems(m_sym.data) == [], problems(m_sym.data))


# ======================= c) Patch-only group (no walls) =======================
P_po = edit.new_project()
g_po = G.createGroup(P_po, None, 'PatchOnly')
if g_po.id not in P_po.settings.convChecked:
    P_po.settings.convChecked.append(g_po.id)
A0 = edit.newAnchor(P_po, V3(0, 1.5, 0))
A1 = edit.newAnchor(P_po, V3(2, 1.5, 0))
A2 = edit.newAnchor(P_po, V3(2, 1.5, 2))
A3 = edit.newAnchor(P_po, V3(0, 1.5, 2))
pcs = [curve(P_po, [A0, A1], g_po.id), curve(P_po, [A1, A2], g_po.id),
       curve(P_po, [A2, A3], g_po.id), curve(P_po, [A3, A0], g_po.id)]
pt_po, msg = PT.makePatch(P_po, pcs, rows=3, cols=4)
check('c: 패치 전용 그룹 생성', pt_po is not None and msg is None, msg)
plan = CV.conversionPlan(P_po)
check('c: conversionPlan이 패치 전용 그룹 포함(3-튜플 유지)',
      len(plan) == 1 and len(plan[0]) == 3 and plan[0] == (g_po, 0, 0),
      f'plan={plan}')
T_po = RW.buildRowTables(P_po).T
dbg_po = {}
ms_po = CV.convert_groups(P_po, T_po, dbg_per_mesh=dbg_po)
check('c: convert_groups가 rows*cols 면 & srcPatches=[pt.id] 메시 생성',
      len(ms_po) == 1 and ms_po[0].srcPatches == [pt_po.id] and ms_po[0].srcSurfs == []
      and len(ms_po[0].data.faces) == pt_po.rows * pt_po.cols
      and len(ms_po[0].data.pos) == (pt_po.rows + 1) * (pt_po.cols + 1),
      f'verts={len(ms_po[0].data.pos)}, faces={len(ms_po[0].data.faces)}, srcPatches={ms_po[0].srcPatches}')
check('c: 패치 전용 메시 clean faces', problems(ms_po[0].data) == [], problems(ms_po[0].data))


# ======================= d) meshSignature =======================
grid_rev = {wall.id: 1}
sig0 = CONV.meshSignature(P, m, grid_rev)
check('d: meshSignature 비어있지 않음', sig0 is not None and isinstance(sig0, str))
check('d: 변경 없으면 signature 동일', CONV.meshSignature(P, m, grid_rev) == sig0)

# unrelated item change
g_other = G.createGroup(P, None, 'Unrelated')
u0 = edit.newAnchor(P, V3(-5, 0, 0)); u1 = edit.newAnchor(P, V3(-5, 0, 1))
_uc = curve(P, [u0, u1], g_other.id)
rebuild_dirty(P)
check('d: 무관한 아이템 추가 시 signature 불변', CONV.meshSignature(P, m, grid_rev) == sig0)

# patch rows change
PT.setPatchProp(P, pt, 'rows', pt.rows + 1)
sig_rows = CONV.meshSignature(P, m, grid_rev)
check('d: patch rows 변경 시 signature 변경', sig_rows != sig0)
PT.setPatchProp(P, pt, 'rows', pt.rows - 1)

# patch bulge change
PT.setPatchProp(P, pt, 'bulge', 0.25)
sig_bulge = CONV.meshSignature(P, m, grid_rev)
check('d: patch bulge 변경 시 signature 변경', sig_bulge != sig0 and sig_bulge != sig_rows)
PT.setPatchProp(P, pt, 'bulge', 0.0)
check('d: 원복 시 원래 signature 복원', CONV.meshSignature(P, m, grid_rev) == sig0)

# mesh without patches keeps old signature shape & stability
P_np = edit.new_project()
P_np.settings.step = 0.5
g_np = G.createGroup(P_np, None, 'WallOnly')
if g_np.id not in P_np.settings.convChecked:
    P_np.settings.convChecked.append(g_np.id)
c_a = curve(P_np, [edit.newAnchor(P_np, V3(0, 1, 0)), edit.newAnchor(P_np, V3(0, 1, 2))], g_np.id)
c_b = curve(P_np, [edit.newAnchor(P_np, V3(1, 1, 0)), edit.newAnchor(P_np, V3(1, 1, 2))], g_np.id)
s_np = WL.makeSurface(P_np, c_a, c_b)
rebuild_dirty(P_np)
T_np = RW.buildRowTables(P_np).T
m_np = CV.convert_groups(P_np, T_np, register=True)[0]
sig_np1 = CONV.meshSignature(P_np, m_np, {s_np.id: 1})
sig_np2 = CONV.meshSignature(P_np, m_np, {s_np.id: 1})
check('d: 패치 없는 메시 signature 유지 (기존 6요소 구조 & 불변)',
      sig_np1 == sig_np2 and len(json.loads(sig_np1)) == 6,
      f'len={len(json.loads(sig_np1))}')


# ======================= e) save / load round-trip =======================
P_io, g_io, wall_io, pt_io, T_io = wall_patch_scene(xoff=2.0, rows=3, step=0.5)
m_io = CV.convert_groups(P_io, T_io, register=True)[0]
d_io = IO.project_to_dict(P_io)
mesh_rec = next(o for o in d_io['items'] if o['type'] == 'mesh' and o['id'] == m_io.id)
check('e: 패치 있는 메시 저장 시 srcPatches 키 포함', mesh_rec.get('srcPatches') == [pt_io.id], mesh_rec.get('srcPatches'))
txt_io = IO.project_file_text(P_io)
P_io2 = IO.load_project_text(txt_io)
m_io2 = P_io2.items[m_io.id]
check('e: 패치 있는 메시 로드 후 srcPatches 및 지오메트리 라운드트립',
      m_io2.srcPatches == [pt_io.id]
      and len(m_io2.data.pos) == len(m_io.data.pos)
      and len(m_io2.data.faces) == len(m_io.data.faces),
      f'srcPatches={m_io2.srcPatches}, verts={len(m_io2.data.pos)}')

d_np = IO.project_to_dict(P_np)
mesh_rec_np = next(o for o in d_np['items'] if o['type'] == 'mesh' and o['id'] == m_np.id)
check('e: 패치 없는 메시 저장 시 srcPatches 키 생략(하위호환)', 'srcPatches' not in mesh_rec_np, list(mesh_rec_np.keys()))
txt_np = IO.project_file_text(P_np)
P_np2 = IO.load_project_text(txt_np)
txt_np2 = IO.project_file_text(P_np2)
P_np3 = IO.load_project_text(txt_np2)
check('e: 패치 없는 메시 로드/재저장 바이트 동일',
      P_np2.items[m_np.id].srcPatches == [] and txt_np2 == txt_np and IO.project_file_text(P_np3) == txt_np2)


# ======================= f) startConversion hides patch; setView live shows it =======================
P_f, g_f, wall_f, pt_f, T_f = wall_patch_scene(xoff=2.0, rows=3, step=0.5)
check('f: 변환 전 패치 visible=True', pt_f.visible is True)
entries, msg_f = CONV.startConversion(P_f, T_f)
check('f: startConversion 성공 및 패치 숨김(visible=False)',
      msg_f is None and len(entries) == 1 and pt_f.visible is False
      and P_f.items[entries[0]].srcPatches == [pt_f.id],
      f'entries={entries}, msg={msg_f}, visible={pt_f.visible}')
CONV.setView(P_f, 'live')
check('f: setView("live") -> 패치 다시 보임(visible=True)',
      pt_f.visible is True and CONV.viewOf(P_f) == 'live',
      f'visible={pt_f.visible}, view={CONV.viewOf(P_f)}')
CONV.setView(P_f, 'baked')
check('f: setView("baked") -> 패치 다시 숨김(visible=False)',
      pt_f.visible is False and CONV.viewOf(P_f) == 'baked',
      f'visible={pt_f.visible}, view={CONV.viewOf(P_f)}')
CONV.cancelConversion(P_f)
check('f: cancelConversion -> 패치 다시 보임(visible=True)', pt_f.visible is True, pt_f.visible)

# also confirm flow
entries2, msg_f2 = CONV.startConversion(P_f, T_f)
n_conf = CONV.confirmConversion(P_f)
check('f: confirmConversion 후에도 패치 숨김, setView("live")로 다시 보임',
      msg_f2 is None and n_conf == 1 and pt_f.visible is False
      and (CONV.setView(P_f, 'live') > 0) and pt_f.visible is True)


# ======================= g) Winding (unflipped & flip=True) =======================
def sum_normal(pos, faces):
    n = V3()
    for f in faces:
        n.add(faceNormal(pos, f))
    return n


P_g, g_g, wall_g, pt_g, T_g = wall_patch_scene(xoff=2.0, rows=3, step=0.5)
pd_g = PT.patchData(P_g, pt_g)
m_g = CV.convert_groups(P_g, T_g)[0]
n_prev = sum_normal(pd_g.pos, pd_g.faces)
n_conv = sum_normal(m_g.data.pos, m_g.data.faces[-len(pd_g.faces):])
check('g: 변환 패치 면 와인딩 == 프리뷰 패치 (dot > 0)',
      n_conv.dot(n_prev) > 0,
      f'dot={n_conv.dot(n_prev):.6g}')

err_flip = PT.setPatchProp(P_g, pt_g, 'flip', True)
pd_flip = PT.patchData(P_g, pt_g)
m_flip = CV.convert_groups(P_g, T_g)[0]
n_prev_flip = sum_normal(pd_flip.pos, pd_flip.faces)
n_conv_flip = sum_normal(m_flip.data.pos, m_flip.data.faces[-len(pd_flip.faces):])
check('g: flip=True 시 프리뷰·변환 메시 함께 반전 (원본 프리뷰와 dot < 0)',
      err_flip is None and n_prev_flip.dot(n_prev) < 0
      and n_conv_flip.dot(n_prev) < 0 and n_conv_flip.dot(n_prev_flip) > 0,
      f'prev_dot={n_prev_flip.dot(n_prev):.6g}, conv_dot={n_conv_flip.dot(n_prev):.6g}, aligned={n_conv_flip.dot(n_prev_flip):.6g}')


# ======================= h) Count mismatch & per-side join stats =======================
sides_a = pj.get('sides', {}).get(pt.id, {}) if pj else {}
s0_a = sides_a.get(0)
check('h: 일치 케이스(a) 공유 변 0 완전 결합 (joined == total)',
      s0_a is not None and s0_a[0] == s0_a[1] and s0_a[1] == pt.cols + 1,
      f'sides={sides_a}')

P_h, g_h, wall_h, pt_h, T_h = wall_patch_scene(xoff=2.0, rows=3, step=0.5, cols=pt.cols + 1)
PT.setPatchProp(P_h, pt_h, 'match', False)                       # fork.17: the 2b behaviour (Match Walls off)
dbg_h = {}
ms_h = CV.convert_groups(P_h, T_h, dbg_per_mesh=dbg_h)
m_h = ms_h[0]
pj_h = dbg_h[m_h.id].get('patchJoin')
sides_h = pj_h.get('sides', {}).get(pt_h.id, {}) if pj_h else {}
s0_h = sides_h.get(0)
probs_h = problems(m_h.data)
check('h: 불일치 케이스(cols = wall rows + 1) 변환 성공 & clean faces',
      len(ms_h) == 1 and probs_h == [],
      f'faces={len(m_h.data.faces)}, probs={probs_h}, sides={sides_h}')
check('h: 불일치 케이스 공유 변 0 부분 결합 (joined < total)',
      s0_h is not None and 0 < s0_h[0] < s0_h[1] and s0_h[1] == pt_h.cols + 1,
      f'sides={sides_h}')


# ======================= i) Patch + patch sharing one curve =======================
P_pp = edit.new_project()
P_pp.settings.step = 0.5
g_pp = G.createGroup(P_pp, None, 'TwoPatches')
if g_pp.id not in P_pp.settings.convChecked:
    P_pp.settings.convChecked.append(g_pp.id)
L0 = edit.newAnchor(P_pp, V3(0.0, 1.0, 0.0))
L1 = edit.newAnchor(P_pp, V3(0.0, 1.0, 2.0))
M0 = edit.newAnchor(P_pp, V3(1.5, 1.0, 0.0))
M1 = edit.newAnchor(P_pp, V3(1.5, 1.0, 2.0))
R0 = edit.newAnchor(P_pp, V3(3.0, 1.0, 0.0))
R1 = edit.newAnchor(P_pp, V3(3.0, 1.0, 2.0))
c_mid = curve(P_pp, [M0, M1], g_pp.id)
c_lt = curve(P_pp, [M1, L1], g_pp.id)
c_ll = curve(P_pp, [L1, L0], g_pp.id)
c_lb = curve(P_pp, [L0, M0], g_pp.id)
c_rt = curve(P_pp, [M1, R1], g_pp.id)
c_rr = curve(P_pp, [R1, R0], g_pp.id)
c_rb = curve(P_pp, [R0, M0], g_pp.id)
rows_pp, cols_pp = 3, 4
pt1, msg1 = PT.makePatch(P_pp, [c_mid, c_lt, c_ll, c_lb], rows=rows_pp, cols=cols_pp)
pt2, msg2 = PT.makePatch(P_pp, [c_mid, c_rt, c_rr, c_rb], rows=rows_pp, cols=cols_pp)
assert pt1 is not None and msg1 is None, msg1
assert pt2 is not None and msg2 is None, msg2
rebuild_dirty(P_pp)
pd1 = PT.patchData(P_pp, pt1)
pd2 = PT.patchData(P_pp, pt2)
T_pp = RW.buildRowTables(P_pp).T
dbg_pp = {}
ms_pp = CV.convert_groups(P_pp, T_pp, dbg_per_mesh=dbg_pp)
m_pp = ms_pp[0]
eps_pp = CV.patchJoinEps(P_pp)
shared_verts = cols_pp + 1
pj_pp = dbg_pp[m_pp.id].get('patchJoin')
check('i: 패치+패치 정점 수 = 패치 합 - 공유 변 정점 수',
      len(ms_pp) == 1
      and len(m_pp.data.pos) == len(pd1.pos) + len(pd2.pos) - shared_verts
      and len(m_pp.data.faces) == len(pd1.faces) + len(pd2.faces)
      and pj_pp is not None and pj_pp['sides'][pt2.id][0] == [shared_verts, shared_verts],
      f'verts={len(m_pp.data.pos)}, expected={len(pd1.pos) + len(pd2.pos) - shared_verts}, sides={pj_pp["sides"] if pj_pp else None}')
dmin_pp = min_pair_dist(m_pp.data.pos)
probs_pp = problems(m_pp.data)
check('i: 패치+패치 eps 이내 중복 정점 없음 & clean faces',
      dmin_pp > eps_pp and probs_pp == [],
      f'min_dist={dmin_pp:.6g}, eps={eps_pp:.6g}, probs={probs_pp}')


# ======================= j) C1: replacedBy & adoptions for patch-only sub-group =======================
P_j = edit.new_project()
P_j.settings.step = 0.5
gA = G.createGroup(P_j, None, 'A')
gB = G.createGroup(P_j, gA.id, 'B')
J0 = edit.newAnchor(P_j, V3(0.0, 1.5, 0.0))
J1 = edit.newAnchor(P_j, V3(1.5, 1.5, 0.0))
J2 = edit.newAnchor(P_j, V3(1.5, 1.5, 1.5))
J3 = edit.newAnchor(P_j, V3(0.0, 1.5, 1.5))
jcs = [curve(P_j, [J0, J1], gB.id), curve(P_j, [J1, J2], gB.id),
       curve(P_j, [J2, J3], gB.id), curve(P_j, [J3, J0], gB.id)]
pt_j, msg_j = PT.makePatch(P_j, jcs, rows=2, cols=3)
assert pt_j is not None and msg_j is None, msg_j
rebuild_dirty(P_j)
T_j = RW.buildRowTables(P_j).T

P_j.settings.convChecked = [gB.id]
entries_b, msg_b = CONV.startConversion(P_j, T_j)
old_mid = entries_b[0] if entries_b else None
n_b = CONV.confirmConversion(P_j)
check('j: 하위 그룹 B 단독 변환 및 확정', msg_b is None and n_b == 1 and old_mid is not None, f'entries={entries_b}, msg={msg_b}')

P_j.settings.convChecked = [gA.id]
entries_a, msg_a = CONV.startConversion(P_j, T_j)
new_mid = entries_a[0] if entries_a else None
ad_j = CONV.adoptions(P_j)
check('j: 상위 그룹 A 변환 시 adoptions가 새 대기 메시 -> 기존 메시 매핑',
      msg_a is None and new_mid is not None and ad_j == {new_mid: old_mid},
      f'adoptions={ad_j}, expected={{{new_mid}: {old_mid}}}')
n_a = CONV.confirmConversion(P_j)
ms_j = CONV.meshes(P_j)
check('j: A 확정 후 패치 포함 메시 정확히 1개만 남음',
      n_a == 1 and len(ms_j) == 1 and ms_j[0].id == new_mid and pt_j.id in (ms_j[0].srcPatches or ()),
      f'meshes={[(x.id, x.srcPatches) for x in ms_j]}')


# ======================= k) C2: joinPatch NaN / inf robustness =======================
base_k = M.MeshData(
    pos=[V3(0.0, 0.0, 0.0), V3(1.0, 0.0, 0.0), V3(1.0, 1.0, 0.0),
         V3(math.nan, 0.0, 0.0), V3(math.inf, 0.0, 0.0), V3(-math.inf, 0.0, 0.0)],
    faces=[[0, 1, 2]],
)
d_k = M.MeshData(
    pos=[V3(0.0, 0.0, 0.0), V3(1.0, 0.0, 0.0), V3(1.0, -1.0, 0.0), V3(math.nan, -1.0, 0.0)],
    faces=[[0, 1, 2, 3]],
)
d_k.bmap = {(0, 0): 0, (0, 1): 1, (1, 0): 1, (1, 1): 2, (2, 0): 2, (2, 1): 3, (3, 0): 3, (3, 1): 0}
err_k = None
jp_k = None
try:
    jp_k = CV.joinPatch(base_k, d_k, 1e-4)
except Exception as exc:
    err_k = exc
check('k: NaN/inf 포함 베이스·패치에서 joinPatch 예외 없음 및 유한 경계 정점 결합',
      err_k is None and jp_k is not None and jp_k.joined == 2 and jp_k.open == 2
      and len(jp_k.pos) == len(base_k.pos) + 2 and len(jp_k.faces) == 2,
      f'err={err_k!r}, joined={jp_k.joined if jp_k else None}, open={jp_k.open if jp_k else None}, verts={len(jp_k.pos) if jp_k else None}')


# ======================= l) C3 (fork.16): patch winding follows joined neighbours =======================
# l1) Synthetic, deterministic: base quad strip on x in [-1, 0], z in [0, 2] whose directed edges along x=0
# run (z0->z1), (z1->z2); patch 2x1 quad grid on x in [0, 1], z in [0, 2] with side 0 on x=0.
base_l1 = M.MeshData(
    pos=[V3(0.0, 0.0, 0.0), V3(0.0, 0.0, 1.0), V3(0.0, 0.0, 2.0),
         V3(-1.0, 0.0, 0.0), V3(-1.0, 0.0, 1.0), V3(-1.0, 0.0, 2.0)],
    faces=[[0, 1, 4, 3], [1, 2, 5, 4]],
)
pos_l1 = [V3(0.0, 0.0, 0.0), V3(0.0, 0.0, 1.0), V3(0.0, 0.0, 2.0),
          V3(1.0, 0.0, 0.0), V3(1.0, 0.0, 1.0), V3(1.0, 0.0, 2.0)]
bmap_l1 = {(0, 0): 0, (0, 1): 1, (0, 2): 2}

# Inconsistent patch: directed edges along x=0 also run (0->1), (1->2) -> must reorient
d_l1_inc = M.MeshData(pos=[p.clone() for p in pos_l1], faces=[[0, 1, 4, 3], [1, 2, 5, 4]])
d_l1_inc.bmap = dict(bmap_l1)
j_l1_inc = CV.PatchJoiner(base_l1, 1e-6)
st_l1_inc = j_l1_inc.add(d_l1_inc)
out_l1_inc = j_l1_inc.data()
dups_l1_inc = dup_directed_edges(out_l1_inc.faces)
check('l1: 비일관 패치 join 시 reoriented=True, joined=3, 방향 중복 엣지 없음',
      st_l1_inc['reoriented'] is True and st_l1_inc['joined'] == 3 and dups_l1_inc == [],
      f'reoriented={st_l1_inc["reoriented"]}, joined={st_l1_inc["joined"]}, dups={dups_l1_inc}')

# Already opposite patch: directed edges along x=0 run (1->0), (2->1) -> no reorient needed
d_l1_opp = M.MeshData(pos=[p.clone() for p in pos_l1], faces=[list(reversed(f)) for f in d_l1_inc.faces])
d_l1_opp.bmap = dict(bmap_l1)
j_l1_opp = CV.PatchJoiner(base_l1, 1e-6)
st_l1_opp = j_l1_opp.add(d_l1_opp)
out_l1_opp = j_l1_opp.data()
dups_l1_opp = dup_directed_edges(out_l1_opp.faces)
check('l1: 이미 반대 방향 엣지 패치 join 시 reoriented=False, joined=3, 방향 중복 엣지 없음',
      st_l1_opp['reoriented'] is False and st_l1_opp['joined'] == 3 and dups_l1_opp == [],
      f'reoriented={st_l1_opp["reoriented"]}, joined={st_l1_opp["joined"]}, dups={dups_l1_opp}')

# User flip=True on inconsistent patch: faces arrive already reversed by user flip; joiner undoes flip, votes, reorients, then re-applies flip
d_l1_uflip = M.MeshData(pos=[p.clone() for p in pos_l1], faces=[list(reversed(f)) for f in d_l1_inc.faces])
d_l1_uflip.bmap = dict(bmap_l1)
j_l1_uflip = CV.PatchJoiner(base_l1, 1e-6)
st_l1_uflip = j_l1_uflip.add(d_l1_uflip, flip=True)
out_l1_uflip = j_l1_uflip.data()
n_pf1 = len(d_l1_inc.faces)
pf1_false = [list(f) for f in out_l1_inc.faces[-n_pf1:]]
pf1_true = [list(f) for f in out_l1_uflip.faces[-n_pf1:]]
check('l1: flip=True 시 패치 면은 flip=False 결과의 정확한 역순',
      st_l1_uflip['reoriented'] is True and st_l1_uflip['joined'] == 3
      and pf1_true == [list(reversed(f)) for f in pf1_false],
      f'reoriented={st_l1_uflip["reoriented"]}, false={pf1_false}, true={pf1_true}')

# l2) Integration: scene (a) with wall flipped so wall faces point opposite to patch preview
P_l2, g_l2, wall_l2, pt_l2, _ = wall_patch_scene(xoff=2.0, rows=3, step=0.5)
wall_l2.p['flip'] = True
rebuild_dirty(P_l2)
T_l2 = RW.buildRowTables(P_l2).T
wall_only_l2 = CV.buildGroupMesh(P_l2, [wall_l2], T_l2)
pd_l2 = PT.patchData(P_l2, pt_l2)
n_wf2 = len(wall_only_l2.faces)
n_pf2 = len(pd_l2.faces)

dbg_l2 = {}
m_l2 = CV.convert_groups(P_l2, T_l2, dbg_per_mesh=dbg_l2)[0]
pj_l2 = dbg_l2[m_l2.id].get('patchJoin')
s0_l2 = pj_l2.get('sides', {}).get(pt_l2.id, {}).get(0) if pj_l2 else None
dups_l2 = dup_directed_edges(m_l2.data.faces)
n_wall_l2 = sum_normal(m_l2.data.pos, m_l2.data.faces[:n_wf2])
n_patch_l2 = sum_normal(m_l2.data.pos, m_l2.data.faces[-n_pf2:])
n_prev_l2 = sum_normal(pd_l2.pos, pd_l2.faces)
check('l2: 반전된 벽 + 패치 통합 변환 시 공유 변 5/5 결합, 방향 중복 엣지 없음, 패치 법선 == 벽 법선',
      len(m_l2.data.faces) == n_wf2 + n_pf2 and s0_l2 == [5, 5]
      and dups_l2 == [] and problems(m_l2.data) == []
      and n_patch_l2.dot(n_wall_l2) > 0 and n_patch_l2.dot(n_prev_l2) < 0,
      f's0={s0_l2}, dups={dups_l2}, probs={problems(m_l2.data)}, wall_dot={n_patch_l2.dot(n_wall_l2):.6g}, prev_dot={n_patch_l2.dot(n_prev_l2):.6g}')

pf2_false = [list(f) for f in m_l2.data.faces[-n_pf2:]]
err_l2_flip = PT.setPatchProp(P_l2, pt_l2, 'flip', True)
m_l2_flip = CV.convert_groups(P_l2, T_l2)[0]
pf2_true = [list(f) for f in m_l2_flip.data.faces[-n_pf2:]]
check('l2: pt.flip=True 시 패치 면은 pt.flip=False 결과의 정확한 역순',
      err_l2_flip is None and pf2_true == [list(reversed(f)) for f in pf2_false],
      f'n_pf={n_pf2}, sample_false={pf2_false[0] if pf2_false else None}, sample_true={pf2_true[0] if pf2_true else None}')


# ======================= m) C6: broken patch in patch-only group =======================
P_m = edit.new_project()
g_m = G.createGroup(P_m, None, 'BrokenPatchOnly')
P_m.settings.convChecked = [g_m.id]
M0_ = edit.newAnchor(P_m, V3(0.0, 1.5, 0.0))
M1_ = edit.newAnchor(P_m, V3(2.0, 1.5, 0.0))
M2_ = edit.newAnchor(P_m, V3(2.0, 1.5, 2.0))
M3_ = edit.newAnchor(P_m, V3(0.0, 1.5, 2.0))
mcs = [curve(P_m, [M0_, M1_], g_m.id), curve(P_m, [M1_, M2_], g_m.id),
       curve(P_m, [M2_, M3_], g_m.id), curve(P_m, [M3_, M0_], g_m.id)]
pt_m, msg_m = PT.makePatch(P_m, mcs, rows=2, cols=2)
assert pt_m is not None and msg_m is None, msg_m
pt_m.sides[0]['a1'] = -999                                          # break corner continuity without deleting the patch
rebuild_dirty(P_m)
T_m = RW.buildRowTables(P_m).T
plan_m = CV.conversionPlan(P_m)
ms_m = CV.convert_groups(P_m, T_m)
check('m: 깨진 패치 전용 그룹은 conversionPlan 및 convert_groups에서 제외',
      PT.validPatch(P_m, pt_m) is False and plan_m == [] and ms_m == [],
      f'valid={PT.validPatch(P_m, pt_m)}, plan={plan_m}, meshes={ms_m}')


# ======================= n) C4: effects._meshes includes patch-only ticked group =======================
em_po = E._meshes(P_po)
em_m = E._meshes(P_m)
check('n: effects._meshes가 유효 패치 전용 체크 그룹 포함 (깨진 패치는 제외)',
      len(em_po) == 1 and em_po[0][0] is g_po and em_po[0][1] == [] and em_m == [],
      f'em_po={em_po}, em_m={em_m}')


# ======================= o) C7: PatchJoiner incremental hashing (20000 base verts, 10 patches) =======================
rng = random.Random(42)
base_o = M.MeshData(
    pos=[V3(rng.uniform(-10.0, 10.0), rng.uniform(-10.0, 10.0), rng.uniform(-10.0, 10.0)) for _ in range(20000)],
    faces=[[0, 1, 2]],
)
eps_o = 1e-4
patches_o = []
for pi in range(10):
    b0 = pi * 5
    pos_p = []
    for r in range(5):
        for s in range(5):
            if r == 0:
                pos_p.append(base_o.pos[b0 + s].clone())
            else:
                pos_p.append(V3(100.0 + pi * 10.0 + s * 0.5, float(r) * 0.5, 0.0))
    faces_p = [[r * 5 + s, r * 5 + s + 1, (r + 1) * 5 + s + 1, (r + 1) * 5 + s] for r in range(4) for s in range(4)]
    bmap_p = {}
    for k in range(5):
        bmap_p[(0, k)] = k
        bmap_p[(2, k)] = 20 + (4 - k)
        bmap_p[(1, k)] = k * 5 + 4
        bmap_p[(3, k)] = (4 - k) * 5
    dp = M.MeshData(pos=pos_p, faces=faces_p)
    dp.bmap = bmap_p
    patches_o.append(dp)
t0_o = time.perf_counter()
joiner_o = CV.PatchJoiner(base_o, eps_o)
stats_o = [joiner_o.add(dp) for dp in patches_o]
out_o = joiner_o.data()
dt_o = time.perf_counter() - t0_o
wrap_o = CV.joinPatch(base_o, patches_o[0], eps_o)
st0 = stats_o[0]
check('o: PatchJoiner 20000정점 베이스 + 10패치 완료 및 첫 패치 통계 == joinPatch 래퍼',
      len(out_o.faces) == 1 + 10 * 16
      and st0['joined'] == wrap_o.joined and st0['open'] == wrap_o.open
      and st0['dropped'] == wrap_o.dropped and st0['sides'] == wrap_o.sides
      and st0['joined'] >= 5,
      f'time={dt_o * 1000:.1f}ms, verts={len(out_o.pos)}, faces={len(out_o.faces)}, joined0={st0["joined"]}, open0={st0["open"]}')


bad = [n for ok, n in RESULTS if not ok]
print(f'SUMMARY 통과 {len(RESULTS) - len(bad)} / 실패 {len(bad)}')
sys.exit(1 if bad else 0)
