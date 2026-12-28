# SPDX-License-Identifier: GPL-3.0-or-later
"""Fork (fork.30): drag a HairMesh Outliner row onto a group. A toggle sees the press, an operator button only
the release. Draw away the pressed toggle before letting Blender see any moves, or it starts toggling whole rows."""
import json
import time
from math import dist

import bpy
from bpy.props import BoolVectorProperty

from ..core import outliner as OL
from ..core.outliner import NOWHERE
from . import modal_keys, pick, pointer, select, session

_SIZE = 32                                                          # the limit of a BoolVectorProperty
_PICK = [f'hairmesh_outliner_pick_{i}' for i in range(256)]         # 8192 items
_DROP = [f'hairmesh_outliner_drop_{i}' for i in range(256)]         # (a group takes three buttons and more)
_bases = {key: i * _SIZE for keys in (_PICK, _DROP) for i, key in enumerate(keys)}
_TIP = ('Select this item (Shift adds or takes out; Ctrl on a group selects everything inside it; a double click renames). '
        'Drag it onto a group to move it there, or onto the project row for the root level; a selected row takes the whole selection')
_slots = OL.Slots(len(_PICK) * _SIZE)
_selected = set()
_pressed = None
_foreign = None                                                     # where the press was that Blender drags over our rows
_drag = None


def _button(prop, keys, items, missing):
    if prop is not None:
        wm, key, index = prop
        if isinstance(wm, bpy.types.WindowManager) and key in keys and 0 <= index < _SIZE:
            n = _bases[key] + index
            if n < len(items):
                return items[n]
    return missing


def picked(prop):
    return _button(prop, _PICK, _slots.items, None)


def target(prop):
    return _button(prop, _DROP, _drag.targets, NOWHERE) if _drag is not None else NOWHERE


def _pick_property(key):
    start = _bases[key]

    def get(wm):
        return tuple(i in _selected for i in _slots.items[start:start + _SIZE])

    def set_pick(wm, values):
        global _pressed
        changed = [i for i, (old, new) in enumerate(zip(get(wm), values)) if old != new]
        _pressed = picked((wm, key, changed[0])) if len(changed) == 1 else None

    def update(wm, context):
        global _pressed
        if _pressed is not None:
            try:
                bpy.ops.hairmesh.outliner_drag('INVOKE_DEFAULT')
            finally:
                _pressed = None

    return BoolVectorProperty(name='Select HairMesh Item', description=_TIP, size=_SIZE, get=get, set=set_pick, update=update)


def _drop_property(key):
    start = _bases[key]

    def get(wm):
        d = _drag
        if d is None or d.hover is NOWHERE:
            return (False,) * _SIZE
        return tuple(i < len(d.targets) and d.targets[i] == d.hover for i in range(start, start + _SIZE))

    def set_drop(wm, values):
        pass

    return BoolVectorProperty(name='Move Here', description='Drop the dragged items here', size=_SIZE, get=get, set=set_drop)


def begin_draw(context, popup, sel_items):
    """Only the surface of the press can retire its button or supply drop targets."""
    global _selected
    _selected = set(sel_items)
    d = _drag
    if d is None or d.popup != popup or d.window != context.window:
        return None
    if not popup and (context.region is None or context.region.as_pointer() != d.region):
        return None
    d.targets.clear()
    if d.finishing is not None and d.clean:
        d.pick_drawn = True                                         # the waiting toggle is gone, draw the ordinary list again
        return None
    return d


def pick_button(layout, wm, iid, alive, **kw):
    n = _slots.slot(iid, alive)
    if n is None:
        return False
    layout.prop(wm, _PICK[n // _SIZE], index=n % _SIZE, toggle=True, **kw)
    return True


def drop_button(layout, wm, d, gid, text='', icon='NONE'):
    n = len(d.targets)
    if n >= len(_DROP) * _SIZE:
        layout.label(text=text, icon=icon)
        return
    d.targets.append(gid)
    layout.prop(wm, _DROP[n // _SIZE], index=n % _SIZE, toggle=True, text=text, icon=icon)


def threshold(context):
    from . import ops_select
    return max(ops_select.drag_threshold(context), 0.4 * 20 * pick.ui_scale(context))


def _click(context, event, iid):
    from . import ops_outliner
    rename = ops_outliner.double_click(context, iid, event.shift, event.ctrl)
    return bpy.ops.hairmesh.select_item('EXEC_DEFAULT', True, item=iid, extend=event.shift, contents=event.ctrl, rename=rename)


class _Closed(Exception):
    """The area or the temporary region went away."""


class _Drag:
    def __init__(self, context, event, root, ids, pressed):
        self.root = root.session_uid
        self.ids, self.pressed = ids, pressed
        self.window, self.area, self.workspace = context.window, context.area, context.workspace
        self.rp = context.region_popup
        self.popup = self.rp is not None
        self.region = None if self.popup else context.region.as_pointer()
        self.start = event.mouse_prev_press_x, event.mouse_prev_press_y
        self.limit = threshold(context)
        self.late = event.value == 'RELEASE'                        # the window's eventstate can be ahead of the queue
        self.late_move = False
        self.clean_by = time.monotonic() + 1.0
        self.timer = None
        self.elapsed = 0.0
        self.keys = modal_keys._keys[0]
        self.on = self.clean = self.drawn = self.poked = False
        self.hover = NOWHERE
        self.move_xy = None
        self.confirmed = False
        self.texts, self.targets = [], []
        self.released = None
        self.wait_until = None
        self.moves_after_release = 0
        self.finishing = None
        self.clicked = False
        self.finish_by = None
        self.pick_drawn = False
        self.passed = False

    def tick(self, event):
        if event.type != 'TIMER':
            return False
        if hasattr(event, 'timer'):
            return event.timer == self.timer
        # Where Event doesn't expose the timer, count only advances of our own clock.
        elapsed = self.timer.time_duration
        if elapsed == self.elapsed:
            return False
        self.elapsed = elapsed
        return True

    def surface(self, xy=None, redraw=False, read=False):
        """A pop-up region is safe to read only through the override, even for its bounds and redraw."""
        if self.window.workspace != self.workspace or self.area not in list(self.window.screen.areas):
            raise _Closed
        region = self.rp if self.popup else next((r for r in self.area.regions if r.as_pointer() == self.region), None)
        if region is None:
            raise _Closed
        try:
            where = {} if self.popup else {'area': self.area}       # (a sidebar's region is found only with its area)
            with bpy.context.temp_override(window=self.window, region=region, **where):
                r = bpy.context.region
                if r is None:
                    raise _Closed
                if redraw:
                    if self.popup:
                        r.tag_refresh_ui()
                    r.tag_redraw()
                if xy is not None:
                    x, y = xy
                    inside = r.x <= x < r.x + r.width and r.y <= y < r.y + r.height
                    return inside, bpy.context.property if read and inside and self.drawn else None
        except (ReferenceError, TypeError, ValueError, RuntimeError) as e:
            raise _Closed from e

    def poke(self):
        """Ask for one mouse move under a still pointer. A zero pan in the header leaves the list alone."""
        hdr = next((r for r in self.area.regions if r.type == 'HEADER'), None)
        if hdr is not None:
            with bpy.context.temp_override(window=self.window, area=self.area, region=hdr):
                bpy.ops.view2d.pan('EXEC_DEFAULT', deltax=0, deltay=0)
        self.poked = True

    def show(self, context, gid):
        self.on = True
        self.hover = gid
        root, P, _sel = select.current(context)
        if root is None or root.session_uid != self.root:
            raise _Closed
        self.texts = OL.drag_texts(P, self.ids, gid)
        pointer.ask('outliner', context, 'STOP' if gid is NOWHERE else 'HAND_CLOSED')
        text = next((t for t in self.texts if len(t) <= 60), self.texts[-1])   # (the bar can be scrolled out of sight)
        modal_keys.show(context, ((('Move' if gid is NOWHERE else 'LMB',), text), (('Wheel',), 'Scroll'), (('Esc', 'RMB'), 'Cancel')))
        self.surface(redraw=True)

    def restore(self):
        if self.on:
            self.on = False
            pointer.release('outliner')
            if self.keys is None:
                modal_keys.clear(self)                              # self.workspace is the one whose status bar we took
            else:
                modal_keys.show(self, self.keys)


def _end(context, d):
    global _drag
    if d is not None and _drag is d:
        _drag = None
        d.restore()
        if d.timer is not None:
            try:
                if d.window in list(context.window_manager.windows):
                    context.window_manager.event_timer_remove(d.timer)
            except (ReferenceError, RuntimeError):                  # the window closed or another file loaded
                pass
            d.timer = None


class HAIRMESH_OT_outliner_drag(bpy.types.Operator):
    """Select a row or drag it onto a group"""
    bl_idname = 'hairmesh.outliner_drag'
    bl_label = 'Drag HairMesh Item'
    bl_options = {'INTERNAL'}                                       # select_item or outliner_drop owns the undo step
    _d = None

    def invoke(self, context, event):
        global _drag, _foreign
        if _drag is not None or event.type not in ('LEFTMOUSE', 'RET', 'NUMPAD_ENTER'):
            return {'CANCELLED'}
        if event.type == 'LEFTMOUSE':
            # Blender switches every checkbox that a press on another one is dragged over, our rows among them. The press
            # was elsewhere then; taking the release from it would leave it switching without a button held.
            down = event.mouse_prev_press_x, event.mouse_prev_press_y
            far = dist(down, (event.mouse_x, event.mouse_y)) > threshold(context)
            if far and (event.value != 'RELEASE' or down == _foreign):   # (let go already: a quick click, unless we saw it held)
                _foreign = down
                return {'CANCELLED'}
        iid = _pressed if _pressed is not None else picked(context.property)
        root, P, sel = select.current(context)
        ids = OL.drag_ids(P, sel.items, iid) if P is not None else []
        if not ids:
            return {'CANCELLED'}
        if event.type != 'LEFTMOUSE':
            return _click(context, event, iid)
        self._d = _drag = d = _Drag(context, event, root, ids, iid)
        try:
            d.surface(redraw=True)
            d.timer = context.window_manager.event_timer_add(0.02, window=context.window)
            context.window_manager.modal_handler_add(self)
            return {'RUNNING_MODAL'}
        except _Closed:
            _end(context, d)
            return {'CANCELLED'}
        except Exception:
            _end(context, d)
            raise

    def _finish(self, context, result=None, clicked=False):
        d = self._d
        d.restore()
        d.finishing = result or {'CANCELLED'}
        d.clicked = clicked and d.finishing == {'FINISHED'}
        d.finish_by = time.monotonic() + 0.3 if d.clean else None
        d.surface(redraw=True)
        return {'RUNNING_MODAL'}

    def _finishing(self, context, event, xy, tick, press):
        """Changing the kind of button under a still pointer leaves it inactive until the UI sees a move."""
        d = self._d
        redraw = d.clean and d.finish_by is None
        if redraw:
            d.finish_by = time.monotonic() + 0.3
        d.surface(redraw=redraw)
        expired = d.clean and time.monotonic() >= d.finish_by
        if press and not (expired or d.passed) and d.clicked and dist(xy, d.start) <= 3 * pick.ui_scale(context):
            d.finishing = None                                      # a second press on the spot, with no toggle under it yet
            d.start = xy
            d.pick_drawn = d.passed = d.poked = False
            _root, P, sel = select.current(context)                 # (the first click may have changed the selection)
            d.ids = OL.drag_ids(P, sel.items, d.pressed) if P is not None else []
        elif d.clean:
            if event.value == 'PRESS' or press:
                _end(context, d)
                return d.finishing | {'PASS_THROUGH'}
            if expired or (tick and d.passed):
                _end(context, d)
                return d.finishing
            if d.pick_drawn and event.type == 'MOUSEMOVE':          # every move: the next press needs the row the pointer is on by then
                d.passed = True
                return {'PASS_THROUGH'}
            if tick and d.pick_drawn:
                d.poke()
        return {'RUNNING_MODAL'}

    def _drop(self, context, gid):
        d = self._d
        root = session.find_root(context)
        if root is None or root.session_uid != d.root:
            return self._finish(context)
        d.restore()                                                 # (before it: a slow rebuild leaves its own note in the status bar)
        result = bpy.ops.hairmesh.outliner_drop('EXEC_DEFAULT', True, items=json.dumps(d.ids),
                                               group=-1 if gid is None else gid, with_walls=True)
        return self._finish(context, result)

    def _modal(self, context, event):
        d = self._d
        t, v = event.type, event.value
        xy = event.mouse_x, event.mouse_y
        tick = d.tick(event)
        if not d.clean and time.monotonic() >= d.clean_by:
            _end(context, d)
            d.surface(redraw=True)
            return {'CANCELLED'}
        press = t == 'LEFTMOUSE' and v in ('PRESS', 'DOUBLE_CLICK')
        if d.finishing is not None:
            return self._finishing(context, event, xy, tick, press)
        if t == 'WINDOW_DEACTIVATE' or (t in ('ESC', 'RIGHTMOUSE') and v == 'PRESS'):
            return self._finish(context)
        if press and not d.late:
            return self._finish(context)                            # lost release
        release = t == 'LEFTMOUSE' and v == 'RELEASE'
        move = t == 'MOUSEMOVE'
        if d.late:
            # Pressed and let go within one frame. A move behind it in the queue costs us the release, and where that was:
            # a click, then, never a drag nobody has seen. Reset in the property's menu comes without either.
            d.late_move = d.late_move or move
            if tick or press:
                if not (d.late_move or press):
                    return self._finish(context)
                release = True
        wheel = t in ('WHEELUPMOUSE', 'WHEELDOWNMOUSE', 'WHEELINMOUSE', 'WHEELOUTMOUSE') and not event.ctrl   # (Ctrl+wheel changes the value of a button)
        if not (move or wheel or tick or release):
            return {'RUNNING_MODAL'}
        inside, prop = d.surface(xy, read=tick and not release)
        if release:
            d.late = False
        if not d.on:
            if release:
                root = session.find_root(context)
                if root is None or root.session_uid != d.root:
                    return self._finish(context)
                return self._finish(context, _click(context, event, d.pressed), clicked=True)
            if move and not d.late and dist(xy, d.start) > d.limit:
                d.show(context, NOWHERE)
            return {'RUNNING_MODAL'}

        if d.released is not None:
            far = dist(xy, d.released)
            if not inside or far > d.limit or time.monotonic() >= d.wait_until:
                return self._finish(context)
            if move and d.drawn and d.moves_after_release < 4:
                d.moves_after_release += 1
                return {'PASS_THROUGH'}
            if not tick or not d.drawn:
                return {'RUNNING_MODAL'}
            # The first move can just turn off the old button. Count moves the UI saw, not timer events.
            if d.moves_after_release >= 2:
                gid = target(prop)
                if gid is not NOWHERE and (far <= 2 or gid == d.hover):   # (a hand still moving: the row it was on before and is on after)
                    return self._drop(context, gid)
            if d.moves_after_release >= 4:
                return self._finish(context)
            d.poke()
            return {'RUNNING_MODAL'}

        if release:
            if not inside:
                return self._finish(context)
            # On release Blender can still report the button under the previous move.
            if d.confirmed and xy == d.move_xy and d.hover is not NOWHERE:
                return self._drop(context, d.hover)
            d.released = xy
            d.wait_until = time.monotonic() + 1.0
            if d.drawn:
                d.poke()
        elif tick or not inside:
            if not inside:
                d.move_xy = None
            d.confirmed = tick and xy == d.move_xy
            gid = target(prop)
            if gid != d.hover:
                d.show(context, gid)
            if inside and d.drawn and not d.poked:
                d.poke()
        elif d.drawn:
            d.confirmed = False                                    # a wheel can put a new row under a still pointer too
            if move:
                d.move_xy = xy
                d.poked = True
            return {'PASS_THROUGH'}
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        d = self._d
        if d is None or _drag is not d:
            return {'CANCELLED'}
        try:
            return self._modal(context, event)
        except _Closed:
            _end(context, d)
            return {'CANCELLED'}
        except Exception:
            _end(context, d)
            try:
                d.surface(redraw=True)
            except _Closed:
                pass
            raise

    def cancel(self, context):
        _end(context, self._d)                                      # Blender may already have freed the region


def reset():
    global _slots, _pressed, _foreign
    _end(bpy.context, _drag)
    _foreign = None
    _slots = OL.Slots(len(_PICK) * _SIZE)
    _selected.clear()
    _pressed = None


def register():
    bpy.utils.register_class(HAIRMESH_OT_outliner_drag)
    for key in _PICK:
        setattr(bpy.types.WindowManager, key, _pick_property(key))
    for key in _DROP:
        setattr(bpy.types.WindowManager, key, _drop_property(key))


def unregister():
    reset()
    for key in _PICK + _DROP:
        delattr(bpy.types.WindowManager, key)
    bpy.utils.unregister_class(HAIRMESH_OT_outliner_drag)
