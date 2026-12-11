# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.15: unit tests of Patch conversion (phase 2b: model/IO srcPatches,
# convert.py joinPatch / patchJoinEps / conversionPlan / convert_groups / buildConvMesh, conversion.py
# startConversion / meshSignature / setView / cancelConversion). Pure Python, no bpy:
#   "<Blender 5.3>/5.3/python/bin/python.exe" -X utf8 tests/test_patch_convert.py
import json
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import (                                         # noqa: E402
    conversion as CONV,
    convert as CV,
    edit,
    groups as G,
    hairmesh_io as IO,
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
plan_pts = CV.conversionPlanPatches(P_po)
check('c: conversionPlan이 패치 전용 그룹 포함(3-튜플 유지)',
      len(plan) == 1 and len(plan[0]) == 3 and plan[0] == (g_po, 0, 0) and plan_pts == {g_po.id: 1},
      f'plan={plan}, patches={plan_pts}')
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


bad = [n for ok, n in RESULTS if not ok]
print(f'SUMMARY 통과 {len(RESULTS) - len(bad)} / 실패 {len(bad)}')
sys.exit(1 if bad else 0)
