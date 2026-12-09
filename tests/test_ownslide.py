# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh): unit tests of core/ownslide.py (sliding an anchor along its own curve). Pure Python, no bpy:
#   "<Blender 5.3>/5.3/python/bin/python.exe" tests/test_ownslide.py
import math
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import edit, ownslide as OS                      # noqa: E402
from hairmesh.core.curves import markAnchorsDirty, rebuild_dirty                      # noqa: E402
from hairmesh.core.vec3 import V3                                   # noqa: E402

RESULTS = []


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


def dense(P, c, per=200):
    """the curve as a dense polyline (its own Bezier segments)"""
    from hairmesh.core.curves import bez, curveSegs
    out = []
    for s in curveSegs(P, c):
        for k in range(per):
            out.append(bez(*s, k / per))
    out.append(curveSegs(P, c)[-1][3].clone())
    return out


def dist_to_poly(p, poly):
    bd = math.inf
    for j in range(len(poly) - 1):
        a = poly[j]; ab = poly[j + 1].clone().sub(a); l2 = ab.lengthSq()
        f = 0 if l2 <= 0 else min(1, max(0, p.clone().sub(a).dot(ab) / l2))
        bd = min(bd, a.clone().addScaledVector(ab, f).distanceTo(p))
    return bd


def max_dev(poly, ref):
    return max(dist_to_poly(p, ref) for p in poly)


def length(poly):
    return sum(poly[k].distanceTo(poly[k - 1]) for k in range(1, len(poly)))


def seg_samples(c, segs):
    return [(s.p.x, s.p.y, s.p.z) for s in c.samples if s.seg in segs]


WAVY = [(0, 0, 0), (1, 0.6, 0.1), (2, 0.2, 0.3), (3, 0.9, 0.2), (4, 0.4, 0), (5, 1.0, -0.2)]   # (an extreme zigzag: what lies outside the window, Esc)
STRAND = [(0, 0, 0), (0.9, -0.25, 0.05), (1.7, -0.7, 0.15), (2.3, -1.35, 0.2), (2.7, -2.1, 0.15), (2.85, -2.9, 0.0)]   # (a lock of hair falling from the crown)


def run_interior(fair, rnd, label, pts=WAVY, shape_tol=None):
    P = edit.new_project()
    c = curve(P, pts, fair=fair, rnd=rnd)
    rebuild_dirty(P)
    ref = dense(P, c, 60); L0 = length(ref)
    a = c.anchors[2]; prev = c.anchors[1]; nxt = c.anchors[3]
    out0 = seg_samples(c, {0, 3, 4})
    W = OS.open_window(P, c, a)
    pos0 = a.pos.clone()
    worst = 0; between = True; on = 0
    for f in (0.0, 0.1, 0.3, 0.45, 0.6, 0.8, 0.95, 1.0, -1.0, 2.0):
        s = OS.place(P, W, f * W.total())
        rebuild_dirty(P)
        on = max(on, dist_to_poly(a.pos, ref))
        between = between and W.lo - 1e-12 <= s <= W.hi + 1e-12 and a.pos.distanceTo(prev.pos) > 1e-4 and a.pos.distanceTo(nxt.pos) > 1e-4
        worst = max(worst, max_dev(dense(P, c, 60), ref))
    out1 = seg_samples(c, {0, 3, 4})
    same_out = max(math.dist(p, q) for p, q in zip(out0, out1))
    check(f'{label}: 앵커가 원래 커브 위에 있음', on < 1e-3 * L0, f'최대 거리 {on:.2e} (커브 길이 {L0:.3f})')
    check(f'{label}: 앵커가 이웃 앵커 사이에 머묾', between)
    if shape_tol is not None:
        check(f'{label}: 창 안 모양 유지(최대 이탈 < 창 길이의 {shape_tol:.1%})', worst < shape_tol * W.total(), f'최대 이탈 {worst:.2e}, 창 길이 {W.total():.3f}')
    else:
        print('INFO', f'{label}: 창 안 최대 이탈 {worst:.3f} (창 길이 {W.total():.3f}; 지그재그는 한 세그먼트로 다 못 맞춤)')
    check(f'{label}: 창 밖 샘플 불변', same_out < 1e-6 * L0, f'최대 변화 {same_out:.2e}')
    check(f'{label}: 이웃 순서 유지', c.anchors.index(a) == 2)
    OS.restore(P, W.snap); a.pos.copy(pos0)
    from hairmesh.core.curves import markAnchorsDirty
    markAnchorsDirty(P, [a]); rebuild_dirty(P)
    back = max_dev(dense(P, c, 60), ref)
    check(f'{label}: 복원하면 원래 모양', back < 1e-9 * L0 + 1e-12 and not any(o.in_ or o.out for o in c.ovr.values()), f'이탈 {back:.2e}, ovr {len(c.ovr)}')


def test_end():
    P = edit.new_project()
    c = curve(P, WAVY, fair=0.5, rnd=0.6)
    rebuild_dirty(P)
    ref = dense(P, c, 60); L0 = length(ref)
    keep = seg_samples(c, {0, 1, 2, 3})                             # (everything but the last segment)
    a = c.anchors[-1]
    W = OS.open_window(P, c, a)
    check('끝 앵커: 뒤쪽 이웃만, 창은 끝 세그먼트 하나', W.nxt is None and W.prev is c.anchors[-2] and W.seg_out is None and W.s0 == W.total())
    OS.place(P, W, W.s0 * 0.5); rebuild_dirty(P)
    d = dense(P, c, 60); shrink = length(d)
    check('끝 앵커: 안쪽으로 밀면 커브가 짧아짐', shrink < L0 - 1e-3, f'{L0:.3f} -> {shrink:.3f}')
    exact = max(dist_to_poly(q, ref) for q in d)
    check('끝 앵커: 남은 커브는 원래 커브 그대로(정확 분할)', exact < 1e-3 * L0, f'최대 이탈 {exact:.2e}')
    same = max(math.dist(p, q) for p, q in zip(keep, seg_samples(c, {0, 1, 2, 3})))
    check('끝 앵커: 다른 세그먼트 불변', same < 1e-9, f'{same:.2e}')
    s = OS.place(P, W, W.total() + 5); rebuild_dirty(P)
    check('끝 앵커: 바깥으로 끌어도 원래 끝까지만(연장 없음)', abs(s - W.s0) < 1e-12 and a.pos.distanceTo(W.pos0) < 1e-12)
    back = max_dev(dense(P, c, 60), ref)
    check('끝 앵커: 제자리로 오면 원래 모양 그대로', back < 1e-12 + 1e-9 * L0, f'{back:.2e}')
    # first anchor too
    P = edit.new_project(); c = curve(P, WAVY); rebuild_dirty(P); ref = dense(P, c, 60)
    a = c.anchors[0]; W = OS.open_window(P, c, a)
    check('첫 앵커: 앞쪽 이웃 없음, 안쪽으로만', W.prev is None and W.nxt is c.anchors[1] and W.s0 == 0 and W.lo == 0)
    ref_out = [OS.bez(*W.seg_out, k / 2000) for k in range(2001)]
    OS.place(P, W, 0.5 * W.total()); rebuild_dirty(P)
    off = dist_to_poly(a.pos, ref_out)
    check('첫 앵커: 안쪽에서 원래 커브 위', off < 1e-6 * length(ref), f'{off:.2e}')


def test_exact_side():
    """moving toward next, the anchor -> next segment is the kept one cut: exact; prev -> anchor is fitted"""
    P = edit.new_project()
    c = curve(P, STRAND, fair=0.5, rnd=0.6); rebuild_dirty(P)
    a = c.anchors[2]
    W = OS.open_window(P, c, a)
    ref_out = [OS.bez(*W.seg_out, k / 400) for k in range(401)]
    OS.place(P, W, W.s0 + 0.5 * (W.total() - W.s0)); rebuild_dirty(P)
    from hairmesh.core.curves import curveSegs
    seg = curveSegs(P, c)[2]
    dev = max(dist_to_poly(OS.bez(*seg, k / 50), ref_out) for k in range(51))
    check('정확 분할: 앵커→다음 세그먼트가 원래 곡선과 일치', dev < 1e-6, f'{dev:.2e}')
    OS.place(P, W, W.s0); rebuild_dirty(P)
    check('제자리로 돌아오면 원래 핸들 그대로(ovr 없음)', not c.ovr and a.pos.distanceTo(W.pos0) == 0, f'{len(c.ovr)}')


def test_closed():
    P = edit.new_project()
    ring = [(math.cos(k * 2 * math.pi / 5), 0.2 * math.sin(3 * k), math.sin(k * 2 * math.pi / 5)) for k in range(5)]
    c = curve(P, ring, closed=True)
    rebuild_dirty(P)
    ref = dense(P, c); L0 = length(ref)
    a = c.anchors[0]
    W = OS.open_window(P, c, a)
    check('닫힌 커브: 첫 앵커의 앞 이웃은 마지막 앵커', W.prev is c.anchors[-1] and W.nxt is c.anchors[1])
    worst = 0
    for f in (0.2, 0.7):
        OS.place(P, W, f * W.total()); rebuild_dirty(P)
        worst = max(worst, max_dev(dense(P, c, 60), ref))
    check('닫힌 커브: 모양 유지', worst < 5e-3 * L0, f'{worst:.2e}')


def test_trunk_and_branch():
    P = edit.new_project()
    c1 = curve(P, STRAND)
    shared = c1.anchors[1:4]                                        # c2 runs along c1's anchors 1..3 (a welded trunk), then leaves
    c2 = curve(P, [(0, 1.5, 0), None, None, None, (3.5, 2.0, 0.5)], anchors=[None, *shared, None])
    br = curve(P, [None, (1.2, -1.0, 0.4), (1.0, -2.0, 0.0)], anchors=[c1.anchors[3], None, None])   # a branch leaving from anchor 3 (a neighbour of the slid one)
    rebuild_dirty(P)
    ref1 = dense(P, c1, 60); ref_br = dense(P, br, 60)
    a = c1.anchors[2]
    hosts = OS.windows(P, a)
    check('용접 트렁크: 같은 이웃을 가진 커브는 창 하나', len(hosts) == 1, f'{[h.name for h in hosts]}')
    W = OS.open_window(P, hosts[0], a)
    check('용접 트렁크: 두 커브 모두 맞춤 대상', {c1.id, c2.id} <= {h.id for h in W.trunk})
    for f in (0.2, 0.8):
        OS.place(P, W, f * W.total()); rebuild_dirty(P)
    d1 = dense(P, c1, 60)
    seg1 = [p for p in d1[60:180]]                                   # c1 segments 1, 2 (anchors 1-2-3)
    d2 = dense(P, c2, 60)
    seg2 = [p for p in d2[60:180]]                                   # c2 segments 1, 2 (the same anchors)
    gap = max(dist_to_poly(p, seg2) for p in seg1)
    check('용접 트렁크: 겹친 구간이 갈라지지 않음', gap < 1e-9, f'{gap:.2e}')
    dbr = max_dev(dense(P, br, 60), ref_br)
    check('이웃 앵커에서 나가는 분기 모양 불변', dbr < 1e-9, f'{dbr:.2e}')


def test_split_at_anchor():
    """b runs along c (anchors 1, 2) and leaves c at the slid anchor 2: no kink in b there; Esc puts all back"""
    from hairmesh.core.curves import curveHandles
    P = edit.new_project()
    c = curve(P, STRAND, fair=0.5, rnd=0.6)
    b = curve(P, [(0, 1.0, 0), None, None, (1.5, -1.5, 0.8), (1.2, -2.5, 1.0)], anchors=[None, c.anchors[1], c.anchors[2], None, None])
    rebuild_dirty(P)

    def kink(h, k):
        H = curveHandles(P, h, k); p = h.anchors[k].pos
        u = p.clone().sub(H['hin']).normalize(); v = H['hout'].clone().sub(p).normalize()
        return math.degrees(math.acos(max(-1.0, min(1.0, u.dot(v)))))
    a = c.anchors[2]; k0 = kink(b, 2); samp0 = [(q.p.x, q.p.y, q.p.z) for h in P.curves() for q in h.samples]
    W = OS.open_window(P, c, a)
    check('갈라지는 커브: 한쪽 세그먼트만 따라가는 커브를 기록', any(e[0] is b for x in W.align for e in x[1]) and all(x[0] for x in W.align), f'{[([e[0].name for e in x[1]], x[0]) for x in W.align]}')
    worst = 0.0
    for f in (0.25, 0.75):
        OS.place(P, W, f * W.total()); rebuild_dirty(P)
        worst = max(worst, kink(b, 2))
    check('갈라지는 커브: 앵커에서 꺾이지 않음', worst < k0 + 1e-6, f'{k0:.3f}° -> {worst:.3f}°')
    OS.restore(P, W.snap); a.pos.copy(W.pos0); markAnchorsDirty(P, [a]); rebuild_dirty(P)
    back = [(q.p.x, q.p.y, q.p.z) for h in P.curves() for q in h.samples]
    check('갈라지는 커브: 되돌리면 원래 그대로', back == samp0)


def test_codex_cases():
    """the cases of the final review: coincident points, two branches along one stretch, a kink on purpose, a curve
    passing an anchor twice, the screen seen end on, the restore into the same objects"""
    from hairmesh.core import model as M
    from hairmesh.core.curves import curveHandles, curveSegs
    # coincident first two points: no window (no NaN)
    P = edit.new_project(); c = curve(P, [(0, 0, 0), (0, 0, 0), (1, -1, 0)]); rebuild_dirty(P)
    ws = OS.open_windows(P, c.anchors[2])
    ok = all(math.isfinite(w.total()) for w in ws)
    check('겹친 점: NaN 창 없음', ok, f'{len(ws)}개')
    for w in ws:
        OS.place(P, w, 0.5 * w.total())
    check('겹친 점: 앵커 좌표 유한', OS._finite(c.anchors[2].pos))
    # host P-A-Q, branches P-A-R and S-A-R (two ways away from the window at A): refused
    P = edit.new_project()
    c = curve(P, STRAND)
    A = c.anchors[2]; Pp = c.anchors[1]; Q = c.anchors[3]
    R = edit.newAnchor(P, OS.V3(1.6, -1.6, 0.9)); Sx = edit.newAnchor(P, OS.V3(2.4, 0.2, 0.3))
    b1 = curve(P, [None, None, None], anchors=[Pp, A, R])
    b2 = curve(P, [None, None, None], anchors=[Sx, A, R])
    rebuild_dirty(P)
    check('S–A–R처럼 창 밖 두 방향으로 갈라지는 앵커: 거부', OS.open_window(P, c, A).bad == 'branches' and OS.open_windows(P, A) == [])
    # P-A-R and a branch A-R starting at A: both A-R handles follow together
    P = edit.new_project()
    c = curve(P, STRAND)
    A = c.anchors[2]; Pp = c.anchors[1]; Q = c.anchors[3]
    R = edit.newAnchor(P, OS.V3(1.6, -1.6, 0.9))
    b1 = curve(P, [None, None, None], anchors=[Pp, A, R])
    b4 = curve(P, [None, None], anchors=[A, R])
    rebuild_dirty(P)
    W = OS.open_window(P, c, A)
    OS.place(P, W, 0.75 * W.total()); rebuild_dirty(P)
    h1 = curveHandles(P, b1, 1)['hout'].clone().sub(A.pos).normalize(); h4 = curveHandles(P, b4, 0)['hout'].clone().sub(A.pos).normalize()
    check('A–R을 같이 지나는 가지: 앵커의 핸들 방향이 같이 움직임', h1.distanceTo(h4) < 1e-9 and not W.bad, f'{h1.distanceTo(h4):.2e} {W.bad}')
    # P-A-R smooth through, Q-A-R with a kink on purpose: refused (which to follow?)
    P = edit.new_project()
    c = curve(P, STRAND)
    A = c.anchors[2]; Pp = c.anchors[1]; Q = c.anchors[3]
    R = edit.newAnchor(P, OS.V3(1.6, -1.6, 0.9))
    b1 = curve(P, [None, None, None], anchors=[Pp, A, R])
    b3 = curve(P, [None, None, None], anchors=[Q, A, R])
    rebuild_dirty(P)
    b3.ovr[A.id] = M.HandleOverride(in_=OS.V3(0.3, 0.2, 0), out=OS.V3(-0.2, -0.3, 0.1)); b3.dirty = True; rebuild_dirty(P)
    check('A–R 가지의 관계가 서로 다름(매끈 / 일부러 꺾음): 거부', OS.open_window(P, c, A).bad == 'branches')
    # a branch through the anchor with two points on top of each other: no NaN written anywhere
    P = edit.new_project()
    c = curve(P, STRAND)
    A = c.anchors[2]
    bb = curve(P, [None, (1.2, -1.6, 0.4), (1.2, -1.6, 0.4)], anchors=[A, None, None])
    rebuild_dirty(P)
    for w in OS.open_windows(P, A):
        OS.place(P, w, 0.5 * w.total())
    rebuild_dirty(P)
    fin = all(OS._finite(v) for h in P.curves() for o in h.ovr.values() for v in (o.in_, o.out) if v is not None)
    check('겹친 점이 있는 가지: 어느 커브에도 NaN을 쓰지 않음', fin and all(OS._finite(q.p) for h in P.curves() for q in h.samples))
    # an anchor twice in a curve near the window (A-S-T-P-A-R): refused
    P = edit.new_project()
    c = curve(P, STRAND)
    A = c.anchors[2]; Pp = c.anchors[1]
    S1 = edit.newAnchor(P, OS.V3(2, 1, 0)); T1 = edit.newAnchor(P, OS.V3(1, 1.5, 0)); R = edit.newAnchor(P, OS.V3(1.6, -1.6, 0.9))
    curve(P, [None] * 6, anchors=[A, S1, T1, Pp, A, R]); rebuild_dirty(P)
    check('앵커를 두 번 지나는 커브(A–S–T–P–A–R): 거부', OS.open_window(P, c, A).bad == 'twice')
    # a kink on purpose (frozen handles of b at A not in line): kept as it was
    P = edit.new_project()
    c = curve(P, STRAND)
    A = c.anchors[2]
    b = curve(P, [(0, 1.0, 0), None, None, (1.5, -1.5, 0.8)], anchors=[None, c.anchors[1], A, None])
    rebuild_dirty(P)
    b.ovr[A.id] = M.HandleOverride(in_=OS.V3(-0.3, 0.2, 0), out=OS.V3(-0.2, -0.3, 0.1)); b.dirty = True; rebuild_dirty(P)
    out0 = curveHandles(P, b, 2)['hout'].clone().sub(A.pos)
    W = OS.open_window(P, c, A)
    OS.place(P, W, W.s0 + 1e-5); rebuild_dirty(P)
    out1 = curveHandles(P, b, 2)['hout'].clone().sub(A.pos)
    check('의도된 꺾임(Rotate Junction 등): 그대로 유지', out1.distanceTo(out0) < 1e-9, f'{out1.distanceTo(out0):.2e}')
    # a curve A-B-C-A: C's window refused
    P = edit.new_project()
    a0 = edit.newAnchor(P, OS.V3(0, 0, 0)); a1 = edit.newAnchor(P, OS.V3(1, 0, 0)); a2 = edit.newAnchor(P, OS.V3(1, 1, 0))
    cc = curve(P, [None, None, None, None], anchors=[a0, a1, a2, a0]); rebuild_dirty(P)
    check('같은 앵커를 두 번 지나는 커브: 창 거부', OS.open_windows(P, a2) == [])
    # end on, the end anchor: stays at the end
    P = edit.new_project(); c = curve(P, STRAND); rebuild_dirty(P)
    W = OS.open_window(P, c, c.anchors[-1])
    r = OS.s_from_screen(W, lambda p: (0.0, 0.0, 0.0), 5, 5, prefer=W.s0)
    check('한 점으로 보이는 창(끝 앵커): 끝에 그대로', abs(r[0] - W.s0) < 1e-12, f'{r[0]:.4f} / {W.s0:.4f}')
    # a straight end segment 10 px long on screen: past the end, the exact end
    P = edit.new_project(); c = curve(P, [(0, 0, 0), (1, 0, 0), (2, 0, 0)]); rebuild_dirty(P)
    W = OS.open_window(P, c, c.anchors[-1])
    r = OS.s_from_screen(W, lambda p: (p.x * 5, 0.0, 0.0), 20, 0, prefer=0.5 * W.total())
    check('화면 10px 직선: 끝 너머의 커서는 정확히 원래 끝', abs(r[0] - W.total()) < 1e-12, f'{r[0] / W.total():.4f}')
    # end on: every point of the window on one pixel: the anchor stays
    P = edit.new_project(); c = curve(P, STRAND); rebuild_dirty(P)
    W = OS.open_window(P, c, c.anchors[2])
    r = OS.s_from_screen(W, lambda p: (0.0, 0.0, 0.0), 5, 5, prefer=W.s0)
    check('화면에서 한 점으로 보이는 창: 앵커 자리 유지', abs(r[0] - W.s0) < 1e-9 * W.total(), f'{r[0]:.4f} / {W.s0:.4f}')
    # restore into the same objects
    P = edit.new_project(); c = curve(P, STRAND); rebuild_dirty(P)
    x = c.anchors[1]; c.ovr[x.id] = M.HandleOverride(in_=OS.V3(-0.37, 0, 0), out=None); held = c.ovr[x.id]
    W = OS.open_window(P, c, c.anchors[2])
    OS.place(P, W, 0.3 * W.total()); OS.restore(P, W.snap)
    check('복원: 같은 HandleOverride 객체에 값을 되돌림', c.ovr[x.id] is held and held.in_.x == -0.37)


def test_refusals():
    P = edit.new_project()
    c = curve(P, WAVY); rebuild_dirty(P)
    a = c.anchors[2]
    from hairmesh.core import model as M
    a.att = M.Attachment(c=c.id, t=0.5)
    check('붙은 끝(att)은 대상 아님', OS.can_slide(P, a) == [])
    a.att = None
    c.visible = False
    check('숨긴 커브는 대상 아님', OS.can_slide(P, a) == [])


EXAMPLE = os.environ.get('HM_EXAMPLE') or r'D:\work\아무거나\ZN\Stylized HairMesh Creator HTML V1.0.2\Examples\ExampleProject-Wolfcut.hairmesh'


def test_example():
    """the real hair of the Wolfcut example: 80 anchors slid to 30 % and 70 % of their windows; the curve as a whole
    against the curve before (max distance), relative to the window's length, and everything outside the window"""
    if not os.path.isfile(EXAMPLE):
        print('SKIP Wolfcut 예제 없음:', EXAMPLE)
        return
    import random
    from hairmesh.core import hairmesh_io as IO
    from hairmesh.core.curves import markAnchorsDirty
    P = IO.read_project(EXAMPLE); rebuild_dirty(P)
    cands = [(c, a) for c in P.curves() for a in c.anchors if c in OS.windows(P, a)]
    random.seed(7); random.shuffle(cands)
    rel = []; outside = 0.0; others = 0.0; n = 0
    for c, a in cands[:80]:
        ref = dense(P, c, 30); pos0 = a.pos.clone()
        before = {h.id: [(q.p.x, q.p.y, q.p.z) for q in h.samples] for h in P.curves()}
        W = OS.open_window(P, c, a)
        for f in (0.3, 0.7):
            OS.place(P, W, f * W.total()); rebuild_dirty(P)
            rel.append(max(min(dist_to_poly(q, ref), dist_to_poly(q, W.pts)) for q in dense(P, c, 12)) / W.total())   # (an end let out: along the kept extension)
            # every curve other than those through the window's segments: not a bit changed... except where the
            # slid anchor is theirs too (a branch ending on it follows it)
            for h in P.curves():
                if h in W.trunk or any(x is a for x in h.anchors):
                    continue
                d = max((math.dist(p, (q.p.x, q.p.y, q.p.z)) for p, q in zip(before[h.id], h.samples)), default=0.0)
                others = max(others, d)
            n += 1
        OS.restore(P, W.snap); a.pos.copy(pos0); markAnchorsDirty(P, [a]); rebuild_dirty(P)
    rel.sort()
    med = rel[len(rel) // 2]; p90 = rel[int(len(rel) * 0.9)]; mx = rel[-1]
    check('Wolfcut: 모양 이탈(창 길이 대비) 중앙값 < 1%, 90% < 3%, 최대 < 8%', med < 0.01 and p90 < 0.03 and mx < 0.08,
          f'{n}회, 중앙값 {med:.4f}, 90% {p90:.4f}, 최대 {mx:.4f}')
    check('Wolfcut: 창과 무관한 다른 커브는 불변', others < 1e-6 * P.S.scale, f'최대 변화 {others:.2e}')


for fair, rnd, label in ((None, None, '기본'), (0.5, 0.6, '새 커브 기본값(Smoothing 50%, Roundness 60%)'), (1.0, 1.0, 'Smoothing·Roundness 100%')):
    run_interior(fair, rnd, '지그재그 ' + label)
    run_interior(fair, rnd, '머리 가닥 ' + label, STRAND, 0.01)
test_end()
test_closed()
test_exact_side()
test_split_at_anchor()
test_codex_cases()
test_trunk_and_branch()
test_refusals()
test_example()

fails = [n for ok, n in RESULTS if not ok]
print(f'SUMMARY 통과 {len(RESULTS) - len(fails)} / 실패 {len(fails)}')
sys.exit(1 if fails else 0)
