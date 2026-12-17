# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Riel
"""Step 4.6b (D4.6, approved): the profile editor — a modal operator drawing the original's profile frames
(profileEditor 10167) with gpu over the 3D View: the panel's profile (one frame: the Profile tab's Edit Profile) or a
modifier's three profiles side by side (Start, Middle, End: its sheet's Edit Profiles). LMB drags a point (Shift snaps
to 0.05; glued points move together, Ctrl pulls one apart; a point brought within 8 px of its neighbor glues), RMB
adds a point on the nearest edge (on a modifier: into the profiles after it too, glued into the ones before), a
double click deletes one (from all three; a profile keeps 3). A click selects a point as Blender's clicks do (it stays
selected after the release; Shift+click toggles it in the selection; a click on nothing inside a frame deselects), and
X / Delete delete the selected points (with none selected, the point under the pointer); a drag on a selected point moves
the frame's selected points by the same offset, stopping them together at the frame's edge; a drag on another one
selects it alone first (Shift: adds it, and the selection moves) (lot 1.0.3) - the selection is not in the
original, whose click only drags (profileEditor 6853-6897): docs/features-adicionadas.md. Ctrl+Z and Ctrl+Shift+Z step
through the edits made since the editor opened (the Knife's keys, not in the original either: _undo), the selection as it
was with each edit. fork.29 adds a box across frames, G / R / S about each selection and M for the profile brush.
Esc backs out one level at a time. Enter confirms a transform or closes the editor, as does a click outside.

The double click is paired here (_DoubleClick): Blender turns every DOUBLE_CLICK into a PRESS before a modal()
sees it ("This bypass just disables support for double-click in modal handlers", wm_event_modalkeymap_begin), so the
delete never worked by hand (the owner's 4.4 manual test, step 41). The editor runs over any tool (the Modifiers tab
opens it), so its clicks cannot go through the tool keymap as the wall cut's do: the first press must stay in the
modal, which then pairs the second one with Blender's own rule (wm_event_is_double_click: the same button, the first
press released without becoming a drag, the second within the drag threshold of it and under Preferences > Input >
Double Click Speed after it). A point moves only once the pointer leaves Blender's drag threshold (Preferences > Input
> Drag Threshold): a click with a hand's tremor changes and commits nothing, so its release is cheap and the next
press still pairs with it.

The rules are core/profedit.py (bit for bit with the original's but for the fork.29 tools, the frame in the original's
pixels: the UI scale is taken out). While points move, the modifier's surface is drawn here from rebuildTube (the
drawing follows the mouse); its live object, the project text and the undo step follow when the edit is confirmed — one
undo step per edit, as the original's commit on pointerup."""
import copy
import math
import time

import bpy
from bpy.props import EnumProperty

from ..core import brush as BR, profedit as PE, tube as TB
from . import live, owner, pick, select, session
from .coords import to_blender

GAP_PX = 14                                                         # between two frames, in the original's pixels
MARGIN_PX = 48                                                      # from the region's bottom edge
STATE = {'op': None}                                                # the running editor (the draw handler reads it)
HEADER = 'HairMesh Profile Editor'
BRUSH = {'radius': 40, 'hardness': 0.3}                            # fork.29: frame pixels, independent of the anchor Brush
NAV = {'MIDDLEMOUSE', 'WHEELUPMOUSE', 'WHEELDOWNMOUSE', 'TRACKPADPAN', 'TRACKPADZOOM'}
KEYS = ((('LMB',), 'Select'), (('LMB Drag',), 'Move / Box'), (('Shift',), 'Extend / Snap'), (('Ctrl',), 'Subtract / Split'),
        (('G', 'R', 'S'), 'Transform'), (('M',), 'Brush'), (('RMB',), 'Add'), (('Double-Click', 'X'), 'Delete'),
        (('Enter', 'Esc'), 'Exit'), (('Ctrl+Z', 'Ctrl+Shift+Z'), 'Undo / Redo'))   # (Exit first: a narrow window at 150 % cuts the end of the bar)
KEYS_BRUSH = ((('LMB Drag',), 'Move'), (('Shift+Alt+LMB',), 'Smooth'), (('Ctrl+LMB', '[', ']'), 'Radius'), (('Shift+LMB',), 'Hardness'),
              (('M', 'Esc'), 'Select'), (('G', 'R', 'S'), 'Transform'), (('RMB',), 'Add'), (('X',), 'Delete'),
              (('Enter',), 'Exit'), (('Ctrl+Z', 'Ctrl+Shift+Z'), 'Undo / Redo'))
KEYS_TRANSFORM = ((('X', 'Y'), 'Axis (G / S)'), (('Ctrl',), 'Snap'), (('Shift',), 'Precision'), (('0–9', '.', '-', 'Backspace'), 'Value'),
                  (('LMB', 'Enter'), 'Confirm'), (('RMB', 'Esc'), 'Cancel'))
NOTHING_SELECTED = 'Click or box-select points first, then X deletes them'


def _drag_threshold(ui):
    """WM_event_drag_threshold for a mouse: the preference times the UI scale, in region pixels"""
    return bpy.context.preferences.inputs.drag_threshold_mouse * ui


class _DoubleClick:
    """press(event) -> True when this press is the second one of a double click; release(event) after the first
    one's release; other(event) for another button or key; dragged() when the first press became a drag (no pair).
    The time is the handler's (Python sees no event time stamps): a slow first click — one that commits an edit on
    its release — eats into it, so a click that doesn't drag must not commit"""
    def __init__(self, ui):
        self.ui = ui
        self.last = None                                            # [type, time, x, y, released]

    def press(self, event):
        now = time.perf_counter()
        x, y = event.mouse_region_x, event.mouse_region_y
        L = self.last
        th = _drag_threshold(self.ui)
        dbl = (L is not None and L[0] == event.type and L[4] and abs(x - L[2]) <= th and abs(y - L[3]) <= th
               and (now - L[1]) * 1000.0 < bpy.context.preferences.inputs.mouse_double_click_time)
        self.last = None if dbl else [event.type, now, x, y, False]   # (a third press starts over: one double click, one action)
        return dbl

    def release(self, event):
        if self.last is not None and self.last[0] == event.type:
            self.last[4] = True

    def other(self, event):
        """another button or key pressed: Blender's prev_type is no longer the button's release, no pair"""
        if event.value == 'PRESS' and (self.last is None or event.type != self.last[0]):
            self.last = None

    def dragged(self):
        self.last = None


def editor_state(ui):
    """what invoke sets besides the target (tests/test_blender_c47.py builds an editor from it)"""
    return {'mode': 'SELECT', 'xf': None, 'box': None, 'stroke': None, 'adjust': None, 'mouse': None,
            'drag': None, 'drag_refs': None,                       # (frame k, point i, the run moved)
            'drag_others': [],                                      # frame k's other selected points, moved by the same offset
            'preview': None,                                        # (the modifier's surface while a point moves: world lines)
            'hover': None,
            'press_xy': None, 'moving': False,                      # (the press; a drag once past the threshold)
            'sel': [], 'sel_press': [],                             # [(frame k, point i)]: the selected points, in the order picked (lot 1.0.2); and as they were at the press
            'click': None,                                          # (what a press on a selected point does to the selection on a release without a drag)
            'sel_done': [], 'sel_undone': [],                       # ((before, after) selection per edit, as 'steps' / 'past': Ctrl+Z restores it)
            'steps': 0, 'undone': 0,                                # (a modifier: its edits here, and those undone, are steps of Blender's history)
            'past': [], 'future': [], 'kept': None,                 # (the panel's profile has no step there: its own history, panel_state's)
            'clicks': _DoubleClick(ui)}


TIMES = []                                                          # the last moves' cost, seconds (tools/sim_c46_shots.py reads it)


def frames_layout(region_w, n, ui):
    """the frames' boxes in region pixels: [(x0, y_top, w, h)], side by side, centered, MARGIN_PX above the bottom"""
    w = PE.FRAME_W * ui; h = PE.FRAME_H * ui; g = GAP_PX * ui
    total = n * w + (n - 1) * g
    x = (region_w - total) / 2
    y_top = MARGIN_PX * ui + h
    return [(x + k * (w + g), y_top, w, h) for k in range(n)]


def region_to_frame(box, mx, my, ui):
    """region pixels (y up) -> the frame's own pixels (y down, the original's scale)"""
    x0, y_top, _w, _h = box
    return (mx - x0) / ui, (y_top - my) / ui


def frame_to_region(box, fx, fy, ui):
    x0, y_top, _w, _h = box
    return x0 + fx * ui, y_top - fy * ui


def _gesture(Ps, **kw):
    # The outer list itself can be edited in place by a script.
    return dict(refs=list(Ps), lengths=list(map(len, Ps)), **kw)


def _edit(Ps, tf, **kw):
    # tf keeps the original coordinates of every point the gesture can move.
    return _gesture(Ps, work=[[list(q) for q in pts] for pts in Ps], tf=tf, **kw)


def _valid(g, Ps):
    return len(Ps) == len(g['refs']) and all(p is ref and len(p) == n for p, ref, n in zip(Ps, g['refs'], g['lengths']))


def _plain(event):
    return not (event.shift or event.ctrl or event.alt or event.oskey)


class HAIRMESH_OT_profile_editor(bpy.types.Operator):
    """Click or box-select profile points, drag to move, use G / R / S to move, rotate or scale, or M to brush. Right click adds a point, double click or X deletes. Ctrl+Z undoes, Enter confirms or closes and Esc backs out one level"""
    bl_idname = 'hairmesh.profile_editor'
    bl_label = 'Edit Profile'
    bl_options = {'REGISTER'}                                       # (a modifier: each edit pushes its own undo step, _commit; the panel: one step at the close, _finish; nothing edited, nothing pushed)

    target: EnumProperty(name='Target', items=(('TUBE', 'Modifier', "The selected modifier's three profiles", 0),
                                               ('PANEL', 'Panel', "The Profile tab's profile (what Apply sweeps)", 1)), default='TUBE', options={'SKIP_SAVE'})

    @classmethod
    def description(cls, context, properties):
        if properties.target == 'PANEL':
            return ('Click or box-select points on the profile Apply sweeps. G / R / S transform them and M toggles Brush. '
                    "After Apply, the modifier's Start, Middle and End profiles are edited from its sheet (Edit Profiles)")
        return cls.__doc__

    @classmethod
    def poll(cls, context):
        if not (owner.visible(context) and session.find_root(context) is not None and context.area is not None and context.area.type == 'VIEW_3D'):
            return False
        return True

    # ---- the profiles edited ----
    def _raw(self):
        # Check the actual lists before ownProfs can equalise their lengths.
        if self.target == 'PANEL':
            return [self.panel]
        t = self.tube()
        if t is None:
            return []
        return list(t.profs) if t.profs is not None else [t.profile] * 3

    def shown(self):
        g = self.xf or self.stroke or self.drag_refs
        if g is not None:
            return g['work']
        if self.target == 'PANEL':
            return [self.panel]
        t = self.tube()
        return TB.tubeProfs(t) if t is not None else []             # (always three, and read only)

    def profiles(self):
        if self.target == 'PANEL':
            return [self.panel]
        root, P, sel = select.current(bpy.context)
        t = P.items.get(self.tube_id) if P is not None else None
        return TB.ownProfs(t) if t is not None else []

    def tube(self):
        _r, P, _s = select.current(bpy.context)
        return P.items.get(self.tube_id) if P is not None and self.tube_id is not None else None

    def invoke(self, context, event):
        from .ops_profile import panel_profile, selected_tube
        self.root_name = session.find_root(context).name
        self.tube_id = None
        if self.target == 'TUBE':
            _r, _P, t = selected_tube(context)
            if t is None:
                self.report({'INFO'}, 'Select a Profile modifier first')
                return {'CANCELLED'}
            self.tube_id = t.id
        else:
            self.panel = [list(q) for q in panel_profile(context)]
        self.ui = context.preferences.system.ui_scale
        self.is_tube = self.target == 'TUBE'
        for k, v in editor_state(self.ui).items():
            setattr(self, k, v)
        if self.target == 'PANEL':
            self.kept = self.panel_state(context)
            self.opened = self.kept                                 # (what the panel held at the start: the close pushes a step only if it differs)
        STATE['op'] = self
        if STATE.get('handle') is None:
            STATE['handle'] = bpy.types.SpaceView3D.draw_handler_add(draw_px, (), 'WINDOW', 'POST_PIXEL')
            STATE['handle3d'] = bpy.types.SpaceView3D.draw_handler_add(draw_3d, (), 'WINDOW', 'POST_VIEW')
        context.window_manager.modal_handler_add(self)
        live.header(context.area, HEADER, KEYS)
        context.area.tag_redraw()
        return {'RUNNING_MODAL'}

    def boxes(self, context):
        return frames_layout(context.region.width, len(self.shown()), self.ui)

    def hit(self, context, event):
        """(frame k, x, y in the frame's pixels) under the pointer, or None outside the frames"""
        for k, box in enumerate(self.boxes(context)):
            fx, fy = region_to_frame(box, event.mouse_region_x, event.mouse_region_y, self.ui)
            if 0 <= fx <= PE.FRAME_W and 0 <= fy <= PE.FRAME_H:
                return k, fx, fy
        return None

    def modal(self, context, event):
        try:
            return self._modal(context, event)
        except Exception:
            self.cancel(context)
            raise

    def _modal(self, context, event):
        t, v = event.type, event.value
        if t == 'INBETWEEN_MOUSEMOVE':
            if self.xf is not None:
                self._accumulate(event)
            return {'RUNNING_MODAL'}
        if t not in {'LEFTMOUSE', 'MOUSEMOVE'}:
            self.clicks.other(event)                                # (a right click, a key: no double click across it)
        if t == 'MOUSEMOVE':
            self.mouse = (event.mouse_region_x, event.mouse_region_y)
        g = self.xf or self.box or self.stroke or self.adjust or self.drag_refs
        if g is not None and not _valid(g, self._raw()):
            self._lost(context)
            return {'RUNNING_MODAL'}
        if t == 'WINDOW_DEACTIVATE':
            self.clicks.last = None
            if g is not None and self.xf is None:
                self._done(context, g, False)
            return {'RUNNING_MODAL'}
        if g is not None:
            if t in NAV:
                return {'PASS_THROUGH'}
            if self.xf is not None:
                return self._transform(context, event)
            if g is not self.drag_refs:
                return self._held(context, event, g)
        if self.drag is None and v == 'PRESS':
            if t in {'G', 'R', 'S', 'M'} and _plain(event) and not event.is_repeat:
                self.mouse = (event.mouse_region_x, event.mouse_region_y)
                if t == 'M':
                    self._mode(context, 'SELECT' if self.mode == 'BRUSH' else 'BRUSH')
                else:
                    self._begin_transform(context, t)
                return {'RUNNING_MODAL'}
            if self.mode == 'BRUSH':
                if t == 'ESC':
                    self._mode(context, 'SELECT')
                    return {'RUNNING_MODAL'}
                if t in {'LEFT_BRACKET', 'RIGHT_BRACKET'}:
                    resize = BR.smaller if t == 'LEFT_BRACKET' else BR.bigger
                    BRUSH['radius'] = round(resize(BRUSH['radius']))
                    self._header(context)
                    return {'RUNNING_MODAL'}
        if t == 'MOUSEMOVE':
            if self.drag is not None:
                if not self.moving:
                    th = _drag_threshold(self.ui)
                    px, py = self.press_xy
                    if abs(event.mouse_region_x - px) <= th and abs(event.mouse_region_y - py) <= th:
                        return {'RUNNING_MODAL'}                    # (a tremor: no drag yet, WM_event_drag_test)
                    self.moving = True; self.clicks.dragged()
                t0 = time.perf_counter()
                k, i, group = self.drag
                box = self.boxes(context)[k]
                fx, fy = region_to_frame(box, event.mouse_region_x, event.mouse_region_y, self.ui)
                PE.move_many(g['work'][k], i, group, self.drag_others, g['tf'][k]['start'],
                             fx, fy, event.shift, event.ctrl, glue=self.is_tube)
                self._preview(context, t0)
            else:
                h = self.hit(context, event)
                self.hover = (h[0], PE.nearest(self.profiles()[h[0]], h[1], h[2])) if h is not None else None
            context.area.tag_redraw()
            return {'RUNNING_MODAL'}
        if t == 'Z' and v == 'PRESS' and event.ctrl and self.drag is None:
            self._undo(context, event.shift)
            return {'RUNNING_MODAL'}
        if t in {'X', 'DEL'} and v == 'PRESS' and self.drag is None:
            n = [len(p) for p in self.profiles()]
            self.sel = [(k, i) for k, i in self.sel if k < len(n) and i < n[k]]   # (the profiles changed under the editor, as by the pie: no stale index)
            if self.hover is not None and not (self.hover[0] < len(n) and 0 <= self.hover[1] < n[self.hover[0]]):
                self.hover = None
            if not n:
                self.report({'INFO'}, 'The Profile modifier is gone: Enter or Esc ends the editor')
            elif self.sel:
                self._delete(context, self.sel[-1][0], *(i for _k, i in self.sel))
            elif self.hover is not None:
                self._delete(context, *self.hover)                  # (none selected: the point under the pointer)
            else:
                self.report({'INFO'}, NOTHING_SELECTED)
            return {'RUNNING_MODAL'}
        if t == 'LEFTMOUSE' and v in {'PRESS', 'DOUBLE_CLICK'}:      # (a modal only ever sees PRESS: _DoubleClick)
            if self.drag is not None:
                self._done(context, self.drag_refs, False)
                self.clicks.last = None
            dbl = self.mode == 'SELECT' and self.clicks.press(event)
            h = self.hit(context, event)
            if h is None:
                return self._finish(context)                        # (a click outside the frames: the editor ends)
            self.mouse = (event.mouse_region_x, event.mouse_region_y)
            if self.mode == 'BRUSH':
                self._brush_press(context, event, *h)
                return {'RUNNING_MODAL'}
            k, fx, fy = h; Ps = self.profiles(); pts = Ps[k]; i = PE.nearest(pts, fx, fy)
            if dbl and i >= 0:
                self._delete(context, k, i)                         # (the dblclick, 6900)
                return {'RUNNING_MODAL'}
            if i >= 0:
                self.sel_press = list(self.sel)
                self.sel, self.click = PE.select_press(self.sel, (k, i), event.shift)   # (lot 1.0.2: a click selects, as Blender's)
                group, others = PE.drag_group(pts, self.sel, k, i, event.ctrl, glue=self.target == 'TUBE')   # (lot 1.0.3: a selected point drags frame k's selection)
                self.drag = (k, i, group); self.drag_others = others
                start = {j: list(pts[j]) for j in (*group, *others)}
                self.drag_refs = _edit(Ps, tf={k: {'start': start}})
                self.press_xy = (event.mouse_region_x, event.mouse_region_y); self.moving = False
            else:
                how = 'add' if event.shift else 'sub' if event.ctrl else 'new'
                self.box = _gesture(Ps, m0=self.mouse, before=list(self.sel), how=how, active=False)
            context.area.tag_redraw()
            return {'RUNNING_MODAL'}
        if t == 'LEFTMOUSE' and v == 'RELEASE':
            self.clicks.release(event)
            if self.drag is not None:
                self._done(context, self.drag_refs, False)
            return {'RUNNING_MODAL'}
        if t == 'RIGHTMOUSE' and v == 'PRESS' and event.shift and self.drag is None:
            return {'PASS_THROUGH'}                                 # (Shift + RMB: the HairMesh pie, as the original's window handler opens its main pie, 7968)
        if t == 'RIGHTMOUSE' and v == 'PRESS' and self.drag is None:   # (not in the middle of a drag: its indices would move)
            h = self.hit(context, event)
            if h is None:
                return self._finish(context)
            k, fx, fy = h; Ps = self.profiles()
            bi, s, q = PE.insert_at(Ps[k], fx, fy, event.shift)
            if self.target == 'TUBE':
                PE.insert_three(Ps, k, bi, s, q)
            else:
                Ps[k].insert(bi + 1, q)
            before = list(self.sel)
            self.sel = PE.insert_selection(self.sel, bi, k)
            self.hover = None
            self._commit(context, before)
            return {'RUNNING_MODAL'}
        if t in {'RET', 'NUMPAD_ENTER', 'ESC'} and v == 'PRESS':
            return self._finish(context)
        if t in NAV:
            return {'PASS_THROUGH'}                                 # (the view moves; the frames stay)
        return {'RUNNING_MODAL'}

    # ---- fork.29: one gesture owns the events until it ends ----
    def _header(self, context):
        if self.xf is not None:
            g = self.xf
            name = {'G': 'Move', 'R': 'Rotate', 'S': 'Scale'}[g['key']]
            axis = ' ' + g['axis'] if g['axis'] else ''
            typed = f" [{g['typed']}]" if g['typed'] else ''
            live.header(context.area, f"{HEADER}: {name}{axis}: {g['value']}{typed}", KEYS_TRANSFORM)
        elif self.mode == 'BRUSH':
            live.header(context.area, f"{HEADER}: Brush   Radius {BRUSH['radius']} px   Hardness {BRUSH['hardness']:.0%}", KEYS_BRUSH)
        else:
            live.header(context.area, HEADER, KEYS)
        context.area.tag_redraw()

    def _mode(self, context, mode):
        self.mode = mode
        self.clicks.last = None
        self._header(context)

    def _preview(self, context, t0):
        tb = self.tube() if self.is_tube else None
        if tb is not None:
            self.preview = surface_lines(self.root_name, tb, self.shown())
        self._hover(context, self.mouse)
        TIMES.append(time.perf_counter() - t0)
        del TIMES[:-200]

    def _clear(self):
        self.drag = self.drag_refs = self.click = self.press_xy = None
        self.drag_others = []; self.sel_press = []; self.moving = False
        self.xf = self.box = self.stroke = self.adjust = self.preview = None

    def _discard(self):
        if self.adjust is not None:
            BRUSH[self.adjust['what']] = self.adjust['old']
        elif self.box is not None:
            self.sel = self.box['before']
        self.clicks.last = None
        self._clear()

    def _lost(self, context):
        self._discard()
        Ps = self.profiles()
        self.sel = [(k, i) for k, i in self.sel if 0 <= k < len(Ps) and 0 <= i < len(Ps[k])]
        self._hover(context, self.mouse)
        self._header(context)

    def _hover(self, context, m):
        self.hover = None
        Ps = self.shown()
        for k, (box, pts) in enumerate(zip(frames_layout(context.region.width, len(Ps), self.ui), Ps)):
            fx, fy = region_to_frame(box, *m, self.ui)
            if 0 <= fx <= PE.FRAME_W and 0 <= fy <= PE.FRAME_H:
                i = PE.nearest(pts, fx, fy)
                self.hover = (k, i) if i >= 0 else None

    def _done(self, context, g, cancel):
        if not _valid(g, self._raw()):
            return self._lost(context)
        if cancel:
            self._discard()
        else:
            drag = g is self.drag_refs
            changed = list(PE.changed_points(g['work'], g['tf'])) if 'work' in g else []
            # Same Profile refills the same list. Never mix the two edits: the one already saved stays.
            if set(changed) & set(PE.changed_points(g['refs'], g['tf']) if changed else ()):
                self._lost(context)
                self.report({'INFO'}, 'The profile was changed outside the editor: this edit was dropped')
                return
            before = self.sel_press if drag else None
            if not drag:
                self.clicks.last = None
            if g is self.box and not g['active'] and g['how'] == 'new':
                self.sel = []
            if drag and not self.moving:
                self.sel = PE.select_release(self.sel, self.click)
            commit = self.moving if drag else 'work' in g and not PE.unchanged(g['work'], g['tf'])
            if commit:
                for k, i in changed:
                    g['refs'][k][i] = list(g['work'][k][i])
                if self.is_tube:
                    _r, P, _s = select.current(context)
                    tb = P.items[self.tube_id]
                    tb.dirty = True
                    TB.ensureTubeRef(P, tb)                         # (an older modifier gets its radius now: the save below keeps it)
            # A failed live update or undo push must leave the saved edit in memory.
            self._clear()
            if commit:
                self._commit(context, before)
            if drag:
                context.area.tag_redraw()
                return
        self._hover(context, self.mouse)
        self._header(context)

    def _held(self, context, event, g):
        t, v = event.type, event.value
        if v == 'PRESS' and t in {'ESC', 'RIGHTMOUSE'}:
            self._done(context, g, True)
        elif v == 'PRESS' and t in {'RET', 'NUMPAD_ENTER'}:
            self._done(context, g, False)
            return self._finish(context)
        elif t == 'LEFTMOUSE' and v in {'RELEASE', 'PRESS', 'DOUBLE_CLICK'}:
            self._done(context, g, False)                           # a new press after a lost release
        elif t == 'MOUSEMOVE':
            if self.box is not None:
                self._box_move(context, g)
            elif self.adjust is not None:
                dy = (self.mouse[1] - g['m0'][1]) / self.ui
                adjust = BR.maxRadius if g['what'] == 'radius' else BR.maxHardness
                BRUSH[g['what']] = adjust(g['old'], dy)
                self._header(context)
            else:
                self._dab(context, g)
            context.area.tag_redraw()
        return {'RUNNING_MODAL'}

    def _box_move(self, context, g):
        if not g['active']:
            if max(abs(x - y) for x, y in zip(self.mouse, g['m0'])) <= _drag_threshold(self.ui):
                return
            self.clicks.dragged()
            g['active'] = True
        picked = []
        for k, box in enumerate(self.boxes(context)):
            a = region_to_frame(box, *g['m0'], self.ui)
            b = region_to_frame(box, *self.mouse, self.ui)
            picked.extend((k, i) for i in PE.box_points(g['refs'][k], *a, *b))
        self.sel = PE.box_select(g['before'], picked, g['how'])

    def _brush_press(self, context, event, k, fx, fy):
        what = BR.anchorDragKey(event.shift, event.ctrl, event.alt, event.oskey)
        smooth = event.shift and event.alt and not (event.ctrl or event.oskey)
        Ps = self.profiles()
        if what:
            self.adjust = _gesture(Ps, m0=self.mouse, what=what, old=BRUSH[what])
        elif smooth or _plain(event):
            start = [list(q) for q in Ps[k]]
            tf = {k: {'start': dict(enumerate(start))}}
            self.stroke = _edit(Ps, tf, k=k, start=start, m0=self.mouse, last=self.mouse, smooth=smooth)
            if smooth:
                self._dab(context, self.stroke, first=True)
            else:
                self.stroke['weights'] = PE.brush_weights(start, fx, fy, BRUSH['radius'], BRUSH['hardness'])
        context.area.tag_redraw()

    def _dab(self, context, g, first=False):
        t0 = time.perf_counter()
        k = g['k']; pts = g['work'][k]
        if g['smooth']:
            amt = BR.FIRST_DAB if first else BR.dabAmount(math.dist(self.mouse, g['last']) / self.ui)
            g['last'] = self.mouse
            p = region_to_frame(self.boxes(context)[k], *self.mouse, self.ui)
            if not PE.brush_smooth(pts, *p, BRUSH['radius'], BRUSH['hardness'], amt, self.is_tube):
                return
        else:
            if not g['weights']:
                return
            dx, dy = ((x - y) / (self.ui * PE.scale()) for x, y in zip(self.mouse, g['m0']))
            PE.brush_move(pts, g['start'], g['weights'], dx, dy, self.is_tube)
        self._preview(context, t0)

    def _begin_transform(self, context, key):
        Ps = self.profiles()
        tf = PE.transform_start(Ps, self.sel, self.is_tube)
        if not tf:
            self.report({'INFO'}, 'Click or box-select points first, then G, R or S moves, turns or scales them')
            return
        if key != 'G' and not PE.turns(tf):
            self.report({'INFO'}, 'Select at least two separate points to rotate or scale')
            return
        boxes = self.boxes(context)
        centres = [frame_to_region(boxes[k], *PE.to_screen(t['centre']), self.ui) for k, t in tf.items()]
        m = self.mouse
        c = min(centres, key=lambda p: math.dist(p, m))
        self.xf = _edit(Ps, tf, key=key, axis=None, typed='', m0=m, virt=m, last=m, c=c,
                           d0=max(math.dist(m, c), 1), turn=0.0, angle=math.atan2(m[1] - c[1], m[0] - c[0]),
                           value={'G': '0, 0', 'R': '0°', 'S': '1'}[key])
        self._header(context)

    def _accumulate(self, event):
        g = self.xf
        m = (event.mouse_region_x, event.mouse_region_y)
        fac = 0.1 if event.shift else 1.0
        x, y = g['virt'] = tuple(p + (q - r) * fac for p, q, r in zip(g['virt'], m, g['last']))
        g['last'] = m
        if g['key'] == 'R':
            a = math.atan2(y - g['c'][1], x - g['c'][0])
            g['turn'] += (a - g['angle'] + math.pi) % math.tau - math.pi
            g['angle'] = a

    def _transform(self, context, event):
        from .ops_transform import DIGITS
        g = self.xf
        t, v = event.type, event.value
        if v == 'PRESS' and t in {'LEFTMOUSE', 'RET', 'NUMPAD_ENTER', 'ESC', 'RIGHTMOUSE'}:
            self._done(context, g, t in {'ESC', 'RIGHTMOUSE'})
            return {'RUNNING_MODAL'}
        if t == 'MOUSEMOVE':
            self._accumulate(event)
        elif v == 'PRESS' and t in {'X', 'Y'} and g['key'] != 'R' and not event.is_repeat:
            g['axis'] = None if g['axis'] == t else t
        elif v == 'PRESS' and (t in DIGITS or t in {'MINUS', 'NUMPAD_MINUS', 'BACK_SPACE'}):
            g['typed'] = PE.type_key(g['typed'], DIGITS.get(t, 'BACK' if t == 'BACK_SPACE' else '-'))
        elif t not in {'LEFT_CTRL', 'RIGHT_CTRL'}:
            return {'RUNNING_MODAL'}
        self._apply_transform(context, g, event.ctrl)
        return {'RUNNING_MODAL'}

    def _apply_transform(self, context, g, ctrl):
        t0 = time.perf_counter()
        Ps, tf, axis = g['work'], g['tf'], g['axis']
        typed = PE.typed_value(g['typed'])
        snap = ctrl and typed is None
        if g['key'] == 'G':
            if typed is None:
                dx, dy = (PE.snap_to((x - y) / (self.ui * PE.scale()), 0.05 if snap else 0)
                          for x, y in zip(g['virt'], g['m0']))
            else:
                dx, dy = (0, typed) if axis == 'Y' else (typed, 0)
            dx, dy = PE.translate(Ps, tf, 0 if axis == 'Y' else dx, 0 if axis == 'X' else dy)
            g['value'] = f'{dx:.5g}' if axis == 'X' else f'{dy:.5g}' if axis == 'Y' else f'{dx:.5g}, {dy:.5g}'
        elif g['key'] == 'R':
            step = math.radians(5) if snap else 0
            a = math.radians(typed) if typed is not None else PE.snap_to(g['turn'], step)
            g['value'] = f'{math.degrees(PE.rotate(Ps, tf, a, step)):.5g}°'
        else:
            f = typed if typed is not None else PE.snap_to(PE.pointer_scale(g['virt'], g['c'], g['d0']), 0.1 if snap else 0)
            g['value'] = f'{PE.scale_by(Ps, tf, f, axis):.5g}'
        self._preview(context, t0)
        self._header(context)

    def _delete(self, context, k, *idx):
        """the dblclick (6900-6906): point i goes — from the three profiles of a modifier (onDelete), a profile keeps 3;
        X / Delete: the selected points (lot 1.0.2: their indices, which a modifier's three profiles share), in one edit"""
        Ps = self.profiles()
        before = list(self.sel)
        left = PE.delete_points(Ps if self.target == 'TUBE' else [Ps[k]], idx, self.sel)
        if left is None:
            self.report({'INFO'}, PE.TOO_FEW)
            return
        self.sel = left; self.hover = None
        self._commit(context, before)

    def panel_state(self, context):
        """the panel's profile with what the Profile tab reads of it (the preset menu's name, the edited points)"""
        h = context.scene.hairmesh_profile
        return [list(q) for q in self.panel], h.get('preset_name'), h.get('edited')

    def _undo(self, context, redo):
        """Ctrl+Z / Ctrl+Shift+Z: the last edit made since the editor opened, never one from before. A modifier's edits are
        steps of Blender's history and are walked there, so leaving the editor leaves that history right; the panel's profile
        has no step of its own and keeps its own list"""
        if self.target == 'PANEL':
            src, dst = (self.future, self.past) if redo else (self.past, self.future)
            done = bool(src)
            if done:
                dst.append(self.kept)
                self.kept = src.pop()
                self.panel = [list(q) for q in self.kept[0]]
                h = context.scene.hairmesh_profile
                for key, v in zip(('preset_name', 'edited'), self.kept[1:]):
                    if v is not None:
                        h[key] = v
                    else:
                        h.pop(key, None)
        else:
            done = (self.undone if redo else self.steps) > 0
            if done:
                (bpy.ops.ed.redo if redo else bpy.ops.ed.undo)()
                self.steps += 1 if redo else -1; self.undone += -1 if redo else 1
        if not done:
            self.report({'INFO'}, f'Nothing to {"redo" if redo else "undo"} in the editor')
            return
        src, dst = (self.sel_undone, self.sel_done) if redo else (self.sel_done, self.sel_undone)
        pair = src.pop() if src else ([], [])
        dst.append(pair)
        n = [len(p) for p in self.profiles()]
        self.sel = [(k, i) for k, i in pair[1 if redo else 0] if k < len(n) and i < n[k]]   # (the selection as it was with that edit)
        self.hover = None
        context.area.tag_redraw()

    def _commit(self, context, before=None):
        """an edit done (the original's onDone -> commit): the project text, the live object, one undo step; `before`:
        the selection before the edit (Ctrl+Z gives it back)"""
        root = bpy.data.objects.get(self.root_name)
        if root is None:
            return
        self.sel_done.append((list(self.sel) if before is None else list(before), list(self.sel))); self.sel_undone.clear()
        if self.target == 'PANEL':
            import json
            context.scene.hairmesh_profile['edited'] = json.dumps(self.panel)
            from .ops_profile import EDITED
            context.scene.hairmesh_profile['preset_name'] = EDITED    # (the preset menu says "— edited —", 6943)
            self.past.append(self.kept); self.future.clear()
            self.kept = self.panel_state(context)
            context.area.tag_redraw()
            return
        P = session.get_project(root)
        session.save_project(root, P)
        live.update(context, root)
        bpy.ops.ed.undo_push(message='HairMesh Profile Edit')
        self.steps += 1; self.undone = 0
        context.area.tag_redraw()

    def _end(self, context):
        STATE['op'] = None
        for k in ('handle', 'handle3d'):
            h = STATE.pop(k, None)
            if h is not None:
                bpy.types.SpaceView3D.draw_handler_remove(h, 'WINDOW')
        try:
            live.header(context.area, None); context.area.tag_redraw()
        except Exception:
            pass

    def _finish(self, context):
        if self.drag is not None:
            self._done(context, self.drag_refs, False)
        if self.target == 'PANEL' and self.panel_state(context) != getattr(self, 'opened', None):
            bpy.ops.ed.undo_push(message='HairMesh Profile Edit')   # (the panel has no step per edit: one for the whole session)
        self._end(context)
        return {'FINISHED'}

    def cancel(self, context):
        try:
            self._discard()
        finally:
            self._end(context)


# ---------------- drawing ----------------

GRID = (0.17, 0.17, 0.17, 1.0); AXIS = (0.29, 0.29, 0.29, 1.0); BG = (0.10, 0.10, 0.10, 0.92); BORDER = (0.23, 0.23, 0.23, 1.0)
FILL = (0.56, 0.47, 0.88, 0.28); LINE = (0.73, 0.64, 1.0, 1.0); PT = (0.89, 0.84, 1.0, 1.0); HOVER = (1.0, 0.82, 0.48, 1.0)
DRAG = (1.0, 0.60, 0.18, 1.0); GLUED = (0.37, 0.82, 1.0, 1.0); CENTRE = (0.79, 0.72, 1.0, 1.0)
SELECTED = (1.0, 0.60, 0.18, 1.0); SEL_RING = (1.0, 1.0, 1.0, 1.0)   # (a selected point: orange, bigger, in a white ring - never by the colour alone, G11)
SEL_RING_PX = 7.5                                                   # (2 px clear of the dot's 5.5)
LABEL = (0.75, 0.75, 0.75, 1.0)                                     # the labels inside a frame (the original's #6d6d6d was too dim over the viewport: the outside review)
NAMES = ('Start', 'Middle', 'End')
LABEL_UP = '↑ Outwards'; LABEL_ACROSS = '← Across the Lock →'
# the original's widths (ctx.lineWidth, 6835-6849), at 100 %: pick.line_scale, which also sizes the dots
GRID_PX = 1.0; OUTLINE_PX = 1.5; RING_PX = 2.0


def draw_px():
    op = STATE.get('op')
    ctx = bpy.context
    if op is None or ctx.region is None:
        return
    import blf
    import gpu
    from gpu_extras.batch import batch_for_shader
    from mathutils.geometry import tessellate_polygon
    from .draw import polyline2d
    ui = op.ui
    lw = pick.line_scale(ctx)
    region = ctx.region
    sh = gpu.shader.from_builtin('UNIFORM_COLOR')
    Ps = op.shown()
    boxes = frames_layout(ctx.region.width, len(Ps), ui)
    for k, box in enumerate(boxes):
        gpu.state.blend_set('ALPHA')                                # (per frame: blf.draw leaves another blend; the fill of every frame after the first came out bright, premultiplied)
        x0, y_top, w, h = box
        rect = [(x0, y_top - h), (x0 + w, y_top - h), (x0 + w, y_top), (x0, y_top)]
        sh.uniform_float('color', BG); batch_for_shader(sh, 'TRI_FAN', {'pos': rect}).draw(sh)
        polyline2d(region, [*rect, rect[0]], BORDER, GRID_PX * lw, smooth=False)
        for v in (-1, -0.5, 0, 0.5, 1):                             # (the grid every 0.5, the axes brighter: 6834-6838)
            gx, _ = frame_to_region(box, *PE.to_screen([v, 0]), ui); _, gy = frame_to_region(box, *PE.to_screen([0, v]), ui)
            polyline2d(region, [(gx, y_top - h), (gx, y_top), (x0, gy), (x0 + w, gy)], AXIS if v == 0 else GRID, GRID_PX * lw, 'LINES', smooth=False)
        pts = Ps[k]
        scr = [frame_to_region(box, *PE.to_screen(q), ui) for q in pts]
        if len(scr) >= 3:
            try:
                tris = tessellate_polygon([[(p[0], p[1], 0.0) for p in scr]])
                sh.uniform_float('color', FILL)
                batch_for_shader(sh, 'TRIS', {'pos': [scr[i] for t in tris for i in t]}).draw(sh)
            except Exception:
                pass
            polyline2d(region, [*scr, scr[0]], LINE, OUTLINE_PX * lw)
        cx, cy = frame_to_region(box, PE.FRAME_W / 2, PE.FRAME_H / 2, ui)
        _dot(sh, batch_for_shader, cx, cy, 2.5 * lw, CENTRE)        # (the curve passes here, 6840)
        for i, (sx, sy) in enumerate(scr):
            glued = op.is_tube and len(TB.gluedRun(pts, i)) > 1
            on_drag = op.drag is not None and op.drag[0] == k and (i in op.drag[2] or i in op.drag_others)
            on_hover = op.hover is not None and op.hover == (k, i)
            on_sel = (k, i) in op.sel
            if glued:
                polyline2d(region, _ring(sx, sy, (10.5 if on_sel else 8) * lw), GLUED, RING_PX * lw)   # (outside the selection's ring)
            if on_sel:
                polyline2d(region, _ring(sx, sy, SEL_RING_PX * lw), SEL_RING, RING_PX * lw)
            _dot(sh, batch_for_shader, sx, sy, (5.5 if on_drag or on_hover or on_sel else 4.5) * lw,
                 DRAG if on_drag else SELECTED if on_sel else HOVER if on_hover else PT)
        blf.size(0, 10 * ui); blf.color(0, *LABEL)
        blf.position(0, x0 + 4 * ui, y_top - 12 * ui, 0); blf.draw(0, LABEL_UP)
        blf.position(0, x0 + w - blf.dimensions(0, LABEL_ACROSS)[0] - 4 * ui, y_top - h + 5 * ui, 0); blf.draw(0, LABEL_ACROSS)
        if op.is_tube:
            blf.size(0, 11 * ui); blf.color(0, 0.81, 0.81, 0.81, 1.0)
            blf.position(0, x0, y_top + 6 * ui, 0); blf.draw(0, NAMES[k])
    gpu.state.blend_set('ALPHA')
    if op.box and op.box['active']:
        x, y = op.box['m0']; u, v = op.mouse
        rect = [(x, y), (u, y), (u, v), (x, v)]
        sh.uniform_float('color', (0.42, 0.68, 1.0, 0.18))
        batch_for_shader(sh, 'TRI_FAN', {'pos': rect}).draw(sh)
        polyline2d(region, [*rect, rect[0]], SEL_RING, lw, smooth=False)
    elif op.mode == 'BRUSH' and op.mouse is not None:
        from .brush import circle_points, CIRCLE_PX
        x, y = op.adjust['m0'] if op.adjust else op.mouse
        if op.stroke or op.adjust or any(l <= x <= l + w and t - h <= y <= t for l, t, w, h in boxes):
            r = BRUSH['radius'] * ui; width = CIRCLE_PX * lw
            polyline2d(region, circle_points(x, y, r), (1, 1, 1, 0.95 if op.stroke else 0.75), width)
            polyline2d(region, circle_points(x, y, max(2, r * BRUSH['hardness'])), (1, 1, 1, 0.35), width)
            if op.adjust and op.adjust['what'] == 'radius':
                polyline2d(region, circle_points(x, y, op.adjust['old'] * ui), (1, 1, 1, 0.5), max(1, width / 2))
            elif op.adjust:
                text = f"{BRUSH['hardness']:.0%}"
                blf.size(0, 18 * ui); blf.color(0, 1, 1, 1, 0.95)
                tw, th = blf.dimensions(0, text)
                blf.position(0, x - tw / 2, y - th / 2, 0); blf.draw(0, text)
    gpu.state.blend_set('NONE')


def _dot(sh, bfs, x, y, r, col, n=12):
    import math
    sh.uniform_float('color', col)
    bfs(sh, 'TRI_FAN', {'pos': [(x, y)] + [(x + r * math.cos(2 * math.pi * j / n), y + r * math.sin(2 * math.pi * j / n)) for j in range(n + 1)]}).draw(sh)


def _ring(x, y, r, n=24):
    """pure: a closed loop of n + 1 points around (x, y)"""
    import math
    return [(x + r * math.cos(2 * math.pi * j / n), y + r * math.sin(2 * math.pi * j / n)) for j in range(n + 1)]


def surface_lines(root_name, t, profs):
    """the modifier's surface (rebuildTube: its loop and edge lines) in world space, computed in the modal on a move —
    never in a draw callback — with `profs`, the gesture's points, on a copy of the tube: rebuildTube writes dirty, cl
    and maybe rRef, and the model stays as it was until the confirm; None when it has none"""
    from mathutils import Vector
    root = bpy.data.objects.get(root_name)
    if root is None:
        return None
    from . import slow
    try:
        with slow.part('Profile modifier surface', t.name):           # (4.7b: with curls this was ~150 ms per move — extras' frames now kept, tube._extras_frames)
            # Extras and their frame cache use the tube id, settings and source samples.
            # Keep those keys while isolating writes to dirty, cl and the radius defaults.
            preview = copy.copy(t)
            preview.p = dict(t.p)
            preview.profs = profs
            preview.profile = profs[0]
            m, _w = TB.rebuildTube(session.get_project(root), preview)
    except Exception:                                               # (one surface must not take the editor down)
        return None
    if m is None:
        return None
    M = root.matrix_world
    pos = [tuple(M @ Vector(to_blender(q))) for q in m.pos]
    return [pos[i] for a, b in m.loops for i in (a, b)] + [pos[i] for a, b in m.edges for i in (a, b)]


def draw_3d():
    """while a point moves, the modifier's surface the modal computed (its live object follows on the release)"""
    op = STATE.get('op')
    lines = getattr(op, 'preview', None) if op is not None else None
    if not lines:
        return
    import gpu
    from gpu_extras.batch import batch_for_shader
    ctx = bpy.context
    sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    sh.bind()
    sh.uniform_float('viewportSize', (ctx.region.width, ctx.region.height))
    sh.uniform_float('lineWidth', max(1.0, GRID_PX * pick.line_scale(ctx)))
    sh.uniform_bool('lineSmooth', True)
    sh.uniform_float('color', (0.73, 0.64, 1.0, 0.9))
    gpu.state.blend_set('ALPHA')
    batch_for_shader(sh, 'LINES', {'pos': lines}).draw(sh)
    gpu.state.blend_set('NONE')


CLASSES = (HAIRMESH_OT_profile_editor,)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    op = STATE.get('op')
    if op is not None:
        STATE['op'] = None
    for k in ('handle', 'handle3d'):
        h = STATE.pop(k, None)
        if h is not None:
            bpy.types.SpaceView3D.draw_handler_remove(h, 'WINDOW')
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
