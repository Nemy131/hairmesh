# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Riel
# Ported from Stylized HairMesh Creator 1.0.3 by catarackta (https://catarackta.netlify.app/), used with the author's permission.
"""Phase 4.3: the Crown tool of the original (hair-modeler.clean.html:7345-7841, 5824-5842, 5988-5994, 6037-6040,
7907, 8960-8968) — the data part, pure and bit for bit with the original (tests/test_crowntool_parity.py, harness
--script ops createCrown, addCrownCurve, crownProp, attach, detachConn, slide, crownSym, crownSymOff, crownFrame).

  Create      crownFit / createCrown: a crown group from the reference (CROWN_TMPL) fitted on the head's top, or with
              its whorl on a clicked point; addCrownCurve: one more crown curve in the widest gap.
  Connectors  updateAttachments (the frame's: attached anchors follow their connector, one moved away comes off with a
              toast), attachAnchor, checkAttach's candidates, connectToConnector / insertIntoConnector (a curve end
              becomes an anchor of the connector), detachFromConnector (Ctrl + click), slideStep (Ctrl + drag).
  Symmetry    crownMakeSymmetric (one half mirrored onto the other across X = S.center.x), crownSymSync (the frame's:
              a moved anchor moves its pair, the middle ones stay on the plane). fork.44: the plane goes with a crown
              moved, turned or scaled as a whole (k.p.sym.plane, symPlane; without it X = S.center.x).

The frame of the original runs crownSymSync and updateAttachments every frame (14804-14808); here frameSync runs the
same steps at the end of every operator that changes the model (D4.8: session.save_project) and on every move of a
drag. What needs the viewport (the projector, the picked curve) comes in as arguments; the selection is a
core.selection.Selection (S.sel / S.asel), changed in place. The crown's last synced positions (k._symLast) live on
the crown item (Crown.sym_last), never in the file."""
import re

from math import hypot, isfinite

from . import curves as CM, edit
from . import tubeanchor as TA
from .crown import crownCurves, crownStep, symOn
from .geom import pointOnCurve, resample
from .js import clamp, js_max, js_or
from .model import Attachment
from .raycast import Box3, Raycaster
from .vec3 import V3
from .weld import nearestT

CROWN_TMPL = {   # from a Maya reference scene of a crown (whorl first; lower connector front-left -> back -> front-right)
    'part': [[-0.292, 152.001, -7.159], [-0.214, 152.122, -5.566], [-0.178, 152.0, -3.971], [-0.125, 151.931, -2.401], [-0.124, 151.477, -0.875]],
    'low': [[-5.735, 149.179, -1.348], [-6.411, 149.301, -4.072], [-6.509, 149.444, -6.919], [-5.284, 149.606, -9.464], [-3.017, 149.751, -11.143], [-0.194, 149.852, -11.672],
            [2.634, 149.894, -11.076], [5.026, 149.877, -9.511], [6.338, 149.779, -6.931], [6.418, 149.634, -4.07], [5.768, 149.475, -1.29]],
    'rad': [
        [[-5.735, 149.179, -1.348], [-3.175, 151.339, -0.846], [-0.124, 151.477, -0.875]],
        [[-6.453, 149.263, -3.354], [-4.716, 151.037, -3.06], [-2.526, 152.181, -2.831], [-0.104, 152.044, -2.731]],
        [[-6.471, 149.467, -7.359], [-4.828, 151.209, -6.546], [-2.642, 152.281, -5.862], [-0.214, 152.122, -5.546]],
        [[-5.019, 149.634, -9.876], [-3.809, 151.168, -8.771], [-2.046, 152.068, -7.713], [-0.219, 152.102, -6.412]],
        [[-0.107, 149.854, -11.674], [-0.096, 151.022, -10.384], [-0.114, 151.859, -8.865], [-0.292, 152.001, -7.159]],
        [[3.096, 149.895, -10.844], [2.21, 151.144, -9.463], [0.999, 152.017, -8.034], [-0.219, 152.102, -6.412]],
        [[6.348, 149.778, -6.906], [4.503, 151.371, -6.274], [2.234, 152.354, -5.786], [-0.214, 152.122, -5.546]],
        [[6.358, 149.591, -3.248], [4.493, 151.161, -2.743], [2.264, 152.222, -2.39], [-0.144, 151.826, -2.094]],
        [[5.768, 149.475, -1.29], [3.2, 151.35, -0.85], [-0.124, 151.477, -0.875]],
    ],
}
CROWN_MADE = 'Crown created — move the parting line, the lower connector and the crown curves; attach lock roots to the lower connector'
CURVE_ADDED = 'Crown curve added'
from .attach import CAME_OFF_CONNECTOR  # noqa: E402
CAME_OFF = CAME_OFF_CONNECTOR                                        # (the original's toast, 11003)
NOTHING_TO_MIRROR = 'The crown has nothing on that side to mirror'
SYM_OFF = 'Crown symmetry off — both halves are free'
# lot 1.1.2, item 3: a crown curve with no pair (added after the crown was made symmetric) is not mirrored
NO_MIRROR = 'This crown curve has no mirror: the other side stays — Mirror Again in the crown sheet copies one half onto the other'
CLICK_HEAD = 'Click on the head (or press Create in the panel)'
STAYS = 'A crown curve stays on its connector'


def sym_text(master):
    return 'left (+X) → right (−X)' if master > 0 else 'right (−X) → left (+X)'


SIDE_PIE = {1: 'Left (+X) → Right (−X)', -1: 'Right (−X) → Left (+X)'}   # the Symmetric pie's two items (the master side first)


def connectors(P):
    # port of connectors (10978)
    return [c for c in P.curves() if c.conn]


def crownOf(P, it):
    """the crown an item belongs to (the crown itself, its connectors, its curves' group), or None"""
    if it is None:
        return None
    if it.type == 'crown':
        return it
    for k in P.crowns():
        if it.id in (k.part, k.low) or (it.type == 'curve' and it.parent == k.parent):
            return k
    return None


def _head_hits(P, o, d):
    mesh = edit.head_trimesh(P)
    if mesh is None:
        return []
    rc = Raycaster()
    rc.set(o, d)
    # (ours, 4.3: only the triangles whose box meets the box of the half-line o + t d, t >= 0, are tested —
    # Raycaster.intersectObject's seg_box: a hit lies in both boxes, so the hits and their order are the same; the
    # ~80 rays of a crown made on the example's head: 1.2 s -> a few ms)
    inf = float('inf'); eps = 1e-9 * (1.0 + max(abs(o.x), abs(o.y), abs(o.z)))   # (widened a hair: the rounding of origin + dir * t, as rebuildDisc's box)
    lo = tuple(oc - eps if dc >= 0 else -inf for oc, dc in ((o.x, d.x), (o.y, d.y), (o.z, d.z)))
    hi = tuple(oc + eps if dc <= 0 else inf for oc, dc in ((o.x, d.x), (o.y, d.y), (o.z, d.z)))
    return rc.intersectObject(mesh, seg_box=(lo, hi))


def headHit(P, o, d):
    # port of headHit (11258): the nearest hit of a ray on the head, or None
    hits = _head_hits(P, o, d.clone().normalize())
    return hits[0] if hits else None


def headVisible(P, shown=True):
    """S.head && isVisible(S.head): the head's eye and, in Blender, its object shown (`shown`: pick.head_visible — the
    H of the head object; the callers in the core pass it as placePoint's head_visible does)"""
    return shown and P.head is not None and P.head.visible and edit.head_trimesh(P) is not None


CROWN_HEAD_H = 539.6026000976562                                    # (ours, lot 1.3d) the example's S.headH: the head the original's fit starts at the reference's own size on


def fitSeed(P):
    """ours (lot 1.3d, a user's report on 1.1.1): where crownFit starts its scale — the head's height over the example's.
    The original starts at 1 (the reference crown's own size, in the units of a head about 540 tall) and goes 2.6 units
    below the top: on a head a few units tall (Blender's metres) the side rays pass under it, the crown keeps the
    reference's size, many times the head's, and its preview at the head's loop step has millions of quads. From this
    seed every step of the fit scales with the head: the crown is the same proportion of the head as on the example, at
    any scale; on the example the seed is 1.0 exactly (the original's crown, bit for bit)"""
    return P.S.headH / CROWN_HEAD_H


CROWN_EX_FRAME = (-1.52587890625e-05, 1309.5, -30.250518798828125)   # (ours, lot 1.3d) the example's S.center.x, S.yRef, S.center.z
CROWN_EX_S = 14.807666257891395                                     # (ours, lot 1.3d) crownFit's scale on the example's head (the original's start)
FIT_SPREAD = 0.1                                                    # (ours, lot 1.3d) how far from the example's proportion the original's fit may land


def fitStart(P, head_shown=True):
    """ours (the owner's decision of 22/11/2026, lot 1.3d): crownFit's start for Blender's Create — the original's (1)
    where its fit lands within FIT_SPREAD of the example's proportion (the crown over the head as on the example: on a
    head at the app's scale the crown is the app's, bit for bit), else fitSeed (a head in metres: the original's rays
    pass under it and its crown keeps the reference's size). The scale of the fit does not depend on the clicked point"""
    seed = fitSeed(P)
    fit = crownFit(P, None, None, head_shown, 1)
    if fit is not None and abs(fit['s'] / (seed * CROWN_EX_S) - 1) <= FIT_SPREAD:
        return 1
    return seed


def crownFit(P, target, normal, head_shown=True, s0=1):
    # port of crownFit (hair-modeler.clean.html:11259): fitting the reference to the head — the top of the head (rays
    # from above), its width at the height of the lower connector (rays from the sides) -> scale; the back of the head
    # there (a ray from behind) -> where the back of the lower connector goes. `target` (a clicked point): the whorl goes
    # there instead. None without a head. `s0` (ours, lot 1.3d): the scale the fit starts at, 1 in the original (11269);
    # Blender's Create passes fitStart(P)
    if not headVisible(P, head_shown):
        return None
    S = P.S
    B = Box3().setFromPoints(edit.head_trimesh(P).pos); big = S.scale * 2; R = S.scale * 0.06   # (Box3.setFromObject: the geometry's box, the identity matrix)
    top = None
    for i in range(-3, 4):
        for j in range(-3, 4):
            h = headHit(P, V3(S.center.x + i * R / 3, B.max.y + big * 0.1, S.center.z + j * R / 3), V3(0, -1, 0))
            if h and (top is None or h['point'].y > top.y):
                top = h['point'].clone()
    if top is None:
        return None
    T = CROWN_TMPL; tw = 13.2; depth = 2.6; back0 = V3(0, 149.6, -11.45)   # the reference: width / depth below the top / back point
    s = s0; cx = top.x; y = top.y
    for _it in range(4):
        y = top.y - depth * s
        l = headHit(P, V3(top.x - big, y, top.z), V3(1, 0, 0)); r = headHit(P, V3(top.x + big, y, top.z), V3(-1, 0, 0))
        if not l or not r:
            break
        w = r['point'].x - l['point'].x
        if not (w > 1e-6):
            break
        s = w / tw; cx = (l['point'].x + r['point'].x) / 2
    bk = headHit(P, V3(cx, y, B.min.z - big), V3(0, 0, 1))
    p0 = V3(*T['part'][0])

    def to(p):
        if target:
            return p.clone().sub(p0).multiplyScalar(s).add(target).addScaledVector(normal or V3(0, 1, 0), 0.25 * s)
        return p.clone().sub(back0).multiplyScalar(s).add(V3(cx, y, bk['point'].z if bk else top.z - 6 * s))
    return {'s': s, 'to': to}


def attachAnchor(P, a, conn):
    # port of attachAnchor (11011)
    if len(conn.samples) < 2:
        CM.rebuildCurve(P, conn)
    a.att = Attachment(c=conn.id, t=nearestT(conn, a.pos)); a.attPos = None


def createCrown(P, sel, target=None, normal=None, sym=True, head_shown=True, s0=1, bare=1):
    """port of createCrown (hair-modeler.clean.html:11283): a new crown from the reference, fitted on the head's top
    (Create: `target` None), or with its whorl on the clicked point `target` (the face normal `normal`). `sym`: the
    tool's Symmetric (S.crownSym !== false); `head_shown`: the head object shown in Blender. The crown is the
    selection. Returns (the crown, the toast). Like every function here it reads the curves' samples as the frame
    left them: the caller rebuilds the dirty curves first (curves.rebuild_dirty). `s0`: crownFit's start (fitStart).
    `bare` (ours, lot 1.3d: the owner's decision of 22/11/2026): the reference's scale with no fit (the head hidden), 1
    in the original (its own size); Blender passes fitSeed when the project has a head — the reference moved from the
    example's frame to this head's (S.center, S.yRef) at that scale, or scaled about its whorl on the clicked point"""
    from . import groups as G
    T = CROWN_TMPL; fit = crownFit(P, target, normal, head_shown, s0)
    off = target.clone().sub(V3(*T['part'][0])) if not fit and target else V3()

    p0 = V3(*T['part'][0])

    def place(p):
        if fit:
            return fit['to'](p)
        if bare == 1:
            return p.clone().add(off)                               # (the original)
        if target:
            return p.clone().sub(p0).multiplyScalar(bare).add(target)
        return p.clone().sub(V3(*CROWN_EX_FRAME)).multiplyScalar(bare).add(V3(P.S.center.x, P.S.yRef, P.S.center.z))
    src = (next((x for x in G.convTargets(P) if x.conv is not None and not x.guidesGroup and not x.meshesGroup), None)   # (x.conv: an object, {} too, is true in JS)
           or next((x for x in P.groups() if x.conv is not None and not x.guidesGroup and not x.meshesGroup), None))
    g = edit.addItem(P, 'group', None); g.name = f'Crown {P.counters.get("crown", 0) + 1}'
    conv = dict(src.conv) if src else {}
    conv['step'] = G.projectStep(P)
    g.conv = conv; g.guides = 'auto'
    if g.id not in P.settings.convChecked:
        P.settings.convChecked.append(g.id)
    every = []

    def mk(pts, name):
        c = edit.makeCurve(P, g.id); c.name = name
        c.anchors = [edit.newAnchor(P, place(V3(*p))) for p in pts]
        every.extend(c.anchors)
        return c
    part = mk(T['part'], 'Parting line'); low = mk([], 'Lower connector'); part.conn = 'part'; low.conn = 'low'
    k = edit.addItem(P, 'crown', g.id, {'part': part.id, 'low': low.id, 'p': {'rings': 0, 'visV': 1}, 'dirty': True})
    ch = P.childrenOf(g.id); ch.remove(k.id); ch.insert(0, k.id)
    rads = [mk(r, f'Crown curve {i + 1}') for i, r in enumerate(T['rad'])]
    # the lower connector runs through the lower ends of the crown curves (shared anchors) — no anchors of its own between
    low.anchors = [c.anchors[0] for c in rads]; low.dirty = True
    # anchors that went inside the head come out of it
    if headVisible(P, head_shown):
        box = Box3().setFromPoints([a.pos for a in every]); size = box.getSize(V3()).length(); C0 = box.getCenter(V3()); C0.y -= size * 0.6
        for a in every:
            d = a.pos.clone().sub(C0).normalize()
            hits = _head_hits(P, C0, d)
            h = hits[len(hits) - 1] if hits else None               # the outermost hit
            if h and h['distance'] > a.pos.distanceTo(C0):
                a.pos.copy(h['point']).addScaledVector(d, size * 0.015)
    CM.rebuildCurve(P, part); CM.rebuildCurve(P, low)
    for c in rads:
        attachAnchor(P, c.anchors[len(c.anchors) - 1], part)
    if sym:                                                         # symmetric from the start (the tool's option)
        for c in rads:
            CM.rebuildCurve(P, c)
        crownMakeSymmetric(P, sel, k, 1, True)
    sel.anchors = []; sel.items = [k.id]
    P.gen += 1
    return k, CROWN_MADE


def addCrownCurve(P, sel, k):
    """port of addCrownCurve (hair-modeler.clean.html:11315): one more crown curve in the middle of the widest gap
    between the crown curves (shaped like its neighbours); it is the selection. Returns (the curve, the toast), or
    (None, None) when the crown has fewer than two crown curves."""
    part = P.items.get(k.part); low = P.items.get(k.low); rs = crownCurves(P, k)
    if not part or not low or len(rs) < 2:
        return None, None
    bi = 0
    for i in range(1, len(rs) - 1):
        if rs[i + 1]['u'] - rs[i]['u'] > rs[bi + 1]['u'] - rs[bi]['u']:
            bi = i
    A = rs[bi]; B = rs[bi + 1]

    def pts(r):
        p = [s.p for s in r['c'].samples]
        return resample(p[::-1] if r['rev'] else p, 4)
    pa = pts(A); pb = pts(B); c = edit.makeCurve(P, k.parent); c.name = f'Crown curve {len(rs) + 1}'
    c.anchors = [edit.newAnchor(P, p.clone().lerp(pb[i], 0.5)) for i, p in enumerate(pa)]
    arr = P.childrenOf(c.parent); arr.remove(c.id); arr.insert(_index(arr, B['c'].id), c.id)
    # lower end: a new anchor of the connector between the neighbours' ones (shared), else attached
    ea = A['c'].anchors[len(A['c'].anchors) - 1] if A['rev'] else A['c'].anchors[0]
    eb = B['c'].anchors[len(B['c'].anchors) - 1] if B['rev'] else B['c'].anchors[0]
    ia = _index(low.anchors, ea); ib = _index(low.anchors, eb); um = (A['u'] + B['u']) / 2
    if ia >= 0 and ib >= 0 and abs(ia - ib) == 1:
        n = edit.newAnchor(P, pointOnCurve(low, um) or c.anchors[0].pos); c.anchors[0] = n; low.anchors.insert(max(ia, ib), n); low.dirty = True
    else:
        attachAnchor(P, c.anchors[0], low); c.anchors[0].att.t = um
    attachAnchor(P, c.anchors[3], part); c.anchors[3].att.t = (A['s'] + B['s']) / 2
    c.dirty = True; sel.anchors = []; sel.items = [c.id]
    P.gen += 1
    return c, CURVE_ADDED


def _index(lst, x):
    """Array.prototype.indexOf by identity: -1 when missing (a splice at -1 inserts before the last element)"""
    for i, y in enumerate(lst):
        if y is x or y == x:
            return i
    return -1


def _has(lst, x):
    return any(y is x for y in lst)


# ---------------- connectors ----------------

def updateAttachments(P):
    """port of updateAttachments (hair-modeler.clean.html:10993), for any curve since lot 1.4c: core/attach.py.
    Returns (the anchors moved, the toasts)."""
    from .attach import updateAttachments as follow
    return follow(P)


def attachCandidates(P, a):
    """the first half of checkAttach (hair-modeler.clean.html:11016): the connectors an anchor END dragged near them may
    attach to (the viewport picks the one under the anchor: pickCurve over them), or [] when this anchor cannot attach
    (already attached, a disc's ring, not the end of a curve that is no connector)"""
    if a.att is not None or any(c.ring for c in edit.curvesWith(P, a)):
        return []
    if not any(not c.conn and (c.anchors[0] is a or c.anchors[len(c.anchors) - 1] is a) for c in edit.curvesWith(P, a)):
        return []
    return [c for c in connectors(P) if not _has(c.anchors, a)]


def insertIntoConnector(P, conn, a):
    # port of insertIntoConnector (hair-modeler.clean.html:11049): the anchor goes into the connector's anchors, on it
    if len(conn.samples) < 2:
        CM.rebuildCurve(P, conn)
    t = nearestT(conn, a.pos); p = pointOnCurve(conn, t); L = conn.arc; d = t * L[len(L) - 1]
    i = 0
    while i < len(L) - 2 and L[i + 1] < d:
        i += 1
    seg = conn.samples[i].seg; a.att = None
    if p is not None:
        a.pos.copy(p)
    conn.anchors.insert(seg + 1, a); CM.markAnchorsDirty(P, [a, *conn.anchors])
    P.gen += 1


def connectToConnector(P, a, conn):
    """port of connectToConnector (hair-modeler.clean.html:11026): a curve end on a connector becomes an anchor OF the
    connector (shared, like the crown curves made with the crown). Returns the toast."""
    other = [c.anchors[len(c.anchors) - 1] if c.anchors[0] is a else c.anchors[0] for c in edit.curvesWith(P, a)]
    k = next((x for x in P.crowns() if x.low == conn.id), None); part = P.items.get(k.part) if k else None
    insertIntoConnector(P, conn, a)
    if k and part and any((o.att is not None and o.att.c == part.id) or _has(part.anchors, o) for o in other):
        return 'Crown curve connected to the lower connector'
    return 'Attached — the anchor is part of the connector now: drag it to reshape the connector, Ctrl + drag slides it along, Ctrl + click detaches'


def detachFromConnector(P, sel, a):
    """port of detachFromConnector (hair-modeler.clean.html:11035): Ctrl + click on a curve's anchor on a connector —
    the curve comes off with an anchor of its own at the same spot (the connector keeps its shape; crown curves stay);
    an old-style attached anchor just lets go. Returns the toast, or None when nothing came off (`sel` changed only
    when a curve came off: the new anchor alone)."""
    if a.att is not None:
        h = P.items.get(a.att.c)
        a.att = None; a.attPos = None; CM.markAnchorsDirty(P, [a])
        return 'Anchor detached from the connector' if h is not None and h.conn else 'Anchor detached from the curve'   # (lot 1.4c: attached to any curve)
    if not any(c.conn for c in edit.curvesWith(P, a)):
        return None
    crownC = {r['c'].id for k in P.crowns() for r in crownCurves(P, k)}
    users = [c for c in edit.curvesWith(P, a) if not c.conn and not c.ring and c.id not in crownC]
    if not users:
        return None
    n = edit.newAnchor(P, a.pos); n.smooth = a.smooth; n.man = a.man
    if users and all(c.bend > 0 for c in users):
        n.sec = a.sec                                               # fork.40: keep cross-section only when all detached edges use Bend Angle
    for c in users:
        c.anchors = [n if x is a else x for x in c.anchors]
        TA.rename(P, c, {a.id: n.id})                               # fork.32
        o = c.ovr.pop(a.id, None)
        if o is not None:
            c.ovr[n.id] = type(o)(in_=o.in_.clone() if o.in_ else None, out=o.out.clone() if o.out else None)
    pts = P.patches()
    if pts:                                                         # fork.14: follow detached curves to n, or drop split patches
        from .patches import remapSides
        user_ids = {c.id for c in users}
        amap = {a.id: n.id}
        for pt in pts:
            if pt.id not in P.items:
                continue
            touch = [sd for sd in pt.sides if sd.get('a0') == a.id or sd.get('a1') == a.id]
            use_map = amap if touch and all(sd.get('c') in user_ids for sd in touch) else None
            if not remapSides(P, pt, amap=use_map):
                edit.deleteItem(P, pt.id)
    CM.markAnchorsDirty(P, [a, n]); sel.anchors = [n.id]; sel.items = []
    P.gen += 1
    return f'{users[0].name if len(users) == 1 else str(len(users)) + " curves"} detached from the connector'


def slideTarget(P, a):
    """the curve Ctrl + drag slides `a` along (5825): its connector when attached, else a connector holding it, or
    None"""
    if a.att is not None:
        h = P.items.get(a.att.c)
        return h if h is not None and h.type == 'curve' else None
    return next((c for c in edit.curvesWith(P, a) if c.conn), None)


def slideStep(P, d, m, screen):
    """port of slideStep (hair-modeler.clean.html:11057): Ctrl + drag of an attached anchor or an anchor of a connector
    — it slides along the connector as it was when the drag began. `d` = {'a': the anchor, 'poly': the connector's
    sample points at the start, 'moved'}; `m` = (x, y) the pointer; `screen(p)` -> (x, y, z) (toScreen)."""
    Q = d['poly']; best = None; bd = float('inf'); bl = 0; acc = 0
    for i in range(len(Q) - 1):
        a = screen(Q[i]); b = screen(Q[i + 1]); sl = Q[i].distanceTo(Q[i + 1])
        if a[2] <= 1 and b[2] <= 1:
            vx = b[0] - a[0]; vy = b[1] - a[1]; l2 = vx * vx + vy * vy
            t = clamp(((m[0] - a[0]) * vx + (m[1] - a[1]) * vy) / l2, 0, 1) if l2 > 0 else 0
            dd = hypot(a[0] + vx * t - m[0], a[1] + vy * t - m[1])
            if dd < bd:
                bd = dd; best = Q[i].clone().lerp(Q[i + 1], t); bl = acc + sl * t
        acc += sl
    if best is None:
        return False
    an = d['a']; an.pos.copy(best)
    if an.att is not None:
        an.att.t = bl / (acc or 1)
    an.attPos = best.clone()
    d['moved'] = True; CM.markAnchorsDirty(P, [an])
    return True


# ---------------- symmetry ----------------

ON_PLANE = 1e-9                                                     # (crownSymSync's own: a middle anchor nearer the plane than this is on it)


def _unit(nx, ny, nz, d):
    """fork.44: the plane n·p = d with a unit normal towards +X (so that Left (+X) stays the character's left), or, when
    it has no X, with its largest component positive; None for a normal of no length"""
    L = hypot(nx, ny, nz)
    if not (isfinite(L) and L > 1e-9 and isfinite(d / L)):
        return None
    if abs(L - 1) > 1e-15:
        nx /= L; ny /= L; nz /= L; d /= L
    if (nx if abs(nx) > 1e-6 else max((nx, ny, nz), key=abs)) < 0:
        nx = -nx; ny = -ny; nz = -nz; d = -d
    return nx, ny, nz, d


def ownPlane(k):
    """fork.44: the mirror plane crown k keeps since it was moved, turned or scaled as a whole (k.p.sym.plane = [nx, ny,
    nz, d]: n·p = d), or None: the head's center. A value that is no plane (a file's) counts as none"""
    sy = k.p.get('sym')
    v = sy.get('plane') if isinstance(sy, dict) else None
    if (not isinstance(v, (list, tuple)) or len(v) != 4
            or not all(isinstance(x, (int, float)) and not isinstance(x, bool) and abs(x) <= 1e300 for x in v)):
        return None
    return _unit(*map(float, v))


def symPlane(P, k):
    """fork.44: the mirror plane of crown k, (nx, ny, nz, d)"""
    return ownPlane(k) or (1.0, 0.0, 0.0, P.S.center.x)


def planeDist(plane, p):
    nx, ny, nz, d = plane
    return p.x - d if ny == nz == 0 else nx * p.x + ny * p.y + nz * p.z - d


def mirrorIn(plane, p):
    """point p across the plane (across X: the original's sum, bit for bit)"""
    nx, ny, nz, d = plane
    if ny == nz == 0:
        return V3(2 * d - p.x, p.y, p.z)
    return p.clone().addScaledVector(V3(nx, ny, nz), -2 * planeDist(plane, p))


def flipIn(plane, v):
    """a direction across the plane"""
    nx, ny, nz, _d = plane
    if ny == nz == 0:
        return V3(-v.x, v.y, v.z)
    return v.clone().addScaledVector(V3(nx, ny, nz), -2 * (nx * v.x + ny * v.y + nz * v.z))


def _ontoPlane(plane, p):
    nx, ny, nz, d = plane
    if ny == nz == 0:
        p.x = d
    else:
        p.addScaledVector(V3(nx, ny, nz), -planeDist(plane, p))


def _setPlane(P, k, plane, first=None):
    """fork.44: k.p.sym.plane — no key when it is the head's center again. `first`: a master anchor of a pair (the first
    of the two, crownMakeSymmetric): the side it is on now is the master side the sheet names"""
    sy = {key: v for key, v in k.p['sym'].items() if key != 'plane'}
    # (no wider: in a slow move of the whole crown the middle anchors would go back to the center step after step)
    if not (abs(plane[1]) <= 1e-9 and abs(plane[2]) <= 1e-9 and abs(plane[3] - P.S.center.x) <= P.S.scale * 1e-9):
        sy['plane'] = [x + 0.0 for x in plane]                      # (no -0.0 in the file)
    if first is not None and sy.get('master') in (1, -1):
        sy['master'] = 1 if planeDist(plane, first) > 0 else -1
    k.p = {**k.p, 'sym': sy}                                        # (a new dict: a snapshot keeps the one before)


def _sameMove(X, Y):
    """fork.44: the one move that takes the points X to Y — shift, turn or reflection, even scale — as a function of a
    plane, or None: they did not move as one body, or lie along a line (the turn is not known). Points in one plane
    are enough: the mirror plane is square to it or is it"""
    if len(X) < 4:
        return None
    import numpy as np
    X = np.array(X); Y = np.array(Y); far = np.abs([X, Y]).max()
    if not far < 1e150:                                             # (not finite, or its square is not)
        return None
    move = np.linalg.norm(Y - X, axis=1).max(); c = X.mean(0); e = Y.mean(0); X -= c; Y -= e
    U, S, Vt = np.linalg.svd(Y.T @ X)
    if not S[1] > S[0] * 1e-10:
        return None
    R = U @ Vt; s = S.sum() / (X * X).sum()
    size = min(np.linalg.norm(X, axis=1).max(), np.linalg.norm(Y, axis=1).max())
    # (against the move too: one anchor dragged by less than a millionth of the crown is no move of the whole)
    if np.linalg.norm(Y - s * X @ R.T, axis=1).max() > min(size * 1e-6, move * 1e-3) + far * 1e-13:
        return None

    def to(plane):
        n = np.array(plane[:3]); p = R @ ((plane[3] - n @ c) * n) * s + e; m = R @ n
        m[np.abs(m) < 1e-12] = 0.0; m /= np.linalg.norm(m)          # (a shift: the normal as it was)
        return _unit(*map(float, m), float(m @ p))
    return to


def _misfit(plane, pairs, mids):
    """how far the pairs [(point, point)] and the middle points are from being symmetric across the plane"""
    return max([mirrorIn(plane, a).distanceTo(b) for a, b in pairs] + [abs(planeDist(plane, p)) for p in mids], default=0.0)


def _pairPlane(P, plane, pairs, mids):
    """fork.44: the plane halfway between the pairs, when every pair and middle point is symmetric across it and not
    across `plane`; else None"""
    off = _misfit(plane, pairs, mids)
    vs = [b.clone().sub(a) for a, b in pairs]
    if not vs or off <= ON_PLANE or not all(isfinite(x) for p in [*mids, *(p for pr in pairs for p in pr)] for x in p.toArray()):
        return None
    ref = max(vs, key=lambda v: v.lengthSq()); n = V3()
    for v in vs:
        n.addScaledVector(v, 1 if v.dot(ref) >= 0 else -1)
    d = sum(n.dot(a) + n.dot(b) for a, b in pairs) / (2 * len(pairs))
    new = _unit(n.x, n.y, n.z, d)
    # (against `off` too: in a slow drag of some anchors the ones left behind are off any plane by about as much)
    if new is None or _misfit(new, pairs, mids) > min(P.S.scale * 1e-4, off * 1e-3):
        return None
    return new


def _settle(P, k, A, at):
    """fork.44: the plane of crown k read again from where its anchors are (`at`: anchor id -> point), when its middle
    ones are off it although nobody moved them: the head's center is another one (another head; a project without a
    head, opened again)"""
    sy = k.p['sym']; plane = symPlane(P, k)
    mids = [at[i] for i in sy.get('mid') or [] if i in at and i in A and A[i].att is None]
    if all(abs(planeDist(plane, p)) <= ON_PLANE for p in mids):
        return
    pairs = [(at[x], at[y]) for x, y in sy.get('pairs') or [] if x in at and y in at and x in A and y in A]
    new = _pairPlane(P, plane, pairs, mids)
    if new is not None:
        _setPlane(P, k, new, pairs[0][0])


def _carryPlane(P, k, A, last, loose):
    """fork.44: a crown moved as a whole since the last sync (`last`) takes its mirror plane along — before, its middle
    anchors went back to the head's center, and the ends attached to the parting line came off. Moved as one body
    (_sameMove), or, scaled along one axis, still symmetric across another plane. An edit of some anchors moves no plane.
    What is no part of the crown now does not count when it stayed (the crown item selected, not its group): a curve
    detached from it, a lock in its group. Nor does, for _pairPlane, an anchor without a pair to compare: with every
    other one dragged, the plane goes along though the added curve's anchor, or the one whose mirror is on a detached
    curve, was left out of the selection"""
    sy = k.p['sym']; plane = symPlane(P, k)
    pairs = [(x, y) for x, y in sy.get('pairs') or [] if x in A and y in A and x in last and y in last]
    mids = [i for i in sy.get('mid') or [] if i in A and i in last and A[i].att is None]
    body = [i for i in dict.fromkeys([*(i for pr in pairs for i in pr), *mids, *(a.id for a in loose if a.id in last)]) if A[i].att is None]
    went = {i for i in {*body, *(i for pr in pairs for i in pr)} if not last[i].equals(A[i].pos)}

    def rests(pairs, mids):                                         # (nothing moved, or along the plane)
        return (went.isdisjoint([*mids, *(i for pr in pairs for i in pr)])
                or _misfit(plane, [(A[x].pos, A[y].pos) for x, y in pairs], [A[i].pos for i in mids]) <= ON_PLANE)

    def asOne(ids):
        to = _sameMove([last[i].toArray() for i in ids], [A[i].pos.toArray() for i in ids])
        return to(plane) if to is not None else None

    if rests(pairs, mids):
        return
    tries = [(pairs, mids)]; new = asOne(body)
    here = {a.id for c in (P.items.get(k.low), P.items.get(k.part)) if c is not None for a in c.anchors}
    if new is None and any(i in here and i in went for i in body):  # (neither connector moved: not the crown)
        here |= {a.id for r in crownCurves(P, k) for a in r['c'].anchors}
        if not here.issuperset(body):
            pairs = [pr for pr in pairs if here.issuperset(pr)]; mids = [i for i in mids if i in here]
            if rests(pairs, mids):
                return
            tries.append((pairs, mids)); new = asOne([i for i in body if i in here])
    if new is None:                                                 # (last: halfway between the pairs is less exact than the move)
        for pairs, mids in tries:
            if not went.isdisjoint(mids) or all(x in went and y in went for x, y in pairs):
                new = _pairPlane(P, plane, [(A[x].pos, A[y].pos) for x, y in pairs], [A[i].pos for i in mids])
                if new is not None:
                    break
    if new is None or (all(abs(x - y) <= 1e-9 for x, y in zip(new[:3], plane[:3]))
                       and all(abs(planeDist(new, A[i].pos) - planeDist(plane, A[i].pos)) <= ON_PLANE for i in [*mids, *(x for x, _y in pairs)])):
        return
    _setPlane(P, k, new, A[pairs[0][0]].pos if pairs else None)


def keepMiddle(P, k):
    """fork.44: a crown brought in from another project (Migrate Hair), symmetric across that one's center: the plane its
    middle anchors came in on is its own when this project's center is another"""
    if not symOn(k) or ownPlane(k) is not None:
        return
    xs = [P.anchors[i].pos.x for i in k.p['sym'].get('mid') or [] if i in P.anchors and P.anchors[i].att is None]
    if xs and max(xs) - min(xs) <= ON_PLANE:
        _setPlane(P, k, (1.0, 0.0, 0.0, xs[0]))


def _carryTips(P, pulled):
    """fork.44: before the middle anchors `pulled` go back to the plane: an end moved together with the connector it is
    held on, and still on it there, stays attached where it is along it (part of a crown moved: its parting line and
    some curves)"""
    from .attach import _onCurve, tol
    ids = {id(a) for a in pulled}
    hosts = {c.id: c for c in P.curves() if any(id(a) in ids for a in c.anchors)}
    for a in P.anchors.values():
        h = hosts.get(a.att.c) if a.att is not None else None
        if h is None or a.attPos is None or a.pos.distanceToSquared(a.attPos) <= 1e-14:
            continue
        if h.dirty or len(h.samples) < 2:
            CM.rebuildCurve(P, h)
        t, q = _onCurve(h, a.pos)
        if q is not None and q.distanceTo(a.pos) <= tol(P):
            a.att.t = t; a.attPos = a.pos.clone()


def crownMakeSymmetric(P, sel, k, master, silent=False):
    """port of crownMakeSymmetric (hair-modeler.clean.html:11336): the master half (1: the character's left, +X; -1: its
    right) copied onto the other across X = S.center.x — the lower connector's anchors there and the crown curves there
    replaced by mirrored copies (lock curves attached on that side stay: their anchors go onto the new connector), the
    parting line and the anchors near the plane onto it. Returns the toast (None when silent). fork.44: across the
    crown's own plane when it has one (ownPlane) — with the symmetry off, as long as the parting line is still on it —
    and across the head's center when that plane is all but there (a crown put back by hand, or scaled where it is)."""
    part = P.items.get(k.part); low = P.items.get(k.low)
    if not part or not low:
        return None
    for c in (part, low):
        if c.dirty or len(c.samples) < 2:
            CM.rebuildCurve(P, c)
    S = P.S
    size = js_or(low.arc[len(low.arc) - 1] if low.arc else None, S.scale)
    plane = symPlane(P, k); tol = js_max(size * 0.01, 1e-6); home = (1.0, 0.0, 0.0, S.center.x)
    if (not symOn(k) and any(abs(planeDist(plane, a.pos)) >= tol for a in part.anchors)
            or all(abs(planeDist(plane, a.pos) - planeDist(home, a.pos)) <= size * 1e-3 for a in [*part.anchors, *low.anchors])):
        plane = home                                                # fork.44: moved since the symmetry went off, or its plane is the head's center but for a hair

    def side(a):
        dx = planeDist(plane, a.pos)
        return 0 if abs(dx) < tol else (1 if dx > 0 else -1)      # (Math.sign)

    def mir(p):
        return mirrorIn(plane, p)
    rads = crownCurves(P, k); crownIds = {r['c'].id for r in rads}

    def lowEnd(r):
        return r['c'].anchors[len(r['c'].anchors) - 1] if r['rev'] else r['c'].anchors[0]
    L = list(low.anchors); sides = [side(a) for a in L]; masters = [a for i, a in enumerate(L) if sides[i] == master]
    if not masters and not any(side(lowEnd(r)) == master for r in rads):
        return None if silent else NOTHING_TO_MIRROR
    pairs = []; mid = []; amap = {}

    def mirA(a):
        if id(a) not in amap:
            n = edit.newAnchor(P, mir(a.pos)); n.smooth = a.smooth; n.man = a.man; amap[id(a)] = n; pairs.append([a.id, n.id])
        return amap[id(a)]

    def toMid(a):
        if a.att is None:
            _ontoPlane(plane, a.pos)
        if a.id not in mid:
            mid.append(a.id)
    TA.bake(P, low)                                                 # fork.32: the lower connector loses the replaced side
    for a in part.anchors:                                          # the parting line lies on the plane
        toMid(a)
    # the lower connector: the master side, the middle, the master side mirrored — in the connector's order
    foreign = [a for i, a in enumerate(L) if sides[i] == -master and any(not c.conn and not c.ring and c.id not in crownIds for c in edit.curvesWith(P, a))]
    mids = [a for i, a in enumerate(L) if sides[i] == 0]
    for a in mids:
        toMid(a)
    iM = next((i for i in range(len(L)) if sides[i] == master), -1); iS = next((i for i in range(len(L)) if sides[i] == -master), -1)
    # a lock anchor there that already IS a master anchor's mirror (its pair from the last mirroring, or at the
    # mirrored spot) stays as that mirror — else the lock's anchor and a new copy both sat in the connector at one
    # place and it ran there and back (a doubled crown after Mirror again)
    sy0 = k.p.get('sym'); oldPairs = (sy0.get('pairs') if sy0 else None) or []
    reused = set(); reach = js_max(tol, crownStep(P, k) * 1.5)
    for m in masters:
        f = None
        for x, y in oldPairs:
            o = y if x == m.id else (x if y == m.id else None)
            if o is not None and f is None:
                f = next((a for a in foreign if a.id == o and id(a) not in reused), None)
        if f is None:
            bd = reach
            for a in foreign:
                dd = float('inf') if id(a) in reused else a.pos.distanceTo(mir(m.pos))
                if dd < bd:
                    bd = dd; f = a
        if f is not None:
            reused.add(id(f)); f.pos.copy(mir(m.pos)); amap[id(m)] = f; pairs.append([m.id, f.id])
    copies = [mirA(a) for a in masters][::-1]
    low.anchors = [*copies, *mids, *masters] if 0 <= iS < iM else [*masters, *mids, *copies]
    low.dirty = True; CM.rebuildCurve(P, low)
    # crown curves: the master side's are mirrored, the other side's go, the middle ones go onto the plane
    from .model import HandleOverride

    def flipV(v):
        return flipIn(plane, v) if v is not None else None
    for r in rads:
        s = side(lowEnd(r))
        if s == -master:
            edit.deleteItem(P, r['c'].id)
            continue
        if s == 0:
            for a in r['c'].anchors:
                if not _has(part.anchors, a) and not _has(low.anchors, a):
                    toMid(a)
            r['c'].dirty = True
            continue
        n = edit.makeCurve(P, r['c'].parent); n.name = re.sub(r'(\s+mirror)+\Z', '', r['c'].name, flags=re.IGNORECASE) + ' mirror'

        def copyA(a):
            if _has(part.anchors, a):
                return a                                            # on the parting line (the plane) — shared
            if a.att is not None:
                mm = edit.newAnchor(P, mir(a.pos)); mm.man = a.man   # (fork: its frozen handles are copied below)
                mm.att = Attachment(c=a.att.c, t=nearestT(low, mir(a.pos)) if a.att.c == low.id else a.att.t); mm.attPos = None
                return mm
            return mirA(a)
        n.anchors = [copyA(a) for a in r['c'].anchors]
        for aid, o in r['c'].ovr.items():
            a = next((x for x in r['c'].anchors if x.id == aid), None)
            if a is not None:
                m = n.anchors[_index(r['c'].anchors, a)]
                n.ovr[m.id] = HandleOverride(in_=flipV(o.in_), out=flipV(o.out))
    # the other lock curves on the replaced side stay attached (the connector rebuilt after each: its samples give the place)
    for a in foreign:
        if id(a) not in reused:
            insertIntoConnector(P, low, a); CM.rebuildCurve(P, low)
    TA.clean(P, low)                                                # fork.32: only now are all the foreign anchors back
    CM.markAnchorsDirty(P, [*part.anchors, *low.anchors])
    for c in P.curves():
        if c.parent == k.parent:
            c.dirty = True
    k.p = {**k.p, 'sym': {'on': True, 'master': master, 'pairs': pairs, 'mid': mid}}; k.sym_last = None
    _setPlane(P, k, plane)                                          # fork.44
    from .patches import fixPatches                                 # fork.14: drop patches broken by rebuilt connector / crown curves
    fixPatches(P)
    P.gen += 1
    if silent:
        return None
    sel.anchors = []; sel.items = [k.id]
    return f'Crown mirrored: {sym_text(master)} — symmetric now, either side drives the other'


def crownSymOff(P, k):
    """the Symmetric checkbox unticked (7828): k.p.sym = null. Returns the toast. fork.44: a plane of its own stays, for
    Symmetric to use again"""
    own = ownPlane(k)
    k.p = {**k.p, 'sym': {'on': False, 'plane': list(own)} if own else None}
    return SYM_OFF


def _symCrowns(P):
    """the symmetric crowns with their pairs, both ways: [(k, {anchor id: its pair's id}, the middle ids)]. An anchor
    the pairs give two different mates, or that is in the middle too (a weld onto a middle curve, then Mirror Again),
    has no pair here: a delete does not guess"""
    out = []
    for k in P.crowns():
        sy = k.p.get('sym')
        if not sy or not sy.get('on'):
            continue
        mid = set(sy.get('mid') or [])
        pm = {}; bad = set(mid)
        for pr in sy.get('pairs') or []:
            if len(pr) != 2 or pr[0] == pr[1]:
                continue
            for x, y in ((pr[0], pr[1]), (pr[1], pr[0])):
                if pm.get(x, y) != y:
                    bad.add(x)
                pm[x] = y
        pm = {x: y for x, y in pm.items() if x not in bad and y not in bad}
        out.append((k, pm, mid))
    return out


def _mirrorCurve(P, k, pm, mid, c, rads):
    """the crown curve that is the mirror of crown curve c (crownMakeSymmetric's copy, or the curve it copied): the one
    whose own anchors — the parting line's, the middle ones and those attached to a connector left out — are the
    pairs of c's own; None when there is no such curve or more than one"""
    part = P.items.get(k.part)
    shared = mid | ({a.id for a in part.anchors} if part else set())

    def own(h):
        return [a.id for a in h.anchors if a.id not in shared and a.att is None]
    mine = own(c)
    if not mine or any(i not in pm for i in mine):
        return None
    want = {pm[i] for i in mine}
    if want == set(mine):
        return None
    hs = [h for h in rads if h is not c and set(own(h)) == want]
    return hs[0] if len(hs) == 1 else None


def symDeletePartners(P, anchors):
    """Fork (Nemy131/hairmesh): the anchors a delete takes along on a symmetric crown — the pair of each anchor given
    (crownSymSync's pairs: either side drives the other, so a delete too; the original's deleteAnchors, 6268, leaves
    the pair, which then has no mirror). The middle ones have none; an end of a crown curve attached to a connector
    (no pair: crownMakeSymmetric attaches a new copy) takes the same end of the mirror curve. Both must be on the
    crown's curves or connectors now (a pair read from a file may name an anchor gone since). A pair that a curve
    outside the crown also uses (the root of a lock on the other side, on the lower connector) is held: deleting it
    would cut locks the user did not select.
    Returns ([(anchor given, its pair to add)], in the order given; [the pairs held])."""
    given = {a.id for a in anchors}
    out = []; held = []; seen = set()
    for k, pm, mid in _symCrowns(P):
        rads = [r['c'] for r in crownCurves(P, k)]
        mine = {k.low, k.part} | {c.id for c in rads}
        A = {a.id: a for c in P.curves() if c.id in mine for a in c.anchors}
        for a in anchors:
            if a.id not in A:
                continue
            b = A.get(pm.get(a.id))
            if b is None and a.att is not None:
                for c in rads:
                    i = next((j for j, x in enumerate(c.anchors) if x is a), None)
                    if i is None or i not in (0, len(c.anchors) - 1):
                        continue
                    h = _mirrorCurve(P, k, pm, mid, c, rads)
                    if h is not None and len(h.anchors) == len(c.anchors) and h.anchors[i].att is not None:
                        b = h.anchors[i]
                        break
            if b is None or b is a or b.id in given or b.id in seen:
                continue
            seen.add(b.id)
            if any(c.id not in mine for c in edit.curvesWith(P, b)):
                held.append(b)
            else:
                out.append((a, b))
    return out, held


def symDeletePartnerCurves(P, ids):
    """Fork (Nemy131/hairmesh): the crown curves a delete takes along on a symmetric crown — the mirror of each crown
    curve given (_mirrorCurve, found the same whether or not it is given too). Returns their ids, not given."""
    ids = set(ids)
    out = []
    for k, pm, mid in _symCrowns(P):
        rads = [r['c'] for r in crownCurves(P, k)]
        for c in rads:
            if c.id not in ids:
                continue
            h = _mirrorCurve(P, k, pm, mid, c, rads)
            if h is not None and h.id not in ids and h.id not in out:
                out.append(h.id)
    return out


def _unpaired(P, k, sy):
    """the anchors of crown k's curves that have no pair and are not in the middle (ours, lot 1.1.2: a crown curve
    added after the crown was made symmetric); attached ones follow their connector. fork.44: a pair with an anchor on
    a connector only (its crown curve detached or deleted) is a pair still, as crownSymSync takes it"""
    mine = [a for c in P.curves() if c.parent == k.parent and c.id not in (k.low, k.part) for a in c.anchors]
    here = {a.id for a in mine} | {a.id for c in (P.items.get(k.low), P.items.get(k.part)) if c is not None for a in c.anchors}
    paired = {i for pr in sy.get('pairs') or [] if all(j in here for j in pr) for i in pr} | set(sy.get('mid') or [])   # (a pair whose other anchor's curve was deleted pairs nothing)
    return [a for a in mine if a.id not in paired and a.att is None]


def crownSymSync(P, said=None):
    """port of crownSymSync (hair-modeler.clean.html:11389): symmetric crowns — an anchor moved on either side since the
    last sync moves its pair, the middle ones stay on the plane. The first sync of a crown (after it was made, mirrored
    or read) only records. Returns the anchors it moved. Ours (lot 1.1.2, item 3): an anchor with no pair that moved
    puts NO_MIRROR in `said` (a list), once per anchor until the crown is mirrored again. fork.44: a crown moved as a
    whole takes its plane along first (_carryPlane); a middle anchor two crowns share (a weld) stays on the first one's
    plane — pulled by both, it slid between their planes sync after sync."""
    out = []; taken = set()
    for k in P.crowns():
        sy = k.p.get('sym')
        if not sy or not sy.get('on'):
            continue
        A = {}; moved = []
        for c in P.curves():
            if c.parent == k.parent or c.id == k.low or c.id == k.part:
                for a in c.anchors:
                    A[a.id] = a
        fresh = k.sym_last is None
        if fresh:
            k.sym_last = {}; k.sym_said = set()
        last = k.sym_last
        warned = k.sym_said if k.sym_said is not None else set()
        loose = _unpaired(P, k, sy)
        _settle(P, k, A, {i: a.pos for i, a in A.items()} if fresh else last)   # fork.44
        _carryPlane(P, k, A, last, loose)
        plane = symPlane(P, k)
        for a in loose:
            p = last.get(a.id)
            if not fresh and p is not None and not p.equals(a.pos) and a.id not in warned and said is not None:
                warned.add(a.id); said.append(NO_MIRROR)                # (said to no one, it is still to say)
            last[a.id] = a.pos.clone()
        k.sym_said = warned; both = set()
        for ia, ib in sy.get('pairs') or []:
            a = A.get(ia); b = A.get(ib)
            if a is None or b is None:
                continue
            if not fresh and ia in last and ib in last:            # (a pair not recorded yet — its curve came back with an undo — records only: the original would throw in its frame)
                am = not last[ia].equals(a.pos); bm = not last[ib].equals(b.pos)
                if am and not bm:
                    b.pos.copy(mirrorIn(plane, a.pos)); moved.append(b)
                elif bm and not am:
                    a.pos.copy(mirrorIn(plane, b.pos)); moved.append(a)
            last[ia] = a.pos.clone(); last[ib] = b.pos.clone(); both |= {ia, ib}
        mids = [A[i] for i in sy.get('mid') or [] if i in A]
        off = [a for a in mids if a.att is None and a.id not in taken and abs(planeDist(plane, a.pos)) > ON_PLANE]
        taken |= {a.id for a in mids}
        if off:
            _carryTips(P, off)                                      # fork.44
        for a in off:
            _ontoPlane(plane, a.pos); moved.append(a)
        last.update((a.id, a.pos.clone()) for a in mids if a.id not in both)   # fork.44 (one in a pair too: as the pair left it, before the pull — its pair follows next time, as before)
        if moved:
            CM.markAnchorsDirty(P, moved)
        out.extend(moved)
    return out


def syncSnapshot(P):
    """(ours, 4.3: the Esc of a Blender drag puts back what frameSync moved while it ran) the position and attachment of
    every anchor attached or on a crown's curves and connectors, and every crown's last synced positions; None when
    there is nothing a frame step could move. Fork: the attached end's attSig too — an end that came off in the drag
    (attSig None) and was put back would otherwise not read its fraction again on the next edit of its curve; and the
    crowns' symmetry, whose plane goes with a crown moved as a whole (fork.44)"""
    crowns = P.crowns()
    if not crowns and not any(a.att is not None for a in P.anchors.values()):
        return None
    keep = {}
    for c in P.curves():
        mine = any(c.parent == k.parent or c.id in (k.part, k.low) for k in crowns)
        for a in c.anchors:
            if (mine or a.att is not None) and id(a) not in keep:
                keep[id(a)] = (a, a.pos.clone(), a.att.copy() if a.att is not None else None, a.attPos.clone() if a.attPos is not None else None, a.attSig)
    return list(keep.values()), [(k, dict(k.sym_last) if k.sym_last is not None else None, set(k.sym_said) if k.sym_said is not None else None, k.p.get('sym')) for k in crowns]


def syncRestore(P, snap):
    """puts back a syncSnapshot (the anchors' curves resampled by the next frame)"""
    if snap is None:
        return
    anchors, syms = snap
    for a, pos, att, attPos, sig in anchors:
        a.pos.copy(pos); a.att = att.copy() if att is not None else None; a.attPos = attPos.clone() if attPos is not None else None
        a.attSig = sig                                              # (an immutable tuple, attach._pass)
    for k, last, said, sym in syms:
        k.sym_last = dict(last) if last is not None else None
        k.sym_said = set(said) if said is not None else None            # (lot 1.1.2: the notice said in the drag put back, said again on the next)
        if k.p.get('sym') is not sym:
            k.p = {**k.p, 'sym': sym}                               # fork.44
    if anchors:
        CM.markAnchorsDirty(P, [a for a, *_r in anchors])


def recordSym(P):
    """the crowns' last synced positions as they are now (ours, 4.3: a model read again from the text — an undo, a
    load — is the state after a frame of the original: the next sync compares with it)"""
    for k in P.crowns():
        sy = k.p.get('sym')
        if not sy or not sy.get('on'):
            continue
        A = {a.id: a for c in P.curves() if c.parent == k.parent or c.id in (k.low, k.part) for a in c.anchors}
        _settle(P, k, A, {i: a.pos for i, a in A.items()})          # fork.44
        k.sym_last = {i: A[i].pos.clone() for i in [*(i for pr in sy.get('pairs') or [] for i in pr), *(sy.get('mid') or [])] if i in A}
        k.sym_last.update((a.id, a.pos.clone()) for a in _unpaired(P, k, sy))   # (lot 1.1.2: the anchors with no pair too)


def syncPaths(P):
    paths = {c.id: c for c in P.curves() if c.path}
    for c in paths.values():
        run = CM.pathAnchors(P, c.path)
        if run and (len(run) != len(c.anchors) or any(a is not b for a, b in zip(run, c.anchors))):
            break
    else:
        return []
    # A path of a path may lose anchors only after its source has synced.
    saved = [(t, t.p, t.dirty) for t in P.tubes() if t.src in paths]
    for c in {paths[t.src] for t, p, dirty in saved if TA.KEY in p}:
        TA.bake(P, c)
    changed = CM.syncPathCurves(P)
    for c in changed:
        TA.clean(P, c)
    ids = {c.id for c in changed}
    for t, p, dirty in saved:
        if t.src not in ids:
            t.p, t.dirty = p, dirty
    return changed


def frameSync(P, edges=None, on_moved=None):
    """The crown part of the original's frame (14804-14809): crownSymSync, syncPathCurves (1.0.2), the dirty curves
    rebuilt, updateAttachments, the dirty curves rebuilt — D4.8: run at the end of every operator that changes the
    model and on every move of a drag. The edge curves follow always (`edges`, a list, gets the ones changed: the
    caller touches them, where the original sets S.surfDirty). Without a crown or an attached anchor nothing else could
    move: nothing more is done (the dirty curves wait for the next rebuild). Returns (the anchors moved, the toasts)."""
    if not P.crowns() and not any(a.att is not None for a in P.anchors.values()):
        ch = syncPaths(P)                                           # fork.32 (edge curves stay on the curves they run along)
        if edges is not None:
            edges.extend(ch)
        return [], []
    said = []
    moved = crownSymSync(P, said)
    if moved and on_moved is not None:                              # fork.28: attachments need the turned handles
        on_moved(moved)
    ch = syncPaths(P)                                                # fork.32
    if edges is not None:
        edges.extend(ch)
    CM.rebuild_dirty(P)
    from .attach import updateAttachments as follow
    m2, toasts = follow(P, on_moved=on_moved)
    CM.rebuild_dirty(P)
    return moved + m2, said[:1] + list(toasts)                       # (the last is the one said: an anchor come off its connector wins)


# ---------------- the panel (crownProps 11415) ----------------

def setCrownParam(k, key, value):
    """the crown's panel: Rings (k.p.rings = +r.value, 7810), Whorl (k.p = {...k.p, whorl}, 7818)"""
    if key == 'rings':
        k.p['rings'] = value
    else:
        k.p = {**k.p, key: value}
    k.dirty = True


def infoText(k):
    # crownProps (11415): what crownData said about the crown
    i = k.info
    if i:
        return f'Vertical loops: {i["loops"]} · rings: {i["rings"]} · parting vertices: {i["part"]}'
    return 'The crown needs its parting line, lower connector and at least one crown curve.'
