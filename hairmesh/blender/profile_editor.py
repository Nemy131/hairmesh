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
Esc backs out one level at a time. Enter confirms a transform or closes the editor. The window fits the viewport,
Ctrl+Wheel resizes it, Move repositions it, Home resets it and × closes it. A box or brush can start outside a frame.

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
pixels: the frame scale is taken out). While points move, the modifier's surface is drawn here from rebuildTube (the
drawing follows the mouse); its live object, the project text and the undo step follow when the edit is confirmed — one
undo step per edit, as the original's commit on pointerup."""
import copy
import math
import time

import bpy
from bpy.props import EnumProperty

from ..core import brush as BR, profedit as PE, tube as TB
from ..core.profedit import frame_to_region, region_to_frame
from . import brush, live, owner, pick, prefs, select, session
from .coords import to_blender

STATE = {'op': None}                                                # the running editor (the draw handler reads it)
HEADER = 'HairMesh Profile Editor'
BRUSH = {'radius': 40, 'hardness': 0.3}                            # fork.29: frame pixels, independent of the anchor Brush
NAV = {'MIDDLEMOUSE', 'WHEELUPMOUSE', 'WHEELDOWNMOUSE', 'TRACKPADPAN', 'TRACKPADZOOM'}
KEYS = ((('LMB',), 'Select'), (('LMB Drag',), 'Move / Box'), (('Shift',), 'Extend / Snap'), (('Ctrl',), 'Subtract / Split'),
        (('G', 'R', 'S'), 'Transform'), (('M',), 'Brush'), (('RMB',), 'Add'), (('Double-Click', 'X'), 'Delete'),
        (('Enter', 'Esc'), 'Exit'), (('Ctrl+Wheel',), 'Size'), (('Ctrl+Z', 'Ctrl+Shift+Z'), 'Undo / Redo'))   # (Exit first: a narrow window at 150 % cuts the end of the bar)
KEYS_BRUSH = ((('LMB Drag',), 'Move'), (('Shift+Alt+LMB',), 'Smooth'), (('Ctrl+LMB', '[', ']'), 'Radius'), (('Shift+LMB',), 'Hardness'),
              (('M', 'Esc'), 'Select'), (('G', 'R', 'S'), 'Transform'), (('RMB',), 'Add'), (('X',), 'Delete'),
              (('Enter',), 'Exit'), (('Ctrl+Wheel',), 'Size'), (('Ctrl+Z', 'Ctrl+Shift+Z'), 'Undo / Redo'))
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
        x, y = event.mouse_x, event.mouse_y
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
            'hover': None, 'window_drag': None, 'warned': False, 'win': None, 'geometry': None, 'over_ui': False,
            'press_xy': None, 'moving': False,                      # (the press; a drag once past the threshold)
            'sel': [], 'sel_press': [],                             # [(frame k, point i)]: the selected points, in the order picked (lot 1.0.2); and as they were at the press
            'click': None,                                          # (what a press on a selected point does to the selection on a release without a drag)
            'sel_done': [], 'sel_undone': [],                       # ((before, after) selection per edit, as 'steps' / 'past': Ctrl+Z restores it)
            'steps': 0, 'undone': 0,                                # (a modifier: its edits here, and those undone, are steps of Blender's history)
            'past': [], 'future': [], 'kept': None,                 # (the panel's profile has no step there: its own history, panel_state's)
            'clicks': _DoubleClick(ui)}


TIMES = []                                                          # the last moves' cost, seconds (tools/sim_c46_shots.py reads it)


def _rect(r):
    return r.x, r.y, r.x + r.width, r.y + r.height


def _free(area, view):
    return PE.free_rect(_rect(view), ((_rect(r), getattr(r, 'alignment', None))
                                       for r in area.regions if r.type in brush.UI_REGIONS))


def _view(context, event):
    if context.region and context.region.type == 'WINDOW':
        return context.region
    views = [r for r in context.area.regions if r.type == 'WINDOW' and r.width > 1 and r.height > 1]
    return next((r for r in views if r.x <= event.mouse_x < r.x + r.width and r.y <= event.mouse_y < r.y + r.height),
                views[0] if views else None)


def _running(context):
    op = STATE.get('op')
    if op is None:
        return False
    try:
        return bool(op.as_pointer()) and any(o.bl_idname in {'HAIRMESH_OT_profile_editor', 'hairmesh.profile_editor'}
                                             for w in context.window_manager.windows for o in w.modal_operators)
    except (ReferenceError, AttributeError):
        return False


def draws_in(op, region):
    return region is not None and region.type == 'WINDOW' and region.as_pointer() == op.region_ptr


def _button(win, m):
    return PE.contains(win.move, *m) or PE.contains(win.close, *m)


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
    """Click or box-select profile points, drag to move, use G / R / S to move, rotate or scale, or M to brush. Right click adds a point, double click or X deletes. Ctrl+Z undoes. Ctrl+Wheel resizes, Move drags the window and Home resets it. Enter confirms or closes, Esc backs out one level and × closes"""
    bl_idname = 'hairmesh.profile_editor'
    bl_label = 'Edit Profile'
    bl_options = {'REGISTER'}                                       # (a modifier: each edit pushes its own undo step, _commit; the panel: one step at the close, _finish; nothing edited, nothing pushed)

    target: EnumProperty(name='Target', description='The profile to edit', items=(('TUBE', 'Modifier', "The selected modifier's three profiles", 0),
                                               ('PANEL', 'Panel', "The Profile tab's profile (what Apply sweeps)", 1)), default='TUBE', options={'SKIP_SAVE'})

    @classmethod
    def description(cls, context, properties):
        if properties.target == 'PANEL':
            return ('Click or box-select points on the profile Apply sweeps. G / R / S transform them and M toggles Brush. '
                    "After Apply, the modifier's Start, Middle and End profiles are edited from its sheet (Edit Profiles). "
                    'Ctrl+Wheel resizes, Move drags the window, Home resets it and Enter or × closes it')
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
        t = self.tube()
        return TB.ownProfs(t) if t is not None else []

    def tube(self):
        r, P, _s = select.current(bpy.context)                      # (another project made active, from a second window: its modifier can have this id)
        return P.items.get(self.tube_id) if P is not None and r.name == self.root_name and self.tube_id is not None else None

    def invoke(self, context, event):
        from .ops_profile import panel_profile, selected_tube
        if _running(context):
            self.report({'INFO'}, 'The profile editor is already open')
            return {'CANCELLED'}
        view = _view(context, event)
        if view is None:
            return {'CANCELLED'}
        self.region_ptr = view.as_pointer()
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
        self.settings = prefs.profile_window(context)
        self._layout(context.area, view, len(self.shown()))
        STATE['op'] = self
        if STATE.get('handle') is None:
            STATE['handle'] = bpy.types.SpaceView3D.draw_handler_add(draw_px, (), 'WINDOW', 'POST_PIXEL')
            STATE['handle3d'] = bpy.types.SpaceView3D.draw_handler_add(draw_3d, (), 'WINDOW', 'POST_VIEW')
        with context.temp_override(region=view):
            context.window_manager.modal_handler_add(self)
        if getattr(context, 'region_popup', None) is not None:      # (the D whose button this was would stay open over the frames: the notice of a screen change closes the pop-ups, the screen is the same)
            context.window.screen = context.window.screen
        live.header(context.area, HEADER, KEYS)
        context.area.tag_redraw()
        return {'RUNNING_MODAL'}

    def _region(self, context):
        for area in context.window.screen.areas:
            if area.type == 'VIEW_3D':
                for r in area.regions:
                    if draws_in(self, r):
                        return area, r
        return None, None

    def _layout(self, area, view, n, xy=None):
        geometry = (_rect(view), _free(area, view), n, self.ui)
        changed = self.geometry != geometry
        if changed or xy is not None:
            self.geometry = geometry
            self.win = PE.window_layout(geometry[1], n, self.ui, self.settings, xy)
        return changed

    def _save_window(self, context, settings):
        prefs.save_profile_window(settings, context)
        self.settings = prefs.profile_window(context)

    def _resize(self, context, settings):
        self.clicks.last = None
        if settings != self.settings:
            self._save_window(context, settings)
            _, free, n, ui = self.geometry
            self.win = PE.window_layout(free, n, ui, self.settings)
            self._hover()
            context.area.tag_redraw()

    def _move_window(self, context, event, area, view, n):
        d = self.window_drag
        t, v = event.type, event.value
        cancel = v == 'PRESS' and t in {'ESC', 'RIGHTMOUSE'}
        enter = v == 'PRESS' and t in {'RET', 'NUMPAD_ENTER'}
        done = enter or t == 'WINDOW_DEACTIVATE' or (t == 'LEFTMOUSE' and v in {'PRESS', 'DOUBLE_CLICK', 'RELEASE'})
        if t == 'MOUSEMOVE':
            dx, dy = (a - b for a, b in zip(self.mouse, d['m0']))
            if d['xy'] is not None or max(abs(dx), abs(dy)) > _drag_threshold(self.ui):
                d['xy'] = d['start'][0] + dx, d['start'][1] + dy
        if cancel:
            d['xy'] = None
            self.geometry = None
        self._layout(area, view, n, d['xy'])
        if cancel or done:
            if done and d['xy'] is not None and self.win:
                self._save_window(context, (self.settings[0], *self.win.uv))
                self.geometry = None
                self._layout(area, view, n)                         # (from the stored single precision, as it is drawn)
            self.window_drag = None
        self._hover()
        area.tag_redraw()
        if enter:
            return self._finish(context)
        return {'PASS_THROUGH'} if t in NAV else {'RUNNING_MODAL'}

    def _hit(self):
        if self.win and self.mouse is not None and not self.over_ui and not _button(self.win, self.mouse):
            k = PE.nearest_frame(self.win.boxes, *self.mouse)
            if k is not None:
                return k, *region_to_frame(self.win.boxes[k], *self.mouse)
        return None

    def modal(self, context, event):
        try:
            return self._modal(context, event)
        except Exception:
            self.cancel(context)
            raise

    def _modal(self, context, event):
        area, view = self._region(context)
        if view is None or context.area is None or STATE.get('op') is not self:
            if STATE.get('op') is self:
                self._discard()
                self._push_panel(context)                           # (the edits confirmed before the view went)
            self.cancel(context)
            return {'CANCELLED'}
        t, v = event.type, event.value
        m = event.mouse_x - view.x, event.mouse_y - view.y          # a sidebar invocation can keep UI-relative mouse_region
        if t == 'INBETWEEN_MOUSEMOVE':
            if self.xf is not None:
                self._accumulate(event, m)
            return {'RUNNING_MODAL'}
        if t not in {'LEFTMOUSE', 'MOUSEMOVE'}:
            self.clicks.other(event)
        if t != 'WINDOW_DEACTIVATE':
            self.mouse = m
        self.over_ui = brush.over_ui_at(area, view, event.mouse_x, event.mouse_y)
        self.ui = self.clicks.ui = context.preferences.system.ui_scale
        n = len(self.shown())
        if self.window_drag is not None:
            return self._move_window(context, event, area, view, n)
        changed = self._layout(area, view, n)
        g = self.xf or self.box or self.stroke or self.adjust or self.drag_refs
        if g is not None:
            valid = _valid(g, self._raw())
            if not valid or changed:
                self._lost(context, resized=valid)
                return {'RUNNING_MODAL'}
        if changed:
            self.clicks.last = None
            self._hover()
            area.tag_redraw()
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
            if t == 'MOUSEMOVE':
                if not self.moving:
                    th = _drag_threshold(self.ui)
                    px, py = self.press_xy
                    if abs(self.mouse[0] - px) <= th and abs(self.mouse[1] - py) <= th:
                        return {'RUNNING_MODAL'}                    # (a tremor: no drag yet, WM_event_drag_test)
                    self.moving = True; self.clicks.dragged()
                t0 = time.perf_counter()
                k, i, group = self.drag
                box = self.win.boxes[k]
                fx, fy = region_to_frame(box, *self.mouse)
                PE.move_many(g['work'][k], i, group, self.drag_others, g['tf'][k]['start'],
                             fx, fy, event.shift, event.ctrl, glue=self.is_tube)
                self._preview(context, t0)
                area.tag_redraw()
            elif t == 'LEFTMOUSE' and v == 'RELEASE':
                self.clicks.release(event)
                self._done(context, g, False)
            elif v == 'PRESS' and t in {'RET', 'NUMPAD_ENTER', 'ESC'}:
                return self._finish(context)
            elif t == 'LEFTMOUSE' and v in {'PRESS', 'DOUBLE_CLICK'}:
                self._done(context, g, False)                       # a lost release: handle the new press below
                self.clicks.last = None
            if self.drag is not None or t != 'LEFTMOUSE' or v == 'RELEASE':
                return {'RUNNING_MODAL'}

        if t == 'RIGHTMOUSE' and v == 'PRESS' and event.shift:
            return {'PASS_THROUGH'}                                 # the HairMesh pie
        if self.win is None:
            if v == 'PRESS' and t in {'LEFTMOUSE', 'RIGHTMOUSE', 'RET', 'NUMPAD_ENTER', 'ESC'}:
                return self._finish(context)
            if t == 'Z' and v == 'PRESS' and event.ctrl:
                self._undo(context, event.shift)                    # (a modifier deleted by the pie: the keys still walk back)
            elif t in {'X', 'DEL'} and v == 'PRESS' and not n:
                self.report({'INFO'}, 'The Profile modifier is gone: Enter or Esc ends the editor')
            return {'PASS_THROUGH'} if t in NAV else {'RUNNING_MODAL'}
        if t == 'MOUSEMOVE':
            self._hover()
            area.tag_redraw()
            return {'RUNNING_MODAL'}
        if t in NAV:
            if (t in {'WHEELUPMOUSE', 'WHEELDOWNMOUSE'} and v == 'PRESS' and event.ctrl
                    and not self.over_ui and PE.contains(self.win.rect, *m)):
                size = PE.wheel_size(self.win, t == 'WHEELUPMOUSE')
                if size is not None:
                    self._resize(context, (size, *self.settings[1:]))
                return {'RUNNING_MODAL'}
            return {'PASS_THROUGH'}
        if v == 'PRESS':
            if t == 'HOME':
                self._resize(context, PE.AUTO_WINDOW)
                return {'RUNNING_MODAL'}
            if t in {'G', 'R', 'S', 'M'} and _plain(event) and not event.is_repeat:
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
            if t in {'RET', 'NUMPAD_ENTER', 'ESC'}:
                return self._finish(context)
            if t == 'Z' and event.ctrl:
                self._undo(context, event.shift)
                return {'RUNNING_MODAL'}
            if t in {'X', 'DEL'}:
                if event.is_repeat:                                 # (held: the selection went, the pointer's own point must not follow)
                    return {'RUNNING_MODAL'}
                Ps = self.shown()
                self.sel = [(k, i) for k, i in self.sel if k < len(Ps) and i < len(Ps[k])]
                self._hover()                                       # X at this event's pointer, even without a move
                if self.sel:
                    self._delete(context, self.sel[-1][0], *(i for _k, i in self.sel))
                elif self.hover is not None:
                    self._delete(context, *self.hover)
                else:
                    self.report({'INFO'}, NOTHING_SELECTED)
                return {'RUNNING_MODAL'}
        if t not in {'LEFTMOUSE', 'RIGHTMOUSE'} or v not in {'PRESS', 'DOUBLE_CLICK'}:
            return {'RUNNING_MODAL'}
        if self.over_ui:
            self.clicks.last = None
            if not self.warned:
                self.report({'INFO'}, 'Close the profile editor first (Enter, Esc or ×)')
                self.warned = True
            return {'RUNNING_MODAL'}
        if _button(self.win, m):
            self.clicks.last = None
            if t == 'LEFTMOUSE' and v == 'PRESS':
                if PE.contains(self.win.close, *m):
                    return self._finish(context)
                self.window_drag = dict(m0=m, start=self.win.rect[:2], xy=None)
                area.tag_redraw()
            return {'RUNNING_MODAL'}
        if t == 'LEFTMOUSE' and self.mode == 'BRUSH':
            self.clicks.last = None
            self._brush_press(context, event)
            return {'RUNNING_MODAL'}
        h = self._hit()
        if t == 'RIGHTMOUSE':
            if h is None:
                return {'RUNNING_MODAL'}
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
        if h is None:
            self.clicks.last = None
        else:
            dbl = self.clicks.press(event)
            k, fx, fy = h
            i = PE.nearest(self.shown()[k], fx, fy)
            if dbl and i >= 0:
                self._delete(context, k, i)                         # (the dblclick, 6900)
                return {'RUNNING_MODAL'}
            if i >= 0:
                Ps = self.profiles(); pts = Ps[k]
                self.sel_press = list(self.sel)
                self.sel, self.click = PE.select_press(self.sel, (k, i), event.shift)   # (lot 1.0.2: a click selects, as Blender's)
                group, others = PE.drag_group(pts, self.sel, k, i, event.ctrl, glue=self.target == 'TUBE')   # (lot 1.0.3: a selected point drags frame k's selection)
                self.drag = (k, i, group); self.drag_others = others
                start = {j: list(pts[j]) for j in (*group, *others)}
                self.drag_refs = _edit(Ps, tf={k: {'start': start}})
                self.press_xy = self.mouse; self.moving = False
        if self.drag is None:
            how = 'add' if event.shift else 'sub' if event.ctrl else 'new'
            self.box = _gesture(self._raw(), m0=m, before=list(self.sel), how=how, active=False, inside=h is not None)
        area.tag_redraw()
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
        self._hover()
        TIMES.append(time.perf_counter() - t0)
        del TIMES[:-200]

    def _clear(self):
        self.window_drag = None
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

    def _lost(self, context, resized=False):
        if resized and self.drag_refs is not None:
            self.sel = self.sel_press
        self._discard()
        Ps = self.shown() if resized else self.profiles()
        self.sel = [(k, i) for k, i in self.sel if 0 <= k < len(Ps) and 0 <= i < len(Ps[k])]
        self._hover()
        self._header(context)

    def _hover(self):
        self.hover = None
        h = self._hit()
        if h is not None:
            k, fx, fy = h
            Ps = self.shown()
            if k < len(Ps):
                i = PE.nearest(Ps[k], fx, fy)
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
            if g is self.box and g['inside'] and not g['active'] and g['how'] == 'new':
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
        self._hover()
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
                self._box_move(g)
            elif self.adjust is not None:
                dy = (self.mouse[1] - g['m0'][1]) / (self.win.s if g['what'] == 'radius' else self.ui)
                adjust = BR.maxRadius if g['what'] == 'radius' else BR.maxHardness
                BRUSH[g['what']] = adjust(g['old'], dy)
                self._header(context)
            else:
                self._dab(context, g)
            context.area.tag_redraw()
        return {'RUNNING_MODAL'}

    def _box_move(self, g):
        if not g['active']:
            if max(abs(x - y) for x, y in zip(self.mouse, g['m0'])) <= _drag_threshold(self.ui):
                return
            self.clicks.dragged()
            g['active'] = True
        picked = []
        Ps = self.shown()
        for k, box in enumerate(self.win.boxes):
            a = region_to_frame(box, *g['m0'])
            b = region_to_frame(box, *self.mouse)
            picked.extend((k, i) for i in PE.box_points(Ps[k], *a, *b))
        self.sel = PE.box_select(g['before'], picked, g['how'])

    def _brush_press(self, context, event):
        what = BR.anchorDragKey(event.shift, event.ctrl, event.alt, event.oskey)
        smooth = event.shift and event.alt and not (event.ctrl or event.oskey)
        if what:
            self.adjust = _gesture(self._raw(), m0=self.mouse, what=what, old=BRUSH[what])
        elif smooth or _plain(event):
            k = PE.nearest_frame(self.win.boxes, *self.mouse, BRUSH['radius'] * self.win.s)
            if k is None:
                return
            weights = None
            if not smooth:
                weights = PE.brush_weights(self.shown()[k], *region_to_frame(self.win.boxes[k], *self.mouse), BRUSH['radius'], BRUSH['hardness'])
                if not weights:                                     # (it holds its first points: none, nothing to move)
                    return
            Ps = self.profiles()
            start = [list(q) for q in Ps[k]]
            tf = {k: {'start': dict(enumerate(start))}}
            self.stroke = _edit(Ps, tf, k=k, start=start, m0=self.mouse, last=self.mouse, smooth=smooth)
            if smooth:
                self._dab(context, self.stroke, first=True)
            else:
                self.stroke['weights'] = weights
        context.area.tag_redraw()

    def _dab(self, context, g, first=False):
        t0 = time.perf_counter()
        k = g['k']; pts = g['work'][k]
        if g['smooth']:
            amt = BR.FIRST_DAB if first else BR.dabAmount(math.dist(self.mouse, g['last']) / self.win.s)
            g['last'] = self.mouse
            p = region_to_frame(self.win.boxes[k], *self.mouse)
            if not PE.brush_smooth(pts, *p, BRUSH['radius'], BRUSH['hardness'], amt, self.is_tube):
                return
        else:
            dx, dy = ((x - y) / (self.win.s * PE.scale()) for x, y in zip(self.mouse, g['m0']))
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
        boxes = self.win.boxes
        centres = [frame_to_region(boxes[k], *PE.to_screen(t['centre'])) for k, t in tf.items()]
        m = self.mouse
        c = min(centres, key=lambda p: math.dist(p, m))
        self.xf = _edit(Ps, tf, key=key, axis=None, typed='', m0=m, virt=m, last=m, c=c,
                           d0=max(math.dist(m, c), 1), turn=0.0, angle=math.atan2(m[1] - c[1], m[0] - c[0]),
                           value={'G': '0, 0', 'R': '0°', 'S': '1'}[key])
        self._header(context)

    def _accumulate(self, event, m):
        g = self.xf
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
            self._accumulate(event, self.mouse)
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
                dx, dy = (PE.snap_to((x - y) / (self.win.s * PE.scale()), 0.05 if snap else 0)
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
        if STATE.get('op') is not self:
            return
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
        self._push_panel(context)
        self._end(context)
        return {'FINISHED'}

    def _push_panel(self, context):
        if self.target == 'PANEL' and self.panel_state(context) != getattr(self, 'opened', None):
            bpy.ops.ed.undo_push(message='HairMesh Profile Edit')   # (the panel has no step per edit: one for the whole session)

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
    if op is None or not draws_in(op, ctx.region):
        return
    import blf
    import gpu
    from gpu_extras.batch import batch_for_shader
    from mathutils.geometry import tessellate_polygon
    from .draw import polyline2d
    ui = ctx.preferences.system.ui_scale
    lw = pick.line_scale(ctx)
    region = ctx.region
    Ps = op.shown()
    xy = op.window_drag['xy'] if op.window_drag else None
    win = PE.window_layout(_free(ctx.area, region), len(Ps), ui, op.settings, xy)
    if win is None:
        return
    boxes = win.boxes
    sh = gpu.shader.from_builtin('UNIFORM_COLOR')
    for k, box in enumerate(boxes):
        gpu.state.blend_set('ALPHA')                                # (per frame: blf.draw leaves another blend; the fill of every frame after the first came out bright, premultiplied)
        x0, y_top, w, h = box
        rect = [(x0, y_top - h), (x0 + w, y_top - h), (x0 + w, y_top), (x0, y_top)]
        sh.uniform_float('color', BG); batch_for_shader(sh, 'TRI_FAN', {'pos': rect}).draw(sh)
        polyline2d(region, [*rect, rect[0]], BORDER, GRID_PX * lw, smooth=False)
        for v in (-1, -0.5, 0, 0.5, 1):                             # (the grid every 0.5, the axes brighter: 6834-6838)
            gx, _ = frame_to_region(box, *PE.to_screen([v, 0])); _, gy = frame_to_region(box, *PE.to_screen([0, v]))
            polyline2d(region, [(gx, y_top - h), (gx, y_top), (x0, gy), (x0 + w, gy)], AXIS if v == 0 else GRID, GRID_PX * lw, 'LINES', smooth=False)
        pts = Ps[k]
        scr = [frame_to_region(box, *PE.to_screen(q)) for q in pts]
        if len(scr) >= 3:
            try:
                tris = tessellate_polygon([[(p[0], p[1], 0.0) for p in scr]])
                sh.uniform_float('color', FILL)
                batch_for_shader(sh, 'TRIS', {'pos': [scr[i] for t in tris for i in t]}).draw(sh)
            except Exception:
                pass
            polyline2d(region, [*scr, scr[0]], LINE, OUTLINE_PX * lw)
        cx, cy = frame_to_region(box, PE.FRAME_W / 2, PE.FRAME_H / 2)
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
        if blf.dimensions(0, LABEL_UP)[0] + 8 * ui <= w:
            blf.position(0, x0 + 4 * ui, y_top - 12 * ui, 0); blf.draw(0, LABEL_UP)
        tw = blf.dimensions(0, LABEL_ACROSS)[0]
        if tw + 8 * ui <= w:
            blf.position(0, x0 + w - tw - 4 * ui, y_top - h + 5 * ui, 0); blf.draw(0, LABEL_ACROSS)
        if op.is_tube:
            blf.size(0, 11 * ui); blf.color(0, 0.81, 0.81, 0.81, 1.0)
            u = x0 + blf.dimensions(0, NAMES[k])[0] + 4 * ui
            if u <= min(x0 + w, win.move[0]):
                gpu.state.blend_set('ALPHA')                        # (a plate: at the top of the view the name lies over Blender's own text)
                sh.uniform_float('color', BG); batch_for_shader(sh, 'TRI_FAN', {'pos': [(x0, y_top), (u, y_top), (u, win.rect[3]), (x0, win.rect[3])]}).draw(sh)
                blf.position(0, x0, y_top + 6 * ui, 0); blf.draw(0, NAMES[k])
    for bounds, label in ((win.move, 'Move'), (win.close, '×')):
        x, y, u, v = bounds
        hot = (op.window_drag and bounds == win.move) or (op.mouse and PE.contains(bounds, *op.mouse))
        gpu.state.blend_set('ALPHA')
        sh.uniform_float('color', LINE if hot else BG)
        batch_for_shader(sh, 'TRI_FAN', {'pos': [(x, y), (u, y), (u, v), (x, v)]}).draw(sh)
        blf.size(0, (11 if label == 'Move' else 15) * ui)
        tw, th = blf.dimensions(0, label)
        if tw > u - x - 2 * ui:
            blf.size(0, 11 * ui * (u - x - 2 * ui) / tw)
            tw, th = blf.dimensions(0, label)
        blf.color(0, *(BG if hot else SEL_RING))
        blf.position(0, (x + u - tw) / 2, (y + v - th) / 2, 0); blf.draw(0, label)
    gpu.state.blend_set('ALPHA')
    if op.box and op.box['active']:
        x, y = op.box['m0']; u, v = op.mouse
        rect = [(x, y), (u, y), (u, v), (x, v)]
        sh.uniform_float('color', (0.42, 0.68, 1.0, 0.18))
        batch_for_shader(sh, 'TRI_FAN', {'pos': rect}).draw(sh)
        polyline2d(region, [*rect, rect[0]], SEL_RING, lw, smooth=False)
    elif op.mode == 'BRUSH' and op.mouse is not None and not op.window_drag:
        from .brush import circle_points, CIRCLE_PX
        x, y = op.adjust['m0'] if op.adjust else op.mouse
        if op.stroke or op.adjust or (not _button(win, op.mouse) and not brush.over_ui_at(ctx.area, region, region.x + x, region.y + y)):
            r = BRUSH['radius'] * win.s; width = CIRCLE_PX * lw
            fade = 1 if op.stroke or op.adjust or PE.nearest_frame(boxes, x, y, r) is not None else 0.4
            polyline2d(region, circle_points(x, y, r), (1, 1, 1, 0.95 if op.stroke else 0.75 * fade), width)
            polyline2d(region, circle_points(x, y, max(2, r * BRUSH['hardness'])), (1, 1, 1, 0.35 * fade), width)
            if op.adjust and op.adjust['what'] == 'radius':
                polyline2d(region, circle_points(x, y, op.adjust['old'] * win.s), (1, 1, 1, 0.5), max(1, width / 2))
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
            m, _w = TB.rebuildTube(session.get_project(root), preview, nr=TB.TUBE_NR)  # fork.40: fixed wire ring count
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
