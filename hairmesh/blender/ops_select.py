# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Riel
"""The Select sub-tool (phase 3.3): what the original's pointer handlers do with the cursor tool
(hair-modeler.clean.html:5763-6054) as modal operators of the HairMesh tool, plus Backspace, B and C.

  LMB (hairmesh.select)         on an anchor: select it (Shift adds, Ctrl toggles) and drag the selected anchors on
                                the plane facing the camera through it (or, with the "Drag on Head" option of this
                                port, over the head surface under the cursor); Shift while dragging one anchor
                                slides it along the curve under the cursor (snapDragToCurve). On a curve: select it
                                (Shift toggles). Ctrl in the empty: paint the selection of the curves the stroke
                                crosses (a welded trunk goes together), under a blue disc that follows the cursor
                                (ours). Empty: a box over the anchors; a click clears. On a live wall (3.8d, ours: the
                                original selects it on the press and a drag does nothing): nothing yet — past Blender's
                                drag threshold the box starts, as from the empty space; released before, the wall is
                                selected.
  double LMB (hairmesh.select_curve_anchors)  on a curve (3.8d, ours: the original has no double click in Select): the
                                curve selected as an item becomes all its anchors (the last = the end nearest the click);
                                its anchors all selected become the curve again; Shift adds its anchors to the selection.
  RMB (hairmesh.insert_anchor)  on a curve: a new anchor at that point, into every curve welded along the segment,
                                dragged right away; elsewhere the event passes (Blender's context menu).
  B + LMB (hairmesh.smooth_drag) the smoothness of the selected anchors, 200 px = 100 %.
  Backspace (hairmesh.delete_selected)  the selected anchors (with or without keeping the shape), else the items;
  X (hairmesh.delete_ask, after a question) and Delete (hairmesh.delete_now) the same, contextual (4.4).
  C (hairmesh.select_circle)    the Circle Select of this port over anchors and curves.

The geometry is the core's (edit.py); the viewport only supplies rays, the camera direction and the projector, as the
Draw sub-tool does. Every operator has a non-modal form with properties for the tests (blender -b has no viewport):
anchor / curve / deselect_all, delta, curve + sample + t, value, keep_shape. Whoever changes the model ends with
session.save_project (one undo step, the original's commit) and live.update (the preview rebuilt inside the same undo
step; live.schedule, the debounced timer, only follows the moves of a drag)."""
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Any
from math import ceil, hypot

import bpy
from bpy.props import BoolProperty, FloatProperty, FloatVectorProperty, IntProperty

from ..core import crowntool as CT, curves as CM, edit, effects, guidetool as GT, handleedit as HE, handlefollow as HF, ownslide as OS, weld as W
from ..core.selection import Selection
from ..core.vec3 import V3
from . import draw as drawmod, handles as handlesmod, live, modal_keys, owner, pick, pointer, select, session, slow, ops_strand, strands  # fork.36:
from .coords import f32
from .ops_draw import NAV_EVENTS, head_visible, model_cam, model_ray
from .ops_gizmo import FOLLOW_DESCRIPTION, execute_mover, follow_attachment

PICK_ANCHOR_PX = 10                                                 # pickAnchor (8426)
PICK_CURVE_PX = 7                                                   # pickCurve (8432)
BOX_MIN_PX = 3                                                      # a marquee no bigger than this is a click (6050)
PAINT_STEP_PX = 4                                                   # paintSel samples the stroke every 4 px (5857)
PAINT_CURSOR_PX = PICK_CURVE_PX                                     # the blue disc of the paint stroke shows the pick radius (an addition of this port)
CIRCLE_STEP_PX = 5                                                  # the wheel changes the Circle Select radius by this
DRAG_HEADER = 'HairMesh: Moving Anchor(s)'
FOLLOW_HEADER = 'HairMesh: Following the Head'
NO_HEAD_HEADER = 'HairMesh: Moving Anchor(s), No Head Shown'
DRAG_KEYS = ((('Shift',), 'Slide Along Curve'), (('Ctrl',), 'Slide Along Its Own Curve'), (('Alt',), 'Follow Head Surface'), (('Esc',), 'Cancel'))   # (fork: Ctrl on one or more anchors)
NO_HEAD_KEYS = (DRAG_KEYS[0], DRAG_KEYS[1], DRAG_KEYS[3])           # (Alt has no head to follow)
OWN_HEADER = 'HairMesh: Sliding Along Its Own Curve'                # (fork: Ctrl while dragging anchors, core/ownslide.py)
OWN_NONE = 'HairMesh: This Anchor Cannot Slide Along Its Own Curve'
OWN_NONE_MANY = 'HairMesh: None of These Anchors Can Slide Along Their Own Curves'
OWN_SWITCH_PX = 6                                                   # fork: another curve through the anchor takes over when nearer by this (as snap_drag_to_curve)
SLIDE_KEYS = ((('LMB Drag',), 'Slide Along the Connector'), (('Ctrl',), 'Click: Detach'), (('Esc',), 'Cancel'))
SLIDE_KEYS_CURVE = ((('LMB Drag',), 'Slide Along the Curve'), (('Ctrl',), 'Click: Detach'), (('Esc',), 'Cancel'))   # (lot 1.4c: an end attached to any curve)
SMOOTH_KEYS = ((('B + LMB Drag',), 'Smoothness'), (('B',), 'Release: Confirm'))
CIRCLE_KEYS = ((('LMB',), 'Select'), (('Shift', 'LMB'), 'Deselect'), (('Wheel', '+', '-'), 'Radius'), (('MMB',), 'Navigate'), (('RMB', 'Esc'), 'Exit'))
HANDLE_HEADER = 'HairMesh: Moving the Handle (Aligned)'            # fork: a Bezier handle of a selected anchor (core/handleedit.py)
HANDLE_CORNER = 'HairMesh: Moving the Handle (Corner: This Side Only)'
HANDLE_KEYS = ((('Shift',), 'Corner: This Side Only'), (('Esc',), 'Cancel'))
CURVE_CLICK = None                                                  # the first click of a double click on a curve (3.8d): {'curve', 'before', 'xy', 'root', 't'}


def is_box(view, bx0, by0, bx1, by1):
    """whether a marquee from (bx0, by0) to (bx1, by1) boxes, or is a click (BOX_MIN_PX at the interface's Resolution
    Scale, as the clicks' other thresholds)"""
    m = view.px(BOX_MIN_PX)
    return bx1 - bx0 > m or by1 - by0 > m


DOUBLE_PX = 6                                                       # the second click this near the first (Blender pairs presses close together)


def drag_threshold(context):
    """Blender's drag threshold for the mouse (Preferences > Input > Drag Threshold, in pixels, scaled with the UI as
    WM_event_drag_threshold does)"""
    try:
        px = context.preferences.inputs.drag_threshold_mouse
    except AttributeError:
        px = 3
    return px * pick.ui_scale(context)


def curve_anchor_ids(c, nearest_last=None):
    """the anchor ids of curve c, once each, the end nearest to `nearest_last` (an anchor) last"""
    ids = list(dict.fromkeys(a.id for a in c.anchors))
    if nearest_last is not None and ids and nearest_last == ids[0]:
        ids.reverse()
    return ids


def double_click_selection(before, c, near, extend):
    """the selection after a double click on curve c (3.8d): `before` = the selection before the first click, `near`
    = the id of the end anchor nearest the click; Shift (`extend`) adds the curve's anchors; else the curve's anchors,
    or, when they were all selected already, the curve itself"""
    ids = curve_anchor_ids(c, near)
    if extend:
        drop = set(ids)
        return Selection([], [*[a for a in before.anchors if a not in drop], *ids])
    if before.anchors and set(ids) <= set(before.anchors):
        return Selection([c.ring or c.id], [])
    return Selection([], ids)


class View:
    """What an operator needs of the 3D View it runs in: the root and its model, the projector (toScreen) and the
    ray / camera conversions in the model's space. View.of(context) is None outside a 3D View region or without a
    project."""

    def __init__(self, context, root):
        self.context = context
        self.root = root
        self.P = session.get_project(root)
        self.region = context.region
        self.rv3d = context.region_data
        self.project = pick.region_projector(self.region, self.rv3d, root.matrix_world)
        self.ui = pick.ui_scale(context)

    @classmethod
    def of(cls, context):
        if context.area is None or context.area.type != 'VIEW_3D' or context.region is None or context.region_data is None:
            return None
        root = session.find_root(context)
        if root is None:
            return None
        try:
            return cls(context, root)
        except Exception:
            return None

    def ray(self, event):
        return model_ray(self.root, self.region, self.rv3d, (event.mouse_region_x, event.mouse_region_y))

    def cam(self):
        return model_cam(self.root, self.rv3d)[0]

    def px(self, n):
        return n * self.ui

    def anchors(self, sel):
        """S.anchorList: the anchors shown and pickable (the anchors of the curves a group's mode hides go with them, 1381)"""
        from ..core import groups as G
        shown = G.shownCurves(self.P, sel.items, sel.anchors, None, None, drawmod.snap_curve)[0]   # (rebuildAnchors: the mode's curves, a service curve's anchors too)
        return edit.anchorList(self.P, sel.items, sel.anchors, shown={c.id for c in shown})

    def curves(self):
        """the curves pickCurve sees: hair curves that are visible and drawn (c.obj.visible, syncVisuals 11952):
        with 2+ anchors, shown by their group's mode (groups.shownCurves; a selected group is part of S.sel since
        15/10/2026, U1; the curve an anchor slides along shows anyway)"""
        from ..core import groups as G
        if not pick.curves_shown(self.P):                           # (the Display's Curves off: pickCurve returns null, 8433)
            return []
        sel = select.load(self.context.scene.hairmesh)
        return G.visibleCurves(G.shownCurves(self.P, sel.items, sel.anchors, None, None, drawmod.snap_curve)[0], sel.items)   # (a service curve only while selected, 16484)

    def occluder(self, depth=0.002):
        """`occluded(point)` for snap_drag_to_curve: the head (as the original raycasts it) hides the point when its
        hit on the ray from the camera through the point's pixel comes first (5729-5733), by more than `depth` of the
        head's scale (the original's 0.2 %; the release of a dragged end asks its own, ops_gizmo.SIGHT_DEPTH); None
        without a head"""
        P = self.P
        if P.head is None or not P.head.visible or not head_visible(self.root) or edit.head_trimesh(P) is None:
            return None
        if pick.blender_xray(self.context):                         # Blender's X-Ray (3.8c): the head hides nothing
            return None

        def occluded(point):
            s = self.project(point)
            if s is None:
                return False
            ray = model_ray(self.root, self.region, self.rv3d, (s[0], s[1]))
            hit = edit.pickHead(P, ray)
            return hit is not None and hit['distance'] < ray.origin.distanceTo(point) - depth * P.S.scale
        return occluded


def _finish_edit(context, root, P, report=None, msg=None):
    session.save_project(root, P)                                   # the original's commit(): one undo step
    live.update(context, root)                                      # the preview inside the operator's own undo step
    select.redraw(context)
    if report is not None and msg:
        report({'INFO'}, msg)
    return {'FINISHED'}


class _AnchorDragMixin:
    """The anchor drag (startAnchorDrag 5756, the 'anchor' case of pointermove 5912-5922 and pointerup 5996-6000),
    shared by Select (LMB on an anchor) and Insert Anchor (RMB on a curve). While one anchor is dragged the anchor
    it would weld into is found (findWeldCandidate, magenta); on release checkWeld opens the weld pie (ops_weld),
    unless the drag was a slide or a cancel."""

    if TYPE_CHECKING:                                               # (the operator's own, from bpy.types.Operator)
        report: Callable[..., Any]

    def _drag_start(self, context, event, anchors, ref):
        v = self.view; P = v.P
        self.mover = HF.mover(P, context.window_manager.hairmesh_brush.brush_follow)
        self.drag = edit.startAnchorDrag(anchors, v.ray(event), v.cam(), ref)
        self.starts0 = [a.pos.clone() for a in anchors]             # for Esc (the snap release rewrites drag.starts)
        self.weld_pool = None                                       # (S.anchorList for findWeldCandidate, kept through the drag: _find_weld)
        self.sync0 = CT.syncSnapshot(P)                             # (4.3: what the crown's frame step moves during the drag — the pairs, the attached anchors)
        self.occluded = v.occluder()
        # the "Drag on Head" option (ours): only with a head that is shown, as the Draw tool's placePoint sees it
        self.on_head = bool(context.scene.hairmesh.drag_on_head and P.head is not None and P.head.visible and head_visible(v.root)
                            and edit.head_trimesh(P) is not None)
        self.nearest = None                                         # (lot 4.7b item 6: the head's BVH at the first Alt)
        self.head_ok = P.head is not None and P.head.visible and head_visible(v.root)
        self.own = None; self.own_snaps = []                        # fork: the slide along its own curve (Ctrl) and what Esc puts back of it
        self.own_armed = not event.ctrl                             # (fork: a Ctrl held at the press is the click's — toggle, unweld —: let go first)
        context.window_manager.modal_handler_add(self)
        live.header(context.area, DRAG_HEADER, DRAG_KEYS if self.head_ok else NO_HEAD_KEYS)
        return {'RUNNING_MODAL'}

    def _drag_move(self, context, event, alt=None, ctrl=None):
        v = self.view; P = v.P; d = self.drag; ray = v.ray(event)
        alt = event.alt if alt is None else alt
        ctrl = event.ctrl if ctrl is None else ctrl
        if alt and getattr(self, 'nearest', None) is None and getattr(self, 'head_ok', False):
            self.nearest = pick.head_nearest(P)
        if not ctrl:                                                # (fork: before Shift's slide, which returns early)
            if getattr(self, 'own_no', False):
                live.header(context.area, DRAG_HEADER)              # (the refusal's notice goes with the Ctrl)
            self.own_no = False; self.own_armed = True              # (refused while Ctrl stays down: asked again at the next Ctrl)
        if event.shift and len(d.list) == 1:
            r = pick.snap_drag_to_curve(P, d.list[0], v.project, event.mouse_region_x, event.mouse_region_y, d.snap, self.occluded)
            if r is not None:
                c, point = r
                if getattr(self, 'own', None) is not None:
                    self._own_off(context, ray)                     # (fork: Shift wins over Ctrl)
                if c.id != d.snap:
                    live.header(context.area, f'HairMesh: Sliding Along {c.name}')
                    drawmod.snap_curve = c.id
                edit.dragSnap(P, d, c, point)
                drawmod.weld_cand = None                            # (5912: no weld candidate while sliding — none is looked for)
                self._after_move(context, weld=False)
                return
        if d.snap is not None:                                      # Shift released: free again from here, no jump
            edit.dragSnapRelease(d, ray); drawmod.snap_curve = None
            live.header(context.area, DRAG_HEADER)
        # fork: Ctrl, read during the drag (a Ctrl + click is the selection's), slides the anchor along its own curve
        # (several anchors: each along its own, core/ownslide.py), the curve keeping its shape; let go: free again from there, the shape kept
        if ctrl and len(d.list) == 1 and getattr(self, 'own_armed', True) and not getattr(self, 'own_no', False) and self._own_move(context, event):
            return
        if ctrl and len(d.list) >= 2 and getattr(self, 'own_armed', True) and not getattr(self, 'own_no', False) and self._own_move_many(context, event):
            return
        if getattr(self, 'own', None) is not None:
            self._own_off(context, ray)
        # lot 4.7b item 6 (ours, the owner's request): Alt, read during the drag (an Alt + click is Blender's), slides the
        # anchors over the head, each keeping the distance it had when Alt went down; let go: free again from there
        follow = alt and getattr(self, 'nearest', None) is not None
        if follow and d.follow is None:
            d.follow = edit.surfaceDists(d.list, self.nearest)
            live.header(context.area, FOLLOW_HEADER)
        elif not follow and d.follow is not None:
            edit.dragRebase(d, ray); d.follow = None                # (no jump: the plane drag from where they are)
            live.header(context.area, DRAG_HEADER)
        elif alt and getattr(self, 'nearest', None) is None:
            live.header(context.area, NO_HEAD_HEADER)
        if follow:
            if d.on_head:
                edit.dragRebase(d, ray)                             # ("Drag on Head" gives way while Alt is down)
            edit.dragAnchors(P, d, ray)
            edit.followSurface(P, d.list, d.follow, self.nearest)
            self._after_move(context)
            return
        if self.on_head:
            if edit.dragOnHead(P, d, ray):                          # over the head: the anchors sit on it
                self._after_move(context)
                return
            if d.on_head:                                           # off the head: back to the view plane from where they are, no jump
                edit.dragRebase(d, ray)
        edit.dragAnchors(P, d, ray)
        self._after_move(context)

    def _after_move(self, context, weld=True, attach=True):
        from .ops_gizmo import attach_drag_end, attach_preview, end_preview_clear, slide_held
        if self.drag.snap is None:
            slide_held(self.view, self.view.P, self.drag.list)      # (an attached end slides along its curve, or comes off)
        mover = self.mover if self.own is None else None
        if mover:
            mover.step(self.drag.list)
        if weld:
            self._find_weld(context)
        if attach:
            attach_preview(self.view, self.view.P, self.drag.list)  # (4.4: every crown's connectors, the curve under the end and the Attach dot)
        else:
            end_preview_clear(); attach_drag_end()                  # (fork: sliding along its own curve, the release neither attaches nor welds: no hint)
        live.schedule(self.view.root.name, on_moved=mover.step if mover else None)
        context.area.tag_redraw()

    # ---- fork: sliding the anchor along its own curve (Ctrl) ----
    def _ctrl_key(self, context, event):
        """Ctrl pressed or let go during the drag: pressed, the slide starts at once; let go while sliding, free again
        from there. Let go with nothing slid (the Ctrl of a Ctrl+click, let go before the button): no move at all, the
        next Ctrl slides."""
        if event.value == 'PRESS':
            if getattr(self, 'own_armed', True):
                self._drag_move(context, event, ctrl=True)
            return
        own = getattr(self, 'own', None)
        if own is None or not own['moved']:
            if own is not None:
                self._own_off(context, self.view.ray(event))       # (slid nowhere: the plane drag as it was)
            if getattr(self, 'own_no', False):
                live.header(context.area, DRAG_HEADER)
            self.own_no = False; self.own_armed = True
            return
        self._drag_move(context, event, ctrl=False)

    def _own_move(self, context, event):
        """Ctrl down with one anchor dragged: on its first move every window the anchor may slide in is kept (one per
        curve through it, a welded trunk once: ownslide.windows); the window nearest the cursor on screen takes the
        anchor (another one only when nearer by OWN_SWITCH_PX, and then from where Ctrl found it). False when the
        anchor cannot slide (an attached end, a disc's point, a crown's curve...): the drag goes on as without Ctrl."""
        v = self.view; P = v.P; d = self.drag; a = d.list[0]
        x, y = event.mouse_region_x, event.mouse_region_y
        if self.own is None:
            CM.rebuild_dirty(P)                                     # (the windows read the curves as drawn now)
            ws = OS.open_windows(P, a)                              # (all of them before any moves: each from the shape Ctrl found)
            if not ws:
                self.own_no = True
                live.header(context.area, OWN_NONE)
                return False
            self.own_snaps.extend(w.snap for w in ws)
            if d.follow is not None:
                d.follow = None                                     # (Alt's distances: taken again when Ctrl goes up)
            self.own = {'ws': ws, 'cur': None, 'pos0': a.pos.clone(), 's': None, 'moved': False}
        own = self.own; best = None; cur = None
        for w in own['ws']:
            here = own['s'] if w is own['cur'] and own['s'] is not None else w.s0
            r = OS.s_from_screen(w, v.project, x, y, prefer=here)   # (seen end on: where the anchor is)
            if r is None:
                continue
            if best is None or r[1] < best[1][1]:
                best = (w, r)
            if w is own['cur']:
                cur = (w, r)
        if best is None:
            return True                                             # (the window off the screen: the anchor stays)
        if cur is not None and cur[1][1] <= best[1][1] + v.px(OWN_SWITCH_PX):
            best = cur
        w, (s, _px) = best
        if w is not own['cur']:
            if own['cur'] is not None:                              # another curve through the anchor: from where Ctrl found it
                OS.restore(P, own['cur'].snap); a.pos.copy(own['pos0'])
            own['cur'] = w
            drawmod.snap_curve = w.host.id
            live.header(context.area, f'{OWN_HEADER}: {w.host.name}')
        own['s'] = OS.place(P, w, s)
        if own['s'] != w.s0 or own['moved']:
            d.moved = True; own['moved'] = True                     # (a Ctrl pressed and let go where the anchor is: no move)
        drawmod.weld_cand = None                                    # (as the Shift slide: no weld candidate)
        self._after_move(context, weld=False, attach=False)
        return True

    def _own_move_many(self, context, event):
        """(fork: several anchors) each follows the mouse displacement from Ctrl, picking its own window"""
        v = self.view; P = v.P; d = self.drag
        x, y = event.mouse_region_x, event.mouse_region_y
        if self.own is None:
            CM.rebuild_dirty(P)
            G = OS.open_group(P, d.list)
            if G is None:
                self.own_no = True
                live.header(context.area, OWN_NONE_MANY)
                return False
            self.own_snaps.extend(G.snaps)
            d.follow = None
            self.own = {'group': G, 'm0': (x, y), 'moved': False}
            live.header(context.area, f'{OWN_HEADER}: {len(G.moving)} of {len(d.list)} Anchors')
        own = self.own; G = own['group']; x0, y0 = own['m0']
        choices = {}
        for a in G.moving:
            i = a.id; p = v.project(G.pos0[i])
            if p is None:
                continue                                            # (behind the camera: keep the last pick)
            tx, ty = p[0] + (x - x0), p[1] + (y - y0)
            best = cur = None
            for w in G.ws[i]:
                here = G.last[i][1] if w is G.cur.get(i) else w.s0
                r = OS.s_from_screen(w, v.project, tx, ty, prefer=here)
                if r is None:
                    continue
                if best is None or r[1] < best[1][1]:
                    best = (w, r)
                if w is G.cur.get(i):
                    cur = (w, r)
            if best is not None:
                if cur is not None and cur[1][1] <= best[1][1] + v.px(OWN_SWITCH_PX):
                    best = cur
                choices[i] = (best[0], best[1][0])
        used = OS.place_group(P, G, choices)
        if own['moved'] or any(s is not None and s != G.cur[i].s0 for i, s in used.items()):
            d.moved = True; own['moved'] = True
        drawmod.snap_curve = None; drawmod.weld_cand = None
        self._after_move(context, weld=False, attach=False)
        return True

    def _own_off(self, context, ray):
        """Ctrl let go (or Shift took over): the anchor and the handles stay as slid, the plane drag restarts from there"""
        self.own = None; drawmod.snap_curve = None
        edit.dragRebase(self.drag, ray)
        if self.mover:
            self.mover.rebase()
        live.header(context.area, DRAG_HEADER)

    def _find_weld(self, context):
        # S.weldCand = drag.list.length === 1 ? findWeldCandidate(drag.list[0]) : null (5921)
        v = self.view; d = self.drag
        cand = None
        if len(d.list) == 1:
            pool = getattr(self, 'weld_pool', None)
            if pool is None or pool[0] != drawmod.snap_curve:       # (no item, selection or group mode changes in a drag: the anchors shown stay, lot 4.7b item 5)
                sel = select.load(context.scene.hairmesh).prune(v.P)
                from .ops_gizmo import drag_weld_pool
                pool = self.weld_pool = (drawmod.snap_curve, drag_weld_pool(v, v.P, sel, d.list))
            from .ops_gizmo import find_weld
            cand = find_weld(v, v.P, d.list[0], pool[1])
        drawmod.weld_cand = cand.id if cand is not None else None
        return cand

    def _drag_end(self, context, cancel=False):
        d = self.drag; v = self.view; P = v.P
        from .ops_gizmo import attach_drag_end
        attach_drag_end()
        drawmod.snap_curve = None; drawmod.weld_cand = None
        live.header(context.area, None)
        if cancel:
            # Blender's Esc convention (the original has no cancel: a release always commits): back where it started,
            # and an anchor the right button had just inserted goes away again
            if self._drag_restore():
                select.store(context.scene.hairmesh, Selection())
            live.update(context, v.root, commit=False); context.area.tag_redraw()   # back to the preview of the last step, no timer left behind (nothing written: 3.7)
            return {'CANCELLED'}
        attached = None
        own = getattr(self, 'own', None) is not None                # fork: released while sliding along its own curve: it stays on it
        if d.moved and len(d.list) == 1 and not own:
            from .ops_gizmo import release_one
            sel = select.load(context.scene.hairmesh).prune(P)
            attached = release_one(v, P, sel, d.list, self.report)  # (released over a curve: attached before the save, one undo step)
            if attached is not None:
                follow_attachment(v.root, self.mover, d.list)
        if d.moved or d.inserted:
            session.save_project(v.root, P); live.update(context, v.root)
        else:
            live.cancel(v.root.name)                                # a drag that moved nothing: no timer may fire after the operator
        context.area.tag_redraw()
        if d.moved and len(d.list) == 1 and attached is None and not own:
            self._check_weld(context)                               # checkWeld (8797): the pie when another anchor is within 14 px
        return {'FINISHED'}

    def _drag_restore(self):
        """the model as the press found it (Esc, an error, Blender ending the modal): the anchors where they started, the
        crown's frame step undone (an attached end that came off is attached again) and an anchor the right button
        inserted gone. In memory only. Returns whether an inserted anchor went (its selection goes too)."""
        d = self.drag; P = self.view.P
        for snap in reversed(getattr(self, 'own_snaps', ())):      # fork: the handles the slides along its own curve froze, back as they were
            OS.restore(P, snap)
        self.own = None
        for a, s in zip(d.list, self.starts0):
            a.pos.copy(s)
        if self.mover:
            self.mover.restore()
        CT.syncRestore(P, self.sync0)
        gone = False
        if d.inserted:
            CM.markAnchorsDirty(P, d.list)  # While the inserted anchor still belongs to its curves.
            a = d.list[0]
            for c in edit.curvesWith(P, a):
                edit.removeAnchorFromCurve(P, c, a, False, trial=True)   # fork.32: a cancelled insertion writes no values
            P.gen += 1; gone = True
        CM.markAnchorsDirty(P, d.list); P.rev += 1
        return gone

    def _check_weld(self, context):
        """checkWeld (7340): the weld pie when the released end is over another anchor (released over the body of a
        curve it was attached before the save: _drag_end)"""
        v = self.view
        sel = select.load(context.scene.hairmesh).prune(v.P)
        from .ops_gizmo import check_weld
        return check_weld(v, v.P, sel, self.drag.list[0])


class HAIRMESH_OT_select(ops_strand.StrandDragMixin, _AnchorDragMixin, bpy.types.Operator):  # fork.36:
    """Select anchors and curves of the HairMesh project: click an anchor (Shift adds, Ctrl toggles) and drag it; click a curve, a wall or a converted mesh (Shift adds); Ctrl + drag over curves paints their selection; drag in the empty space boxes anchors; a click in the empty space clears"""
    bl_idname = 'hairmesh.select'
    bl_label = 'HairMesh Select'
    bl_options = {'REGISTER', 'UNDO'}

    anchor: IntProperty(name='Anchor', description='Non-modal form: the anchor id clicked (with Toggle on a welded anchor of a selected curve: unweld, as Ctrl + click does)', default=-1, options={'HIDDEN', 'SKIP_SAVE'})
    strand: IntProperty(name='Strand', description='Non-modal form: the Profile modifier whose strand anchor is clicked', default=-1, options={'HIDDEN', 'SKIP_SAVE'})  # fork.36:
    strand_anchor: IntProperty(name='Strand Anchor', description='Non-modal form: the strand anchor id clicked', default=-1, options={'HIDDEN', 'SKIP_SAVE'})
    curve: IntProperty(name='Curve', description='Non-modal form: the curve id clicked', default=-1, options={'HIDDEN', 'SKIP_SAVE'})
    wall: IntProperty(name='Wall', description='Non-modal form: the wall (surface item) id clicked', default=-1, options={'HIDDEN', 'SKIP_SAVE'})
    item: IntProperty(name='Item', description='Any item by id (a group row of the HairMesh Outliner, a curve, a wall): selectItem of the original', default=-1, options={'HIDDEN', 'SKIP_SAVE'})
    extend: BoolProperty(name='Extend', description='Shift: add to the selection (a curve or wall: toggle it)', default=False, options={'SKIP_SAVE'})
    toggle: BoolProperty(name='Toggle', description="Ctrl: toggle the anchor; with a NURBS disc selected, a curve, wall or item clicked puts its group into the disc's Groups list (again: out)", default=False, options={'SKIP_SAVE'})
    deselect_all: BoolProperty(name='Deselect All', description='Non-modal form: clear the selection (a click in the empty space)', default=False, options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return owner.visible(context) and context.mode == 'OBJECT' and session.find_root(context) is not None

    # ---- modal (the viewport) ----
    def invoke(self, context, event):
        global CURVE_CLICK
        if any(self.properties.is_property_set(k) for k in ('anchor', 'curve', 'wall', 'item', 'deselect_all', 'strand')):  # fork.36:
            return self.execute(context)                            # (lot 4.3, item 1: a button, a pie or a menu item that names what to select is the non-modal form — invoked from one, the click's modal started a box at the cursor)
        CURVE_CLICK = None                                          # (any press that is not a click on a curve ends a double click)
        hm = context.scene.hairmesh
        if hm.subtool not in ('SELECT', 'CROWN') or event.alt or event.oskey:
            return {'PASS_THROUGH'}                                 # Draw / Scissors own the click; Alt+LMB is Blender's (emulated 3-button mouse)
        if event.ctrl and event.shift and hm.subtool == 'SELECT':
            from . import brush as brushmod
            if brushmod.start_select_handle(context, event, press=True):
                return {'CANCELLED'}                                # fork.34: the handles of the selected curves, the brush's stroke (no Select undo step)
        v = View.of(context)
        if v is None:
            return {'PASS_THROUGH'}
        self.view = v; self.mode = None; self.drag = None; self.from_wall = False; self.guide_hit = None
        x, y = event.mouse_region_x, event.mouse_region_y
        sel = select.load(hm).prune(v.P)
        a = pick.pick_anchor(v.anchors(sel), v.project, x, y, v.px(PICK_ANCHOR_PX))
        hd = handlesmod.pick(v, sel, x, y, a) if not event.ctrl and context.mode == 'OBJECT' else None
        if hm.subtool == 'SELECT':                                  # fork.36: compare all three hits
            got = ops_strand.click(self, context, event, v, sel, a, hd)
            if got is not None:
                return got
        if hd is not None:                                          # fork: a Bezier handle of a selected anchor (core/handleedit.py)
            return self._handle_start(context, event, hd)
        if a is None and hm.subtool == 'CROWN' and not event.ctrl:
            return {'PASS_THROUGH'}                                 # (4.3: in Crown an anchor, or Ctrl + drag painting curves (5841), is the Select's; elsewhere hairmesh.crown_tool)
        if a is not None:
            on = CT.slideTarget(v.P, a) if event.ctrl else None
            if on is not None and len(on.samples) > 1:
                # Ctrl + drag on an anchor sitting on a crown connector — or attached to any curve (lot 1.4c) —: it
                # slides along it; a Ctrl click detaches it, else as before (5824-5826, 5988-5994)
                poly = [s.p.clone() for s in on.samples]
                self.mode = 'slide'; self.slide = {'a': a, 'poly': poly, 'moved': False}
                self.slide0 = (CT.syncSnapshot(v.P), a.pos.clone(), a.att.copy() if a.att is not None else None, a.attPos.clone() if a.attPos is not None else None)
                self.sel = sel
                live.hold(v.root.name)                              # (4.4, 2a: the walls follow at the release, as the sliders of 4.2c)
                context.window_manager.modal_handler_add(self)
                live.header(context.area, 'HairMesh: Sliding the Anchor Along the Connector' if on.conn else 'HairMesh: Sliding the Anchor Along the Curve',
                            SLIDE_KEYS if on.conn else SLIDE_KEYS_CURVE)
                return {'RUNNING_MODAL'}
            # (lot 1.4c: a plain drag of an attached end no longer makes it an anchor of its connector, as the original
            # did, 5829-5832: the curve that holds an end gets no anchor and keeps its shape; the end slides along it,
            # ops_gizmo.slide_held)
            if event.ctrl and W.unweldAnchor(v.P, a, sel.items) is not None:   # Ctrl + click on a welded anchor of a selected curve (5826): it comes apart
                _finish_edit(context, v.root, v.P, self.report, f'Anchor unwelded ({a.id})')
                return {'FINISHED'}
            selected = sel.click_anchor(a.id, event.shift, event.ctrl)
            select.store(hm, sel)
            if not selected:
                context.area.tag_redraw()
                return {'FINISHED'}
            self.mode = 'drag'
            return self._drag_start(context, event, select.anchors_of(v.P, sel), a.pos)
        if event.ctrl and GT.selectedDisc(v.P, sel.items) is not None:
            # 1.0.2 (7637-7640): a NURBS disc selected, Ctrl + click on a curve or on what pickObjects finds (a wall, a
            # converted mesh): its group into the disc's Groups list, again out; nothing for it — the paint below
            from . import ops_guides
            cc = pick.pick_curve(v.curves(), v.project, x, y, v.px(PICK_CURVE_PX))
            tid = cc['curve'].id if cc is not None else pick.item_under(context, v.root, x, y)
            if ops_guides.disc_excl_click(context, v.root, v.P, sel, tid, self.report):
                return {'FINISHED'}
        if event.ctrl:
            # Ctrl + drag over curves: select them, or, if the first touched curve was selected, deselect (5839-5841)
            sel.anchors = []; self.sel = sel; self.mode = 'paint'; self.paint_mode = None; self.last = None
            select.store(hm, sel)
            drawmod.overlay = ('paint', x, y, v.px(PAINT_CURSOR_PX))   # the blue disc under the cursor while the stroke paints
            self._paint(context, x, y)
            pointer.claim('select'); pointer.ask('select', context, pointer.cursor_for(2 * PAINT_CURSOR_PX))   # (lot 1.2a, item 7: the pointer over a circle, as over Blender's brushes)
            context.window_manager.modal_handler_add(self)
            return {'RUNNING_MODAL'}
        ch = pick.pick_curve(v.curves(), v.project, x, y, v.px(PICK_CURVE_PX))
        if ch is not None and pick.tube_over_curve(context, v.root, v.P, ch, x, y, v.project, v.px(pick.TUBE_CURVE_PX)) is not None:
            ch = None                                               # (lot 4.7b, item 3: its Profile modifier's surface — item_under below takes it)
        if ch is not None:
            CURVE_CLICK = {'curve': ch['curve'].id, 'before': sel.copy(), 'xy': (x, y), 'root': v.root.name, 't': time.monotonic()}   # (a double click may follow: hairmesh.select_curve_anchors)
            sel.select_item(ch['curve'].ring or ch['curve'].id, event.shift)
            select.store(hm, sel); context.area.tag_redraw()
            return {'FINISHED'}
        from . import ops_guides
        got = ops_guides.click_on_guide(context, v, sel, x, y, event.shift, surface=False)   # (4.2c, item 5, ours: a ring or a guide line, as in Guides)
        w = pick.item_under(context, v.root, x, y) if got is None else None
        self.sel = sel; self.box0 = (x, y); self.add = event.shift
        if got is not None or w is not None:
            # a click on a live wall selects it (pickObjects, 5849; 3.5) — on the release (3.8d, ours: the original selects
            # it on the press and a drag does nothing): past Blender's drag threshold the box starts, as from the empty.
            # A converted mesh in front the same way (4.2 ∥ 4.5, item 1, ours): the add-on's selection, never Blender's
            # (4.2c: a ring or a guide line the same way — selected on the release, a drag from it boxes)
            self.mode = 'wall'; self.wall_hit = w; self.guide_hit = got; self.threshold = drag_threshold(context)
            context.window_manager.modal_handler_add(self)
            return {'RUNNING_MODAL'}
        self.mode = 'box'
        drawmod.overlay = ('box', x, y, x, y)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        try:
            ret = self._modal(context, event)
        except Exception:                                           # (4.4, the review: an error mid-slide or mid-drag must not keep the root held)
            self.cancel(context)
            raise
        if getattr(self, 'mode', None) == 'paint':
            self._pointer(context, event, ret)
        return ret

    def _pointer(self, context, event, ret):
        """the paint stroke draws a disc at the cursor (the pick radius): the pointer over it as over Blender's brushes
        (pointer.py), Blender's own off the viewport and once the stroke ends"""
        if 'FINISHED' in ret or 'CANCELLED' in ret:
            pointer.release('select')
            return
        r = getattr(context, 'region', None)
        x, y = getattr(event, 'mouse_region_x', -1), getattr(event, 'mouse_region_y', -1)
        inside = r is not None and 0 <= x < r.width and 0 <= y < r.height
        pointer.follow('select', context, event, inside, 2 * PAINT_CURSOR_PX, passed='PASS_THROUGH' in ret)

    def cancel(self, context):
        # Blender ends the modal itself (a window closed, a file loaded) or an error did: the hold off, the drawing
        # state cleared, no timer left behind — no area to talk to, no datablock written
        from .ops_gizmo import attach_drag_end
        modal_keys.clear(context)
        pointer.release('select')                                   # (the paint stroke's pointer, if it asked for one)
        attach_drag_end(); drawmod.overlay = None; drawmod.snap_curve = None; drawmod.weld_cand = None
        v = getattr(self, 'view', None)
        if v is None:
            return
        live.hold(v.root.name, False); live.cancel(v.root.name)
        try:                                                        # (the model as the press found it: the next operator writes no half drag)
            mode = getattr(self, 'mode', None)
            if mode == 'slide':
                self._slide_restore()
            elif mode == 'drag':
                self._drag_restore()
            elif mode == 'handle':
                self._handle_restore()
            elif mode == 'strand':                                  # fork.36:
                self._strand_restore()
        except Exception:
            pass
        try:
            live.header(context.area, None)
        except Exception:
            pass

    def _modal(self, context, event):
        if self.mode == 'strand':                                   # fork.36:
            return self._strand_modal(context, event)
        if self.mode == 'handle':
            return self._handle_modal(context, event)
        if event.type == 'MOUSEMOVE':
            x, y = event.mouse_region_x, event.mouse_region_y
            if self.mode == 'slide':
                if CT.slideStep(self.view.P, self.slide, (x, y), lambda p, f=self.view.project: f(p) or (0.0, 0.0, 2.0)):   # (slideStep 11057 on the connector as the drag began; behind the view: skipped, as z > 1)
                    self.view.P.rev += 1                            # (4.4, 2a: the anchor and its curve drawn at every step, as slideStep 11057)
                    live.schedule(self.view.root.name)              # (its frame step too: live._drag_sync; the root held: the locks at the release)
                context.area.tag_redraw()
                return {'RUNNING_MODAL'}
            if self.mode == 'drag':
                self._drag_move(context, event)
            elif self.mode == 'paint':
                drawmod.overlay = ('paint', x, y, self.view.px(PAINT_CURSOR_PX)); context.area.tag_redraw()
                self._paint(context, x, y)
            elif self.mode == 'wall':
                if abs(x - self.box0[0]) > self.threshold or abs(y - self.box0[1]) > self.threshold:   # (WM_event_drag_test)
                    self.mode = 'box'; self.from_wall = True
                    drawmod.overlay = ('box', self.box0[0], self.box0[1], x, y); context.area.tag_redraw()
            else:
                drawmod.overlay = ('box', self.box0[0], self.box0[1], x, y); context.area.tag_redraw()
            return {'RUNNING_MODAL'}
        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            return self._release(context, event)
        if event.type in {'LEFT_ALT', 'RIGHT_ALT'} and self.mode == 'drag' and event.value in {'PRESS', 'RELEASE'}:
            self._drag_move(context, event, alt=event.value == 'PRESS')   # (lot 4.7b item 6: at once, not at the next move)
            return {'RUNNING_MODAL'}
        if event.type in {'LEFT_CTRL', 'RIGHT_CTRL'} and self.mode == 'drag' and event.value in {'PRESS', 'RELEASE'}:
            self._ctrl_key(context, event)                          # (fork: the slide along its own curve at once)
            return {'RUNNING_MODAL'}
        if event.type in {'ESC', 'RIGHTMOUSE'} and event.value == 'PRESS':
            return self._cancel(context)
        if event.type in NAV_EVENTS:
            return {'PASS_THROUGH'}
        return {'RUNNING_MODAL'}

    def _release(self, context, event):
        hm = context.scene.hairmesh
        if self.mode == 'slide':
            return self._slide_end(context)
        if self.mode == 'drag':
            return self._drag_end(context)
        drawmod.overlay = None
        if self.mode == 'wall':                                     # released before the drag threshold: the wall
            self._pick_hit()
            select.store(hm, self.sel); context.area.tag_redraw()
            return {'FINISHED'}
        if self.mode == 'paint':
            context.area.tag_redraw()
            return {'FINISHED'}
        x0, y0 = self.box0; x1, y1 = event.mouse_region_x, event.mouse_region_y
        bx0, bx1 = min(x0, x1), max(x0, x1); by0, by1 = min(y0, y1), max(y0, y1)
        boxed = is_box(self.view, bx0, by0, bx1, by1)
        if self.from_wall and not boxed:
            self._pick_hit()                                        # (back near the press: a click on the wall, never a cleared selection)
            select.store(hm, self.sel); context.area.tag_redraw()
            return {'FINISHED'}
        if not boxed and not self.from_wall:
            from . import ops_guides                                # (4.2c: a click on a disc's band — behind the walls and meshes; a drag from it still boxes)
            disc = ops_guides.click_on_guide(context, self.view, self.sel, x1, y1, self.add, lines=False)
            if disc is not None:
                select.store(hm, disc); context.area.tag_redraw()
                return {'FINISHED'}
        inside = pick.anchors_in_box(self.view.anchors(self.sel), self.view.project, bx0, by0, bx1, by1) if boxed else []
        if inside:                                                  # (lot 1.4c, item 4: only what the view shows, unless X-Ray)
            with slow.part('box select: what the view shows'):
                inside = pick.Sight(context, self.view.root, self.view.P, self.view.project).anchors(inside)
        if boxed and ops_strand.boxed(self.view, self.sel, (bx0, by0, bx1, by1), self.add, inside):  # fork.36:
            select.store(hm, self.sel); context.area.tag_redraw()
            return {'FINISHED'}
        self.sel.box([a.id for a in inside], self.add)
        select.store(hm, self.sel); context.area.tag_redraw()
        return {'FINISHED'}

    def _pick_hit(self):
        """the click of the press: the ring or guide line under it (4.2c), else the wall or mesh"""
        if self.guide_hit is not None:
            self.sel = self.guide_hit
        else:
            self.sel.select_item(self.wall_hit, self.add)

    def _paint(self, context, x, y):
        # port of paintSel (5856): the stroke is sampled every 4 px from the last point; the curves welded along the
        # touched segment (a Y trunk) lie on top of each other, they all go together
        v = self.view; frm = self.last or (x, y)
        n = max(1, ceil(hypot(x - frm[0], y - frm[1]) / PAINT_STEP_PX))
        changed = False
        curves = v.curves()
        for i in range(1, n + 1):
            ch = pick.pick_curve(curves, v.project, frm[0] + (x - frm[0]) * i / n, frm[1] + (y - frm[1]) * i / n, v.px(PICK_CURVE_PX))
            if ch is None:
                continue
            if self.paint_mode is None:
                self.paint_mode = self.sel.paint_mode(ch['curve'].id)
            if self.sel.paint(edit.curvesOnSegment(v.P, ch['curve'], ch['seg']), self.paint_mode):
                changed = True
        self.last = (x, y)
        if changed:
            select.store(context.scene.hairmesh, self.sel); context.area.tag_redraw()

    def _slide_restore(self):
        """the slid anchor and the crown's frame step as the press found them (Esc, an error); in memory only"""
        P = self.view.P; a = self.slide['a']
        snap, pos, att, attPos = self.slide0
        CT.syncRestore(P, snap)
        a.pos.copy(pos); a.att = att.copy() if att is not None else None; a.attPos = attPos   # (the slid anchor itself: a connector whose crown was deleted is no crown's)
        CM.markAnchorsDirty(P, [a]); P.rev += 1

    def _slide_end(self, context, cancel=False):
        v = self.view; P = v.P; a = self.slide['a']
        live.hold(v.root.name, False)
        live.header(context.area, None)
        if cancel:
            self._slide_restore()
            live.update(context, v.root, commit=False); context.area.tag_redraw()
            return {'CANCELLED'}
        if self.slide['moved']:
            return _finish_edit(context, v.root, P, None, None)     # (5989: commit)
        sel = self.sel                                              # no move: a Ctrl click — detach from the connector, else as before
        before = [c.id for c in edit.curvesWith(P, a)]
        msg = CT.detachFromConnector(P, sel, a)
        if msg is not None:
            select.store(context.scene.hairmesh, sel); live.touch(v.root, before)
            return _finish_edit(context, v.root, P, self.report, msg)
        if W.unweldAnchor(P, a, sel.items) is not None:
            return _finish_edit(context, v.root, P, self.report, f'Anchor unwelded ({a.id})')
        sel.click_anchor(a.id, False, True)                         # (a Ctrl click toggles the anchor)
        select.store(context.scene.hairmesh, sel); context.area.tag_redraw()
        return {'FINISHED'}

    # ---- fork: dragging a Bezier handle of a selected anchor (core/handleedit.py) ----
    def _handle_start(self, context, event, hd):
        v = self.view; P = v.P
        self.mode = 'handle'
        self.hsync0 = CT.syncSnapshot(P)                            # (what the crown's frame step moves meanwhile: the anchors attached to a reshaped curve)
        self.hstate = HE.begin(P, hd)                               # (the anchor frozen: every handle at it as it is, Esc puts it back)
        self.hpress = (event.mouse_region_x, event.mouse_region_y); self.hfree = False
        self.threshold = drag_threshold(context)
        self.hplane = (hd.pos.clone(), v.cam())
        self.hhit0 = edit.planeHit(v.ray(event), hd.pos, self.hplane[1])
        self.htarget = None
        handlesmod.dragging = (hd.a.id, hd.nb.id)
        context.window_manager.modal_handler_add(self)
        live.header(context.area, HANDLE_CORNER if event.shift else HANDLE_HEADER, HANDLE_KEYS)
        context.area.tag_redraw()
        return {'RUNNING_MODAL'}

    def _handle_move(self, context, event, corner=None):
        v = self.view; ref, n = self.hplane
        corner = event.shift if corner is None else corner
        if event.type == 'MOUSEMOVE':
            if not self.hfree:                                      # (past Blender's drag threshold only: a click that wobbles moves nothing)
                px, py = self.hpress
                if abs(event.mouse_region_x - px) <= self.threshold and abs(event.mouse_region_y - py) <= self.threshold:
                    return
                self.hfree = True
            h = edit.planeHit(v.ray(event), ref, n)
            if h is None or self.hhit0 is None:
                return
            self.htarget = ref.clone().add(h.sub(self.hhit0))
        if self.htarget is None:
            return
        HE.drag(v.P, self.hstate, self.htarget, corner=corner)
        live.header(context.area, HANDLE_CORNER if corner else HANDLE_HEADER, HANDLE_KEYS)
        live.schedule(v.root.name)                                  # (the live walls follow, as an anchor drag)
        context.area.tag_redraw()

    def _handle_modal(self, context, event):
        if event.type == 'MOUSEMOVE':
            self._handle_move(context, event)                       # (Shift read at every move: aligned / corner, from the press's offsets)
            return {'RUNNING_MODAL'}
        if event.type in {'LEFT_SHIFT', 'RIGHT_SHIFT'} and event.value in {'PRESS', 'RELEASE'}:
            self._handle_move(context, event, corner=event.value == 'PRESS')   # (at once, the key's own state)
            return {'RUNNING_MODAL'}
        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            return self._handle_end(context)
        if event.type in {'ESC', 'RIGHTMOUSE'} and event.value == 'PRESS':
            return self._handle_end(context, cancel=True)
        if event.type in NAV_EVENTS:
            return {'PASS_THROUGH'}
        return {'RUNNING_MODAL'}

    def _handle_restore(self):
        handlesmod.dragging = None
        st = getattr(self, 'hstate', None)
        if st is not None:
            HE.restore(self.view.P, st)
            CT.syncRestore(self.view.P, self.hsync0)

    def _handle_end(self, context, cancel=False):
        v = self.view; st = self.hstate
        live.header(context.area, None)
        if cancel or not st.moved:                                  # (a click on a handle that moved nothing changes nothing: not even the freeze)
            self._handle_restore()
            live.update(context, v.root, commit=False) if cancel else live.cancel(v.root.name)
            context.area.tag_redraw()
            return {'CANCELLED'}                                    # (a click that moved nothing: no undo step either)
        handlesmod.dragging = None
        session.save_project(v.root, v.P); live.update(context, v.root)   # (one undo step)
        context.area.tag_redraw()
        return {'FINISHED'}

    def _cancel(self, context):
        drawmod.overlay = None
        if self.mode == 'slide':
            return self._slide_end(context, cancel=True)
        if self.mode == 'drag':
            return self._drag_end(context, cancel=True)
        context.area.tag_redraw()
        return {'CANCELLED'}

    # ---- non-modal (tests, scripts): a click without a viewport ----
    def execute(self, context):
        root, P, sel = select.current(context)
        hm = context.scene.hairmesh
        tid = self.curve if self.curve >= 0 else self.wall if self.wall >= 0 else self.item if self.item >= 0 else None
        if self.toggle and self.anchor < 0 and tid is not None:     # (Ctrl + click with a NURBS disc selected, 7637-7640)
            from . import ops_guides
            if ops_guides.disc_excl_click(context, root, P, sel, tid, self.report):
                return {'FINISHED'}
        if self.strand >= 0:                                       # fork.36:
            return ops_strand.click_execute(self, context)
        if self.anchor >= 0:
            if self.anchor not in P.anchors:
                self.report({'ERROR'}, f'No anchor {self.anchor} in the project')
                return {'CANCELLED'}
            a = P.anchors[self.anchor]
            if self.toggle and W.unweldAnchor(P, a, sel.items) is not None:
                return _finish_edit(context, root, P, self.report, f'Anchor unwelded ({a.id})')
            sel.click_anchor(self.anchor, self.extend, self.toggle)
        elif self.curve >= 0:
            it = P.items.get(self.curve)
            if it is None or it.type != 'curve':
                self.report({'ERROR'}, f'No curve {self.curve} in the project')
                return {'CANCELLED'}
            sel.select_item(it.ring or it.id, self.extend)
        elif self.wall >= 0:
            it = P.items.get(self.wall)
            if it is None or it.type != 'surface':
                self.report({'ERROR'}, f'No wall {self.wall} in the project')
                return {'CANCELLED'}
            sel.select_item(it.id, self.extend)
        elif self.item >= 0:                                        # the outliner's click (selectItem, 11472; Shift adds)
            it = P.items.get(self.item)
            if it is None or it.type == 'head':
                self.report({'ERROR'}, f'No item {self.item} in the project')
                return {'CANCELLED'}
            sel.select_item((it.ring or it.id) if it.type == 'curve' else it.id, self.extend)
        elif self.deselect_all:
            sel.box([], False)
        else:
            self.report({'ERROR'}, 'Click in the 3D View with the Select sub-tool, or pass anchor / curve / wall / item / deselect_all')
            return {'CANCELLED'}
        select.store(hm, sel); select.redraw(context)
        return {'FINISHED'}


class HAIRMESH_OT_deselect_all(bpy.types.Operator):
    """Clear the HairMesh selection (Alt+A with the tool active; with nothing of the HairMesh selected the key is Blender's)"""
    bl_idname = 'hairmesh.deselect_all'
    bl_label = 'HairMesh Deselect All'
    bl_options = {'REGISTER', 'UNDO'}

    # lot 4.3, item 1 (the owner's request): Alt+A contextual like G / R / S — the poll fails with nothing of the
    # HairMesh selected or the tool off, and the key goes on to Blender's (object.select_all DESELECT)
    @classmethod
    def poll(cls, context):
        from . import tool
        if not (owner.visible(context) and context.mode == 'OBJECT' and session.find_root(context) is not None):
            return False
        if context.area is not None and context.area.type == 'VIEW_3D' and not tool.is_active(context):
            return False
        if not select.has_any(context.scene.hairmesh):
            cls.poll_message_set('Nothing of the HairMesh is selected')
            return False
        _r, _P, sel = select.current(context)
        if not (sel.items or sel.anchors):                          # (pruned, 4.4: ids of items gone never keep the key from Blender)
            cls.poll_message_set('Nothing of the HairMesh is selected')
            return False
        return True

    def execute(self, context):
        _root, _P, sel = select.current(context)
        sel.box([], False)
        select.store(context.scene.hairmesh, sel); select.redraw(context)
        return {'FINISHED'}


ALL_NOUNS = {'anchors': ('anchor', 'anchors'), 'curves': ('curve', 'curves'), 'walls': ('wall', 'walls')}


def select_all_text(kind, n, nxt):
    """the status bar after A: what it selected and what the next A does"""
    noun = ALL_NOUNS[kind][0 if n == 1 else 1]
    return f'{n} {noun} selected (all shown)' + (f' · A again: the {nxt}' if nxt else '')


ALL_SETTLE = 4                                                      # (the times A completes its kind with what the new selection shows: one group level each)


def all_shown(P, sel):
    """what A goes round with this selection: the anchors and the curves a click could pick (View.anchors, View.curves)
    and the walls the eye shows (a click picks those, pick.pick_wall)"""
    from ..core import groups as G
    shown = G.shownCurves(P, sel.items, sel.anchors, None, None, drawmod.snap_curve)[0]
    anchors = [a.id for a in edit.anchorList(P, sel.items, sel.anchors, shown={c.id for c in shown})]
    visible = G.visibleCurves(shown, sel.items) if pick.curves_shown(P) else []   # (the Display's Curves off: no curve is picked)
    return {'anchors': anchors, 'curves': list(dict.fromkeys(c.ring or c.id for c in visible)),   # (a guide's ring as a click selects it)
            'walls': [w.id for w in P.surfaces() if edit.isVisible(P, w)]}


def kinds_of(P, sel):
    return {i: getattr(P.items.get(i), 'type', None) for i in sel.items}


class HAIRMESH_OT_select_all(bpy.types.Operator):
    """Select everything of the HairMesh shown, one kind at a time: all the anchors shown, then all the curves, then all the walls, and round again (A with the tool active; never the scene's objects)"""
    bl_idname = 'hairmesh.select_all'
    bl_label = 'HairMesh Select All'
    bl_options = {'REGISTER', 'UNDO'}

    # ours (two users' reports): with the tool active the key is always ours — Blender's Select All would select the
    # objects, and the tool is left to clear them; with nothing of the HairMesh to select it says so. The close of lot
    # 1.4c (the owner's request): each A goes on round the kinds shown (core.selection.Selection.cycle_all)
    @classmethod
    def poll(cls, context):
        from . import tool
        if not (owner.visible(context) and context.mode == 'OBJECT'):
            return False
        return not (context.area is not None and context.area.type == 'VIEW_3D' and not tool.is_active(context))

    def execute(self, context):
        from ..core.selection import nextKind
        root, P, sel = select.current(context)
        if P is None:
            self.report({'INFO'}, 'No HairMesh project in the scene: nothing to select')
            return {'CANCELLED'}
        got = ops_strand.select_all(self, context, P, sel)           # fork.36:
        if got is not None:
            return got
        with slow.part('select all'):
            before = (list(sel.items), list(sel.anchors))
            got = sel.cycle_all(all_shown(P, sel), kinds_of(P, sel))
            kind = got[0] if got is not None else 'anchors'
            shown = all_shown(P, sel)
            # what is shown depends on the selection (a group in Auto mode shows its curves while something of it is
            # selected: activeGroups): the kind is completed with what its selection shows, so that the status bar says
            # what is selected now and what the next A does (the review of the close of lot 1.4c)
            for _ in range(ALL_SETTLE if got is not None else 0):
                mine = set(sel.anchors) if kind == 'anchors' else set(sel.items)
                if set(shown[kind]) <= mine:
                    break
                sel.cycle_all(shown, kinds_of(P, sel))
                shown = all_shown(P, sel)
        if got is None:
            self.report({'INFO'}, 'Nothing of the HairMesh is shown')
            return {'CANCELLED'}
        if (sel.items, sel.anchors) == before:
            self.report({'INFO'}, 'Everything shown is selected already')
            return {'CANCELLED'}
        n = len(set(shown[kind]) & (set(sel.anchors) if kind == 'anchors' else set(sel.items)))
        self.report({'INFO'}, select_all_text(kind, n, nextKind(shown, kind)))
        select.store(context.scene.hairmesh, sel); select.redraw(context)
        return {'FINISHED'}


class HAIRMESH_OT_select_curve_anchors(bpy.types.Operator):
    """Double click a curve: select all its anchors (the last one the end nearest the click); its anchors all selected: back to the curve. Shift + double click adds its anchors to the selection"""
    bl_idname = 'hairmesh.select_curve_anchors'
    bl_label = 'HairMesh Curve Anchors (Double Click)'
    bl_options = {'REGISTER', 'UNDO'}

    curve: IntProperty(name='Curve', description='Non-modal form: the curve id (the selection before the double click: the current one)', default=-1, options={'HIDDEN', 'SKIP_SAVE'})
    near_start: BoolProperty(name='Near Start', description='Non-modal form: the click was nearer the first anchor (it is selected last)', default=False, options={'HIDDEN', 'SKIP_SAVE'})
    extend: BoolProperty(name='Extend', description="Shift: add the curve's anchors to the selection", default=False, options={'HIDDEN', 'SKIP_SAVE'})   # (all hidden: the redo panel would run execute with the selection after the click as the one before)

    @classmethod
    def poll(cls, context):
        return owner.visible(context) and context.mode == 'OBJECT' and session.find_root(context) is not None

    def invoke(self, context, event):
        global CURVE_CLICK
        hm = context.scene.hairmesh
        first = CURVE_CLICK; CURVE_CLICK = None
        if hm.subtool != 'SELECT' or event.alt or event.oskey or first is None:
            return {'PASS_THROUGH'}                                 # (not after a click on a curve: Blender sends the press again, hairmesh.select takes it)
        v = View.of(context)
        if v is None:
            return {'PASS_THROUGH'}
        x, y = event.mouse_region_x, event.mouse_region_y
        if ops_strand.pick_at(v, x, y):                             # fork.36:
            return {'PASS_THROUGH'}
        late = max(1.0, 2 * context.preferences.inputs.mouse_double_click_time / 1000)
        near = max(v.px(DOUBLE_PX), drag_threshold(context))        # (Blender pairs the presses within its drag threshold)
        if (first['root'] != v.root.name or time.monotonic() - first['t'] > late
                or abs(first['xy'][0] - x) > near or abs(first['xy'][1] - y) > near):
            return {'PASS_THROUGH'}                                 # (another project, a stale click, or not the same spot)
        ch = pick.pick_curve(v.curves(), v.project, x, y, v.px(PICK_CURVE_PX))
        if ch is None or ch['curve'].id != first['curve']:
            return {'PASS_THROUGH'}
        c = ch['curve']; A = c.anchors
        s0 = v.project(A[0].pos); s1 = v.project(A[len(A) - 1].pos)
        near = A[0].id if (s0 is not None and (s1 is None or hypot(s0[0] - x, s0[1] - y) < hypot(s1[0] - x, s1[1] - y))) else A[len(A) - 1].id
        return self._apply(context, first['before'].prune(v.P), c, near, event.shift)

    def _apply(self, context, before, c, near, extend):
        sel = double_click_selection(before, c, near, extend)
        select.store(context.scene.hairmesh, sel); select.redraw(context)
        n = len(sel.anchors)
        self.report({'INFO'}, f'{c.name}: {n} anchor{"s" if n != 1 else ""} selected' if n else f'{c.name} selected')
        return {'FINISHED'}

    def execute(self, context):
        root, P, sel = select.current(context)
        if self.curve < 0:                                          # (Shift+R, Repeat Last: a double click is not repeated)
            self.report({'INFO'}, 'Double click a curve in the viewport (Select): its anchors')
            return {'CANCELLED'}
        c = P.items.get(self.curve) if P is not None else None
        if c is None or c.type != 'curve' or not c.anchors:
            self.report({'ERROR'}, f'No curve {self.curve} in the project')
            return {'CANCELLED'}
        A = c.anchors
        return self._apply(context, sel, c, A[0].id if self.near_start else A[len(A) - 1].id, self.extend)


class HAIRMESH_OT_move_anchors(bpy.types.Operator):
    """Move the selected anchors by a vector in the model's space (the drag without a viewport: tests, scripts)"""
    bl_idname = 'hairmesh.move_anchors'
    bl_label = 'Move HairMesh Anchors'
    bl_options = {'REGISTER', 'UNDO'}

    delta: FloatVectorProperty(name='Delta', description='The move, in the model space (Y up)', size=3, default=(0.0, 0.0, 0.0))
    handles_follow: BoolProperty(name='Handles Follow', description=FOLLOW_DESCRIPTION, default=True, options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return owner.visible(context) and session.find_root(context) is not None

    def execute(self, context):
        root, P, sel = select.current(context)
        anchors = select.anchors_of(P, sel)
        if not anchors:
            self.report({'INFO'}, 'No anchors selected')
            return {'CANCELLED'}
        mover = execute_mover(self, context, P)
        edit.moveAnchors(P, anchors, V3(*(f32(d) for d in self.delta)))   # operator floats are float32: the short decimals given
        if mover:
            mover.step(anchors)
            live._drag_sync(root.name, on_moved=mover.step)
        return _finish_edit(context, root, P)


def rmb_picks_curve(subtool, cut_mode):
    """RMB picks the curve under the cursor instead of inserting an anchor: the Scissors (7568), in every mode but the
    wall's, whose cut takes RMB itself (7567)"""
    return subtool == 'SCISSORS' and cut_mode != 'SURFACE'


class HAIRMESH_OT_insert_anchor(ops_strand.StrandDragMixin, _AnchorDragMixin, bpy.types.Operator):  # fork.36:
    """Insert an anchor where the right button hits a curve and drag it; curves welded along that segment get it too"""
    bl_idname = 'hairmesh.insert_anchor'
    bl_label = 'Insert HairMesh Anchor'
    bl_options = {'REGISTER', 'UNDO'}

    curve: IntProperty(name='Curve', description='Non-modal form: the curve id', default=-1, options={'HIDDEN', 'SKIP_SAVE'})
    sample: IntProperty(name='Sample', description='Non-modal form: the index of the sample the point lies after', default=-1, options={'HIDDEN', 'SKIP_SAVE'})
    t: FloatProperty(name='t', description='Non-modal form: the fraction between that sample and the next', default=0.5, min=0.0, max=1.0, options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return owner.visible(context) and context.mode == 'OBJECT' and session.find_root(context) is not None

    def invoke(self, context, event):
        hm = context.scene.hairmesh
        if rmb_picks_curve(hm.subtool, hm.cut_mode) and not (event.shift or event.ctrl or event.alt or event.oskey):
            from .ops_scissors import pick_curve_rmb                # the Scissors: RMB picks the curve to cut (8553; Shift+RMB stays the pie)
            v = View.of(context)
            return {'FINISHED'} if v is not None and pick_curve_rmb(context, event, v) else {'PASS_THROUGH'}
        if hm.subtool in ('DRAW', 'SCISSORS') or event.shift or event.ctrl or event.alt or event.oskey:
            return {'PASS_THROUGH'}                                 # no insert in the Draw tool (5783) nor in the Scissors; Shift+RMB is the pie
        v = View.of(context)
        if v is None:
            return {'PASS_THROUGH'}
        x, y = event.mouse_region_x, event.mouse_region_y
        ch = pick.pick_curve(v.curves(), v.project, x, y, v.px(PICK_CURVE_PX))
        self.view = v                                               # fork.36: insertion shares the drag's undo step
        got = ops_strand.rmb(self, context, event, v, ch)
        if got is not None:
            return got
        if ch is None:
            return {'PASS_THROUGH'}                                 # (two or more curves selected: the walls pie, step 3.5) Blender's context menu meanwhile
        self.view = v
        a = edit.insertAnchorAt(v.P, ch['curve'], ch['seg'], ch['point'])
        select.store(hm, Selection([], [a.id]))                     # S.asel = [a]; S.sel.clear() (5786)
        res = self._drag_start(context, event, [a], a.pos)
        self.drag.inserted = True
        return res

    def cancel(self, context):
        # Blender ends the modal itself (a window closed, a file loaded): as Select's drag, the model as the press found
        # it, the inserted anchor gone, no timer left behind — no area to talk to, no datablock written
        from .ops_gizmo import attach_drag_end
        modal_keys.clear(context)
        attach_drag_end(); drawmod.snap_curve = None; drawmod.weld_cand = None
        try:
            live.hold(self.view.root.name, False); live.cancel(self.view.root.name)
            if getattr(self, 'mode', None) == 'strand':             # fork.36:
                self._strand_restore()
            else:
                self._drag_restore()
        except Exception:
            pass

    def modal(self, context, event):
        try:
            return self._modal(context, event)
        except Exception:                                           # (as Select's drag — an error mid-drag must not leave the hint, the connectors or the root held)
            self.cancel(context)
            raise

    def _modal(self, context, event):
        if getattr(self, 'mode', None) == 'strand':                 # fork.36:
            return self._strand_modal(context, event)
        if event.type == 'MOUSEMOVE':
            self._drag_move(context, event)
            return {'RUNNING_MODAL'}
        if event.type in {'LEFT_CTRL', 'RIGHT_CTRL'} and event.value in {'PRESS', 'RELEASE'}:
            self._ctrl_key(context, event)                          # (fork: the slide along its own curve at once)
            return {'RUNNING_MODAL'}
        if event.type == 'RIGHTMOUSE' and event.value == 'RELEASE':
            return self._drag_end(context)
        if event.type == 'ESC' and event.value == 'PRESS':
            return self._drag_end(context, cancel=True)
        if event.type in NAV_EVENTS:
            return {'PASS_THROUGH'}
        return {'RUNNING_MODAL'}

    def execute(self, context):
        root, P, sel = select.current(context)
        c = P.items.get(self.curve)
        if c is None or c.type != 'curve':
            self.report({'ERROR'}, 'Right-click a curve in the 3D View, or pass curve, sample and t')
            return {'CANCELLED'}
        CM.rebuild_dirty(P)
        if not (0 <= self.sample < len(c.samples) - 1):
            self.report({'ERROR'}, f'sample must be in 0..{len(c.samples) - 2}')
            return {'CANCELLED'}
        s0 = c.samples[self.sample]; s1 = c.samples[self.sample + 1]
        a = edit.insertAnchorAt(P, c, s0.seg, s0.p.clone().lerp(s1.p, f32(self.t)))
        select.store(context.scene.hairmesh, Selection([], [a.id]))
        return _finish_edit(context, root, P, self.report, f'HairMesh: anchor inserted in {c.name}')


class HAIRMESH_OT_smooth_drag(bpy.types.Operator):
    """Set the smoothness of the selected anchors: hold B and drag with the left button, 200 px = 100 % (the header shows the value); release B to finish"""
    bl_idname = 'hairmesh.smooth_drag'
    bl_label = 'HairMesh Anchor Smoothness'
    bl_options = {'REGISTER', 'UNDO'}

    value: FloatProperty(name='Smoothness', description='Non-modal form: set this smoothness on the selected anchors', default=-1.0, min=-1.0, max=1.0, options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return owner.visible(context) and session.find_root(context) is not None

    def invoke(self, context, event):
        root, P, sel = select.current(context)
        anchors = select.anchors_of(P, sel)
        if not anchors or context.area is None or context.area.type != 'VIEW_3D':
            self.report({'INFO'}, 'Select anchors first: B + a left drag changes their smoothness')
            return {'CANCELLED'}                                    # (handled: B does not reach Blender's box select while the tool is active)
        self.root, self.P, self.anchors = root, P, anchors
        self.starts = [a.smooth for a in anchors]; self.x0 = None; self.changed = False
        self._hud(context, anchors[len(anchors) - 1].smooth)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _hud(self, context, v):
        live.header(context.area, f'Smoothness: {round(v * 100)}%', SMOOTH_KEYS)

    def cancel(self, context):
        # Blender ends the modal itself (a window closed, a file loaded): the smoothness as it was, no timer left behind
        modal_keys.clear(context)
        try:
            live.cancel(self.root.name)
            edit.smoothDrag(self.P, self.anchors, self.starts, 0)
        except Exception:
            pass

    def modal(self, context, event):
        t = event.type
        if t == 'LEFTMOUSE' and event.value == 'PRESS':
            self.x0 = event.mouse_region_x; self.starts = [a.smooth for a in self.anchors]   # keys.KeyB && S.asel.length (5803)
        elif t == 'LEFTMOUSE' and event.value == 'RELEASE':
            self.x0 = None
            if self.changed:
                live.schedule(self.root.name)                       # (the walls on the release, B still held: the moves change the curves alone)
        elif t == 'MOUSEMOVE' and self.x0 is not None:
            v = edit.smoothDrag(self.P, self.anchors, self.starts, event.mouse_region_x - self.x0)
            self.changed = True; self._hud(context, v)
            context.area.tag_redraw()
        elif (t == 'B' and event.value == 'RELEASE') or (t in {'ESC', 'RIGHTMOUSE', 'RET'} and event.value == 'PRESS'):
            return self._finish(context)
        elif t in NAV_EVENTS:
            return {'PASS_THROUGH'}
        return {'RUNNING_MODAL'}

    def _finish(self, context):
        live.header(context.area, None)
        if not self.changed:
            context.area.tag_redraw()
            return {'CANCELLED'}
        return _finish_edit(context, self.root, self.P)

    def execute(self, context):
        root, P, sel = select.current(context)
        anchors = select.anchors_of(P, sel)
        if not anchors or self.value < 0:
            self.report({'ERROR'}, 'Hold B and drag in the 3D View with anchors selected, or pass value')
            return {'CANCELLED'}
        edit.setSmooth(P, anchors, f32(self.value))
        return _finish_edit(context, root, P)


class HAIRMESH_OT_delete_selected(bpy.types.Operator):
    """Delete the selected anchors (the curves they were in stay selected; curves left with one anchor go too), else the selected curves"""
    bl_idname = 'hairmesh.delete_selected'
    bl_label = 'Delete HairMesh Selection'
    bl_options = {'REGISTER', 'UNDO'}

    item: BoolProperty(name='Item', description='Delete the selected item itself (the Delete Modifier button), not the strand anchors selected on it', default=False, options={'HIDDEN', 'SKIP_SAVE'})  # fork.36:
    keep_shape: BoolProperty(name='Keep Shape', description="The curves keep their shape: the neighbors' handles are frozen to the arc the anchor was on (the pie's \"delete, keep shape\")", default=False)

    @classmethod
    def poll(cls, context):
        return owner.visible(context) and session.find_root(context) is not None

    def execute(self, context):
        return delete_selection(self, context, self.keep_shape)


def delete_selection(op, context, keep_shape=False):
    """deleteSelected (11985): the selected anchors (deleteAnchors), else every selected item (deleteItem: curves, walls,
    guides, crowns, groups with everything inside, converted meshes) — Backspace, X (after its question) and Delete"""
    root, P, sel = select.current(context)
    if sel.strand and not getattr(op, 'item', False):                # fork.36:
        return ops_strand.delete_anchors(op, context, root, P, sel)
    anchors = select.anchors_of(P, sel)
    groups = False
    gone = []
    pairs = []
    if anchors:
        pairs, held = CT.symDeletePartners(P, anchors)              # (fork: a symmetric crown's pairs go too, either side drives the other)
        mate = {a.id: b for a, b in pairs}
        anchors = [x for a in anchors for x in ((a, mate[a.id]) if a.id in mate else (a,))]   # (each pair right after its anchor: Keep Shape takes both sides in the same order)
        ids = {a.id for a in anchors}
        had = {c.id: (c.name, sum(1 for x in c.anchors if x.id not in ids)) for a in anchors for c in edit.curvesWith(P, a) if not c.ring}
        touched = edit.deleteAnchors(P, anchors, keep_shape)
        if touched is None:
            op.report({'WARNING'}, "Disc points can't be deleted: use Reset deformations")
            return {'CANCELLED'}
        sel = Selection(touched, [])                                # the edited curves stay selected (4798)
        n = len(anchors) - len(pairs)
        msg = f'HairMesh: {n} anchor{"s" if n > 1 else ""} deleted' + (f', and {len(pairs)} on the other side of the symmetric crown' if pairs else '')
        if held:
            msg += f'; {len(held)} on the other side kept: locks of other groups are rooted there'
        # (lot 1.2a, the owner's decision 15: the original's rule stays — a curve whose every segment left runs along
        # other curves is deleted, 7254; after Separate Zones at an X that is the whole source curve — and now it says so)
        gone = [name for iid, (name, left) in had.items() if iid not in P.items and left >= 2]
    elif sel.items:
        n = 0
        from ..core import groups as G, scene as SC
        pairs = CT.symDeletePartnerCurves(P, sel.items)            # (fork: the mirror of a symmetric crown's curve goes too)
        items = list(sel.items) + pairs
        # (1.0.3: shell / even too, deleteItem 876 there; also those inside a group deleted)
        tips = [it for it in P.items.values() if it.type in ('tip', 'shell', 'even') and any(G.isDescendant(P, it.id, i) for i in items)]
        tip_curves = [cid for k in tips for cid in SC.evenshell_touch(P, k)]   # (a converted shell: every lock — its rings reach any group's)
        for iid in list(sel.items):
            if iid in P.items:
                groups = groups or P.items[iid].type == 'group'
                edit.deleteItem(P, iid); n += 1                     # deleteSelected (8106): every selected item, groups with everything inside
        mirrored = 0
        for iid in pairs:                                           # (those a deleted group or crown took along already: not counted)
            if iid in P.items:
                edit.deleteItem(P, iid); mirrored += 1
        edit.dropOrphanServiceCurves(P)                             # 1.0.2 (10414): the Hole curves left by walls deleted before
        sel = Selection([], [])
        msg = f'HairMesh: {n} item{"s" if n > 1 else ""} deleted' + (f', and {mirrored} curve{"s" if mirrored > 1 else ""} on the other side of the symmetric crown' if mirrored else '')
        if tip_curves:                                              # (a Density, Proxy shell or Even loops deleted, 769: S.surfDirty — the locks of its group, scene.evenshell_touch)
            live.touch(root, [i for i in tip_curves if i in P.items])
    else:
        op.report({'INFO'}, 'Nothing selected')
        return {'CANCELLED'}
    select.store(context.scene.hairmesh, sel)
    if groups:                                                      # a group went (the outliner's X, Backspace: U6): its collection goes too, the locks are rebuilt
        from ..core import groups as G
        from . import ops_groups
        G.panelsRendered(P, None)
        session.save_project(root, P)
        ops_groups.sync_collections(context, root, P)               # (S.surfDirty: the locks that lost walls are rebuilt by themselves)
    r = _finish_edit(context, root, P, op.report, msg)
    if gone:
        op.report({'INFO'}, f'HairMesh: {", ".join(gone)} deleted too: what was left of {"it" if len(gone) == 1 else "them"} runs along other curves')
    return r


def delete_question(P, sel):
    """X's question (4.4): "Delete 3 anchors?", "Delete Curve 12?", "Delete 4 items?" """
    if sel.strand:                                                  # fork.36:
        return ops_strand.delete_question(P, sel)
    anchors = select.anchors_of(P, sel)
    if anchors:
        more = len(CT.symDeletePartners(P, anchors)[0])             # (fork: the symmetric crown's pairs said too)
        return f'Delete {len(anchors)} anchor{"s" if len(anchors) > 1 else ""}' + (f' and {more} on the other side of the crown' if more else '') + '?'
    items = [P.items[i] for i in sel.items if i in P.items]
    more = len(CT.symDeletePartnerCurves(P, sel.items))
    tail = f' and {more} mirrored crown curve{"s" if more > 1 else ""}' if more else ''
    return f'Delete {items[0].name}{tail}?' if len(items) == 1 else f'Delete {len(items)} items{tail}?'


class _ContextualDelete:
    """4.4, item 5 (the owner's request): X and Delete contextual like G / R / S and Alt+A — the HairMesh selection with
    the tool active in the 3D View; with nothing of it selected (or the tool off) the poll fails and the key goes on to
    Blender's (object.delete). Backspace stays hairmesh.delete_selected."""
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        from . import tool
        if not (owner.visible(context) and context.mode == 'OBJECT' and session.find_root(context) is not None):
            return False
        if context.area is not None and context.area.type == 'VIEW_3D' and not tool.is_active(context):
            return False
        if not select.has_any(context.scene.hairmesh):              # (the cheap test first: no project read)
            cls.poll_message_set('Nothing of the HairMesh is selected')
            return False
        _r, _P, sel = select.current(context)
        if not (sel.items or sel.anchors):                          # (pruned: ids of items gone never keep the key from Blender)
            cls.poll_message_set('Nothing of the HairMesh is selected')
            return False
        return True

    def execute(self, context):
        return delete_selection(self, context)


class HAIRMESH_OT_delete_ask(_ContextualDelete, bpy.types.Operator):
    """Delete the HairMesh selection after a short question (X with the tool active): the selected anchors, else the selected items. With nothing of the HairMesh selected the key is Blender's"""
    bl_idname = 'hairmesh.delete_ask'
    bl_label = 'Delete HairMesh Selection (Ask)'

    def invoke(self, context, event):
        _root, P, sel = select.current(context)
        return context.window_manager.invoke_confirm(self, event, title='HairMesh', message=delete_question(P, sel), confirm_text='Delete', icon='WARNING')


class HAIRMESH_OT_delete_now(_ContextualDelete, bpy.types.Operator):
    """Delete the HairMesh selection at once (Delete with the tool active): the selected anchors, else the selected items. With nothing of the HairMesh selected the key is Blender's"""
    bl_idname = 'hairmesh.delete_now'
    bl_label = 'Delete HairMesh Selection (Direct)'


class HAIRMESH_OT_select_circle(bpy.types.Operator):
    """Select anchors and curves with a circle (C): the circle follows the cursor; a left drag selects what it covers (a stroke starting over anchors paints anchors, one starting over a bare stretch of curve paints curves), Shift + drag deselects, the middle button turns, pans and zooms the view as usual, the wheel or + / - changes the radius, Esc or a right click leaves"""
    bl_idname = 'hairmesh.select_circle'
    bl_label = 'Circle Select'
    bl_options = {'REGISTER', 'UNDO'}

    radius: IntProperty(name='Radius', description='In pixels', default=25, min=1, max=500, subtype='PIXEL')

    @classmethod
    def poll(cls, context):
        return owner.visible(context)                               # even without a project: C must not fall into Blender's Circle Select of objects

    def invoke(self, context, event):
        v = View.of(context)
        if v is None:
            self.report({'INFO'}, 'HairMesh Circle Select needs a project and the 3D View')
            return {'CANCELLED'}
        self.view = v; self.sel = select.load(context.scene.hairmesh).prune(v.P)
        self.painting = None; self.deselect = False; self.changed = False
        self._circle(context, event)
        self._hud(context)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _circle(self, context, event):
        drawmod.overlay = ('circle', event.mouse_region_x, event.mouse_region_y, self.radius * self.view.ui)
        context.area.tag_redraw()

    def _hud(self, context):
        live.header(context.area, f'Circle Select (Radius: {self.radius} px)', CIRCLE_KEYS)

    def cancel(self, context):
        modal_keys.clear(context)                                   # (Blender ends the modal itself: a window closed, a file loaded)
        drawmod.overlay = None

    def modal(self, context, event):
        t = event.type; press = event.value == 'PRESS'
        if t == 'MOUSEMOVE':
            self._circle(context, event)
            if self.painting is not None:
                self._paint(context, event)
        elif t == 'MIDDLEMOUSE':
            # the close of lot 1.4c (question 15 of the stop of phase 2b, the owner's answer B): the middle button is
            # Blender's navigation inside the circle too (turn, Shift: pan, Ctrl: zoom); the circle stays on
            return {'PASS_THROUGH'}
        elif t == 'LEFTMOUSE' and press:
            self.deselect = event.shift
            v = self.view = View.of(context) or self.view          # (the view as it is now: the middle button may have turned it)
            x, y = event.mouse_region_x, event.mouse_region_y
            self.sight = None                                       # (a stroke: the view as it is now)
            inside = self._sight(context).anchors(pick.anchors_in_circle(v.anchors(self.sel), v.project, x, y, self.radius * v.ui))
            self.painting = 'ANCHORS' if inside else 'CURVES'      # the stroke's kind is decided where it starts
            self._paint(context, event)
        elif t == 'LEFTMOUSE' and event.value == 'RELEASE':
            self.painting = None
        elif t in {'WHEELUPMOUSE', 'NUMPAD_PLUS', 'EQUAL'} and press:
            self.radius = min(500, self.radius + CIRCLE_STEP_PX); self._circle(context, event); self._hud(context)
        elif t in {'WHEELDOWNMOUSE', 'NUMPAD_MINUS', 'MINUS'} and press:
            self.radius = max(1, self.radius - CIRCLE_STEP_PX); self._circle(context, event); self._hud(context)
        elif t in {'ESC', 'RIGHTMOUSE', 'RET'} and press:
            return self._finish(context)
        return {'RUNNING_MODAL'}

    def _sight(self, context):
        """pick.Sight of this view, built once per stroke (lot 1.4c, item 4: only what the view shows, unless X-Ray)"""
        sight = getattr(self, 'sight', None)
        if sight is None:
            with slow.part('circle select: what the view shows'):
                sight = self.sight = pick.Sight(context, self.view.root, self.view.P, self.view.project)
        return sight

    def _paint(self, context, event):
        v = self.view; x, y = event.mouse_region_x, event.mouse_region_y; r = self.radius * v.ui
        if self.painting == 'ANCHORS':
            ids = [a.id for a in self._sight(context).anchors(pick.anchors_in_circle(v.anchors(self.sel), v.project, x, y, r))]
            changed = self.sel.circle(anchor_ids=ids, deselect=self.deselect)
        else:
            sight = self._sight(context)
            ids = [c.id for c in pick.curves_in_circle(v.curves(), v.project, x, y, r) if sight.curve(c, x, y, r)]
            changed = self.sel.circle(curve_ids=ids, deselect=self.deselect)
        if changed:
            self.changed = True
            select.store(context.scene.hairmesh, self.sel); context.area.tag_redraw()

    def _finish(self, context):
        drawmod.overlay = None
        live.header(context.area, None); context.area.tag_redraw()
        return {'FINISHED'} if self.changed else {'CANCELLED'}

    def execute(self, context):
        self.report({'INFO'}, 'HairMesh Circle Select runs in the 3D View: press C with the tool active')
        return {'CANCELLED'}


class HAIRMESH_OT_reverse_curves(bpy.types.Operator):
    """Reverse the direction of the selected curves: the root (diamond anchor) becomes the tip; frozen handles, guide hits and attachments stay in place"""
    bl_idname = 'hairmesh.reverse_curves'
    bl_label = 'Reverse HairMesh Curves'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return owner.visible(context) and session.find_root(context) is not None

    def execute(self, context):
        root, P, sel = select.current(context)
        cs = edit.reverseCurves(P, select.curves_of(P, sel))
        if not cs:
            self.report({'INFO'}, 'Select curves first')
            return {'CANCELLED'}
        return _finish_edit(context, root, P, self.report, 'Curve direction reversed' if len(cs) == 1 else f'{len(cs)} curves reversed')


RECALC_DONE = 'Nothing to recalculate: Recalculate acts only on a handle frozen by "Delete Anchor, Keep Shape" or on a Smoothness below 1'


def recalc_targets(P, sel):
    """the anchors Recalculate resets: the selected ones, else every anchor of the selected curves"""
    anchors = select.anchors_of(P, sel)
    return anchors or list(dict.fromkeys(a for c in select.curves_of(P, sel) for a in c.anchors))


class HAIRMESH_OT_recalc_handles(bpy.types.Operator):
    """Recalculate the handles of the selected anchors (or of every anchor of the selected curves): frozen handles and smoothness tweaks dropped, back to clean automatic arcs"""
    bl_idname = 'hairmesh.recalc_handles'
    bl_label = 'Recalculate HairMesh Handles'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return owner.visible(context) and session.find_root(context) is not None

    @classmethod
    def description(cls, context, properties):
        try:
            _r, P, sel = select.current(context)
            if P is not None and not effects.recalcActs(P, recalc_targets(P, sel)):
                return RECALC_DONE
        except Exception:                                           # (a tooltip must never raise)
            pass
        return cls.__doc__

    def execute(self, context):
        root, P, sel = select.current(context)
        anchors = select.anchors_of(P, sel)
        if not anchors and not select.curves_of(P, sel):
            self.report({'INFO'}, 'Select anchors or curves first')
            return {'CANCELLED'}
        if not effects.recalcActs(P, recalc_targets(P, sel)):      # part 1 of the lot ux7 (the original says "Handles recalculated" anyway, 4808)
            self.report({'INFO'}, RECALC_DONE)
            return {'CANCELLED'}
        if anchors:
            edit.recalcHandles(P, anchors)
        else:
            edit.recalcCurves(P, select.curves_of(P, sel))
        return _finish_edit(context, root, P, self.report, 'Handles recalculated')


FRAME_NEED = "Numpad . frames the HairMesh selection: select anchors, curves, walls or a group first (with nothing of the HairMesh selected it stays Blender's View Selected)"


def frame_why(context):
    """why F (4.0, D4.3) does not act here, or None: a project, something of the HairMesh selected and, in a 3D View,
    the tool active (any sub-tool, as the original's F) — the key passes on otherwise (the Fluent pie on the owner's F)"""
    if not owner.visible(context):
        return 'HairMesh is not shown in this workspace'
    if not select.has_any(context.scene.hairmesh):
        return FRAME_NEED
    root, P, sel = select.current(context)
    if P is None:
        return 'No HairMesh project in this scene'
    if not (sel.items or sel.anchors):
        return FRAME_NEED
    if context.area is not None and context.area.type == 'VIEW_3D':
        from . import tool
        if not tool.is_active(context):
            return 'Numpad . frames the HairMesh selection with the HairMesh tool active (Shift+Alt+H)'
    return None


def view_tan_half(context, rv3d):
    """tan(fov / 2) of the 3D View along its narrower side: the viewport's sensor is 72 mm (36 mm × the view zoom
    of 2, CAMERA_PARAM_ZOOM_INIT_PERSP) across its wider side, as Blender's own View Selected sees it"""
    lens = getattr(context.space_data, 'lens', 50.0) or 50.0
    region = context.region
    w, h = (region.width, region.height) if region is not None else (1, 1)
    return 36.0 / lens * (min(w, h) / max(w, h, 1))


def frame_view(context, root, c, r):
    """the view on the box of frameBox: the center in the middle, back r / tan(fov / 2) (4398-4400); the view's
    direction stays"""
    from mathutils import Vector
    from .coords import to_blender
    rv3d = context.region_data
    if rv3d is None:
        return False
    s = max(root.matrix_world.to_scale())
    if rv3d.view_perspective == 'CAMERA':                           # (the camera itself never moves: the free view takes over)
        rv3d.view_perspective = 'PERSP'
    rv3d.view_location = root.matrix_world @ Vector(to_blender(c))
    rv3d.view_distance = r * s / max(view_tan_half(context, rv3d), 1e-6)
    return True


class HAIRMESH_OT_frame_selection(bpy.types.Operator):
    """Frame the HairMesh selection (numpad .): the selected anchors, else what is inside the selected curves, walls and groups (their anchors and converted meshes); with nothing of the HairMesh selected the key stays Blender's View Selected"""
    bl_idname = 'hairmesh.frame_selection'
    bl_label = 'HairMesh Frame Selection'
    bl_options = {'REGISTER'}

    @classmethod
    def poll(cls, context):
        why = frame_why(context)
        if why:
            cls.poll_message_set(why)
        return why is None

    def execute(self, context):
        root, P, sel = select.current(context)
        CM.rebuild_dirty(P)
        got = strands.frame_box(P, sel) if sel.strand else edit.frameBox(P, sel.items, select.anchors_of(P, sel))  # fork.36:
        if got is None:
            self.report({'INFO'}, 'Nothing to frame')
            return {'CANCELLED'}
        if context.area is None or context.area.type != 'VIEW_3D' or not frame_view(context, root, *got):
            self.report({'INFO'}, 'Numpad . frames in a 3D View')
            return {'CANCELLED'}
        context.area.tag_redraw()
        return {'FINISHED'}


_CLASSES = (HAIRMESH_OT_select, HAIRMESH_OT_select_all, HAIRMESH_OT_deselect_all, HAIRMESH_OT_delete_ask, HAIRMESH_OT_delete_now, HAIRMESH_OT_frame_selection, HAIRMESH_OT_select_curve_anchors, HAIRMESH_OT_move_anchors, HAIRMESH_OT_insert_anchor, HAIRMESH_OT_smooth_drag, HAIRMESH_OT_delete_selected,
            HAIRMESH_OT_select_circle, HAIRMESH_OT_reverse_curves, HAIRMESH_OT_recalc_handles)


def register():
    for cls in _CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
    drawmod.overlay = None; drawmod.snap_curve = None; drawmod.weld_cand = None
