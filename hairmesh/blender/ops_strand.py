# SPDX-License-Identifier: GPL-3.0-or-later
"""fork.36: Strand Curve clicks, drag lifetime and the Profile modifier's sheet."""
from math import hypot

import bpy
from bpy.props import BoolProperty, EnumProperty, IntProperty
from bpy.types import PropertyGroup

from ..core import curves as CM, edit
from ..core.selection import Selection
from . import deferred, live, owner, select, session, strands

NEED = 'Select a Profile modifier or its curve first'
NO_DUPLICATE = 'Strand curve anchors cannot be duplicated: right-click the strand curve to add one'
CURL_NOTE = 'The adjustments stay at their place along the length: after changing the turns of the Curls they may sit on another coil.'


def _change(P, t, p):
    t.p = p; t.dirty = True; P.rev += 1


class StrandDragMixin:
    def _strand_start(self, context, event, view, t, ids, sid, inserted=None):
        from ..core import tube as TB, tubesub as SUB
        if not edit.isVisible(view.P, t):                           # fork.36: ignore hidden modifiers
            return {'CANCELLED'}
        self.view = view; self.mode = 'strand'
        self.stube = t; self.sids = list(ids)
        self.sedit = None; self.sinserted = inserted
        self.sbutton = 'RIGHTMOUSE' if inserted is not None else 'LEFTMOUSE'
        self.soff = not SUB.on(t.p); self.ssaid = False
        self.spress = event.mouse_region_x, event.mouse_region_y
        self.spoint = TB.strand(view.P, t, view.P.items[t.src]).at[sid]
        self.snormal = view.cam()
        self.strand_hit0 = edit.planeHit(view.ray(event), self.spoint, self.snormal)
        live.header(context.area, 'HairMesh: Moving Strand Anchor(s)', ((('Esc',), 'Cancel'),))
        context.area.tag_redraw()
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _strand_modal(self, context, event):
        from .ops_draw import NAV_EVENTS
        from .ops_select import drag_threshold
        v = self.view
        if event.type == 'MOUSEMOVE':
            if self.sedit is None:
                x, y = self.spress
                if hypot(event.mouse_region_x - x, event.mouse_region_y - y) <= drag_threshold(context):
                    return {'RUNNING_MODAL'}
                if self.soff:
                    if not self.ssaid:
                        from .strand_edit import OFF                # fork.36: same hint as G / R / S
                        strands.say(self, OFF)
                        self.ssaid = True
                    return {'RUNNING_MODAL'}
                from .strand_edit import Edit
                self.sedit = Edit(v.P, self.stube, v.P.items[self.stube.src], self.sids)
            hit = edit.planeHit(v.ray(event), self.spoint, self.snormal)
            if hit is not None and self.strand_hit0 is not None:
                self.sedit.move(hit.sub(self.strand_hit0))
                live.schedule(v.root.name)
                context.area.tag_redraw()
        elif event.type == self.sbutton and event.value == 'RELEASE':
            return self._strand_end(context)
        elif event.value == 'PRESS' and (event.type == 'ESC' or (self.sbutton == 'LEFTMOUSE' and event.type == 'RIGHTMOUSE')):
            return self._strand_end(context, cancel=True)
        elif event.type in NAV_EVENTS:
            return {'PASS_THROUGH'}
        return {'RUNNING_MODAL'}

    def _strand_end(self, context, cancel=False):
        live.header(context.area, None)
        v = self.view
        if cancel:
            self._strand_restore()
            live.update(context, v.root, commit=False)
            select.redraw(context)
            return {'CANCELLED'}
        if self.sedit is not None and self.sedit.moved:
            self.sedit.commit(context, v.root)
        elif self.sinserted is not None:
            return select.commit(context, v.root, v.P)
        else:
            if self.sedit is not None and self.sedit.touched:       # fork.36: redraw live mesh back to p0 after back-in-place release
                live.update(context, v.root, commit=False)
            else:
                live.cancel(v.root.name)
            select.redraw(context)
        return {'FINISHED'}

    def _strand_restore(self):
        if self.sedit is not None:
            self.sedit.restore()
        if self.sinserted is not None:
            _change(self.view.P, self.stube, self.sinserted)
            select.store(self.view.context.scene.hairmesh, self.sbefore)


def click(op, context, event, view, sel, a, hd):
    if not strands.active(context):
        return None
    x, y = event.mouse_region_x, event.mouse_region_y
    got = strands.pick(view, sel, x, y)
    if got is None:
        return None
    d, t, sid = got
    other = [strands.screen_d(view, h.pos, x, y) for h in (a, hd) if h is not None]
    if not strands.strand_wins(d, min((v for v in other if v is not None), default=None), view):
        return None
    before = sel.copy()                                             # fork.36: restore selection if _strand_start fails
    hm = context.scene.hairmesh
    try:
        selected = sel.click_strand(t.id, sid, event.shift, event.ctrl)
        select.store(hm, sel)
        if not selected:
            select.redraw(context)
            return {'FINISHED'}
        return op._strand_start(context, event, view, t, sel.strand_ids, sid)
    except Exception:
        select.store(hm, before)
        try:
            live.header(context.area, None)
        except Exception:
            pass
        raise


def click_execute(op, context):
    from ..core import tubesub as SUB
    root, P, sel = select.current(context)
    t = P.items.get(op.strand) if P else None
    if t is None or t.type != 'tube' or not any(r[0] == op.strand_anchor for r in SUB.rows(t.p)):
        op.report({'ERROR'}, f'No strand anchor {op.strand_anchor} on modifier {op.strand}')
        return {'CANCELLED'}
    sel.click_strand(t.id, op.strand_anchor, op.extend, op.toggle)
    select.store(context.scene.hairmesh, sel); select.redraw(context)
    return {'FINISHED'}


def boxed(view, sel, rect, add, main_inside):
    ctx = getattr(view, 'context', None)
    if ctx is not None and not strands.active(ctx):                 # fork.36: never box-select strands outside SELECT
        return False
    if not strands._view_flag(view.P, 'showAnchors'):               # fork.36: match draw() visibility
        return False
    x0, y0, x1, y1 = rect
    best = []
    for t, c, S in strands.shown(view.P, sel):
        ids = [i for i, p in S.at.items() if (q := view.project(p)) is not None and q[2] <= 1  # fork.36: match screen_d depth
               and x0 <= q[0] <= x1 and y0 <= q[1] <= y1]
        if ids and sel.strand and t.id == sel.strand[0]:
            sel.select_strand(t.id, ids, add)
            return True
        if len(ids) > len(best):
            tube, best = t.id, ids
    if main_inside or not best:
        return False
    sel.select_strand(tube, best, add)
    return True


def rmb(op, context, event, view, ch):
    if not strands.active(context):
        return None
    hm = context.scene.hairmesh
    x, y = event.mouse_region_x, event.mouse_region_y
    sel = select.load(hm)
    got = strands.pick_line(view, sel, x, y)
    if got is None or (ch is not None and not strands.strand_wins(got[0], strands.screen_d(view, ch['point'], x, y), view)):
        return None
    from ..core import tubeanchor as TA, tubesub as SUB
    d, t, share, point = got
    c = view.P.items[t.src]
    p0 = t.p
    p, sid = SUB.inserted(p0, share, TA._loops(c.closed, c.anchors))  # fork.36: match tube.py closed rule
    if sid is None:
        if share < SUB.GAP:                                         # fork.36: distinct message near the fixed root
            msg = 'Too near the root: the strand curve starts there'
        elif len(SUB.rows(p0)) >= SUB.CAP:
            msg = f'At most {SUB.CAP} anchors on a strand curve'
        else:
            msg = 'Too near another strand anchor: add it a little further away'
        strands.say(op, msg)
        return {'FINISHED'}
    op.sbefore = sel.copy()
    try:                                                            # fork.36: restore model and selection if _strand_start fails
        _change(view.P, t, p)
        sel.click_strand(t.id, sid)
        select.store(hm, sel)
        return op._strand_start(context, event, view, t, [sid], sid, inserted=p0)
    except Exception:
        _change(view.P, t, p0)
        select.store(hm, op.sbefore)
        try:
            live.header(context.area, None)
        except Exception:
            pass
        raise


def line_at(view, x, y):
    # fork.36: the RMB line gesture must not start where insert_anchor adds a strand anchor
    return strands.active(view.context) and strands.pick_line(view, select.load(view.context.scene.hairmesh), x, y) is not None


def pick_at(view, x, y):
    return strands.active(view.context) and strands.pick(view, select.load(view.context.scene.hairmesh), x, y) is not None


def delete_question(P, sel):
    n = len(sel.strand_ids)
    return f'Delete {n} strand anchor{"s" if n != 1 else ""}?'


def delete_anchors(op, context, root, P, sel):
    from ..core import tubesub as SUB
    tube, ids = sel.strand
    t = P.items[tube]
    tip = any(r[1] == 1 and r[0] in ids for r in SUB.rows(t.p))
    n = len(ids) - int(tip)
    _change(P, t, SUB.removed(t.p, ids))
    msg = f'HairMesh: {n} strand anchor{"s" if n != 1 else ""} deleted' + (', the tip set back to 0' if tip else '')
    return select.commit(context, root, P, Selection([tube], []), op.report, msg)


def select_all(op, context, P, sel):
    if not sel.strand:
        return None
    from ..core import tubesub as SUB
    tube = sel.strand[0]
    ids = [r[0] for r in SUB.rows(P.items[tube].p)]
    if set(ids) <= set(sel.strand_ids):
        return None
    sel.select_strand(tube, ids)
    select.store(context.scene.hairmesh, sel); select.redraw(context)
    op.report({'INFO'}, f'{len(ids)} strand anchors selected (all) · A again: the anchors')
    return {'FINISHED'}


def _selected(context):
    from .ops_profile import selected_tube
    return selected_tube(context)


class _StrandOperator:
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return owner.visible(context) and session.find_root(context) is not None

    def _refuse(self, msg):
        self.report({'INFO'}, msg)
        return {'CANCELLED'}


class HAIRMESH_OT_strand_add(_StrandOperator, bpy.types.Operator):
    """Add an editable centre line to the selected Profile modifier."""
    bl_idname = 'hairmesh.strand_add'
    bl_label = 'Add Strand Curve'

    def execute(self, context):
        from ..core import tubesub as SUB
        root, P, t = _selected(context)
        if t is None and P is not None:
            sel = select.load(context.scene.hairmesh)
            t = next((it for i in reversed(sel.items) for it in P.tubes() if it.src == i), None)
        if t is None:
            return self._refuse(NEED)
        if 'sub' in t.p and not SUB.has(t.p):                       # fork.36: do not overwrite unknown/newer sub schema
            strands.say(self, 'This strand curve was made by a newer version: it cannot be edited here')
            return {'CANCELLED'}
        if SUB.has(t.p) and SUB.rows(t.p):                          # fork.36: allow replacing empty v1 sub
            return self._refuse('This modifier has a strand curve already')
        CM.rebuild_dirty(P)
        _change(P, t, SUB.made(P, t))
        return select.commit(context, root, P, Selection([t.id], []), self.report, f'Strand curve added: {len(SUB.rows(t.p))} anchors')


class HAIRMESH_OT_strand_remove(_StrandOperator, bpy.types.Operator):
    """Remove the strand curve and its adjustments from the selected modifier."""
    bl_idname = 'hairmesh.strand_remove'
    bl_label = 'Remove Strand Curve'

    def execute(self, context):
        from ..core import tubesub as SUB
        root, P, t = _selected(context)
        if t is None or not SUB.has(t.p):
            return self._refuse('Select a Profile modifier with a strand curve first')
        _change(P, t, SUB.without(t.p))
        return select.commit(context, root, P, Selection([t.id], []), self.report, 'Strand curve removed')


class HAIRMESH_OT_strand_reset(_StrandOperator, bpy.types.Operator):
    """Return strand anchors to their unadjusted positions."""
    bl_idname = 'hairmesh.strand_reset'
    bl_label = 'Reset'

    scope: EnumProperty(name='Scope', description='Set which strand anchors to reset', items=(('SELECTED', 'Selected', 'Reset the selected strand anchors.'),
                                             ('ALL', 'All', 'Reset all strand anchors.')), options={'SKIP_SAVE'})

    def execute(self, context):
        from ..core import tubesub as SUB
        root, P, t = _selected(context)
        sel = select.load(context.scene.hairmesh).prune(P) if P is not None else Selection()
        ids = sel.strand_ids if self.scope == 'SELECTED' else None
        if ids == []:
            return self._refuse('Select strand anchors first')
        if t is None or not any(any(r[2:]) for r in SUB.rows(t.p) if ids is None or r[0] in ids):  # fork.36: reset off-mode offsets too
            return self._refuse('Nothing to reset')
        _change(P, t, SUB.reset(t.p, ids))
        return select.commit(context, root, P, sel, self.report, 'Strand adjustments reset')


class HAIRMESH_OT_strand_no_duplicate(bpy.types.Operator):
    """Right-click the strand curve to add an anchor."""
    bl_idname = 'hairmesh.strand_no_duplicate'
    bl_label = 'Cannot Duplicate Strand Anchors'
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        from . import tool
        return tool.is_active(context) and bool(select.current(context)[2].strand)

    def execute(self, context):
        strands.say(self, NO_DUPLICATE)
        return {'CANCELLED'}


_SLIDE = {}                                                         # fork.36: drag-start base for strand_count slider


def _count(self):
    root, P, t = _selected(bpy.context)
    if t is None or 'sub' not in t.p:
        return 2
    from ..core import tubesub as SUB
    return len(SUB.rows(t.p)) or 2


def _set_count(self, v):
    from ..core import tubeanchor as TA, tubesub as SUB
    root, P, t = _selected(bpy.context)
    if t is None or not SUB.has(t.p):
        _SLIDE.clear()
        return
    c = P.items.get(t.src)
    if c is None:
        _SLIDE.clear()
        return
    key = (root.name, t.id)
    ends = deferred.ended()
    saved = _SLIDE.get(key)
    starting = not (saved is not None and t.p is saved[1] and saved[2] == ends)
    if not starting:                                                # fork.36: resample from drag-start base to avoid drift
        base = saved[0]
        sel0 = saved[3]
    else:
        _SLIDE.clear()
        base = t.p
        sel0 = None
    if len(SUB.rows(t.p)) == v:
        return
    res = SUB.resampled(base, v, TA._loops(c.closed, c.anchors))
    out = {**t.p, 'sub': res['sub']} if 'sub' in res else dict(t.p)  # fork.36: preserve keys added in-place (e.g. rRef)
    _change(P, t, out)
    scene = bpy.context.scene
    hm = scene.hairmesh
    sel = select.load(hm)
    if starting:                                                    # fork.36: keep drag-start selection for Esc restore
        sel0 = sel.copy()
    _SLIDE[key] = (base, out, ends, sel0)
    select.store(hm, Selection(sel.items, sel.anchors))
    deferred.changed(bpy.context, root)
    if starting:
        sid = scene.as_pointer() if hasattr(scene, 'as_pointer') else getattr(scene, 'name', id(scene))
        def _restore_sel(scene=scene, sel0=sel0):                   # fork.36: restore to the scene active at drag start
            select.store(scene.hairmesh, sel0.copy())
            select.redraw(bpy.context)
        deferred.on_restore(_restore_sel, key=('strand_selection', sid))


def _on(self):
    root, P, t = _selected(bpy.context)
    if t is None or 'sub' not in t.p:
        return False
    from ..core import tubesub as SUB
    return SUB.on(t.p)


def _set_on(self, v):
    from ..core import tubesub as SUB
    _SLIDE.clear()                                                  # fork.36: another setter invalidates slider base
    root, P, t = _selected(bpy.context)
    if t is None or not SUB.has(t.p) or SUB.on(t.p) == v:
        return
    _change(P, t, SUB.switched(t.p, v))
    deferred.changed(bpy.context, root)


class HairMeshStrandProps(PropertyGroup):
    strand_count: IntProperty(name='Anchors', description='The number of anchors of the strand curve: the adjustments are read again at the new places',
                              min=2, max=48, get=_count, set=_set_count)
    strand_on: BoolProperty(name='Use the Adjustments', description='The strand curve moves the lock; off: the lock as without it, the adjustments kept',
                            get=_on, set=_set_on)


STRAND_ATTRS = frozenset(HairMeshStrandProps.__annotations__)


def strand_rows(context, P, t):
    from .tool import GAP, block, buttons, dim_op, field, why_item
    has = False
    rows = ()
    if 'sub' in t.p:
        from ..core import tubesub as SUB
        has = SUB.has(t.p)
        rows = SUB.rows(t.p)
    if not has:                                                     # fork.36: branch on SUB.has so empty v1 sub can be removed
        inner = [[buttons(context, ('op', 'hairmesh.strand_add', 'Add Strand Curve', 'ADD', {}))]]
    else:
        inner = []
        if rows:
            sel = select.load(context.scene.hairmesh)
            k = len(sel.strand_ids) if sel.strand and sel.strand[0] == t.id else 0
            note = ()
            if SUB.moved(t.p) and any(x.tube == t.id and x.visible is not False and x.kind in ('curl', 'noise') for x in P.of_type('xmod')):
                note = ((1.0, [why_item(CURL_NOTE)]),)
            inner = [[field('Anchors', ('prop', 'strand_count', ''), *note)], [('prop', 'strand_on', 'Use the Adjustments')]]
            if k:
                inner.append([('label', f'{k} of {len(rows)} Anchors Selected', 'NONE')])
            reset = ('op', 'hairmesh.strand_reset', 'Reset Selected', 'LOOP_BACK', {'scope': 'SELECTED'})
            inner.append([buttons(context, dim_op(reset, bool(k)), ('op', 'hairmesh.strand_reset', 'Reset All', 'LOOP_BACK', {'scope': 'ALL'}))])
        inner.append([buttons(context, ('op', 'hairmesh.strand_remove', 'Remove Strand Curve', 'X', {}))])
    return [[GAP], block('strand_curve', 'Strand Curve', 'CURVE_DATA', inner, True)]


CLASSES = (HairMeshStrandProps, HAIRMESH_OT_strand_add, HAIRMESH_OT_strand_remove, HAIRMESH_OT_strand_reset, HAIRMESH_OT_strand_no_duplicate)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.WindowManager.hairmesh_strand = bpy.props.PointerProperty(type=HairMeshStrandProps)


def unregister():
    del bpy.types.WindowManager.hairmesh_strand
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
