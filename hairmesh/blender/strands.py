# SPDX-License-Identifier: GPL-3.0-or-later
"""fork.36: the selectable centre lines of Profile modifiers. Only the originals have handles."""
from math import hypot
from types import SimpleNamespace

from ..core import curves as CM, edit

MAX_SHOWN = 20
LINE = (0.05, 0.85, 0.78)
DOT = (0.45, 1.0, 0.95)
_shown = {}
_batches = {}
_shader = None


def active(context):
    from . import tool
    return context.mode == 'OBJECT' and context.scene.hairmesh.subtool == 'SELECT' and tool.is_active(context)


def shown(P, sel):
    if not sel:
        return []
    key = (P, P.gen, P.rev, tuple(sel.items), tuple(sel.anchors))       # fork.36: key on P identity, not id(P)
    if key in _shown:
        return _shown[key]
    CM.rebuild_dirty(P)
    items = set(sel.items); aids = set(sel.anchors)
    items.update(it.tube for i in sel.items if (it := P.items.get(i)) is not None and it.type == 'xmod')
    out = []
    for t in P.items.values():
        if t.type != 'tube' or 'sub' not in t.p:
            continue
        c = P.items.get(t.src)
        if c is None or c.type != 'curve' or not edit.isVisible(P, t):
            continue
        if t.id not in items and c.id not in items and not any(a.id in aids for a in c.anchors):
            continue
        from ..core import tubesub as SUB, tube as TB
        if SUB.has(t.p) and (S := TB.strand(P, t, c)) is not None:
            out.append((t, c, S))
            if len(out) == MAX_SHOWN:
                break
    _shown.clear()                                                  # never retain the history of a drag
    _shown[key] = out
    return out


def wanted(ctx, P, sel):
    try:
        return active(ctx) and bool(shown(P, sel))
    except Exception:
        return False


def strand_wins(d_strand, d_other, view):
    return d_other is None or d_strand <= d_other + view.px(3)


def screen_d(view, p, x, y):
    q = view.project(p)
    if q is not None and q[2] <= 1:
        return hypot(q[0] - x, q[1] - y)
    return None


def _view_flag(P, key):
    # fork.36: match draw() visibility checks for showCurves / showAnchors
    settings = getattr(P, 'settings', None)
    view = getattr(settings, 'view', None) if settings is not None else None
    return view.get(key) is not False if isinstance(view, dict) else True


def pick(view, sel, x, y):
    if not _view_flag(view.P, 'showAnchors'):                       # fork.36: do not pick hidden strand anchors
        return None
    best = None
    for t, c, S in shown(view.P, sel):
        for sid, p in S.at.items():
            d = screen_d(view, p, x, y)
            if d is not None and d <= view.px(10) and (best is None or d < best[0]):
                best = d, t, sid
    return best


def pick_line(view, sel, x, y):
    if not _view_flag(view.P, 'showCurves'):                        # fork.36: do not pick hidden strand curves
        return None
    best = None
    for t, c, S in shown(view.P, sel):
        pts = [view.project(p) for p in S.line]
        for i, (a, b) in enumerate(zip(pts, pts[1:])):
            if a is None or b is None or a[2] > 1 or b[2] > 1:
                continue
            dx, dy = b[0] - a[0], b[1] - a[1]
            length2 = dx * dx + dy * dy
            u = min(1, max(0, ((x - a[0]) * dx + (y - a[1]) * dy) / length2)) if length2 else 0
            d = hypot(x - a[0] - u * dx, y - a[1] - u * dy)
            if d <= view.px(7) and (best is None or d < best[0]):
                share = S.share[i] + u * (S.share[i + 1] - S.share[i])
                best = d, t, share, S.line[i].clone().lerp(S.line[i + 1], u)
    return best


def frame_box(P, sel):
    if sel.strand:
        for t, c, S in shown(P, sel):
            if t.id == sel.strand[0]:
                anchors = [SimpleNamespace(pos=S.at[i]) for i in sel.strand_ids if i in S.at]
                return edit.frameBox(P, [], anchors) if anchors else None
    return None


def say(op, text, level='INFO'):
    # One module function for the refusals: bpy resolves Operator.report before a patched class attribute,
    # so the live tests observe this instead.
    op.report({level}, text)


def brush_blocked(op, context):
    from . import select
    if not select.load(context.scene.hairmesh).strand:
        return False
    if not getattr(op, '_strand_said', False):
        say(op, "The Brush moves the main curve's anchors: deselect the strand curve's first")
        op._strand_said = True
    return True


def _square_shader():
    global _shader
    if _shader is not None:
        return _shader
    import gpu
    from gpu.types import GPUShaderCreateInfo, GPUStageInterfaceInfo
    iface = GPUStageInterfaceInfo('hairmesh_strand_iface')
    iface.smooth('VEC4', 'vC')
    iface.flat('FLOAT', 'vK')
    info = GPUShaderCreateInfo()
    info.typedef_source('struct HairMeshStrandMats { mat4 mv; mat4 proj; };')
    info.uniform_buf(0, 'HairMeshStrandMats', 'mats')
    info.push_constant('FLOAT', 'opacity')
    info.push_constant('FLOAT', 'pr')
    info.vertex_in(0, 'VEC3', 'pos')
    info.vertex_in(1, 'VEC4', 'col')
    info.vertex_in(2, 'FLOAT', 'size')
    info.vertex_in(3, 'FLOAT', 'kind')
    info.vertex_out(iface)
    info.fragment_out(0, 'VEC4', 'fragColor')
    info.vertex_source('''
void main() {
  vC = col; vK = kind;
  gl_Position = mats.proj * (mats.mv * vec4(pos, 1.0));
  gl_PointSize = size * pr;
}''')
    info.fragment_source('''
void main() {
  vec2 d = gl_PointCoord - 0.5;
  float r = max(abs(d.x), abs(d.y));
  vec3 c = vC.rgb;
  if (vK > 0.5 && r > 0.37) c = vec3(1.0);
  else if (r > (vK > 0.5 ? 0.25 : 0.35)) c = vec3(0.0);
  fragColor = vec4(c, vC.a * opacity);
}''')
    _shader = gpu.shader.create_from_info(info)
    return _shader


def _batch_key(root, P, sel, curves, anchors):
    # fork.36: include P identity so a reloaded project with the same gen/rev misses the batch cache
    strand = (sel.strand[0], tuple(sel.strand_ids)) if sel.strand else None
    return (root.name, P, P.gen, P.rev, tuple(map(tuple, root.matrix_world)), tuple(sel.items), tuple(sel.anchors), strand, curves, anchors)


def _build(root, P, sel, visible, curves, anchors):
    import gpu
    from gpu_extras.batch import batch_for_shader
    from mathutils import Vector
    from ..core import tubesub as SUB
    from . import draw as overlay
    from .coords import to_blender
    matrix = root.matrix_world
    strand = (sel.strand[0], tuple(sel.strand_ids)) if sel.strand else None
    key = _batch_key(root, P, sel, curves, anchors)
    if key in _batches:
        return _batches[key]

    def world(p):
        return matrix @ Vector(to_blender(p))

    lines = []; dots = []; plain = []; squares = None
    sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    for t, c, S in visible:
        alpha = 1.0 if SUB.on(t.p) else 0.4
        if curves and len(S.line) > 1:
            pts = [world(p) for p in S.line]
            batch = batch_for_shader(sh, 'LINE_STRIP', {'pos': pts})
            lines.append((batch, 5, (0, 0, 0), 0.55 * alpha))
            lines.append((batch, 3, LINE, alpha))
            m = overlay.mirror_of(P, c)
            if m is not None:
                mirror = overlay.mirror_world(pts, matrix, *m)
                lines.append((batch_for_shader(sh, 'LINE_STRIP', {'pos': mirror}), 2, LINE, 0.35 * alpha))
        if anchors:
            ids = sel.strand_ids if strand and strand[0] == t.id else []
            for sid, p in S.at.items():
                kind = 2 if ids and sid == ids[-1] else int(sid in ids)
                col = (1, 0, 0) if kind else DOT
                dots.append((world(p), (*col, alpha), 11.0 if kind == 2 else 8.0, float(kind)))
    if dots:
        dots.sort(key=lambda d: d[3])                              # active square last at coincident points
        try:
            data = dict(zip(('pos', 'col', 'size', 'kind'), zip(*dots)))
            squares = batch_for_shader(_square_shader(), 'POINTS', data)
        except Exception:
            sh = gpu.shader.from_builtin('POINT_UNIFORM_COLOR')
            groups = {}
            for p, col, size, kind in dots:
                groups.setdefault((col, size), []).append(p)
            plain = [(col, size, batch_for_shader(sh, 'POINTS', {'pos': pts})) for (col, size), pts in groups.items()]
    _batches.clear()
    _batches[key] = lines, squares, plain
    return _batches[key]


def draw(ctx, root, P, sel, region, lw):
    try:
        if sel is None or not active(ctx) or not (visible := shown(P, sel)):
            return
        import gpu
        from . import draw as overlay
        v = P.settings.view
        lines, squares, plain = _build(root, P, sel, visible, v.get('showCurves') is not False, v.get('showAnchors') is not False)
        ca, aa = overlay.display_alphas(P, 1.0)
        gpu.state.depth_test_set('NONE')
        if lines:
            sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
            sh.bind()
            sh.uniform_float('viewportSize', (region.width, region.height))
            sh.uniform_bool('lineSmooth', True)
            for batch, width, col, alpha in lines:
                sh.uniform_float('lineWidth', width * lw)
                sh.uniform_float('color', (*col, alpha * ca))
                batch.draw(sh)
        if squares is not None:
            sh = _square_shader()
            sh.bind()
            _ubo = overlay._anchor_mats(sh)
            sh.uniform_float('pr', lw)
            sh.uniform_float('opacity', aa)
            gpu.state.program_point_size_set(True)
            try:
                squares.draw(sh)
            finally:
                gpu.state.program_point_size_set(False)
        elif plain:
            sh = gpu.shader.from_builtin('POINT_UNIFORM_COLOR')
            sh.bind()
            for col, size, batch in plain:
                gpu.state.point_size_set(size * lw)
                sh.uniform_float('color', (*col[:3], col[3] * aa))
                batch.draw(sh)
    except Exception:
        from . import errorlog
        errorlog.record('draw: strand curve')
