# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Riel
"""Thickness and tilt on a Profile modifier's anchors (fork.32). Alt+S / Ctrl+T change each
value from its own start. The fields show the last anchor and set the same value on all."""
import copy
import math
import time

import bpy
from bpy.props import EnumProperty, FloatProperty
from bpy.types import PropertyGroup
from mathutils import Vector

from ..core import edit, groups, tube as TB, tubeanchor as TA
from . import deferred, draw, errorlog, live, owner, pick, select, session, strands  # fork.36: strands.say
from .coords import f32, field_same, to_blender
from .ops_draw import NAV_EVENTS
from .ops_gizmo import commit_release
from .ops_transform import DIGITS, can_run, snap, view_region

NEED = 'No Profile modifier on the selection: apply a profile first (Modifiers > Profile)'
HIDDEN = 'The Profile modifier of the selection is hidden: show it first'
NO_TWIST = 'Twist the Profile of the Curls is 0%'
STRAND = 'Thickness and Tilt belong to the anchors of the main curve: select one of those'  # fork.36:
MODAL_KEYS = ((('LMB', 'Enter'), 'Confirm'), (('RMB', 'Esc'), 'Cancel'), (('Digits',), 'Type a Value'),
              (('Ctrl',), 'Snap'), (('Shift',), 'Precision'))


def _tubes(P, tubes, it):
    if it.type == 'curve':
        return [t for t in tubes if t.src == it.id]
    if it.type == 'group':
        return [t for t in tubes if groups.isDescendant(P, t.src, it.id)]
    if it.type == 'xmod':
        it = P.items.get(it.tube)
    return [it] if it is not None and it.type == 'tube' else []


def _anchor_targets(P, tubes, anchors):
    """Group by the last selected anchor on each tube, in tubesAt order at a weld."""
    rank = {aid: i for i, aid in enumerate(anchors)}
    by_rank = {}
    for t in tubes:
        c = P.items.get(t.src)
        if c is None or c.type != 'curve':
            continue
        ids = {a.id for a in c.anchors if a.id in rank}
        if ids:
            last = max(rank[aid] for aid in ids)
            by_rank.setdefault(last, []).append((t, c, ids))
    return [pair for i in reversed(range(len(anchors))) for pair in by_rank.get(i, ())]


def _targets(P, sel):
    """One entry per modifier, including hidden ones for the sheet."""
    tubes = P.tubes()
    if not tubes:
        return []
    if sel.anchors:
        return _anchor_targets(P, tubes, sel.anchors)
    by_id = {}
    for iid in sel.items:
        it = P.items.get(iid)
        if it is None:
            continue
        for t in _tubes(P, tubes, it):
            c = P.items.get(t.src)
            if c is not None and c.type == 'curve' and c.anchors:
                by_id[t.id] = (t, c, {a.id for a in c.anchors})
    return list(by_id.values())


def found(P, sel):
    targets = _targets(P, sel)
    pairs = [(t, c, ids) for t, c, ids in targets if edit.isVisible(P, t)]
    return pairs, None if pairs else HIDDEN if targets else NEED


def _anchors(pairs):
    return {aid for _t, _c, ids in pairs for aid in ids}


def _active(c, ids, sel):
    """Index of the last selected anchor on the first matching curve."""
    for aid in reversed(sel.anchors):
        if aid in ids:
            return next(i for i, a in enumerate(c.anchors) if a.id == aid)
    return 0


def _sign(c, i, cam):
    # Positive tilt turns about -T: counter-clockwise looking down the lock.
    end = len(c.samples) - 1
    if end < 1:
        return 1
    j = min(i * 24, end)
    tangent = c.samples[min(j + 1, end)].p.clone().sub(c.samples[max(j - 1, 0)].p).normalize()
    return -1 if tangent.dot(cam) < -0.25 else 1


def _wire(P, pairs, matrix):
    """World lines along the corners and around the rings at the anchors."""
    def world(p):
        return tuple(matrix @ Vector(to_blender(p)))

    lines = []
    for t, c, _ids in pairs:
        if len(c.samples) < 2 or len(t.profile) < 3:
            continue
        preview = copy.copy(t)
        preview.p = dict(t.p)
        fr = TA.fractions(c)
        ts = sorted(set(fr).union(i / 47 for i in range(48)))
        ev = TA.evaluator(c, preview.p)
        if ev is not None and ev.tilts:
            ts = TA.sections(ts, ts, ev)                            # (only adds rings: every place is kept)
        rings = TB.ringsAt(P, preview, c, ts, 48)
        n = len(rings[0])
        corners = min(n, 12)
        for i in range(corners):
            j = i * n // corners
            lines.append([world(ring[j]) for ring in rings])
        at = dict(zip(ts, rings))
        for f in fr:
            ring = [world(p) for p in at[f]]
            lines.append(ring + ring[:1])
    return lines


def _degrees(angle):
    """Blender's ANGLE to the model's degrees, for the sheet and Adjust Last Operation."""
    return f32(math.degrees(angle))


class _AnchorValue:
    bl_options = {'REGISTER', 'UNDO'}
    tilt = False

    @classmethod
    def poll(cls, context):
        def why(message):
            if message.startswith('G / R / S '):
                message = 'Alt+S / Ctrl+T work with the HairMesh tool active (Shift+Alt+H), in Select (key 1)'
            cls.poll_message_set(message)
        return can_run(context, why)

    def _prepare(self, root, P, sel):
        if sel.strand:                                              # fork.36:
            strands.say(self, STRAND)
            return False
        self.pairs, why = found(P, sel)
        if why:
            self.report({'INFO'}, why)
            return False
        self.root = root; self.P = P; self.writing = False
        self.before = {t.id: (t.p, t.cl) for t, _c, _ids in self.pairs}
        return True

    def invoke(self, context, event):
        from .ops_select import View
        if context.region is None or context.region.type != 'WINDOW':
            region = view_region(context)
            if region is not None:
                with context.temp_override(region=region):          # (a button of the sheet)
                    return self._begin(context, event, View.of(context))
        return self._begin(context, event, View.of(context))

    def _begin(self, context, event, view):
        if view is None:
            return self.execute(context)
        sel = select.load(context.scene.hairmesh).prune(view.P)
        if not self._prepare(view.root, view.P, sel):
            return {'CANCELLED'}
        self.view = view; self.area = context.area
        ids = _anchors(self.pairs)
        self.count = len(ids)
        self.pivot = edit.medianPoint([view.P.anchors[i] for i in ids])
        _t, self.curve, active_ids = self.pairs[0]
        self.index = _active(self.curve, active_ids, sel)
        self.typed = ''; self.result = 0.0 if self.tilt else 1.0
        self.ctrl_ready = not (self.tilt and event.ctrl)
        self.next_wire = 0.0; self.wheel = False
        self._start(self._mouse(event))
        try:
            self._header()
            context.window_manager.modal_handler_add(self)
        except Exception:
            self.cancel(context)
            raise
        return {'RUNNING_MODAL'}

    def _mouse(self, event):
        region = self.view.region
        return Vector((event.mouse_x - region.x, event.mouse_y - region.y))

    def _start(self, m):
        """Start or resume after navigation, from the current value."""
        self.base = self.result
        self.m0 = m; self.last = m; self.virt = m.copy()
        p = self.view.project(self.pivot)
        self.c = Vector(p[:2]) if p is not None else m
        self.d0 = (m - self.c).length
        self.near = self.d0 < self.view.px(60)
        self.turn = 0.0
        self.a_last = math.atan2(m.y - self.c.y, m.x - self.c.x)
        if self.tilt:
            self.sign = _sign(self.curve, self.index, self.view.cam().clone().normalize())

    def _move(self, event):
        v = self.view
        m = self._mouse(event)
        project = pick.region_projector(v.region, v.rv3d, self.root.matrix_world)
        if project.key != v.project.key:                            # (the projector captured the old view matrix)
            v.project = project
            # The wheel leaves the mouse where it was. Orbit and pan use its motion themselves.
            self._start(self.last if self.wheel else m)
        self.wheel = False
        self.virt += (m - self.last) * (0.1 if event.shift else 1.0)
        self.last = m
        if self.tilt and not self.near:
            a = math.atan2(self.virt.y - self.c.y, self.virt.x - self.c.x)
            self.turn += (a - self.a_last + math.pi) % math.tau - math.pi
            self.a_last = a

    def _value(self, ctrl):
        if self.typed not in ('', '-', '.', '-.'):
            v = float(self.typed)
        else:
            dx = (self.virt.x - self.m0.x) / self.view.ui
            if self.tilt:
                v = self.base + (dx * 0.5 if self.near else math.degrees(self.turn) * self.sign)
                if ctrl and self.ctrl_ready:
                    v = snap(v, 5.0)
            else:
                v = self.base * (2 ** (dx / 100) if self.near else (self.virt - self.c).length / self.d0)
                if ctrl:
                    v = max(0.1, snap(v, 0.1))
        return max(-TA.R_MAX, min(TA.R_MAX, v)) if self.tilt else max(TA.S_MIN, min(TA.S_MAX, v))

    def _header(self):
        title, unit = ('Tilt', '°') if self.tilt else ('Thickness', '×')
        val = f'[{self.typed}{unit}]' if self.typed else f'{self.result:.1f}°' if self.tilt else f'{self.result:.3f}×'
        move = ('Right' if self.near else 'Around' if self.tilt else 'Away') + (': Turn' if self.tilt else ': Thicker')
        count = f'{self.count} anchor' + ('s' if self.count != 1 else '')
        live.header(self.area, f'HairMesh {title}: {val} ({count})', (*MODAL_KEYS, (('Move',), move)))

    def _edit(self, value):
        change = {'turn': value} if self.tilt else {'scale': value}
        for t, c, ids in self.pairs:
            p0, _cl = self.before[t.id]
            t.p = TA.edited(c, p0, ids, **change)
            t.dirty = True
        self.P.rev += 1

    def _apply(self, event):
        self.result = self._value(event.ctrl)
        self._edit(self.result)
        start = time.perf_counter()
        if start >= self.next_wire:
            draw.tube_wire = _wire(self.P, self.pairs, self.root.matrix_world)
            end = time.perf_counter()
            if end - start > 0.040:                                 # (keep the last wire while a slow one waits)
                self.next_wire = end + 4 * (end - start)
        live.schedule(self.root.name)
        self.area.tag_redraw()
        self._header()

    def modal(self, context, event):
        try:
            return self._modal(context, event)
        except Exception:
            self.cancel(context)
            raise

    def _modal(self, context, event):
        t = event.type; press = event.value == 'PRESS'
        if not event.ctrl:
            self.ctrl_ready = True                                 # (Ctrl still held from Ctrl+T does not snap)
        if t in {'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE'}:
            self._move(event)
        elif t in {'LEFT_CTRL', 'RIGHT_CTRL'}:
            if event.value == 'RELEASE':
                self.ctrl_ready = True
        elif press and t == 'BACK_SPACE':
            self.typed = self.typed[:-1]
        elif press and self.tilt and t in {'MINUS', 'NUMPAD_MINUS'}:
            self.typed = self.typed[1:] if self.typed.startswith('-') else '-' + self.typed
        elif press and t in DIGITS:
            if DIGITS[t] != '.' or '.' not in self.typed:
                self.typed += DIGITS[t]
        elif press and t in {'RET', 'NUMPAD_ENTER', 'LEFTMOUSE'}:
            return self._finish(context)
        elif press and t in {'ESC', 'RIGHTMOUSE'}:
            self.cancel(context)
            return {'CANCELLED'}
        elif t in NAV_EVENTS:
            self.wheel = t.startswith('WHEEL')
            return {'PASS_THROUGH'}
        else:
            return {'RUNNING_MODAL'}
        self._apply(event)
        return {'RUNNING_MODAL'}

    def _clear(self):
        draw.tube_wire = None
        live.header(self.area, None)

    def _finish(self, context):
        if self.result == (0.0 if self.tilt else 1.0):
            self.cancel(context)
            return {'CANCELLED'}
        if self.tilt:
            self.angle = math.radians(self.result)
        else:
            self.factor = self.result
        self._clear()
        return self._commit(context)

    def _commit(self, context):
        self.writing = True
        commit_release(context, self.root, self.P, [])
        select.redraw(context)
        return {'FINISHED'}

    def _restore(self, context):
        if self.writing:                                            # (the text may already have been written)
            session.forget_model(self.root.name)
        else:
            for t, _c, _ids in self.pairs:
                t.p, t.cl = self.before[t.id]
                t.dirty = True
            self.P.rev += 1
        live.cancel(self.root.name)
        live.update(context, self.root, commit=False)
        if not self.writing:                                        # (a pause may have rebuilt the live surface too)
            for t, _c, _ids in self.pairs:
                t.cl = self.before[t.id][1]

    def cancel(self, context):
        try:
            try:
                self._clear()
            finally:
                self._restore(context)
        except Exception:                                           # (Blender may already have closed the window)
            errorlog.record('profile anchors: cancel')

    def execute(self, context):
        if not self._prepare(*select.current(context)):
            return {'CANCELLED'}
        value = _degrees(self.angle) if self.tilt else f32(self.factor)
        if value == (0.0 if self.tilt else 1.0):
            return {'FINISHED'} if self.options.is_repeat else {'CANCELLED'}
        try:
            self._edit(value)
            return self._commit(context)
        except Exception:
            self._restore(context)
            raise


class HAIRMESH_OT_anchor_thickness(_AnchorValue, bpy.types.Operator):
    """Multiply the profile thickness at the selected anchors (Alt+S). Move away from their center, or right when starting near it, or type a factor"""
    bl_idname = 'hairmesh.anchor_thickness'
    bl_label = 'HairMesh Profile Thickness'

    factor: FloatProperty(name='Factor', description='The thickness at the anchors is multiplied by this', min=TA.S_MIN, max=TA.S_MAX, default=1.0, options={'SKIP_SAVE'})


class HAIRMESH_OT_anchor_tilt(_AnchorValue, bpy.types.Operator):
    """Turn the profile at the selected anchors (Ctrl+T). Move around their center, or right when starting near it, or type degrees"""
    bl_idname = 'hairmesh.anchor_tilt'
    bl_label = 'HairMesh Profile Tilt'
    tilt = True

    angle: FloatProperty(name='Angle', description='How far the profile turns at the anchors', subtype='ANGLE', min=-math.radians(TA.R_MAX), max=math.radians(TA.R_MAX),
                         default=0.0, options={'SKIP_SAVE'})


def _nondefault(t, c, ids=None):
    """Distinct anchors with a non-default value, including values between written ones."""
    if not t.p.get('k'):
        return set()
    return {a.id for a, value in zip(c.anchors, TA.atAnchors(c, t.p))
            if value != TA.DEFAULT and (ids is None or a.id in ids)}


class HAIRMESH_OT_anchor_profile_reset(bpy.types.Operator):
    """Reset thickness, tilt and curl twist at the selected anchors or on the whole Profile modifier"""
    bl_idname = 'hairmesh.anchor_profile_reset'
    bl_label = 'Reset'
    bl_options = {'INTERNAL', 'UNDO'}

    scope: EnumProperty(name='Reset', description='Set what to reset: the selected anchors or the whole modifier', items=(('ANCHORS', 'Selected Anchors', 'The selected anchors alone'), ('MODIFIER', 'Whole Modifier', 'Every anchor of the modifier')),
                        default='ANCHORS', options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return owner.visible(context) and session.find_root(context) is not None

    def execute(self, context):
        if self.scope == 'MODIFIER':
            from .ops_profile import selected_tube
            root, P, t = selected_tube(context)
            c = P.items.get(t.src) if t is not None else None
            pairs = [(t, c, None)] if c is not None else []
            why = None if pairs else NEED
        else:
            root, P, sel = select.current(context)
            if sel.strand:                                          # fork.36:
                strands.say(self, STRAND)
                return {'CANCELLED'}
            pairs, why = found(P, sel)
        changes = [(t, TA.cleared(c, t.p, ids)) for t, c, ids in pairs if _nondefault(t, c, ids)]
        if not changes:
            self.report({'INFO'}, why or 'No per-anchor values to reset')
            return {'CANCELLED'}
        for t, p in changes:
            t.p = p; t.dirty = True
        P.rev += 1
        commit_release(context, root, P, [])
        select.redraw(context)
        return {'FINISHED'}


# ---- the sheets ----

def _curls(P):
    """Active Curls by modifier, in one pass for the whole selection."""
    out = {}
    for x in P.of_type('xmod'):
        if x.kind == 'curl' and x.visible is not False:
            out.setdefault(x.tube, []).append(x)
    return out


def _get(index, convert=float):
    def getter(self):
        default = convert(TA.DEFAULT[index])
        root = session.find_root(bpy.context)
        if root is None:
            return default
        try:
            P = session.get_project(root)
        except Exception:
            return default
        tubes = P.tubes()
        if not tubes:
            return default
        # Matching the ids against the source curves already drops stale anchors.
        sel = select.load(bpy.context.scene.hairmesh)
        if not sel.anchors:
            return default
        curls = _curls(P) if index == 2 else None
        for t, c, ids in _anchor_targets(P, tubes, sel.anchors):
            if (curls is None or t.id in curls) and edit.isVisible(P, t):
                if not t.p.get('k'):
                    return default
                i = _active(c, ids, sel)
                return convert(TA.atAnchors(c, t.p)[i][index])
        return default
    return getter


def _set(key, convert=f32):
    index = 'srf'.index(key)

    def setter(self, v):
        root, P, sel = select.current(bpy.context)
        if not sel.anchors:
            return
        value = convert(v)
        changed = False
        curls = _curls(P) if key == 'f' else None
        for t, c, ids in found(P, sel)[0]:
            if curls is not None and t.id not in curls:
                continue
            # The shown anchor may have that value already, the others need not.
            if all(field_same(x[index], value) for a, x in zip(c.anchors, TA.atAnchors(c, t.p)) if a.id in ids):
                continue
            t.p = TA.edited(c, t.p, ids, **{key: value})
            t.dirty = True; changed = True
        if changed:
            deferred.changed(bpy.context, root)
    return setter


class HairMeshTubeAnchorProps(PropertyGroup):
    """The Profile fields on the anchor sheet, saved on release (deferred.py)."""
    tube_anchor_s: FloatProperty(name='Thickness', description='Multiply the profile radius at the selected anchors',
                                 min=TA.S_MIN, max=TA.S_MAX, soft_max=4.0, precision=3, step=1, default=1.0,
                                 get=_get(0), set=_set('s'))
    tube_anchor_r: FloatProperty(name='Tilt', description='Turn the profile about the curve at the selected anchors',
                                 subtype='ANGLE', min=-math.radians(TA.R_MAX), max=math.radians(TA.R_MAX),
                                 soft_min=-math.pi, soft_max=math.pi, precision=1, step=100,
                                 get=_get(1, math.radians), set=_set('r', _degrees))
    tube_anchor_f: FloatProperty(name='Curl Twist', description="Share of the Curls' Twist the Profile at the selected anchors",
                                 subtype='PERCENTAGE', min=0.0, max=100.0, precision=0, default=100.0,
                                 get=_get(2, lambda v: v * 100), set=_set('f', lambda v: f32(v / 100)))


TUBE_ANCHOR_ATTRS = frozenset(HairMeshTubeAnchorProps.__annotations__)


def anchor_block(context, P, sel):
    from .tool import block, buttons, dim, dim_op, field, why_item
    targets = _targets(P, sel) if sel.anchors else []
    if not targets:
        return None
    pairs = [(t, c, ids) for t, c, ids in targets if edit.isVisible(P, t)]
    ok = bool(pairs)
    rows = []
    for name, attr, icon in (('Thickness', 'tube_anchor_s', 'MOD_THICKNESS'), ('Tilt', 'tube_anchor_r', 'DRIVER_ROTATIONAL_DIFFERENCE')):
        op = ('op', 'hairmesh.anchor_' + name.lower(), '', icon, {}, {'list_text': name})
        rows.append([field(name, ('prop', attr, '', *dim(ok)), (1.0, [dim_op(op, ok)]))])
    by_tube = _curls(P)
    curls = [x for t, _c, _ids in pairs for x in by_tube.get(t.id, ())]
    if curls:
        turns = any(TB.curlTwist(x.p)[0] > 0 for x in curls)
        extra = () if turns else ((1.0, [why_item(NO_TWIST)]),)
        rows.append([field('Curl Twist', ('prop', 'tube_anchor_f', '', *dim(turns)), *extra)])
    reset = ('op', 'hairmesh.anchor_profile_reset', 'Reset', 'LOOP_BACK', {'scope': 'ANCHORS'})
    rows.append([buttons(context, dim_op(reset, any(_nondefault(*pair) for pair in pairs)))])
    if not ok:
        rows.append([why_item(HIDDEN)])
    n = len(_anchors(targets))
    title = 'Profile at the Anchor' + (f's ({n})' if n > 1 else '')
    return block('anchor_profile', title, 'MOD_SCREW', rows, True, None if ok else HIDDEN)


def modifier_rows(context, P, t):
    from .tool import label_buttons
    c = P.items.get(t.src)
    n = len(_nondefault(t, c)) if c is not None else 0
    if not n:
        return []
    count = len({a.id for a in c.anchors})
    return label_buttons(context, ('label', f'Per Anchor: {n} of {count} Set', 'NONE'),
                         ('op', 'hairmesh.anchor_profile_reset', 'Reset All', 'LOOP_BACK', {'scope': 'MODIFIER'}))


CLASSES = (HairMeshTubeAnchorProps, HAIRMESH_OT_anchor_thickness, HAIRMESH_OT_anchor_tilt, HAIRMESH_OT_anchor_profile_reset)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.WindowManager.hairmesh_tube_anchor = bpy.props.PointerProperty(type=HairMeshTubeAnchorProps)


def unregister():
    del bpy.types.WindowManager.hairmesh_tube_anchor
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
