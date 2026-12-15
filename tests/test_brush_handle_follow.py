# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.28: frozen handles and the Anchors Brush. Pure Python, no bpy:
#   "<Blender 5.3>/5.3/python/bin/python.exe" -X utf8 tests/test_brush_handle_follow.py
import math
import os
import sys
import traceback
from struct import pack

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import anchorbrush as AB, attach, crowntool as CT, curves as CM, edit, hairmesh_io as IO
from hairmesh.core import handleedit as HE, handlefollow as HF, model as M
from hairmesh.core.crown import crownCurves
from hairmesh.core.raycast import Ray
from hairmesh.core.selection import Selection
from hairmesh.core.vec3 import V3
from hairmesh.core.walls import makeSurface

EPS = 1e-9
RESULTS = []


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('PASS' if ok else 'FAIL', name, '|', detail, flush=True)


def screen(p):
    return 200 + 10*p.x, 200 + 10*p.y, .5


def ray(m):
    return Ray(V3((m[0]-200)/10, (m[1]-200)/10, 100), V3(0, 0, -1))


VIEW = AB.BrushView(screen, ray, V3(0, 0, -1), V3(0, 0, 100), 400, ortho=40)
WAVE = [(0, 0, 0), (2, 1, 0), (4, 0, 1), (7, 1, 1), (9, 0, 0)]


def curve(P, points):
    h = edit.makeCurve(P, None)
    h.anchors = [edit.newAnchor(P, V3(*p)) if isinstance(p, tuple) else p for p in points]
    h.dirty = True; P.gen += 1
    return h


def scene(points=WAVE):
    P = edit.new_project()
    P.S.scale = 100; P.S.center = V3()
    return P, curve(P, points)


def freeze(P, h):
    for a in h.anchors:
        HE.freeze(P, a)


def press(P, a, op='move', mode=AB.SCREEN, anchors=None, **kw):
    return AB.startStroke(P, VIEW, screen(a.pos)[:2], op, 5, 1, mode, [a] if anchors is None else anchors,
                          set(), P.S.scale, **kw)


def drag(P, a, dx=1, dy=1, follow=True, **kw):
    x, y, _ = screen(a.pos)
    st = press(P, a, follow=follow, **kw)
    assert AB.moveStroke(P, VIEW, (x + dx*10, y + dy*10), st)
    return st


def offsets(h):
    return {i: tuple(None if v is None else pack('<3d', *v.toArray()) for v in (o.in_, o.out))
            for i, o in h.ovr.items()}


def auto_error(P, h):
    # An independent, all-automatic curve through the final positions.
    Q, g = scene([tuple(a.pos.toArray()) for a in h.anchors])
    g.closed = h.closed
    for a, b in zip(h.anchors, g.anchors):
        b.smooth = a.smooth
    return max(CM.curveHandles(P, h, i)[key].distanceTo(CM.curveHandles(Q, g, i)[key])
               for i in range(len(h.anchors)) for key in ('hin', 'hout'))


def aligned(u, v):
    return u.clone().normalize().add(v.clone().normalize()).length() < EPS and u.dot(v) < 0


def test_automatic():
    for frozen in (range(5), (0, 2, 4), (0, 1, 3, 4)):
        for j in (0, 1, 2, 4):
            P, h = scene()
            h.round = h.fair = 0
            for i in frozen:
                HE.freeze(P, h.anchors[i])
            drag(P, h.anchors[j], -.5, 1)
            error = auto_error(P, h)
            check(f'Automatic values, frozen {frozen}, moved {j}', error < EPS, error)


def test_deviation():
    for corner in (True, False):
        P, h = scene()
        a = h.anchors[2]
        o = h.ovr[a.id] = M.HandleOverride(in_=V3(-.5, .25, -.1), out=V3(.8, .2, .4) if corner else V3(1, -.5, .2))
        def measures():
            t = CM.autoTangent(h.anchors, 2)
            return (o.in_.angleTo(t), o.out.angleTo(t), o.in_.length()/a.pos.distanceTo(h.anchors[1].pos),
                    o.out.length()/a.pos.distanceTo(h.anchors[3].pos))
        before = measures(); angle = o.in_.angleTo(o.out)
        drag(P, a, 1, -.5)
        check('Bessel angles and both chord ratios', math.dist(before, measures()) < EPS)
        check('Corner' if corner else 'Aligned', abs(angle-o.in_.angleTo(o.out)) < EPS if corner else aligned(o.in_, o.out))


def test_off():
    P, h = scene(); freeze(P, h)
    before = offsets(h); a = h.anchors[2]
    st = drag(P, a, follow=False)
    check('Off carries offsets bit for bit', offsets(h) == before and a.pos.equals(V3(5, 1, 1)) and AB.onSync(st) is None)
    s = press(P, a, 'smooth')
    check('Default core path unchanged', s.follow is None and offsets(h) == before)


def test_press():
    P, h = scene(); freeze(P, h)
    a = h.anchors[2]; before = offsets(h); origin = screen(a.pos)[:2]
    st = press(P, a, follow=True)
    for j in range(150):
        AB.moveStroke(P, VIEW, (220 + j % 43, 175 + j % 61), st)
    AB.moveStroke(P, VIEW, origin, st)
    check('Back to press, exact', offsets(h) == before)
    AB.moveStroke(P, VIEW, (250, 210), st)
    Q, g = scene(); freeze(Q, g); drag(Q, g.anchors[2])
    check('Detour equals direct', offsets(h) == offsets(g))

    P, h = scene(); freeze(P, h)
    a = h.anchors[2]
    h.ovr[a.id].out = V3(.6, -.1, .2)
    before = offsets(h)
    Q, g = scene(); freeze(Q, g); g.ovr[g.anchors[2].id].out = V3(.6, -.1, .2)
    fresh = HF.begin(Q, AB.anchorCurves(Q))
    s = press(P, a, 'smooth', follow=True)
    check('Shift+Alt press already followed', s.moved and before[a.id] != offsets(h)[a.id])
    for _ in range(6):
        assert AB.moveStroke(P, VIEW, screen(a.pos)[:2], s)
    g.anchors[2].pos.copy(a.pos)
    HF.follow(fresh, [g.anchors[2]])
    check('Seven smooth steps equal one follow from the press', offsets(h) == offsets(g))


def test_weld():
    P, h = scene([(0, 0), (2, 0), (4, 0), (6, 2)])
    root, mid, fork, tip = h.anchors
    g = curve(P, [(6, -2), fork, mid, root])
    freeze(P, h)
    drag(P, tip, -1, .5)
    for a, b in ((root, mid), (mid, fork)):
        check('Reversed trunk ' + str(a.id), h.ovr[a.id].out.equals(g.ovr[a.id].in_)
              and h.ovr[b.id].in_.equals(g.ovr[b.id].out))
    x, y = h.ovr[fork.id], g.ovr[fork.id]
    check('Both branches on the trunk line', aligned(x.in_, x.out) and aligned(x.in_, y.in_) and abs(x.in_.y) > EPS)
    drag(P, mid, 0, 1)
    check('Shared natural end rotates once', h.ovr[root.id].out.equals(g.ovr[root.id].in_) and abs(h.ovr[root.id].out.y) > EPS)


def test_junction():
    P, h = scene([(-3, 0), (0, 0), (3, 0)])
    a = h.anchors[1]; g = curve(P, [a, (1, 3)])
    o = g.ovr[a.id] = M.HandleOverride(out=V3(.8, .3))
    angle = o.out.angleTo(CM.autoTangent(h.anchors, 1))
    drag(P, h.anchors[2], 0, -4)
    t = CM.autoTangent(h.anchors, 1)
    check('Y crosses 90 degrees without flipping', t.dot(g.anchors[1].pos.clone().sub(a.pos)) < 0
          and abs(o.out.angleTo(t)-angle) < EPS)


def test_topology():
    P, h = scene([(-2, 0), (0, 0), (2, 0)])
    p, a, q = h.anchors; g = curve(P, [a, (0, 2)])
    k = g.anchors[1]; a.pass_ = [p.id, k.id]
    HE.freeze(P, a)
    drag(P, k, 1, 0)
    t = CM.autoTangent([p, a, k], 1)
    check('pass_ controls both holders', aligned(h.ovr[a.id].in_, t) and aligned(h.ovr[a.id].in_, g.ovr[a.id].out)
          and aligned(h.ovr[a.id].in_, h.ovr[a.id].out))
    P, h = scene([(0, 0), (2, 0), (2, 2), (0, 2)])
    h.closed = True; freeze(P, h)
    drag(P, h.anchors[0], -.5, .5)
    check('Closed wraps', auto_error(P, h) < EPS)
    P, h = scene()
    a = h.anchors[0]; h.anchors.append(a); P.gen += 1
    h.ovr[a.id] = M.HandleOverride(in_=V3(1, 1), out=V3(2, 0))
    before = offsets(h); drag(P, h.anchors[1])
    check('Repeated anchor skipped', offsets(h) == before)
    P, h = scene()
    a = h.anchors[2]
    check('All automatic, nothing written', not HF.follow(HF.begin(P, AB.anchorCurves(P)), [a]))
    HE.freeze(P, a)
    F = HF.begin(P, AB.anchorCurves(P))
    h.ovr.clear(); h.dirty = False
    check('Missing override stays gone', not HF.follow(F, [a]) and not h.ovr and not h.dirty)


def test_special():
    for key in ('fair', 'round'):
        for index in (3, 2):
            P, h = scene([(i, 0) for i in range(4)])
            setattr(h, key, 1)
            a = h.anchors[1]; HE.freeze(P, a); h.ovr[a.id].out = None
            drag(P, h.anchors[index], -1 if index == 3 else .5, 1)
            H = CM.curveHandles(P, h, 1)
            check(f'One side, {key}=1, moved {index}', aligned(H['hin'].sub(a.pos), H['hout'].sub(a.pos))
                  and h.ovr[a.id].out is None)


def test_degenerate():
    P, h = scene([(0, 0), (2, 0), (5, 0)])
    a = h.anchors[1]; a.smooth = .4
    o = h.ovr[a.id] = M.HandleOverride(in_=V3(), out=V3(1, 0))
    drag(P, h.anchors[2], 1, 2)
    tip = CM.curveHandles(P, h, 1)['hout']
    check('Zero stays zero, stored offset independent of smoothness', o.in_.equals(V3()) and a.smooth == .4
          and abs(o.out.length()-math.sqrt(20)/3) < EPS and abs(tip.distanceTo(a.pos)-.4*o.out.length()) < EPS)

    # p approaches a from below. The weighted sum is (d, (d/.02)^2), even across the old 1e-9 cutoff.
    for d in (0, .9e-9, 1.1e-9, 1e-6):
        P, h = scene([(-1, 0), (0, 0), (1, 0)])
        p, a, q = h.anchors; HE.freeze(P, a)
        F = HF.begin(P, AB.anchorCurves(P))
        p.pos.set(0, -d, 0); HF.follow(F, [p])
        v = h.ovr[a.id].out
        expected = V3(1, d/.02**2).normalize().multiplyScalar(1/3)
        check(f'Continuous short chord {d}', all(map(math.isfinite, v.toArray())) and v.distanceTo(expected) < EPS
              and abs(h.ovr[a.id].in_.length()-1/60) < EPS)
    P, h = scene([(0, 0), (3, 0)]); freeze(P, h)
    a, b = h.anchors; o = h.ovr[a.id]
    drag(P, b, -3, 0)
    check('Collapsed segment keeps 5%', abs(o.out.length()-.05) < EPS)
    drag(P, b, 3, 0)
    check('Reopened in another stroke', abs(o.out.length()-1.05) < EPS)
    P, h = scene([(0, 0), (1e-8, 0)])
    a, b = h.anchors; o = h.ovr[a.id] = M.HandleOverride(out=V3(2, 0))
    drag(P, b, 3, 0)
    check('Tiny chord cannot blow up a long handle', abs(o.out.length()-3) < EPS)
    P, h = scene([(0, 0), (1, 0)]); freeze(P, h)
    drag(P, h.anchors[1], -2, 0)
    check('Half turn', h.ovr[h.anchors[0].id].out.distanceTo(V3(-1/3, 0)) < EPS)


def test_modes():
    for mode in (AB.SCREEN, AB.SURFACE):
        for op in ('move', 'inflate', 'shrink'):
            P, h = scene([(0, 0), (0, 2), (0, 4), (0, 6)])
            g = curve(P, [(2, 0), (2, 2), (2, 4), (2, 6)])
            makeSurface(P, h, g); freeze(P, h); CM.rebuild_dirty(P)
            a, b = h.anchors[1:3]
            anchors = AB.limitAnchors(P, 'ANCHORS', [], [a.id], h.anchors + g.anchors)
            drag(P, a, 5, 0, op=op, mode=mode, anchors=anchors)
            check(f'{mode} {op}, neighbour outside Affect', anchors == [a] and b.pos.equals(V3(0, 4))
                  and (a.pos.x < 0 if op == 'inflate' else a.pos.x > 0)
                  and abs(h.ovr[b.id].out.x) > EPS and auto_error(P, h) < EPS)


def reflect(v, axis):
    u = v.clone()
    setattr(u, axis, -getattr(u, axis))
    return u


def test_mirror():
    for axis in 'xyz':
        points = [V3(2, 2, 2), V3(4, 3, 3), V3(6, 5, 4)]
        setattr(points[0], axis, 0)
        P, h = scene([tuple(p.toArray()) for p in points])
        root, a, _ = h.anchors
        g = curve(P, [root] + [tuple(reflect(p, axis).toArray()) for p in points[1:]])
        freeze(P, h); freeze(P, g)
        for driver in (a, root):
            drag(P, driver, .5, 1, mirror=AB.mirrorMap(P, axis))
            errors = [reflect(x.pos, axis).distanceTo(y.pos) for x, y in zip(h.anchors, g.anchors)]
            for x, y in zip(h.anchors, g.anchors):
                for attr in ('in_', 'out'):
                    v = getattr(h.ovr[x.id], attr)
                    if v is not None:
                        errors.append(reflect(v, axis).distanceTo(getattr(g.ovr[y.id], attr)))
            check(f'Mirror {axis}, plane {driver is root}', getattr(root.pos, axis) == 0 and max(errors) < EPS, max(errors))


def test_crown():
    P = edit.new_project()
    k, _ = CT.createCrown(P, Selection([], []), sym=True, head_shown=False)
    CM.rebuild_dirty(P); CT.crownSymSync(P)
    pairs = dict(k.p['sym']['pairs'])
    a = next(row['c'].anchors[1] for row in crownCurves(P, k)
             if all(x.id in pairs for x in row['c'].anchors[:3]))
    b = P.anchors[pairs[a.id]]
    HE.freeze(P, a); HE.freeze(P, b)
    st = drag(P, a, .5, -.5)
    moved, _ = CT.frameSync(P, on_moved=AB.onSync(st))
    tips = [x.pos for x in HE.handles_of(P, b)]
    errors = [min(reflect(x.pos, 'x').distanceTo(y) for y in tips) for x in HE.handles_of(P, a)]
    check('Crown pair follows during frameSync', b in moved and len(errors) == 2 and max(errors) < EPS, errors)


def test_chain():
    P, A = scene([(0, 0), (3, 1), (6, 0)])
    B = curve(P, [(0, 0), (3, 4), (5, 6)])
    C = curve(P, [(0, 0), (6, 3), (8, 4)])
    b, c = B.anchors[0], C.anchors[0]
    attach.attachTip(P, b, A, .4); attach.attachTip(P, c, B, .3)
    CT.frameSync(P); HE.freeze(P, b); HE.freeze(P, c)
    st = drag(P, A.anchors[1], 1, -1)
    moved, notes = CT.frameSync(P, on_moved=AB.onSync(st))
    check('Both links moved, next frame settled', b in moved and c in moved and not notes and CT.frameSync(P) == ([], []))
    for a, h, host, t in ((b, B, A, .4), (c, C, B, .3)):
        check('Attached at final fraction ' + str(t), a.att is not None and a.att.c == host.id and a.att.t == t
              and a.pos.distanceTo(attach.tipPoint(P, a.att)) < EPS and auto_error(P, h) < EPS)


def test_io():
    P, h = scene()
    a, b = h.anchors[1:3]; HE.freeze(P, a); b.smooth = .65
    h.ovr[b.id] = M.HandleOverride(out=V3(1, .2, 0))
    def kinds(c):
        return ([(x.man, x.smooth) for x in c.anchors], {i: (o.in_ is None, o.out is None) for i, o in c.ovr.items()})
    before = kinds(h)
    old = h.ovr[b.id].out
    drag(P, a)
    check('Never edit a shared vector in place', old.equals(V3(1, .2, 0)) and old is not h.ovr[b.id].out)
    check('Manual flags, smoothness, keys and frozen sides unchanged', kinds(h) == before)
    Q = IO.load_project_text(IO.project_file_text(P)); g = Q.items[h.id]
    check('Save and load', kinds(g) == before and offsets(g) == offsets(h)
          and all(x.pos.equals(y.pos) for x, y in zip(h.anchors, g.anchors)))


if __name__ == '__main__':
    for test in (test_automatic, test_deviation, test_off, test_press, test_weld, test_junction, test_topology,
                 test_special, test_degenerate, test_modes, test_mirror, test_crown, test_chain, test_io):
        try:
            test()
        except Exception:
            traceback.print_exc()
            check(test.__name__, False)
    failed = [name for ok, name in RESULTS if not ok]
    print(f'SUMMARY passed {len(RESULTS)-len(failed)} / failed {len(failed)}')
    sys.exit(1 if failed else 0)
