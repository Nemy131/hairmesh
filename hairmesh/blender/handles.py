# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Nemy131 (HairMesh fork)
# Fork (Nemy131/hairmesh): this module is an addition of the fork, not part of HairMesh 1.2.0.
"""Fork: the Bezier handles of the selected anchors in the viewport (core/handleedit.py): which are shown, drawn (a
line from the anchor to a dot), and which one a click picks. The Select tool (and the Crown tool, whose anchor clicks
are the Select's) shows them; ops_select drags them. The Brush previews nearby handles and highlights the anchors
being brushed, including their Mirror partners."""
from math import hypot

from ..core import anchorbrush as AB, edit, handlebrush as HB, handleedit as HE
from . import select
from .coords import f32, to_blender

MAX_ANCHORS = 100                                                   # the handles of at most this many selected anchors (a box over a whole lock shows none)
MAX_BRUSH_TIPS = 200                                                # (fork.25: display limit only, never a limit on the stroke)
PICK_PX = 9                                                         # a handle dot is picked this near (the anchors' 10 px: an anchor exactly as near wins)
OFF_ANCHOR_PX = 4                                                   # a handle closer than this to its anchor on screen is the anchor's click
DOT_PX = 9.0
LINE_PX = 2.0
AUTO = (0.92, 0.92, 0.92)                                           # an automatic handle (dragging it freezes the anchor)
MANUAL = (1.0, 0.62, 0.12)                                          # a handle edited by hand (Recalculate Handles: automatic again)
DRAGGED = (1.0, 1.0, 0.25)                                          # the handle being dragged
SHADOW = (0.0, 0.0, 0.0, 0.55)

dragging = None                                                     # (anchor id, neighbour id) of the handle being dragged, or None
_cache = {}


def active(context):
    hm = context.scene.hairmesh
    return hm.subtool in ('SELECT', 'CROWN') and context.mode == 'OBJECT'


def shown(P, sel):
    """the handles shown: those of the selected anchors (at most MAX_ANCHORS of them), on curves that are visible"""
    if not sel.anchors or len(sel.anchors) > MAX_ANCHORS or P.settings.view.get('showAnchors') is False:
        return []
    key = (id(P), P.gen, P.rev, tuple(sel.anchors))
    got = _cache.get('k')
    if got is not None and got[0] == key and all(P.anchors.get(h.a.id) is h.a and h.curve.id in P.items and P.items[h.curve.id] is h.curve for h in got[1]):
        return got[1]                                               # (the very objects of this project: an undo reads the project anew)
    from ..core.curves import rebuild_dirty
    rebuild_dirty(P)
    out = []
    for a in select.anchors_of(P, sel):
        out.extend(h for h in HE.handles_of(P, a) if edit.isVisible(P, h.curve))
    _cache['k'] = (key, out)
    return out


def pick(view, sel, x, y, anchor=None):
    """the handle under the cursor (region pixels), or None: within PICK_PX, nearer than the anchor a click would pick,
    and not lying on its own anchor on screen"""
    best = None
    for h in shown(view.P, sel):
        s = view.project(h.pos); q = view.project(h.a.pos)
        if s is None or q is None:
            continue
        if ((s[0] - q[0]) ** 2 + (s[1] - q[1]) ** 2) ** 0.5 < view.px(OFF_ANCHOR_PX):
            continue
        d = ((s[0] - x) ** 2 + (s[1] - y) ** 2) ** 0.5
        if d <= view.px(PICK_PX) and (best is None or d < best[0]):
            best = (d, h)
    if best is None:
        return None
    if anchor is not None:
        q = view.project(anchor.pos)
        if q is not None and ((q[0] - x) ** 2 + (q[1] - y) ** 2) ** 0.5 <= best[0]:
            return None
    return best[1]


def draw(ctx, root, P, sel, region, lw, dots_fn):
    """the handles of the selected anchors: a line from each anchor to each handle and a dot there, over everything
    (no depth test: they are the selection's). dots_fn: draw._draw_dots"""
    if sel is None or not active(ctx):
        return
    items = [(h, 'hot' if dragging == (h.a.id, h.nb.id) else 'near') for h in shown(P, sel)]
    _draw_handles(root, items, region, lw, dots_fn)


def _brush_tips(P, st):
    """(fork.25) Drivers and Mirror followers first, then their other tips, even outside Affect or the circle."""
    segments = {}
    if st is not None:
        for h, *_ in st.drivers:
            segments[h.a, h.nb] = None
            other = st.followers.get(h)
            if other is not None:
                segments[other.a, other.nb] = None
            if len(segments) >= MAX_BRUSH_TIPS:
                break
    active = dict.fromkeys(a for a, nb in segments)
    current = {(a, h.nb): h for a in active for h in HE.handles_of(P, a)}
    tips = [current[k] for k in segments if k in current]
    tips.extend(h for k, h in current.items() if k not in segments)
    return tips[:MAX_BRUSH_TIPS], active


def brush_items(ctx, root, P, sel):
    """(fork.25) Preview whole anchors by nearest tip in the brush's own viewport."""
    from . import brush, pick as picking, pointer
    from ..core import curves as CM
    op = brush.running('ANCHOR')
    if (ctx.mode != 'OBJECT' or P.settings.view.get('showAnchors') is False
            or op is None or op.root_name != root.name or op.area != ctx.area or op.region_ptr != ctx.region.as_pointer()
            or not pointer.shows('brush')):
        return []
    bp = brush.props(ctx)
    if not op.handles_active(bp):
        return []
    m = op.adjust.get('centre', op.mouse) if op.adjust else op.mouse
    if m is None:
        return []
    CM.rebuild_dirty(P)
    sel = sel.prune(P)
    anchors, _visible, shown_ids = brush.anchor_targets(op, P, sel, bp, 'HANDLES')
    project = picking.region_projector(ctx.region, ctx.region_data, root.matrix_world)
    R = op.radius_px(ctx)
    cache = op.stroke['cache'] if op.stroke is not None else {}
    st = cache.get('hst') if cache.get('project') is P else None
    tips, active = _brush_tips(P, st)
    if len(tips) == MAX_BRUSH_TIPS:
        return [(h, 'hot') for h in tips]
    reach = 1.5 * R + 300 * op.ui                                  # (fork.25: generous screen length for the preview only)

    def nearby(a):
        if a in active:
            return False
        s = project(a.pos)
        return s is not None and hypot(s[0] - m[0], s[1] - m[1]) <= reach

    handles = brush.handle_targets(op, P, sel, bp, anchors, shown_ids, nearby, st.batch if st else None)
    groups = {}; nearest = {}
    for h in handles:
        groups.setdefault(h.a, []).append(h)
        s = project(h.pos)
        if s is None or s[2] >= 1:
            continue
        d = hypot(s[0] - m[0], s[1] - m[1])
        if d <= 1.5 * R:
            nearest[h.a] = min(d, nearest.get(h.a, d))
    for a in sorted(nearest, key=nearest.get):
        if len(tips) + len(groups[a]) > MAX_BRUSH_TIPS:
            break
        tips.extend(groups[a])
    if st is not None:
        return [(h, 'hot' if h.a in active else 'near') for h in tips]
    if not tips:
        return []
    mode = AB.SURFACE if bp.brush_anchor_mode == 'SURFACE' else AB.SCREEN
    if mode == AB.SURFACE:
        picking.wall_soup(root, P)
    view = brush._brush_view(ctx, root, P, project, sel)
    view.shown = shown_ids
    cap = HB.captureHandles(P, view, m, R, f32(bp.brush_hardness), mode, tips, anchors, shown_ids, P.S.scale, AB.NEAR_PX * op.ui)
    hot = {h for h, _ in cap}
    return [(h, 'hot' if h in hot else 'near') for h in tips]


def draw_brush(ctx, root, P, items, region, lw, dots_fn):
    """The Brush's hot (captured) and near (manual or automatic) handle tips."""
    _draw_handles(root, items, region, lw, dots_fn)


def _draw_handles(root, items, region, lw, dots_fn):
    if not items:
        return
    import gpu
    from gpu_extras.batch import batch_for_shader
    from mathutils import Vector
    M = root.matrix_world

    def w(p):
        return tuple(M @ Vector(to_blender(p)))
    lines = {}; dots = []
    for h, state in items:
        col = DRAGGED if state == 'hot' else MANUAL if h.man else AUTO
        lines.setdefault(col, []).extend((w(h.a.pos), w(h.pos)))
        dots.append((w(h.pos), (col, DOT_PX, 0.0)))
    sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    sh.bind()
    sh.uniform_float('viewportSize', (region.width, region.height))
    sh.uniform_bool('lineSmooth', True)
    for width, colour in ((LINE_PX + 2.0, None), (LINE_PX, 'own')):
        sh.uniform_float('lineWidth', width * lw)
        for col, pts in lines.items():
            sh.uniform_float('color', SHADOW if colour is None else (*col, 1.0))
            batch_for_shader(sh, 'LINES', {'pos': pts}).draw(sh)
    try:
        dots_fn(region, lw, dots)
    except Exception:                                               # (a backend without the anchors' sprite shader: the lines only)
        pass
