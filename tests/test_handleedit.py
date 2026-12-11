# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh): unit tests of core/handleedit.py (dragging the Bezier handles of an anchor). Pure Python, no bpy:
#   "<Blender 5.3>/5.3/python/bin/python.exe" tests/test_handleedit.py
import json
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import crowntool as CT, edit, handleedit as HE, hairmesh_io as IO   # noqa: E402
from hairmesh.core.crown import crownCurves                         # noqa: E402
from hairmesh.core.curves import bez, curveHandles, curveSegs, markAnchorsDirty, rebuild_dirty   # noqa: E402
from hairmesh.core.selection import Selection                       # noqa: E402
from hairmesh.core.vec3 import V3                                   # noqa: E402

EXAMPLE = os.environ.get('HM_EXAMPLE') or r'D:\work\아무거나\ZN\Stylized HairMesh Creator HTML V1.0.2\Examples\ExampleProject-Wolfcut.hairmesh'
RESULTS = []
EPS = 1e-9


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('PASS' if ok else 'FAIL', name, '|', detail, flush=True)


def curve(P, pts, closed=False, fair=None, rnd=None, anchors=None):
    c = edit.makeCurve(P, None)
    for k, p in enumerate(pts):
        a = anchors[k] if anchors is not None and anchors[k] is not None else edit.newAnchor(P, V3(*p))
        c.anchors.append(a)
    c.closed = closed; c.fair = fair; c.round = rnd; c.dirty = True
    P.gen += 1
    return c


def pts_of(P, c, per=40):
    out = []
    for s in curveSegs(P, c):
        for k in range(per + 1):
            out.append(bez(*s, k / per))
    return out


def dev(p, q):
    return max(a.distanceTo(b) for a, b in zip(p, q)) if len(p) == len(q) else float('inf')


def H(P, c, a):
    return curveHandles(P, c, c.anchors.index(a))


def handle(P, a, nb):
    return next(h for h in HE.handles_of(P, a) if h.nb is nb)


def collinear(a, p, q):
    """p and q on one line through a, on opposite sides"""
    u = p.clone().sub(a.pos); v = q.clone().sub(a.pos)
    if u.length() < EPS or v.length() < EPS:
        return True
    return u.normalize().dot(v.normalize()) < -1 + 1e-9


WAVY = [(0, 0, 0), (1, 0.6, 0.1), (2, 0.2, 0.3), (3, 0.9, 0.2), (4, 0.4, 0), (5, 1.0, -0.2)]


def test_freeze_keeps_shape():
    for sm in (1.0, 0.35, 0.0):
        P = edit.new_project()
        c = curve(P, WAVY, fair=0.4, rnd=0.5)
        a = c.anchors[2]; a.smooth = sm
        rebuild_dirty(P); ref = pts_of(P, c)
        HE.freeze(P, a); rebuild_dirty(P)
        check(f'고정(freeze) 후 모양 불변 (Smoothness {sm})', dev(pts_of(P, c), ref) < 1e-9, f'이탈 {dev(pts_of(P, c), ref):.2e}')
        check(f'고정 후 smooth=1, man 표시 (Smoothness {sm})', a.smooth == 1 and a.man and c.ovr[a.id].in_ is not None and c.ovr[a.id].out is not None)


def test_aligned_and_corner():
    P = edit.new_project()
    c = curve(P, WAVY)
    rebuild_dirty(P)
    a, p, n = c.anchors[2], c.anchors[1], c.anchors[3]
    hd = handle(P, a, n)
    h0 = H(P, c, a); Lin = h0['hin'].distanceTo(a.pos)
    st = HE.begin(P, hd)
    target = hd.pos.clone().add(V3(0.1, 0.5, 0.2))
    HE.drag(P, st, target); rebuild_dirty(P)
    h1 = H(P, c, a)
    check('정렬: 끈 핸들이 목표 위치', h1['hout'].distanceTo(target) < 1e-9, f'{h1["hout"].distanceTo(target):.2e}')
    check('정렬: 반대 핸들이 일직선', collinear(a, h1['hin'], h1['hout']))
    check('정렬: 반대 핸들 길이 유지', abs(h1['hin'].distanceTo(a.pos) - Lin) < 1e-9, f'{h1["hin"].distanceTo(a.pos):.6f} vs {Lin:.6f}')
    HE.drag(P, st, target, corner=True); rebuild_dirty(P)
    h2 = H(P, c, a)
    check('코너(Shift): 끈 핸들만 이동, 반대는 눌렀을 때 그대로', h2['hout'].distanceTo(target) < 1e-9 and h2['hin'].distanceTo(h0['hin']) < 1e-9)
    HE.drag(P, st, target); rebuild_dirty(P)
    check('코너→정렬 전환해도 튀지 않음(누를 때 기준)', H(P, c, a)['hin'].distanceTo(h1['hin']) < 1e-9)
    # end anchor: one handle
    e = c.anchors[0]
    check('끝 앵커는 핸들 1개', len(HE.handles_of(P, e)) == 1 and HE.handles_of(P, e)[0].nb is c.anchors[1])
    return P, c, a, st


def test_frozen_behaviour():
    P = edit.new_project()
    c = curve(P, WAVY)
    rebuild_dirty(P)
    a, n = c.anchors[2], c.anchors[3]
    hd = handle(P, a, n)
    st = HE.begin(P, hd); HE.drag(P, st, hd.pos.clone().add(V3(0.2, 0.4, 0))); rebuild_dirty(P)
    off = {k: (H(P, c, a)[k].clone().sub(a.pos)) for k in ('hin', 'hout')}
    d = V3(0.3, -0.7, 0.25)
    a.pos.add(d); markAnchorsDirty(P, [a]); rebuild_dirty(P)
    moved = {k: (H(P, c, a)[k].clone().sub(a.pos)) for k in ('hin', 'hout')}
    check('앵커 이동 후 핸들 방향·길이 유지', all(off[k].distanceTo(moved[k]) < 1e-9 for k in off))
    ref = pts_of(P, c)
    edit.smoothDrag(P, [a], [1.0], -150); rebuild_dirty(P)
    check('B 드래그(Smoothness) 무영향', a.smooth == 1 and dev(pts_of(P, c), ref) < 1e-12)
    edit.setSmooth(P, [a], 0.2); rebuild_dirty(P)
    check('Smoothness 슬라이더 무영향', a.smooth == 1 and dev(pts_of(P, c), ref) < 1e-12)
    edit.setCurveProp(P, [c], 'round', 1.0); rebuild_dirty(P)
    h_r = H(P, c, a)
    check('Roundness는 고친 앵커 핸들에 무영향', all((h_r[k].clone().sub(a.pos)).distanceTo(moved[k]) < 1e-9 for k in moved))
    edit.setCurveProp(P, [c], 'fair', 1.0); rebuild_dirty(P)
    h_f = H(P, c, a)
    check('Smoothing은 고친 앵커 핸들에 무영향', all((h_f[k].clone().sub(a.pos)).distanceTo(moved[k]) < 1e-9 for k in moved))
    edit.setCurveProp(P, [c], 'round', 0); edit.setCurveProp(P, [c], 'fair', 0)
    edit.recalcHandles(P, [a]); rebuild_dirty(P)
    P2 = edit.new_project(); c2 = curve(P2, [(q.pos.x, q.pos.y, q.pos.z) for q in c.anchors]); rebuild_dirty(P2)
    check('Recalculate Handles로 자동 복귀', not a.man and a.id not in c.ovr and dev(pts_of(P, c), pts_of(P2, c2)) < 1e-9)


def test_esc_and_click():
    P = edit.new_project()
    c = curve(P, WAVY)
    a = c.anchors[2]; a.smooth = 0.5
    rebuild_dirty(P); ref = pts_of(P, c)
    hd = handle(P, a, c.anchors[1])
    st = HE.begin(P, hd); HE.drag(P, st, hd.pos.clone().add(V3(0, 1, 0)))
    HE.restore(P, st); rebuild_dirty(P)
    check('Esc: 모양·Smoothness·표시 원래대로', dev(pts_of(P, c), ref) < 1e-12 and a.smooth == 0.5 and not a.man and a.id not in c.ovr)


def test_closed():
    P = edit.new_project()
    c = curve(P, [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)], closed=True)
    rebuild_dirty(P)
    a = c.anchors[0]
    hs = HE.handles_of(P, a)
    check('닫힌 커브 첫 앵커: 핸들 2개(감김)', len(hs) == 2 and {h.nb.id for h in hs} == {c.anchors[1].id, c.anchors[3].id})
    hd = handle(P, a, c.anchors[3])
    st = HE.begin(P, hd); t = hd.pos.clone().add(V3(-0.2, 0.1, 0.3)); HE.drag(P, st, t); rebuild_dirty(P)
    h = H(P, c, a)
    check('닫힌 커브: 마지막 세그먼트 쪽 핸들 편집·정렬', h['hin'].distanceTo(t) < 1e-9 and collinear(a, h['hin'], h['hout']))


def test_trunk_and_y():
    P = edit.new_project()
    c1 = curve(P, [(0, 0, 0), (1, 0.2, 0), (2, 0.3, 0), (3, 0.2, 0), (4, 0, 0)])
    shared = c1.anchors[1:4]
    c2 = curve(P, [None, None, None, (3.5, -1.0, 0), (4.2, -2.0, 0)], anchors=[*shared, None, None])   # welded along 1..3, leaves at anchor 3
    rebuild_dirty(P)
    a = shared[1]                                                    # inside the trunk
    hs = HE.handles_of(P, a)
    check('용접 줄기 안 앵커: 핸들 2개(공유 세그먼트 1번씩)', len(hs) == 2)
    hd = handle(P, a, shared[2])
    s1 = [s.p for s in c1.samples if s.seg == 2]; s2 = [s.p for s in c2.samples if s.seg == 1]
    same0 = dev(s1, s2)
    st = HE.begin(P, hd); t = hd.pos.clone().add(V3(0, 0.4, 0.2)); HE.drag(P, st, t); rebuild_dirty(P)
    s1 = [s.p for s in c1.samples if s.seg == 2]; s2 = [s.p for s in c2.samples if s.seg == 1]
    check('용접 줄기: 편집한 공유 구간이 두 커브에서 계속 동일', same0 < 1e-9 and dev(s1, s2) < 1e-9, f'전 {same0:.2e}, 후 {dev(s1, s2):.2e}')
    check('용접 줄기: 끈 핸들이 두 커브 모두 목표 위치', H(P, c1, a)['hout'].distanceTo(t) < 1e-9 and H(P, c2, a)['hout'].distanceTo(t) < 1e-9)
    f = shared[2]                                                    # the fork: c1 goes on to (4,0,0), c2 to (3.5,-1,0)
    hs = HE.handles_of(P, f)
    check('갈림길 앵커: 핸들 3개(줄기 + 두 갈래)', len(hs) == 3)
    hd = handle(P, f, c1.anchors[4])
    st = HE.begin(P, hd); t = hd.pos.clone().add(V3(0.1, 0.5, 0)); HE.drag(P, st, t); rebuild_dirty(P)
    h1 = H(P, c1, f); h2 = H(P, c2, f)
    check('갈림길 정렬: c1 갈래를 끌면 줄기 쪽이 일직선', collinear(f, h1['hin'], h1['hout']))
    check('갈림길 정렬: 줄기 공유 핸들이 두 커브에서 같음', h1['hin'].distanceTo(h2['hin']) < 1e-9)
    check('갈림길 정렬: c2 갈래도 줄기와 일직선(길이 유지)', collinear(f, h2['hin'], h2['hout']))
    # Y junction: a branch ending at an interior anchor of a host
    P = edit.new_project()
    host = curve(P, [(0, 0, 0), (1, 0, 0), (2, 0, 0), (3, 0, 0)])
    j = host.anchors[1]
    br = curve(P, [None, (1.5, -1, 0), (2, -2, 0)], anchors=[j, None, None])
    rebuild_dirty(P)
    hs = HE.handles_of(P, j)
    check('Y 정션: 핸들 3개(호스트 2 + 가지 1)', len(hs) == 3)
    hb = handle(P, j, br.anchors[1])
    hin0 = H(P, host, j)
    st = HE.begin(P, hb); t = hb.pos.clone().add(V3(0.3, 0.2, 0)); HE.drag(P, st, t); rebuild_dirty(P)
    check('Y 정션: 가지 핸들만 바뀌고 호스트 핸들은 그대로', H(P, br, j)['hout'].distanceTo(t) < 1e-9
          and all(H(P, host, j)[k].distanceTo(hin0[k]) < 1e-9 for k in ('hin', 'hout')))


def test_io_roundtrip():
    P = edit.new_project()
    c = curve(P, WAVY)
    a = c.anchors[2]; a.smooth = 0.4
    rebuild_dirty(P)
    hd = handle(P, a, c.anchors[3])
    st = HE.begin(P, hd); HE.drag(P, st, hd.pos.clone().add(V3(0.2, 0.3, 0.1))); rebuild_dirty(P)
    ref = pts_of(P, c)
    text = IO.project_file_text(P)
    d = json.loads(text)
    Q = IO.load_project_text(text); rebuild_dirty(Q)
    cq = next(x for x in Q.curves() if x.id == c.id)
    check('저장·읽기 왕복: 모양과 man 유지', dev(pts_of(Q, cq), ref) < 1e-9 and Q.anchors[a.id].man)
    # HairMesh 1.2.0 reads no `hd`: the same shape (s = 1, the offsets are c.ovr)
    for r in (d.get('anchors') or {}).values() if isinstance(d.get('anchors'), dict) else d.get('anchors') or []:
        r.pop('hd', None)
    Q2 = IO.load_project_text(json.dumps(d)); rebuild_dirty(Q2)
    cq2 = next(x for x in Q2.curves() if x.id == c.id)
    check('hd 키 없이 읽어도(원본 1.2.0) 모양 동일', dev(pts_of(Q2, cq2), ref) < 1e-9 and not Q2.anchors[a.id].man and Q2.anchors[a.id].smooth == 1)


def test_crown_mirror():
    if not os.path.exists(EXAMPLE):
        print('SKIP 대칭 크라운: 예제 없음', EXAMPLE)
        return
    P = IO.read_project(EXAMPLE)
    k = P.crowns()[0]
    rebuild_dirty(P)
    CT.crownMakeSymmetric(P, Selection([], []), k, 1); rebuild_dirty(P); CT.crownSymSync(P)
    pm = {}
    for x, y in k.p['sym']['pairs']:
        pm[x] = y; pm[y] = x
    cx = P.S.center.x
    found = None
    for r in crownCurves(P, k):
        c = r['c']
        for a in c.anchors[1:-1]:
            if a.id in pm and abs(a.pos.x - cx) > 1 and HE.can_edit(P, a):
                found = (c, a, P.anchors[pm[a.id]]); break
        if found:
            break
    check('대칭 크라운: 쌍이 있는 안쪽 앵커 찾음', found is not None)
    if not found:
        return
    c, a, b = found
    hd = handle(P, a, c.anchors[c.anchors.index(a) + 1])
    st = HE.begin(P, hd)
    check('대칭 크라운: 짝도 함께 고정', st.pair is not None and b.man)
    t = hd.pos.clone().add(V3(2.0, 3.0, 1.5)); HE.drag(P, st, t); rebuild_dirty(P)
    CT.crownSymSync(P); rebuild_dirty(P)
    worst = 0.0
    for h in P.anchor_curves().get(b.id, ()):
        if not HE.editable(h):
            continue
        hb = H(P, h, b)
        for key in ('hin', 'hout'):
            m = V3(2 * cx - hb[key].x, hb[key].y, hb[key].z)
            # the mirror of b's handle must be one of a's handles
            near = min(min(m.distanceTo(H(P, g, a)[kk]) for kk in ('hin', 'hout')) for g in P.anchor_curves().get(a.id, ()) if HE.editable(g))
            worst = max(worst, near)
    check('대칭 크라운: 짝 앵커 핸들이 거울상', worst < 1e-6 * P.S.scale, f'최대 차 {worst:.2e}')
    pos_b = b.pos.clone()
    CT.crownSymSync(P)
    check('대칭 크라운: 핸들 편집이 앵커 위치를 안 바꿈', b.pos.distanceTo(pos_b) < 1e-12)
    HE.restore(P, st); rebuild_dirty(P)
    # an end of a crown curve attached to the lower connector: its pair is the same end of the mirror curve
    ends = [(r['c'], e) for r in crownCurves(P, k) for e in (r['c'].anchors[0], r['c'].anchors[-1]) if e.att is not None and abs(e.pos.x - cx) > 1 and HE.can_edit(P, e)]
    if not ends:                                                    # (Wolfcut: the crown curves' ends lie on the connector, paired; the attached ones on the middle line)
        print('INFO 대칭 크라운: 가운데 밖의 부착 끝점이 예제에 없음 — 부착 끝점 짝 검사 생략')
    else:
        c, e = ends[0]
        pr = HE._pair(P, e)
        check('대칭 크라운: 부착 끝점의 짝 = 거울 커브의 같은 끝', pr is not None and pr[0] is not e and pr[0].att is not None
              and abs((2 * cx - pr[0].pos.x) - e.pos.x) < 1e-3 * P.S.scale, str(pr[0].pos if pr else None))
        nb = c.anchors[1] if c.anchors[0] is e else c.anchors[-2]
        hd = handle(P, e, nb)
        st = HE.begin(P, hd); HE.drag(P, st, hd.pos.clone().add(V3(1.0, 2.0, 0.5))); rebuild_dirty(P)
        f = pr[0]; worst = 0.0
        for h in P.anchor_curves().get(f.id, ()):
            if h.id not in pr[4]:
                continue
            hf = H(P, h, f)
            for key in ('hin', 'hout'):
                if (key == 'hin' and h.anchors[0] is f) or (key == 'hout' and h.anchors[-1] is f):
                    continue
                m = V3(2 * cx - hf[key].x, hf[key].y, hf[key].z)
                worst = max(worst, min(m.distanceTo(H(P, g, e)[kk]) for g in P.anchor_curves().get(e.id, ()) if g.id in pr[4] for kk in ('hin', 'hout')))
        check('대칭 크라운: 부착 끝점 핸들도 거울상', worst < 1e-6 * P.S.scale, f'최대 차 {worst:.2e}')
        HE.restore(P, st)


def test_refusals():
    P = edit.new_project()
    c = curve(P, [(0, 0, 0), (1, 0, 0), (2, 0, 0)])
    c.conn = 'low'
    rebuild_dirty(P)
    check('커넥터 커브 앵커는 핸들 없음', HE.handles_of(P, c.anchors[1]) == [])
    P = edit.new_project()
    c = curve(P, [(0, 0, 0), (1, 0, 0), (2, 0, 0)])
    c.ring = 99
    check('디스크 링 앵커는 핸들 없음', HE.handles_of(P, c.anchors[1]) == [])


def test_codex_fixes():
    from hairmesh.core import weld as W, effects
    # an implicit recalculation (a join, Reverse Then Weld) keeps the handles edited by hand
    P = edit.new_project()
    c = curve(P, WAVY)
    rebuild_dirty(P)
    a = c.anchors[2]
    hd = handle(P, a, c.anchors[3])
    st = HE.begin(P, hd); HE.drag(P, st, hd.pos.clone().add(V3(0.2, 0.5, 0))); rebuild_dirty(P)
    h0 = H(P, c, a)
    W.recalcSilent(P, [c]); rebuild_dirty(P)
    check('Join 등 암묵적 재계산: 손으로 고친 핸들 유지', a.man and all(H(P, c, a)[k].distanceTo(h0[k]) < 1e-12 for k in h0))
    check('Recalculate 활성(고친 앵커)', effects.recalcActs(P, [a]))
    # back where the press found it: nothing changes (a corner anchor stays a corner)
    P = edit.new_project()
    c = curve(P, WAVY)
    rebuild_dirty(P)
    a = c.anchors[2]
    hd = handle(P, a, c.anchors[3])
    st = HE.begin(P, hd); HE.drag(P, st, hd.pos.clone().add(V3(0, 0.4, 0)), corner=True)
    HE.drag(P, st, hd.pos.clone(), corner=False); rebuild_dirty(P)
    hb = H(P, c, a)
    P2 = edit.new_project(); c2 = curve(P2, WAVY); rebuild_dirty(P2)
    check('제자리로 돌아오면 정렬도 적용 안 함(모양 그대로)', dev(pts_of(P, c), pts_of(P2, c2)) < 1e-9)
    # a dragged anchor welded into another keeps its hand-made handles at smoothness 1
    P = edit.new_project()
    c1 = curve(P, [(0, 0, 0), (1, 0.5, 0), (2, 0, 0)])
    c2 = curve(P, [(2, 1, 0), (3, 1.5, 0), (4, 1, 0)])
    rebuild_dirty(P)
    b = c2.anchors[1]; b.smooth = 0.5
    a = c1.anchors[1]
    hd = handle(P, a, c1.anchors[2])
    st = HE.begin(P, hd); HE.drag(P, st, hd.pos.clone().add(V3(0.1, 0.3, 0))); rebuild_dirty(P)
    off = {k: H(P, c1, a)[k].clone().sub(a.pos) for k in ('hin', 'hout')}
    ref2 = pts_of(P, c2)
    W.weldInto(P, a, b); markAnchorsDirty(P, [b]); rebuild_dirty(P)
    check('용접: 고친 핸들이 smooth 0.5 앵커로 가도 길이 유지', all((H(P, c1, b)[k].clone().sub(b.pos)).distanceTo(off[k]) < 1e-9 for k in off),
          f"{[round((H(P, c1, b)[k].clone().sub(b.pos)).distanceTo(off[k]), 6) for k in off]}")
    check('용접: 받는 앵커의 다른 커브 모양 유지', dev(pts_of(P, c2), ref2) < 1e-9)


def main():
    for t in (test_freeze_keeps_shape, test_aligned_and_corner, test_frozen_behaviour, test_esc_and_click, test_closed,
              test_trunk_and_y, test_io_roundtrip, test_crown_mirror, test_refusals, test_codex_fixes):
        try:
            t()
        except Exception:
            import traceback
            traceback.print_exc()
            check(f'{t.__name__}: 예외 없음', False)
    ok = sum(1 for r in RESULTS if r[0]); bad = len(RESULTS) - ok
    print(f'SUMMARY 통과 {ok} / 실패 {bad}')
    sys.exit(0 if bad == 0 else 1)


if __name__ == '__main__':
    main()
