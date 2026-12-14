# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) fork.25: brush Bezier tips. Pure Python, no bpy:
#   "<Blender 5.3>/5.3/python/bin/python.exe" -X utf8 tests/test_handlebrush.py
import json
import os
import sys
import traceback
from copy import copy
from math import radians, tan
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import anchorbrush as AB, crowntool as CT, curves as CM, edit, handlebrush as HB, handleedit as HE, hairmesh_io as IO
from hairmesh.core.crown import crownCurves
from hairmesh.core.raycast import Ray
from hairmesh.core.selection import Selection
from hairmesh.core.vec3 import V3

RESULTS = []
EPS = 1e-9
K = 10.0; O = 200.0


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('PASS' if ok else 'FAIL', name, '|', detail, flush=True)


def screen(p):
    return (O + K * p.x, O + K * p.y, 0.5)


def ray(m):
    return Ray(V3((m[0] - O) / K, (m[1] - O) / K, 100), V3(0, 0, -1))


VIEW = AB.BrushView(screen, ray, V3(0, 0, -1), V3(0, 0, 100), 400, None, 40.0)


def curve(P, points, closed=False):
    c = edit.makeCurve(P, None)
    c.anchors = [edit.newAnchor(P, V3(*p)) if isinstance(p, tuple) else p for p in points]
    c.dirty = True; c.closed = closed; P.gen += 1
    CM.rebuild_dirty(P)
    return c


def scene(points=((-6, 0, 0), (0, 1, 0), (6, 0, 0)), closed=False):
    P = edit.new_project()
    P.S.scale = 100; P.S.center = V3()
    return P, curve(P, points, closed)


def tip(P, a, nb):
    return next(h.pos for h in HE.handles_of(P, a) if h.nb is nb)


def start(P, anchors, p, R=4, hard=1, mirror=False, shown=None, mode=AB.SCREEN, view=VIEW):
    shown = {c.id for c in P.curves()} if shown is None else shown
    handles = HB.handleTargets(P, anchors, shown)
    mm = AB.mirrorMap(P, 'x') if mirror else None
    return HB.startHandleStroke(P, view, screen(p)[:2], R, hard, mode, handles, anchors, shown, P.S.scale, mirror=mm)


def move(P, st, dx=10, dy=15, view=VIEW):
    return HB.moveHandleStroke(P, view, (st.press[0] + dx, st.press[1] + dy), st, 5)


def aligned(P, a, left, right):
    u = tip(P, a, left).sub(a.pos).normalize()
    v = tip(P, a, right).sub(a.pos).normalize()
    return u.dot(v) < -1 + EPS


def test_capture():
    P, c = scene()
    l, a, r = c.anchors
    p = tip(P, a, r); q = tip(P, a, l)
    st = start(P, [a], a.pos)
    check('Anchor inside, tips outside', not st.drivers and not move(P, st) and not a.man)
    st = start(P, [a], p)
    check('Screen captures the tip outside the anchor radius', len(st.drivers) == 1 and st.drivers[0][0].nb is r)
    before = [x.pos.clone() for x in c.anchors]; rev = P.rev
    check('Click below threshold leaves no override', not move(P, st, 2, 2) and st.batch is None and not a.man and not c.ovr and P.rev == rev)
    check('At threshold the stroke starts', move(P, st, 3, 4) and a.man and P.rev == rev + 1)
    move(P, st)
    check('Drag from the press, anchors stationary', tip(P, a, r).distanceTo(p.clone().add(V3(1, 1.5))) < EPS
          and all(x.pos.equals(y) for x, y in zip(c.anchors, before)))
    check('Opposite aligned at its press length', aligned(P, a, l, r) and abs(tip(P, a, l).distanceTo(a.pos) - q.distanceTo(a.pos)) < EPS)
    HB.cancelHandleStroke(P, st)
    check('Cancel restores overrides and manual flag', not c.ovr and not a.man and tip(P, a, r).distanceTo(p) < EPS)
    st = start(P, [a], p, R=60)
    move(P, st)
    check('Both tips captured, nearest wins the line', len(st.drivers) == 2 and aligned(P, a, l, r)
          and tip(P, a, r).distanceTo(p.clone().add(V3(1, 1.5))) < EPS)
    HB.cancelHandleStroke(P, st)
    a.smooth = 0; CM.markAnchorsDirty(P, [a]); CM.rebuild_dirty(P)
    check('No direction at zero length', not HB.handleTargets(P, [a], {c.id}))


def test_corner():
    P, c = scene()
    l, a, r = c.anchors
    h = next(h for h in HE.handles_of(P, a) if h.nb is r)
    HE.drag(P, HE.begin(P, h), h.pos.clone().add(V3(0, 1, 0)), corner=True)
    p = tip(P, a, r); q = tip(P, a, l)
    st = start(P, [a], p)
    move(P, st, 0, -10)                                            # passes through aligned
    move(P, st)
    check('Shift corner stays independent across moves', tip(P, a, l).distanceTo(q) < EPS and not aligned(P, a, l, r)
          and tip(P, a, r).distanceTo(p.clone().add(V3(1, 1.5))) < EPS)
    HB.cancelHandleStroke(P, st)
    h = next(h for h in HE.handles_of(P, a) if h.nb is r)
    HE.drag(P, HE.begin(P, h), p.clone().add(V3(0, 0.2, 0)))
    p = tip(P, a, r)
    st = start(P, [a], p)
    move(P, st)
    check('Aligned manual anchor still turns its opposite', aligned(P, a, l, r)
          and abs(tip(P, a, l).distanceTo(a.pos) - q.distanceTo(a.pos)) < EPS)
    for angle in (0.99, 1.01):
        P, c = scene(((-6, 0, 0), (0, 0, 0), (6, 0, 0)))
        l, a, r = c.anchors
        h = next(h for h in HE.handles_of(P, a) if h.nb is r)
        HE.drag(P, HE.begin(P, h), h.pos.clone().add(V3(0, h.pos.x * tan(radians(angle)), 0)), corner=True)
        p = tip(P, a, r); q = tip(P, a, l)
        st = start(P, [a], p, R=60)
        move(P, st)
        check(f'Both tips at {angle} degrees from aligned', len(st.drivers) == 2 and
              (aligned(P, a, l, r) if angle < 1 else tip(P, a, l).distanceTo(q.add(V3(1, 1.5))) < EPS))


def test_cache():
    P, c = scene()
    Q, g = scene()
    a = c.anchors[1]; b = g.anchors[1]
    cache = HB.HandleCache()
    with patch.object(HB, 'id', return_value=1, create=True):        # force the address collision of an undo
        old = cache.get(P, [a], {c.id})
        new = cache.get(Q, [b], {g.id})
    check('Same ids and revisions, new project', (P.gen, P.rev, c.id, a.id) == (Q.gen, Q.rev, g.id, b.id)
          and old is not new and len(new) == 2 and all(h.a is b and h.curve is g for h in new))
    replacement = copy(b)
    Q.anchors[b.id] = g.anchors[1] = replacement
    fresh = cache.get(Q, [replacement], {g.id})
    check('Replaced anchor at the same revision', len(fresh) == 2 and all(h.a is replacement for h in fresh))

    cache = HB.HandleCache()
    with patch.object(HE, 'handles_of', wraps=HE.handles_of) as calls:
        cache.get(P, c.anchors, {c.id}, nearby=lambda x: x is a)
        check('Preview computes nearby anchors only', calls.call_count == 1)
        cache.get(P, c.anchors, {c.id})
        st = start(P, [a], tip(P, a, c.anchors[-1]))
        move(P, st)
        calls.reset_mock()
        cache.get(P, c.anchors, {c.id}, batch=st.batch)
        calls.assert_called_once_with(P, a)
        check('Stroke refreshes the batch only', cache.get(P, c.anchors, {c.id}, batch=st.batch) and calls.call_count == 1)


def test_surface_and_weight():
    P, c = scene(((0, 0, 0), (9, 0, 0)))
    a, end = c.anchors
    b, b1 = curve(P, [(0, 0, -5), (9, 0, -5)]).anchors
    f, f1 = curve(P, [(0, 1.8, 0), (9, 1.8, 0)]).anchors
    p = tip(P, a, end); rim = tip(P, f, f1)
    xs = [b, f, a]
    st = start(P, xs, p, R=20, hard=0)
    check('Screen includes the back layer', len(st.drivers) == 3)
    view = AB.BrushView(screen, ray, VIEW.cam_dir, VIEW.cam_pos, 400, ortho=40, near=lambda m, r: ())
    check('Surface without a centre captures nothing', not start(P, xs, p, mode=AB.SURFACE, view=view).drivers)
    view.hit = lambda m: (p, 100)
    st = start(P, xs, p, R=20, hard=0, mode=AB.SURFACE, view=view)
    check('Surface uses tip depth and brush centre', [h.a for h, *_ in st.drivers] == [a, f])
    move(P, st, view=view)
    check('Falloff moves rim less than centre', 0 < st.drivers[1][1] < st.drivers[0][1] == 1
          and 0 < tip(P, f, f1).distanceTo(rim) < tip(P, a, end).distanceTo(p) and not b.man)


def test_batch():
    P, c = scene(((0, 0, 0), (1, 0.6, 0.1), (2, 0.2, 0.3)))
    l, a, r = c.anchors
    touch = curve(P, [r, (4, 1, 0)])
    far = curve(P, [(8, 2, 0), (9, 2, 0)])
    before = [(h, h.pos.clone().sub(h.a.pos)) for x in (a, l) for h in HE.handles_of(P, x)]
    st = start(P, [a, l], tip(P, a, r), R=40)
    rev = P.rev
    move(P, st)
    check('Inner and end frozen, one revision and touching curves dirty', a.man and l.man and P.rev == rev + 1
          and c.dirty and touch.dirty and not far.dirty)
    CM.rebuild_dirty(P)
    move(P, st, 0, 0)
    worst = max(tip(P, h.a, h.nb).sub(h.a.pos).distanceTo(off) for h, off in before)
    check('Back to press restores every offset', worst < EPS and P.rev == rev + 2, worst)
    HB.cancelHandleStroke(P, st)
    xs = AB.limitAnchors(P, 'ANCHORS', [], [a.id], c.anchors)
    st = start(P, xs, a.pos, R=200)
    move(P, st)
    check('Affect Selected Anchors', a.man and not l.man and not r.man and all(h.a is a for h, *_ in st.drivers))
    parallel = AB.BrushView(screen, lambda m: Ray(V3(0, 0, 100), V3(1, 0, 0)), VIEW.cam_dir, VIEW.cam_pos, 400, ortho=40)
    move(P, st, view=parallel)
    check('Missed plane resets the previous move', all(tip(P, h.a, h.nb).sub(h.a.pos).distanceTo(off) < EPS for h, off in before))


def test_junctions():
    P, c = scene()
    l, a, r = c.anchors
    g = curve(P, [a, (0, 7, 0)])
    branch = g.anchors[-1]
    p = tip(P, a, r); q = tip(P, a, branch)
    st = start(P, [a], p, R=35)
    move(P, st)
    check('Y host and independent branch both move', all(tip(P, a, nb).distanceTo(v.clone().add(V3(1, 1.5))) < EPS
          for nb, v in ((r, p), (branch, q))) and aligned(P, a, l, r))
    P, c = scene()
    l, a, r = c.anchors
    g = curve(P, [l, a, (5, 5, 0)])
    cache = HB.HandleCache()
    hs = cache.get(P, [a], {g.id})
    check('Shared trunk visible via second holder, hidden branch omitted', {h.nb for h in hs} == {l, g.anchors[2]}
          and len(hs) == 2 and cache.get(P, [a], {g.id}) is hs)
    st = start(P, [a], tip(P, a, l), shown={g.id})
    move(P, st)
    check('Welded trunk written once to both holders', c.ovr[a.id].in_.distanceTo(g.ovr[a.id].in_) < EPS
          and aligned(P, a, l, r) and aligned(P, a, l, g.anchors[2]))
    check('Cache invalidates on revision and visibility', cache.get(P, [a], {g.id}) is not hs and len(cache.get(P, [a], {c.id, g.id})) == 3)
    P, c = scene(((0, 0, 0), (6, 0, 0), (4, 6, 0)), closed=True)
    a, r, l = c.anchors
    p = tip(P, a, l)
    st = start(P, [a], p)
    move(P, st)
    check('Closed curve wraps to last', tip(P, a, l).distanceTo(p.add(V3(1, 1.5))) < EPS and aligned(P, a, l, r))


def test_mirror():
    P, c = scene(((5, 0, 0), (11, 0, 0)))
    a, nb = c.anchors
    b, nb2 = curve(P, [(-5.2, 0, 0), (-11, 0, 0)]).anchors
    p = tip(P, a, nb); q = tip(P, b, nb2)
    st = start(P, [a], p, mirror=True, shown={c.id})
    move(P, st, 5, 8); move(P, st)
    check('Mirror X reflects delta on hidden, slightly offset partner', b.man and tip(P, b, nb2).distanceTo(q.clone().add(V3(-1, 1.5))) < EPS)
    HB.cancelHandleStroke(P, st)
    st = start(P, [a, b], p, R=200, mirror=True)
    move(P, st)
    check('Mirror follower has priority over later driver', tip(P, b, nb2).distanceTo(q.add(V3(-1, 1.5))) < EPS)
    P, c = scene(((0, 0, 0), (0, 6, 0)))
    a, nb = c.anchors
    p = tip(P, a, nb)
    st = start(P, [a], p, mirror=True)
    move(P, st)
    check('Planar segment stays in plane', not st.followers and tip(P, a, nb).distanceTo(p.add(V3(0, 1.5))) < EPS)
    P, c = scene()
    l, a, r = c.anchors
    p = tip(P, a, r); q = tip(P, a, l)
    st = start(P, [a], p, mirror=True)
    move(P, st)
    check('Planar anchor with mirrored sides moves both along axis', tip(P, a, r).distanceTo(p.add(V3(1, 0))) < EPS
          and tip(P, a, l).distanceTo(q.add(V3(-1, 0))) < EPS)
    P, c = scene(((5, 0, 0), (11, 0, 0)))
    a, nb = c.anchors
    b, _, nb2 = curve(P, [(-5, 0, 0), (-8, 2, 0), (-11, 0, 0)]).anchors
    st = start(P, [a], tip(P, a, nb), mirror=True)
    move(P, st)
    check('No matching mirror segment skips partner', a.man and not b.man and not nb2.man)


def test_crown():
    P = edit.new_project()
    k, _ = CT.createCrown(P, Selection([], []), sym=True, head_shown=False)
    CM.rebuild_dirty(P); CT.crownSymSync(P)
    pairs = dict(k.p['sym']['pairs'])
    c, a = next((row['c'], x) for row in crownCurves(P, k) for x in row['c'].anchors[1:-1]
                if x.id in pairs and abs(x.pos.x - P.S.center.x) > 1 and HE.can_edit(P, x))
    b = P.anchors[pairs[a.id]]
    nb = c.anchors[c.anchors.index(a) + 1]
    p = tip(P, a, nb)
    st = start(P, [a], p, R=1)
    move(P, st)
    q = tip(P, a, nb)
    reflected = V3(2 * P.S.center.x - q.x, q.y, q.z)
    check('Crown pair follows the brushed anchor', b.man and min(h.pos.distanceTo(reflected) for h in HE.handles_of(P, b)) < EPS)
    HB.cancelHandleStroke(P, st)
    check('Cancel restores both crown anchors', not a.man and not b.man and tip(P, a, nb).distanceTo(p) < EPS)
    st = start(P, [a, b], p, R=100000)
    picks = {x: next((h, pos) for h, _, pos, _ in st.drivers if h.a is x) for x in (a, b)}
    move(P, st)
    check('Direct writes on both crown anchors win over crown mirroring',
          all(tip(P, x, h.nb).distanceTo(pos.clone().add(V3(1, 1.5))) < EPS for x, (h, pos) in picks.items()))


def test_persistence():
    P, c = scene()
    l, a, r = c.anchors
    st = start(P, [a], tip(P, a, r))
    move(P, st)
    ref = tip(P, a, r)
    edit.setSmooth(P, [a], 0.2)
    edit.setCurveProp(P, [c], 'round', 1.0); CM.rebuild_dirty(P)
    check('Smoothness and Roundness leave brushed handle', a.man and a.smooth == 1 and tip(P, a, r).distanceTo(ref) < EPS)
    text = IO.project_file_text(P)
    Q = IO.load_project_text(text); CM.rebuild_dirty(Q)
    x = Q.anchors[a.id]
    saved = next(row for row in json.loads(text)['anchors'] if row['id'] == a.id)
    check('hd round trip', saved.get('hd') == 1 and x.man and tip(Q, x, Q.anchors[r.id]).distanceTo(ref) < EPS)
    edit.recalcHandles(Q, [x])
    check('Recalculate Handles unfreezes', not x.man and a.id not in Q.items[c.id].ovr)


def main():
    for test in (test_capture, test_corner, test_cache, test_surface_and_weight, test_batch, test_junctions, test_mirror, test_crown, test_persistence):
        try:
            test()
        except Exception:
            traceback.print_exc()
            check(test.__name__, False)
    ok = sum(1 for passed, _ in RESULTS if passed)
    print(f'SUMMARY 통과 {ok} / 실패 {len(RESULTS) - ok}')
    sys.exit(0 if ok == len(RESULTS) else 1)


if __name__ == '__main__':
    main()
