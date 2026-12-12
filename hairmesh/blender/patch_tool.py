# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Riel
# Fork (Nemy131/hairmesh) 1.2.0+fork.16: modal Patch tool operator (interactive create / edit).
"""The modal Patch tool (fork.16): interactive creation and editing of a Patch (core/patches.py). Wheel changes
columns (3 sides: +/-2), Shift+Wheel rows, Ctrl+Wheel bulge (+/-0.05), F flips the winding, LMB on an anchor of the
loop toggles it as a corner (a 2-curve loop starts pending until clicks bring it to 3 or 4 corners), Enter / Space /
RMB confirms in one undo step (select.commit), Esc cancels and reverts without saving. The pure key and step rules
live in core/patchtool.py."""
import bpy

from ..core import curves as CM, edit, patches, patchtool as PT
from . import draw as drawmod, errorlog, live, owner, pick, select, session, state, wording
from .ops_select import PICK_ANCHOR_PX

DRAW = 'patch_tool'
LOOP_DOT_PX = 6.0                                                   # non-corner loop anchors (at 100 %: pick.line_scale)
CORNER_DOT_PX = 10.0                                                # corner anchors (at 100 %: pick.line_scale)
CORNER_RING_PX = 8.0                                                # ring radius around each corner anchor (at 100 %: ui_scale)
CORNER_RING_W = 2.0                                                 # ring line width (at 100 %: pick.line_scale)


def _info(op):
    """fork.18: the current patch's effective counts from the live wall grids."""
    root = bpy.data.objects.get(op.root_name) if op.pt is not None and op.root_name else None
    return live.patch_match_info(root, op.P, op.pt) if root is not None else None


def _region(area):
    return next((r for r in area.regions if r.type == 'WINDOW'), None) if area is not None else None


def _region_at(area, mx, my):
    """fork.16 review C3: the WINDOW region of `area` under the pointer (window pixels): in a Quad View each quadrant is a
    region of its own with its own view (region.data), not the space's region_3d; None off all of them"""
    for r in (area.regions if area is not None else ()):
        if r.type == 'WINDOW' and r.x <= mx < r.x + r.width and r.y <= my < r.y + r.height:
            return r
    return None


def _rv3d(area, region):
    """the view of `region` itself (ops_fill.view_of): a quadrant's own; the space's only where the region has none"""
    return region.data if getattr(region, 'data', None) is not None else area.spaces.active.region_3d


CHANGED = 'Patch tool cancelled: the project changed meanwhile (an undo or another tool)'
SAVED = 'Patch tool cancelled: the project was saved meanwhile; the patch is back as it was'


def _view3d(context):
    """the 3D View to run in: the one of the context (the D pop-up opens over it), else the window's first"""
    if context.area is not None and context.area.type == 'VIEW_3D':
        return context.area
    scr = context.window.screen if context.window is not None else getattr(context, 'screen', None)
    return next((a for a in scr.areas if a.type == 'VIEW_3D'), None) if scr is not None else None


class HAIRMESH_OT_patch_tool(bpy.types.Operator):
    """Make or edit a Patch (quad grid) interactively: wheel columns, Shift+wheel rows, Ctrl+wheel bulge, F flip, click anchors for corners, Enter confirm, Esc cancel"""
    bl_idname = 'hairmesh.patch_tool'
    bl_label = 'HairMesh Patch'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        if state.has(DRAW):
            cls.poll_message_set('Patch tool is already running: Enter confirms, Esc cancels')
            return False
        if not (owner.visible(context) and session.find_root(context) is not None):
            return False
        return _region(_view3d(context)) is not None

    def invoke(self, context, event):
        area = _view3d(context)
        region = _region(area)
        if area is None or region is None:
            self.report({'WARNING'}, 'Open a 3D View to use the Patch tool')
            return {'CANCELLED'}
        root, P, sel = select.current(context)
        if root is None or P is None:
            self.report({'INFO'}, 'No HairMesh project in this scene')
            return {'CANCELLED'}
        CM.rebuild_dirty(P)
        old_sel = sel.copy()
        last = select.last_item(P, sel)
        if last is not None and last.type == 'patch':               # EDIT mode
            lp = patches.patchLoop(P, last)
            if lp is None:
                self.report({'INFO'}, wording.core(patches.NO_LOOP))
                return {'CANCELLED'}
            self.mode = 'EDIT'
            self.pt = last
            self.snap = self.preview = PT.snapshot(last)
            self.loop_ids, self.junction_ids = lp
            self.curves = None
            self.corners = None
        else:
            cs = select.curves_of(P, sel)
            if not cs:
                self.report({'INFO'}, 'Select the curves around a patch, or a patch')
                return {'CANCELLED'}
            info, msg = patches.loopInfo(P, cs)
            if msg:
                self.report({'INFO'}, wording.core(msg))
                return {'CANCELLED'}
            loop_ids, junction_ids = info
            nj = len(junction_ids)
            if nj > 4:
                self.report({'INFO'}, wording.core(patches.BAD_SIDES.format(n=nj)))
                return {'CANCELLED'}
            self.loop_ids = loop_ids
            self.junction_ids = junction_ids
            self.curves = cs
            self.snap = None
            if nj in (3, 4):                                        # NEW mode
                pt, msg = patches.makePatch(P, cs)
                if pt is None:
                    self.report({'INFO'}, wording.core(msg))
                    return {'CANCELLED'}
                self.mode = 'NEW'
                self.pt = pt
                self.corners = None
            else:                                                   # PENDING mode (2-curve loop: needs 3 or 4 corners)
                self.mode = 'PENDING'
                self.pt = None
                self.corners = tuple(junction_ids)
        self.root_name = root.name
        self.P = P
        self.text_key = session._sha(session._text_of(root) or '')   # review C1: what the project text was (_changed)
        self.old_sel = old_sel
        self.area_ptr = area.as_pointer()                           # (never the area itself: it may be freed while the modal runs)
        self.popup = getattr(context, 'region_popup', None)         # (the D that started it: what is over it stays the D's)
        self._done = False
        if self.pt is not None:
            live.update(context, root, commit=False)                # (preview only: never save before confirm)
        state.add(DRAW, bpy.types.SpaceView3D, _draw, (self,))
        context.window_manager.modal_handler_add(self)
        self._say(area)
        return {'RUNNING_MODAL'}

    def _inside(self, context, area, mx, my):
        """the WINDOW region (a Quad View's quadrant: review C3) under the cursor when it is over the viewport itself —
        not over a panel, a header or another area, nor over the D that started the tool (a click there is the D's) —,
        else None"""
        from . import brush
        region = _region_at(area, mx, my)
        if region is None or brush.over_ui_at(area, region, mx, my) or brush.over_popup(self, context, mx, my):
            return None
        return region

    def _changed(self, root):
        """review C1: None while the project is as the tool left it; 'gone' (no root), 'replaced' (another model: an
        undo, a reload) or 'saved' (its text written by something else while the tool ran: a field, a button of the D)"""
        if root is None or not session.is_root(root):
            return 'gone'
        try:
            if session.get_project(root) is not self.P:
                return 'replaced'
            if session._sha(session._text_of(root) or '') != self.text_key:
                return 'saved'
        except Exception:
            return 'gone'
        return None

    def _where(self, context):
        """(area, its WINDOW region), looked up again at every event among the window's areas; None once the area is
        gone (joined, closed, another workspace)"""
        scr = context.window.screen if context.window is not None else getattr(context, 'screen', None)
        a = next((a for a in scr.areas if a.as_pointer() == self.area_ptr), None) if scr is not None else None
        r = _region(a)
        return (a, r) if r is not None else None

    def _say(self, area):
        live.header(area, PT.headerText(self.pt, self.corners, _info(self)), PT.KEYS)
        area.tag_redraw()

    def _revert(self, context):
        """put the model and selection back as invoke found them (no save, no undo step); idempotent. Review C1: a model
        replaced meanwhile (an undo) is not touched; one saved meanwhile (with the tool's half-made state in it) is put
        back and saved again. Returns what _changed said."""
        if getattr(self, '_done', True):
            return None
        self._done = True
        root = bpy.data.objects.get(self.root_name) if getattr(self, 'root_name', None) else None
        how = self._changed(root)
        if how in ('gone', 'replaced'):
            if how == 'replaced':
                try:
                    live.update(context, root)
                except Exception:
                    pass
            return how
        P = getattr(self, 'P', None)
        if P is not None:
            if self.mode == 'NEW' and self.pt is not None:
                edit.deleteItem(P, self.pt.id)
            elif self.mode == 'EDIT' and self.pt is not None and self.snap is not None:
                if P.items.get(self.pt.id) is self.pt:
                    PT.restore(P, self.pt, self.snap, getattr(self, 'preview', None))
        try:
            if getattr(self, 'old_sel', None) is not None and getattr(context, 'scene', None) is not None:
                select.store(context.scene.hairmesh, self.old_sel)
        except Exception:
            pass
        if root is not None and session.is_root(root):
            try:
                if how == 'saved' and P is not None:
                    session.save_project(root, P)                   # (the text holds the half-made patch: write it back as it was)
                    live.update(context, root)
                else:
                    live.update(context, root, commit=False)
            except Exception:
                errorlog.record('patch tool: putting the project back')
        return how

    def _end(self, context):
        state.remove(DRAW)
        w = self._where(context) if getattr(self, 'area_ptr', None) is not None else None
        if w is not None:
            live.header(w[0], None)
            w[0].tag_redraw()
        else:
            live.modal_keys.clear(context)                          # (the area is gone: the status bar alone)

    def _cancel(self, context):
        how = self._revert(context)
        self._end(context)
        self.report({'WARNING'} if how else {'INFO'}, SAVED if how == 'saved' else CHANGED if how else 'Patch cancelled')
        return {'CANCELLED'}

    def cancel(self, context):                                      # (Blender ends the modal: File > New / Open, the window closed)
        self._revert(context)
        self._end(context)

    def modal(self, context, event):
        try:
            return _step(self, context, event)
        except Exception:                                           # (the rule of 06/11/2026: everything reverted, cleaned, logged, cancelled)
            self._revert(context)
            self._end(context)
            errorlog.record('modal: patch tool')
            return {'CANCELLED'}


def _step(op, context, event):
    """fork.16: one event of the Patch modal (a function of the module so tests can drive it directly)"""
    w = op._where(context)
    if w is None:
        op._revert(context)
        op._end(context)
        return {'CANCELLED'}
    area, _first = w
    root = bpy.data.objects.get(op.root_name) if getattr(op, 'root_name', None) else None
    if op._changed(root):                                           # review C1: saved / undone / gone meanwhile: cancel safely
        return op._cancel(context)
    P = op.P
    act = PT.action(event.type, event.value, event.shift, event.ctrl, event.alt)
    if act == 'cancel':                                             # (Esc cancels wherever the cursor is, as ops_mergepick)
        return op._cancel(context)
    region = op._inside(context, area, event.mouse_x, event.mouse_y)
    if region is None:
        return {'PASS_THROUGH'}                                     # (over a panel, a header, another area, the D)
    if act == 'pass':
        return {'PASS_THROUGH'}                                     # (navigation only: ops_draw.NAV_EVENTS, the pointer, timers)
    if act is None or act == 'other':
        return {'RUNNING_MODAL'}                                    # (review C1: no other key or click runs while the tool is open)
    if act in ('cols+', 'cols-', 'rows+', 'rows-', 'bulge+', 'bulge-', 'flip'):
        if op.pt is None:                                           # (ignored while PENDING: no patch yet)
            return {'RUNNING_MODAL'}
        rev0 = P.rev
        info = _info(op)
        msg = PT.apply(P, op.pt, act, fixed=info[2] if info else ())
        if msg:
            op.report({'INFO'}, wording.core(msg))
        elif P.rev != rev0:
            op.preview = PT.snapshot(op.pt, P)
            live.update(context, root, commit=False)
            op._say(area)
        return {'RUNNING_MODAL'}
    if act == 'corner':
        rv3d = _rv3d(area, region)                                  # (review C3: the quadrant's own view)
        if rv3d is None:
            return {'RUNNING_MODAL'}
        x, y = event.mouse_x - region.x, event.mouse_y - region.y
        project = pick.region_projector(region, rv3d, root.matrix_world)
        anchors = [P.anchors[aid] for aid in op.loop_ids if aid in P.anchors]
        a = pick.pick_anchor(anchors, project, x, y, PICK_ANCHOR_PX * pick.ui_scale(context))
        if a is None:
            return {'RUNNING_MODAL'}
        if op.pt is not None:
            ok, msg = patches.toggleCorner(P, op.pt, a.id)
            if not ok:
                op.report({'INFO'}, wording.core(msg))
                return {'RUNNING_MODAL'}
            op.preview = PT.snapshot(op.pt, P)
            live.update(context, root, commit=False)
            op._say(area)
            return {'RUNNING_MODAL'}
        new_corners, msg = patches.toggleCornerIds(op.loop_ids, op.junction_ids, op.corners, a.id, need=False)
        if msg:
            op.report({'INFO'}, wording.core(msg))
            return {'RUNNING_MODAL'}
        if len(new_corners) in (3, 4):
            pt, msg = patches.makePatch(P, op.curves, corners=new_corners)
            if pt is None:
                op.report({'INFO'}, wording.core(msg))
                return {'RUNNING_MODAL'}
            op.pt = pt
            op.mode = 'NEW'
            op.corners = new_corners
            live.update(context, root, commit=False)
        else:
            op.corners = new_corners
        op._say(area)
        return {'RUNNING_MODAL'}
    if act == 'confirm':
        if op.pt is None:
            op.report({'INFO'}, wording.core(patches.CORNER_COUNT))
            return {'RUNNING_MODAL'}
        pt = op.pt
        if op.mode == 'EDIT' and op.snap is not None and PT.snapshot(pt) == op.snap:
            op._done = True                                         # (review C8: nothing changed: no undo step)
            op._end(context)
            op.report({'INFO'}, 'Patch unchanged')
            return {'CANCELLED'}
        op._done = True
        op._end(context)
        info = _info(op)
        rows, cols = info[:2] if info else (pt.rows, pt.cols)
        msg = f'Patch: {len(pt.sides)} sides, {rows} x {cols}'
        keep = op.old_sel.copy()                                    # (review C8: the selection as it was, the patch added last)
        keep.items = [i for i in keep.items if i != pt.id] + [pt.id]
        return select.commit(context, root, P, keep, op.report, msg)
    return {'RUNNING_MODAL'}


def _draw(op):
    """fork.16: POST_PIXEL markers over the 3D View — every anchor of the loop as a small dot and every corner anchor
    highlighted with a larger dot and a ring in the selected-anchor colour"""
    try:
        ctx = bpy.context
        if ctx.area is None or ctx.area.as_pointer() != op.area_ptr or ctx.region is None or ctx.region_data is None:
            return
        if not drawmod.overlays_on(ctx):
            return
        root = bpy.data.objects.get(op.root_name) if getattr(op, 'root_name', None) else None
        P = getattr(op, 'P', None)
        if root is None or P is None:
            return
        project = pick.region_projector(ctx.region, ctx.region_data, root.matrix_world)
        corners = {sd['a0'] for sd in op.pt.sides} if op.pt is not None else set(op.corners or ())
        loop_pts = []
        corner_pts = []
        for aid in op.loop_ids:
            a = P.anchors.get(aid)
            if a is None:
                continue
            s = project(a.pos)
            if s is None or s[2] > 1.0:
                continue
            (corner_pts if aid in corners else loop_pts).append((s[0], s[1]))
        if not loop_pts and not corner_pts:
            return
        import gpu
        from gpu_extras.batch import batch_for_shader
        from .brush import circle_points
        colors = drawmod.sel_colors(ctx)
        lw = pick.line_scale(ctx)
        ui = pick.ui_scale(ctx)
        gpu.state.blend_set('ALPHA')
        try:
            sh = gpu.shader.from_builtin('POINT_UNIFORM_COLOR')
            sh.bind()
            if loop_pts:
                gpu.state.point_size_set(LOOP_DOT_PX * lw)
                sh.uniform_float('color', (*drawmod.CA['normal'], 0.9))
                batch_for_shader(sh, 'POINTS', {'pos': [(x, y, 0.0) for x, y in loop_pts]}).draw(sh)
            if corner_pts:
                col = (*colors['anchor'], 1.0)
                gpu.state.point_size_set(CORNER_DOT_PX * lw)
                sh.uniform_float('color', col)
                batch_for_shader(sh, 'POINTS', {'pos': [(x, y, 0.0) for x, y in corner_pts]}).draw(sh)
                r = CORNER_RING_PX * ui
                for x, y in corner_pts:
                    drawmod.polyline2d(ctx.region, circle_points(x, y, r, 24), col, CORNER_RING_W * lw)
        finally:
            gpu.state.point_size_set(1.0)
            gpu.state.blend_set('NONE')
    except ReferenceError:                                          # (the operator is gone: a reload)
        state.remove(DRAW)


CLASSES = (HAIRMESH_OT_patch_tool,)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    state.remove(DRAW)
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
