# SPDX-License-Identifier: GPL-3.0-or-later
"""Interactive Rotate Junction. Only confirmation commits the preview."""
import bpy
from bpy.props import IntProperty

from ..core import junction_preview as JP, patchtool, weld
from . import draw, errorlog, live, owner, pick, select, session, state

DRAW = 'junction_preview'
KEYS = ((('Wheel',), 'Change pair'), (('LMB', 'Enter'), 'Confirm'), (('Esc', 'RMB'), 'Cancel'))


def _draw(op):
    ctx = bpy.context
    try:
        if not ctx.area or ctx.area.as_pointer() != op.area_ptr or not ctx.region_data or not draw.overlays_on(ctx):
            return
        root = bpy.data.objects.get(op.root_name)
        if root is None:
            return
        project = pick.region_projector(ctx.region, ctx.region_data, root.matrix_world)
        pair = op.choices[op.index][1]
        for neighbor, points in op.lines:
            active = pair and neighbor in pair
            color = (0.08, 0.95, 1, 1) if active else (1, 0.35, 0.05, 1)
            strip = []
            for point in points:
                p = project(point)
                if p and -1 <= p[2] <= 1:
                    strip.append(p)
                else:
                    if len(strip) > 1:
                        draw.polyline2d(ctx.region, strip, color, 4 * pick.line_scale(ctx))
                    strip = []
            if len(strip) > 1:
                draw.polyline2d(ctx.region, strip, color, 4 * pick.line_scale(ctx))
    except ReferenceError:
        state.remove(DRAW)


class HAIRMESH_OT_junction_preview(bpy.types.Operator):
    """Wheel through smooth directions, click or Enter to accept, Esc or right-click to cancel"""
    bl_idname = 'hairmesh.junction_preview'
    bl_label = 'Junction Preview'
    bl_options = {'UNDO'}

    anchor: IntProperty(name='Anchor', description='The shared anchor of the junction (-1: the last selected one)', default=-1, options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        from .patch_tool import _view3d
        return (not state.has(DRAW) and owner.visible(context) and session.find_root(context) is not None
                and _view3d(context) is not None)

    def invoke(self, context, event):
        from .patch_tool import _view3d
        root, P, sel = select.current(context)
        a = P.anchors.get(self.anchor if self.anchor >= 0 else sel.last_anchor) if P else None
        self.choices = JP.choices(P, a) if a else []
        if len(self.choices) < 2:
            self.report({'INFO'}, 'Select a junction with at least three directions')
            return {'CANCELLED'}
        self.P, self.a, self.index = P, a, 0
        self.root_name = root.name
        self.text_key = session._sha(session._text_of(root) or '')
        area = _view3d(context)
        self.area_ptr = area.as_pointer()
        self.window_ptr = context.window.as_pointer()
        self.popup = getattr(context, 'region_popup', None)
        self.done = False
        self.original = tuple(a.pass_) if a.pass_ else None
        if self.original != self.choices[0][1]:
            # An old direct choice may include a closed direction. Preview Automatic instead.
            weld.setPass(P, a, None)
            live.update(context, root, commit=False)
        self._show(area)
        state.add(DRAW, bpy.types.SpaceView3D, _draw, (self,))
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _show(self, area):
        self.lines = list(JP.segments(self.P, self.a))
        self.rev = self.P.rev
        label, pair = self.choices[self.index]
        ids = f' ({pair[0]} ↔ {pair[1]})' if pair else ''
        live.header(area, f'Junction {self.index + 1}/{len(self.choices)}   {label}{ids}', KEYS)
        area.tag_redraw()

    def _area(self, context):
        for window in context.window_manager.windows:
            if window.as_pointer() == self.window_ptr:
                return next((area for area in window.screen.areas if area.as_pointer() == self.area_ptr
                             and area.type == 'VIEW_3D'), None)
        return None

    def _end(self, context):
        self.done = True
        state.remove(DRAW)
        area = self._area(context)
        if area:
            live.header(area, None)
            area.tag_redraw()
        else:
            live.modal_keys.clear(context)

    def cancel(self, context):
        if self.done:
            return
        try:
            root = bpy.data.objects.get(self.root_name)
            if root and session.is_root(root):
                if session.get_project(root) is self.P:
                    if JP.restore(self.P, self.a, self.original, self.choices[self.index][1]):
                        if session._sha(session._text_of(root) or '') != self.text_key:
                            session.save_project(root, self.P)
                live.update(context, root, commit=False)
        except Exception:
            errorlog.record('junction preview: restore')
        finally:
            self._end(context)

    def modal(self, context, event):
        try:
            return _step(self, context, event)
        except Exception:
            errorlog.record('modal: junction preview')
            self.cancel(context)
            return {'CANCELLED'}


def _step(op, context, event):
    from . import brush
    from .patch_tool import _region_at
    area = op._area(context)
    root = bpy.data.objects.get(op.root_name)
    if (not area or not context.window or context.window.as_pointer() != op.window_ptr
            or root is None or session.find_root(context) != root or session.get_project(root) is not op.P
            or op.P.rev != op.rev or op.P.anchors.get(op.a.id) is not op.a
            or tuple(op.a.pass_ or ()) != (op.choices[op.index][1] or ())
            or session._sha(session._text_of(root) or '') != op.text_key
            or (event.value == 'PRESS' and event.type in {'ESC', 'RIGHTMOUSE'})):
        op.cancel(context)
        return {'CANCELLED'}
    if event.type in patchtool.NAV or event.type.startswith(('TIMER', 'NDOF')):
        return {'PASS_THROUGH'}
    if event.type not in {'RET', 'NUMPAD_ENTER'}:
        x, y = event.mouse_x, event.mouse_y
        region = _region_at(area, x, y)
        if not region or brush.over_ui_at(area, region, x, y) or brush.over_popup(op, context, x, y):
            return {'PASS_THROUGH'}
    if event.value == 'PRESS':
        if event.type in {'WHEELUPMOUSE', 'WHEELDOWNMOUSE'}:
            op.index = (op.index + (1 if event.type == 'WHEELUPMOUSE' else -1)) % len(op.choices)
            weld.setPass(op.P, op.a, op.choices[op.index][1])
            live.update(context, root, commit=False)
            op._show(area)
        elif event.type in {'LEFTMOUSE', 'RET', 'NUMPAD_ENTER'}:
            if op.choices[op.index][1] == op.original:
                op._end(context)
                return {'CANCELLED'}
            result = select.commit(context, root, op.P, None, op.report, 'Junction rotated')
            op._end(context)
            return result
    return {'RUNNING_MODAL'}
