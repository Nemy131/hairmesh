# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Riel
# Fork (Nemy131/hairmesh) 1.2.0+fork.16: pure rules of the modal Patch tool (core only, no bpy).
"""The modal Patch tool (fork.16): interactive creation and editing of a Patch (core/patches.py). Pure Python, no bpy:
the key dispatch, the snapshot/restore for Esc / cancel in edit mode, the clamped property steps (always through
patches.setPatchProp), the header text and the status-bar keys; the modal operator, viewport picking and 2D corner
markers live in blender/patch_tool.py."""
from . import patches

BULGE_STEP = 0.05
BULGE_MIN, BULGE_MAX = -1.0, 1.0

KEYS = (
    (('Wheel',), 'Columns'),
    (('Shift', 'Wheel'), 'Rows'),
    (('Ctrl', 'Wheel'), 'Bulge'),
    (('F',), 'Flip'),
    (('LMB',), 'Anchor: Corner'),
    (('Enter', 'Space', 'RMB'), 'Confirm'),                      # (fork.16 review C6: Space too)
    (('Esc',), 'Cancel'),
)


# fork.16 review C1: the events that go on to the view while the tool runs (blender/ops_draw.NAV_EVENTS without the wheel,
# which is the tool's, plus the pointer's moves, the timers and the modifier keys); everything else over the viewport is
# the tool's and is swallowed ('other'), so no other HairMesh or Blender key (X, G, Ctrl+Z, D...) runs meanwhile
NAV = frozenset({'MIDDLEMOUSE', 'TRACKPADPAN', 'TRACKPADZOOM', 'MOUSEROTATE', 'MOUSESMARTZOOM', 'MOUSEPAN', 'MOUSEZOOM',
                 'NUMPAD_0', 'NUMPAD_1', 'NUMPAD_2', 'NUMPAD_3', 'NUMPAD_4', 'NUMPAD_5', 'NUMPAD_6', 'NUMPAD_7', 'NUMPAD_8', 'NUMPAD_9',
                 'NUMPAD_PERIOD', 'NUMPAD_MINUS', 'NUMPAD_PLUS', 'NUMPAD_SLASH', 'NUMPAD_ASTERIX', 'HOME', 'NDOF_MOTION',
                 'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE', 'WINDOW_DEACTIVATE', 'NONE',
                 'LEFT_SHIFT', 'RIGHT_SHIFT', 'LEFT_CTRL', 'RIGHT_CTRL', 'LEFT_ALT', 'RIGHT_ALT', 'OSKEY'})


def action(event_type, value, shift=False, ctrl=False, alt=False):
    """fork.16: map a Blender event (type, value, modifiers) to a Patch tool action: 'cols+', 'cols-', 'rows+',
    'rows-', 'bulge+', 'bulge-', 'flip', 'corner', 'confirm', 'cancel', 'pass' (viewport navigation: NAV, timers,
    NDOF, Alt + a mouse button), 'other' (any other key or click: swallowed over the viewport, fork.16 review C1) or
    None (release of a handled key, consumed silently)."""
    if event_type in ('WHEELUPMOUSE', 'WHEELDOWNMOUSE'):
        if alt:
            return 'other'                                          # (review C1: Alt + wheel is no navigation of the view)
        if value != 'PRESS':
            return None
        up = event_type == 'WHEELUPMOUSE'
        if ctrl:
            return 'bulge+' if up else 'bulge-'
        if shift:
            return 'rows+' if up else 'rows-'
        return 'cols+' if up else 'cols-'
    if event_type == 'F':
        if shift or ctrl or alt:
            return 'other'                                          # (review C1: Shift+F and the like are swallowed)
        return 'flip' if value == 'PRESS' else None
    if event_type == 'LEFTMOUSE':
        if alt:
            return 'pass'                                           # (Blender's emulate-3-button-mouse navigation)
        return 'corner' if value in ('PRESS', 'DOUBLE_CLICK') else None   # (review C4: a quick second click is a click too)
    if event_type == 'RIGHTMOUSE' and alt:
        return 'pass'
    if event_type in ('RET', 'NUMPAD_ENTER', 'SPACE', 'RIGHTMOUSE'):
        return 'confirm' if value == 'PRESS' else None
    if event_type == 'ESC':
        return 'cancel' if value == 'PRESS' else None
    if event_type in NAV or event_type.startswith('TIMER') or event_type.startswith('NDOF_'):
        return 'pass'                                               # (MMB, trackpad, NDOF, numpad, the pointer's moves, timers)
    return 'other'                                                  # (review C1: any other key or click: swallowed over the viewport)


def snapshot(pt):
    """fork.17: deep copy of a patch's editable fields for Esc / cancel in edit mode"""
    return {'sides': [dict(sd) for sd in pt.sides], 'rows': pt.rows, 'cols': pt.cols, 'bulge': pt.bulge, 'flip': pt.flip, 'match': pt.match}


def restore(P, pt, snap):
    """fork.16: put a snapshot back on `pt`, mark it dirty, bump P.rev and refresh patches._RUNS"""
    pt.sides = [dict(sd) for sd in snap['sides']]
    pt.rows = snap['rows']
    pt.cols = snap['cols']
    pt.bulge = snap['bulge']
    pt.flip = snap['flip']
    pt.match = snap.get('match', True)
    pt.dirty = True
    P.rev += 1
    patches._recordRuns(P, pt)


def apply(P, pt, act, fixed=()):
    """fork.16: apply a wheel / flip action to `pt` through patches.setPatchProp only. Clamps cols (4 sides: >= 1;
    3 sides: even, 2 <= cols <= 2 * rows - 2, stepping by 2), rows (>= 1; 3 sides: >= cols // 2 + 1) and bulge
    (-1..1 in 0.05 steps, rounded to 4 decimals). At a limit nothing changes and None is returned."""
    tri = len(pt.sides) == 3
    if act in ('cols+', 'cols-'):
        if 'cols' in fixed:                                         # fork.17: keep the stored count for when the side is free again
            return patches.MATCH_FIXED.format(what='Columns')
        step = 2 if tri else 1
        delta = step if act == 'cols+' else -step
        if tri:
            hi = max(2, 2 * pt.rows - 2)
            new = max(2, min(hi, pt.cols + delta))
            if new % 2:
                new = max(2, new - 1)
        else:
            new = max(1, pt.cols + delta)
        if new == pt.cols:
            return None
        return patches.setPatchProp(P, pt, 'cols', new)
    if act in ('rows+', 'rows-'):
        if 'rows' in fixed:
            return patches.MATCH_FIXED.format(what='Rows')
        delta = 1 if act == 'rows+' else -1
        lo = (pt.cols // 2 + 1) if tri else 1
        new = max(lo, pt.rows + delta)
        if new == pt.rows:
            return None
        return patches.setPatchProp(P, pt, 'rows', new)
    if act in ('bulge+', 'bulge-'):
        delta = BULGE_STEP if act == 'bulge+' else -BULGE_STEP
        new = round(max(BULGE_MIN, min(BULGE_MAX, pt.bulge + delta)), 4) + 0.0
        if new == pt.bulge:
            return None
        return patches.setPatchProp(P, pt, 'bulge', new)
    if act == 'flip':
        return patches.setPatchProp(P, pt, 'flip', not pt.flip)
    return None


def headerText(pt=None, corners=None, info=None):
    """fork.16: the 3D View header line while the Patch tool runs — with a live patch, or while a 2-curve loop is still
    being given corners"""
    if pt is not None:
        n = len(pt.sides)
        bulge = pt.bulge + 0.0
        rows, cols, fixed = (pt.rows, pt.cols, ()) if info is None else info[:3]
        r = f'{rows} (matched)' if 'rows' in fixed else str(rows)
        c = f'{cols} (matched)' if 'cols' in fixed else str(cols)
        return (f'Patch {n} sides · {r} × {c} · Bulge {bulge:.2f} — '
                'Wheel: columns · Shift+Wheel: rows · Ctrl+Wheel: bulge · F: flip · Click anchor: corner · Enter: confirm · Esc: cancel')
    k = corners if isinstance(corners, int) else len(corners or ())
    return f'Patch {k} corners — Click anchors on the loop to add corners (3 or 4) · Enter: confirm · Esc: cancel'


__all__ = ['NAV', 'BULGE_STEP', 'BULGE_MIN', 'BULGE_MAX', 'KEYS', 'action', 'snapshot', 'restore', 'apply', 'headerText']
