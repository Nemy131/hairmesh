# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Riel
# Ported from Stylized HairMesh Creator 1.0.3 by catarackta (https://catarackta.netlify.app/), used with the author's permission.
"""Step 4.6b (D4.6): the profile editor's rules — a port of profileEditor (hair-modeler.clean.html:10167) without the
canvas: the frame's scale and the screen <-> profile mapping, the point under the pointer, the snap of Shift, the
glued points that move together (Ctrl: one alone), the glue to a neighbour within 8 px, a point added on the nearest
edge (RMB) and one deleted (double click). Screen coordinates are the frame's own: x to the right, y DOWN, in pixels
of the original's 238 x 188 frame (blender/profile_editor.py scales the UI to it, so the 8 and 9 px are the original's).

For a modifier's three profiles (tubeProps 7160-7188) a point added in one goes into the profiles after it at the
same place on that edge and into the ones before it glued to its neighbour (insertAt), and a point deleted goes from
all three."""
import math
from math import hypot
from typing import NamedTuple

from .brush import brushWeight
from .js import clamp, js_round
from .tube import gluedRun

FRAME_W, FRAME_H = 238, 188                                         # (6825)
PICK_PX = 9                                                         # nearest(): within 9 px (6858)
GLUE_PX = 8                                                         # the neighbours of a moved run within 8 px take it over (6886)
TOO_FEW = 'A profile needs at least 3 points'                       # (6903)


# ---- fork.31: the editor window (region pixels, y up) ----

GAP_PX, MARGIN_PX, ROW_PX = 14, 48, 20
AUTO_WINDOW = (1.0, -1.0, -1.0)                                   # size, u, v (automatic on each axis separately)


def free_rect(window, regions):
    """Window coordinates in, WINDOW-relative bounds out. Only the overlapping part of each strip counts."""
    x, y, right, top = window
    l, b, r, t = window
    for (x0, y0, x1, y1), side in regions:
        if x1 - x0 <= 1 or y1 - y0 <= 1:
            continue
        x0, y0, x1, y1 = max(x, x0), max(y, y0), min(right, x1), min(top, y1)
        if x0 >= x1 or y0 >= y1:
            continue
        if side not in {'LEFT', 'RIGHT', 'TOP', 'BOTTOM'}:
            if x1 - x0 < y1 - y0:
                side = 'LEFT' if x0 - x <= right - x1 else 'RIGHT'
            else:
                side = 'BOTTOM' if y0 - y <= top - y1 else 'TOP'
        if side == 'LEFT':
            l = max(l, x1)
        elif side == 'RIGHT':
            r = min(r, x0)
        elif side == 'BOTTOM':
            b = max(b, y1)
        else:
            t = min(t, y0)
    return l - x, b - y, r - x, t - y


def window_settings(size, u, v):
    def valid(a):
        return isinstance(a, (float, int)) and math.isfinite(a)
    return (size if valid(size) and size > 0 else 1.0,
            u if valid(u) and 0 <= u <= 1 else -1.0,
            v if valid(v) and 0 <= v <= 1 else -1.0)


class WindowLayout(NamedTuple):
    free: tuple
    auto: float
    s_min: float
    s_max: float
    s: float
    uv: tuple
    rect: tuple                                                     # (left, bottom, right, top), as are move and close
    move: tuple
    close: tuple
    boxes: tuple                                                    # each frame (left, top, width, height)


def window_layout(free, n, ui, settings=AUTO_WINDOW, xy=None):
    """Only the frames zoom. During a drag xy requests a new bottom left, retaining u/v on a full axis."""
    if n <= 0 or not math.isfinite(ui) or ui <= 0 or not all(map(math.isfinite, free)):
        return None
    x0, y0, x1, y1 = free
    width, height = x1 - x0, y1 - y0
    gap, row = GAP_PX * ui, ROW_PX * ui
    gaps = (n - 1) * gap
    auto = min((0.9 * width - gaps) / (n * FRAME_W), 0.45 * height / FRAME_H)
    hi = min((width - gaps) / (n * FRAME_W), (height - row) / FRAME_H)
    lo = min(0.6 * ui, hi)
    size, u, v = window_settings(*settings)
    s = clamp(auto * size, lo, hi)
    if auto <= 0 or not math.isfinite(s) or s < 0.2 * ui:
        return None
    w, h = FRAME_W * s, FRAME_H * s
    dx, dy = max(0, width - n * w - gaps), max(0, height - h - row)
    if xy is not None:                                              # (under half a pixel is a full axis: the size is stored in single precision)
        if dx > 0.5:
            u = clamp((xy[0] - x0) / dx, 0, 1)
        if dy > 0.5:
            v = clamp((xy[1] - y0) / dy, 0, 1)
    x = x0 + (dx / 2 if u < 0 else dx * u)
    y = y0 + (min(MARGIN_PX * ui, dy) if v < 0 else dy * v)
    right, top = min(x1, x + n * w + gaps), min(y1, y + h + row)
    boxes = tuple((x + k * (w + gap), y + h, w, h) for k in range(n))
    close = (right - row, y + h, right, top)
    move = (max(x, right - row - 54 * ui), y + h, right - row - 2 * ui, top)
    return WindowLayout(free, auto, lo, hi, s, (u, v), (x, y, right, top), move, close, boxes)


def wheel_size(layout, up):
    s = clamp(layout.s * 1.1 ** (1 if up else -1), layout.s_min, layout.s_max)
    return None if math.isclose(s, layout.s, rel_tol=1e-6) else s / layout.auto


def contains(rect, x, y):
    return rect[0] <= x <= rect[2] and rect[1] <= y <= rect[3]


def region_to_frame(box, mx, my):
    x, top, w, _h = box
    s = w / FRAME_W
    return (mx - x) / s, (top - my) / s


def frame_to_region(box, fx, fy):
    x, top, w, _h = box
    s = w / FRAME_W
    return x + fx * s, top - fy * s


def nearest_frame(boxes, mx, my, radius=0):
    """Distance to the rectangle, including its corners. Keep the first frame on a tie."""
    best = None
    for k, (x, top, w, h) in enumerate(boxes):
        d = hypot(max(x - mx, 0, mx - x - w), max(top - h - my, 0, my - top))
        if d == 0:
            return k
        if d <= radius and (best is None or d < radius - 1e-9):
            best, radius = k, d
    return best


def scale(W=FRAME_W, H=FRAME_H):
    """sc (6829): the profile's unit in pixels"""
    return min(W / 2.5, H / 2.4)


def to_screen(q, W=FRAME_W, H=FRAME_H):
    """toS (10173): a profile point -> frame pixels (y down)"""
    sc = scale(W, H)
    return (W / 2 + q[0] * sc, H / 2 - q[1] * sc)


def to_profile(sx, sy, W=FRAME_W, H=FRAME_H):
    """toP (6830): frame pixels -> a profile point, clamped to [-1.2, 1.2] x [-1.1, 1.1]"""
    sc = scale(W, H)
    return [clamp((sx - W / 2) / sc, -1.2, 1.2), clamp((H / 2 - sy) / sc, -1.1, 1.1)]


def nearest(pts, sx, sy, W=FRAME_W, H=FRAME_H):
    """nearest (6858): the index of the point within PICK_PX of (sx, sy), the nearest, else -1"""
    bi = -1; bd = PICK_PX
    for i, q in enumerate(pts):
        x, y = to_screen(q, W, H)
        d = hypot(x - sx, y - sy)
        if d < bd:
            bd = d; bi = i
    return bi


def snap(q, shift):
    """snap (6859): Shift rounds both coordinates to 0.05"""
    return [js_round(v * 20) / 20 for v in q] if shift else q


def press(pts, i, ctrl, glue=True):
    """the LMB press on point i (6863-6866): the run that moves — the glued points together, Ctrl: this one alone"""
    return gluedRun(pts, i) if glue and not ctrl else [i]


def move(pts, group, sx, sy, shift, ctrl, glue=True, W=FRAME_W, H=FRAME_H, skip=()):
    """a drag step (6880-6891): the moved run's points go to the pointer (snapped with Shift); without Ctrl, the
    neighbour before its first point or after its last within GLUE_PX takes it over (the points glue). `skip` (ours,
    lot 1.0.3): points that move along with the run (move_many), never a neighbour to glue to"""
    n = len(pts)
    q = snap(to_profile(sx, sy, W, H), shift)
    if glue and not ctrl:
        x, y = to_screen(q, W, H)
        for k in ((group[0] - 1 + n) % n, (group[len(group) - 1] + 1) % n):
            if k in group or k in skip:
                continue
            kx, ky = to_screen(pts[k], W, H)
            if hypot(kx - x, ky - y) < GLUE_PX:
                q = list(pts[k]); break
    for i in group:
        pts[i] = list(q)
    return q


def insert_at(pts, sx, sy, shift, W=FRAME_W, H=FRAME_H):
    """the RMB (6868-6877): the nearest edge on screen (bi, the point after it at bi + 1) and the parameter s along it,
    and the new point (the pointer, snapped). Returns (bi, s, q); the caller inserts (a single profile: at bi + 1).
    (Shift + RMB never reaches the editor in the original: the window's handler opens the main pie first, 7968.)"""
    bi = 0; bd = math.inf; bt = 0.5
    n = len(pts)
    for i in range(n):
        ax, ay = to_screen(pts[i], W, H); bx, by = to_screen(pts[(i + 1) % n], W, H)
        vx = bx - ax; vy = by - ay; l2 = vx * vx + vy * vy
        t = clamp(((sx - ax) * vx + (sy - ay) * vy) / l2, 0, 1) if l2 > 0 else 0
        d = hypot(ax + vx * t - sx, ay + vy * t - sy)
        if d < bd:
            bd = d; bi = i; bt = t
    return bi, bt, snap(to_profile(sx, sy, W, H), shift)


def insert_three(P, k, bi, s, q):
    """insertAt (tubeProps 7160): the new point q in profile k at bi + 1; in the profiles after k at the same place on
    that edge (a + (b - a) s); in the ones before k glued to the nearer end of that edge"""
    for i, A in enumerate(P):
        a = A[bi]; b = A[(bi + 1) % len(A)]
        A.insert(bi + 1, list(q) if i == k else [a[0] + (b[0] - a[0]) * s, a[1] + (b[1] - a[1]) * s] if i > k else list(a if s < 0.5 else b))


def can_delete(pts):
    """a double click deletes a point only while the profile keeps at least 3 (6903)"""
    return len(pts) > 3


# ---- the selection (lot 1.0.2, ours: the original's click only drags, 6853-6897; docs/features-adicionadas.md) ----
# A point is (frame k, index i); a modifier's three profiles share their indices (insert_three, a delete from all three).

def select_press(sel, p, shift):
    """a press on point p -> (selection, what the release does): an unselected point is selected at once (alone, or
    added with Shift) so a drag moves the point shown selected; on a selected one the release decides (select_release)"""
    if p not in sel:
        return ([*sel, p] if shift else [p]), None
    return list(sel), ('toggle' if shift else 'only', p)


def select_release(sel, pending):
    """a release without a drag: Shift+click on a selected point takes it out (Blender's toggle); a click alone keeps
    only it"""
    if pending is None:
        return list(sel)
    how, p = pending
    return [q for q in sel if q != p] if how == 'toggle' else [p]


def delete_points(Ps, idx, sel):
    """X / Delete on the selected points (and the double click, one index): the indices go from every profile of Ps;
    None (nothing done) when a profile would keep fewer than 3 (6903); else the selection left, its indices moved down"""
    idx = sorted(set(idx))
    if not idx or any(len(A) - len(idx) < 3 for A in Ps):
        return None
    for A in Ps:
        for i in reversed(idx):
            A.pop(i)
    gone = set(idx)
    return [(k, i - sum(1 for d in idx if d < i)) for k, i in sel if i not in gone]


def insert_selection(sel, bi, k):
    """a point inserted at bi + 1 of frame k (RMB): the new point is the selection"""
    return [(k, bi + 1)]


# ---- the drag of the selection (lot 1.0.3, ours: the original drags one point, 6863-6891) ----

def drag_group(pts, sel, k, i, ctrl, glue=True):
    """the press on point i of frame k that may become a drag, after select_press: (group, others). `group` is the run
    press() moves to the pointer, as the original's drag of one point; `others`, the other selected points of frame k
    (with their glued runs; Ctrl: each alone, as press()), which move by the same offset. Selected points of the other
    frames stay. Empty when point i is not selected or is the only selected point of frame k: the drag of one point"""
    group = press(pts, i, ctrl, glue)
    if (k, i) not in sel:
        return group, []
    # Ctrl must split the run even when a box selected all of it.
    excluded = gluedRun(pts, i) if ctrl and glue else group
    others = []
    for kk, j in sel:
        if kk != k or j in excluded or j in others or not 0 <= j < len(pts):
            continue
        for m in press(pts, j, ctrl, glue):
            if m not in excluded and m not in others:
                others.append(m)
    return group, others


def drag_start(pts, i, others):
    """where the dragged point and the others were at the press (move_many measures the offset from them)"""
    return {j: list(pts[j]) for j in (i, *others)}


def move_many(pts, i, group, others, start, sx, sy, shift, ctrl, glue=True, W=FRAME_W, H=FRAME_H):
    """a drag step of the selection: `group` (point i's run) as move() does — to the pointer, snapped with Shift, glued
    to a neighbour that does not move —; each of `others` from where it was at the press by the offset point i made.
    The frame's bounds (to_profile's) hold for every point: the offset is cut so that none leaves it, and the whole
    selection stops at the edge, its shape kept (a point clamped alone would land on a neighbour clamped to the same
    edge, and the two would stay glued). Without others, move() itself (bit for bit)"""
    q = move(pts, group, sx, sy, shift, ctrl, glue, W, H, skip=others)
    if others:
        a = start[i]
        dx = q[0] - a[0]; dy = q[1] - a[1]
        cx = clamp(dx, min(0, max(-1.2 - start[j][0] for j in others)), max(0, min(1.2 - start[j][0] for j in others)))   # (min / max with 0: a point already outside, from a file, never turns the bounds round)
        cy = clamp(dy, min(0, max(-1.1 - start[j][1] for j in others)), max(0, min(1.1 - start[j][1] for j in others)))
        if cx != dx or cy != dy:                                    # (an offset in [dx, 0] keeps point i inside too)
            q = [clamp(a[0] + cx, -1.2, 1.2), clamp(a[1] + cy, -1.1, 1.1)]   # (the clamp: a rounding past the edge)
            for g in group:
                pts[g] = list(q)
        for j in others:
            b = start[j]
            pts[j] = [clamp(b[0] + cx, -1.2, 1.2), clamp(b[1] + cy, -1.1, 1.1)]   # (the clamp: a rounding past the edge)
    return q


# ---- fork.29: box, G / R / S and Brush ----

BX, BY = 1.2, 1.1


def runs(pts, glue):
    seen = set(); groups = []
    for i in range(len(pts)):
        if i not in seen:
            group = [j for j in gluedRun(pts, i) if j not in seen] if glue else [i]
            groups.append(group); seen.update(group)
    return groups


def box_points(pts, x0, y0, x1, y1):
    left, right = sorted((x0, x1)); top, bottom = sorted((y0, y1))
    return [i for i, (x, y) in enumerate(map(to_screen, pts)) if left <= x <= right and top <= y <= bottom]


def box_select(before, picked, how):
    if how == 'sub':
        gone = set(picked)
        return list(dict.fromkeys(p for p in before if p not in gone))
    return list(dict.fromkeys([*before, *picked] if how == 'add' else picked))


def transform_start(Ps, sel, glue):
    tf = {}; selected = set(sel)
    for k, pts in enumerate(Ps):
        groups = [g for g in runs(pts, glue) if any((k, i) in selected for i in g)
                  and all(math.isfinite(v) for i in g for v in pts[i])]
        if groups:
            start = {i: list(pts[i]) for g in groups for i in g}
            centre = tuple(sum(start[g[0]][a] for g in groups) / len(groups) for a in (0, 1))
            tf[k] = {'runs': groups, 'start': start, 'centre': centre}
    return tf


def turns(tf):
    return any(len(t['runs']) > 1 for t in tf.values())


def restore(Ps, tf):
    for k, t in tf.items():
        for i, q in t['start'].items():
            Ps[k][i] = list(q)


def changed_points(Ps, tf, eps=0):
    """Indices changed since the press. Compare against the start even if another editor changed the model."""
    for k, t in tf.items():
        for i, q in t['start'].items():
            if not all(x == y or abs(x - y) <= eps or (math.isnan(x) and math.isnan(y))
                       for x, y in zip(Ps[k][i], q)):
                yield k, i


def unchanged(Ps, tf, eps=1e-9):
    return next(changed_points(Ps, tf, eps), None) is None


def _points(tf):
    for k, t in tf.items():
        for g in t['runs']:
            yield k, g, t['start'][g[0]], t['centre']


def _put(pts, group, start, q):
    # Only correct round-off. An imported coordinate beyond the edge may stay there.
    p = [clamp(v, -b, b) if abs(s) <= b else v for s, v, b in zip(start, q, (BX, BY))]
    for i in group:
        pts[i] = list(p)


def _offset(points, dx, dy):
    # Intersect the allowed offsets, including zero even for points already outside.
    for (x, y), w in points:
        dx = clamp(dx, min(0, (-BX - x) / w), max(0, (BX - x) / w))
        dy = clamp(dy, min(0, (-BY - y) / w), max(0, (BY - y) / w))
    return dx, dy


def translate(Ps, tf, dx, dy):
    dx, dy = _offset(((q, 1) for _, _, q, _ in _points(tf)), dx, dy)
    if dx == dy == 0:
        restore(Ps, tf)
    else:
        for k, g, q, _ in _points(tf):
            _put(Ps[k], g, q, (q[0] + dx, q[1] + dy))
    return dx, dy


def pointer_scale(m, c, d0):
    # Match the start distance even within a pixel of the pivot.
    return max(math.dist(m, c), 1) / d0


def scale_by(Ps, tf, f, axis):
    axes = (0, 1) if axis is None else (0,) if axis == 'X' else (1,)
    lo, hi = -math.inf, math.inf
    for _, _, q, c in _points(tf):
        for a in axes:
            d = q[a] - c[a]; b = (BX, BY)[a]
            if d:
                l, h = sorted(((-b - c[a]) / d, (b - c[a]) / d))
                lo = max(lo, min(1, l)); hi = min(hi, max(1, h))
    f = clamp(f, lo, hi)
    if abs(f) < 0.01:
        f = -0.01 if f < 0 and lo <= -0.01 else 0.01
    if f == 1:
        restore(Ps, tf)
    else:
        for k, g, q, c in _points(tf):
            p = list(q)
            for a in axes:
                p[a] = c[a] + (q[a] - c[a]) * f
            _put(Ps[k], g, q, p)
    return f


def _angles(points, ang, step):
    yield ang
    sign = 1 if ang > 0 else -1
    if step > 0:
        for i in range(1, math.ceil(abs(ang) / step)):
            yield ang - sign * i * step
        yield 0.0
        return
    # Going back at most one revolution, a fitting arc starts at an edge or a full turn.
    base = math.floor(abs(ang) / math.tau) * math.tau
    end = abs(ang) - base
    candidates = {0.0}
    for (cx, cy), dx, dy, bounds in points:
        r = hypot(dx, dy)
        if not r:
            continue
        phase = math.atan2(dy, dx)
        for origin, centre, limits in zip((0, math.pi / 2), (cx, cy), bounds):
            for edge in limits:
                v = (edge - centre) / r
                if -1 <= v <= 1:
                    a = math.acos(v)
                    for theta in (origin + a, origin - a):
                        offset = (sign * (theta - phase)) % math.tau
                        if offset <= end:
                            candidates.add(offset)
    for offset in sorted(candidates, reverse=True):
        yield sign * (base + offset)


def rotate(Ps, tf, ang, step=0.0):
    groups = list(_points(tf))
    points = []
    for _, _, q, c in groups:
        bounds = [(min(-b, s), max(b, s)) for s, b in zip(q, (BX, BY))]
        points.append((c, q[0] - c[0], q[1] - c[1], bounds))
    for a in _angles(points, ang, step):
        if a == round(a / math.tau) * math.tau:
            restore(Ps, tf)
            return a
        cs, sn = math.cos(a), math.sin(a)
        result = []
        for (cx, cy), dx, dy, bounds in points:
            p = (cx + dx * cs - dy * sn, cy + dx * sn + dy * cs)
            if any(v < l - 1e-9 or v > h + 1e-9 for v, (l, h) in zip(p, bounds)):
                break
            result.append(p)
        else:
            for (k, g, q, _), p in zip(groups, result):
                _put(Ps[k], g, q, p)
            return a


def brush_weights(pts, sx, sy, R, hard):
    weights = {}
    for i, q in enumerate(pts):
        if not all(map(math.isfinite, q)):
            continue
        x, y = to_screen(q)
        w = brushWeight(hypot(x - sx, y - sy), R, hard)
        if w > 0:
            weights[i] = w
    return weights


def brush_move(pts, start, weights, dx, dy, glue):
    groups = [(g, start[g[0]], weights[g[0]]) for g in runs(start, glue) if weights.get(g[0], 0) > 0]
    dx, dy = _offset(((q, w) for _, q, w in groups), dx, dy)
    for g, q, w in groups:
        if dx == dy == 0:
            for i in g:
                pts[i] = list(start[i])
        else:
            _put(pts, g, q, (q[0] + w * dx, q[1] + w * dy))


def brush_smooth(pts, sx, sy, R, hard, amt, glue):
    groups = runs(pts, glue)
    if len(groups) < 3:
        return False
    weights = brush_weights(pts, sx, sy, R, hard)
    before = [pts[g[0]] for g in groups]                            # _put replaces points, so neighbours stay frozen
    moved = False
    for j, g in enumerate(groups):
        f = amt * weights.get(g[0], 0)
        if f:
            a, q, b = before[j - 1], before[j], before[(j + 1) % len(groups)]
            p = [v + f * ((l + h) / 2 - v) for l, v, h in zip(a, q, b)]
            if p != q and all(map(math.isfinite, p)):
                _put(pts, g, q, p)
                moved = True
    return moved


def type_key(typed, ch):
    if ch == 'BACK':
        return typed[:-1]
    if ch == '-':
        return typed[1:] if typed.startswith('-') else '-' + typed
    return typed if ch == '.' and '.' in typed else typed + ch


def typed_value(typed):
    try:
        v = float(typed)
        return v if math.isfinite(v) else None
    except ValueError:
        return None


def snap_to(v, step):
    return round(v / step) * step if step > 0 else v
