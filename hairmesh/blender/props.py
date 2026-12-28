# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Riel
"""The tool's state, kept on the Scene (so it is saved with the .blend and takes part in undo): the active sub-tool
and, from step 3.3 on, the selection (ids of the model, never Blender objects)."""
import bpy
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty, StringProperty
from bpy.types import PropertyGroup

from ..core import groups as G
from . import anchorcoords, live_shader, slow
from .coords import LENGTH_PRECISION, LENGTH_UNITS, f32, field_same, length_text as coords_length_text, root_scale

# every sub-tool of the WorkSpaceTool (the original's S.tool: 'cursor' = select, 'draw', 'scissors', 'guide', 'crown';
# its 'modifier' is the Modifiers tab of the D here, tool.TABS, the owner's decision), with its key and the step of
# docs/fase-4-plano.md that makes it work (4.0, D4.1 / D4.2): the enum items, the key, the Q pie slot. Only the READY
# ones exist anywhere (the header row, the Q pie, the D, the N panel, the keymap): nothing is ever shown that does
# nothing. A step that makes one work adds it to READY_STEPS. The numbers are in saved files: they never change.
SUBTOOL_PLAN = (
    # (key, label, description, icon, enum number, step, key type ('ALT+ONE': with modifiers, keymaps.subtool_event), Q pie slot)
    ('SELECT', 'Select', 'Select: select and move anchors and curves (1); double click a curve: its anchors; Esc comes back here', 'RESTRICT_SELECT_OFF', 0, '3', 'ONE', 0),
    ('DRAW', 'Draw', 'Draw: draw a curve on the head — each click places an anchor, Enter finishes (2)', 'GREASEPENCIL', 1, '3', 'TWO', 1),
    ('SCISSORS', 'Scissors', 'Scissors: drag a line across curves to cut them, or cut a wall in two (3 or K)', 'SCULPTMODE_HLT', 2, '3', 'THREE', 2),
    ('GUIDES', 'Guides', 'Guides: guide lines — drag a line across curves, place a NURBS disc or draw one with the pencil; the loops follow them (4)', 'IPO_LINEAR', 3, '4.2', 'FOUR', 4),
    ('CROWN', 'Crown', 'Crown: place the whorl on the head, the parting, the connector and the crown curves (5)', 'FORCE_VORTEX', 4, '4.3', 'FIVE', 5),
    ('BRUSH', 'Brush', 'Brush: move, smooth, inflate or shrink the anchors under a circle (Alt+1)', 'BRUSH_DATA', 7, '4.9m', 'ALT+ONE', None),   # (fork.37, the owner's request: Alt+1, M before)
    ('EDGES', 'Edges', 'Edges: pick edges of a converted mesh and turn the path into curves (V)', 'EDGESEL', 6, '4.9v', 'V', None),
)
READY_STEPS = frozenset({'3', '4.2', '4.3', '4.9m', '4.9v'})        # (4.2: Guides; 4.3: Crown; 4.9m: the anchor brush; 4.9v: Edges)


def ready_subtools(ready=READY_STEPS):
    """the SUBTOOL_PLAN rows that work (their step is done), in order"""
    return tuple(t for t in SUBTOOL_PLAN if t[5] in ready)


# the EnumProperty items of the sub-tools that work
SUBTOOLS = tuple(t[:5] for t in ready_subtools())
SUBTOOL_NUMBERS = frozenset(t[4] for t in SUBTOOLS)
# the Scissors' three modes (S.cutMode, the tool panel's buttons 11383-11395; Split Ends since 1.0.2)
CUT_MODES = (
    ('CURVE', 'Curve', 'Cut curves: drag a line across them', 'CURVE_DATA', 0),
    ('SURFACE', 'Wall', 'Cut a wall in two along a curve placed on it anchor by anchor', 'SURFACE_NSURFACE', 1),
    ('SPLIT', 'Split Ends', 'Click a curve: from there to its tip it splits into two branches (a Y curve)', 'MOD_EDGESPLIT', 2),
)


# the Guides' three modes (S.guideMode, the tool panel's buttons 9015-9017)
GUIDE_MODES = (
    ('LINE', 'Line', 'Drag a line across the selected curves (none selected: every visible one); the loops pass through the crossings', 'IPO_LINEAR', 0),
    ('DISC', 'NURBS Disc', 'Click on the hair: a ring around the head at that height; the curves passing through it get a guide loop', 'MESH_CIRCLE', 1),
    ('PENCIL', 'Pencil', 'Hold the left button and draw a loop around the hair: it closes by itself back at the start, or press Enter; Esc cancels', 'GREASEPENCIL', 2),
)


def _known_subtool(self, value, is_set):
    """the sub-tool as it is read: a number no item has — 5 in a file saved while Modifiers was a sub-tool — is Select.
    Blender reads such a value as '' and no sub-tool would answer a click. On every read, not in load_post: it covers
    every scene of the file, one appended later, and the add-on enabled with the file open"""
    return value if value in SUBTOOL_NUMBERS else 0


def _redraw(self, context):
    for area in context.screen.areas if context.screen else ():
        if area.type == 'VIEW_3D':
            area.tag_redraw()


def _leave_pencil(self, context):
    """4.2: another sub-tool or Guides mode drops the pencil loop being drawn (4713, 9016); then the redraw"""
    if self.subtool != 'GUIDES' or self.guide_mode != 'PENCIL':
        from . import ops_guides
        if ops_guides.pencil is not None:
            ops_guides.cancel_pencil()
    if self.subtool != 'DRAW':
        from .ops_draw import end_clear
        end_clear()                                                 # (the Draw's highlight of where an end joins: lot 1.4c, phase 2b)
    if self.subtool != 'CROWN':
        from .ops_crown import clear_preview
        clear_preview()                                             # (Fork: the dome under the cursor — back in Crown it shows at the next move, not where it was)
    _redraw(self, context)


def _crown_click_changed(self, context):
    """Fork (Nemy131/hairmesh): Click Creates switched — the dome's preview under the cursor from the next move only"""
    from .ops_crown import clear_preview
    clear_preview()
    _redraw(self, context)


def _draw_mode_changed(self, context):
    """the Draw's mode changed: the highlight of where an end joins goes (Lock's hover lights nothing); fork.45: the width
    circle's header follows between Lock and Strand; then the redraw"""
    from . import brush
    from .ops_draw import end_clear
    end_clear()
    brush.draw_mode_changed(context)
    _redraw(self, context)


def _toggle_live(self, context):
    from . import live
    live.set_visible(context, self.live_preview)


def _toggle_smoothing(self, context):
    from . import smoothing
    smoothing.apply_all(self.id_data)
    _redraw(self, context)


# ---- the sliders of the Anchor and Curve panels (phase 3.3): views on the model, nothing stored on the scene ----
# get: the value of the last selected anchor / curve (what the original's panel shows, 8630, 8641); set: every
# selected anchor / curve (8634, 8701), then the model is saved (one undo step) and the live walls follow.

def _current():
    from . import select
    return select.current(bpy.context)


@slow.timed('a field of the Anchor / Curve / Wall sheet')
def _after_set(root, P, touch=None):
    from . import live, select
    from . import session
    session.save_project(root, P)
    if touch:
        live.touch(root, touch)                                     # S.surfDirty, limited to the locks of these curves (bit-identical: live.touch)
    live.update(bpy.context, root)                                  # the preview follows now, inside the property's own undo step
    select.redraw(bpy.context)


def _after_slide(root, rebuild=True):
    """the end of a slider's setter (lot 4.8b): the model has the value; the preview and the undo step follow when the
    interaction ends (deferred.py), so a drag only moves the number"""
    from . import deferred
    deferred.changed(bpy.context, root, rebuild)


# ---- the surface panel (phase 3.5, 8745-8822): views on the LAST selected wall (renderProps shows the last selected
# item); a slider's float32 goes back to the short decimal the original would store (f32). Width segments are shown
# as the slider of the original (segs - 1: 0 = one quad wide); Clean topology applies to every selected wall.
def _wall(key):
    """(root, P, wall, value of key) for the last selected wall, or (None, None, None, None)"""
    from . import select
    root, P, sel = _current()
    sf = select.last_wall(P, sel) if P is not None else None
    return (root, P, sf, sf.p.get(key)) if sf is not None else (None, None, None, None)


# fork (1.2.0+fork.2): the Shape sliders below change every selected wall, not only the last one (Clean already did)
MULTI_WALL_KEYS = ('segs', 'segOff', 'segSpread', 'bulge', 'tfade', 'toff')


def selected_walls(P, sel, last):
    """fork: the walls a Shape slider reaches: every selected wall (the shown one, `last`, included, once), in selection order"""
    from . import select
    walls = select.walls_of(P, sel)
    if last is not None and last not in walls:
        walls.append(last)
    return walls


def _wall_prop(key, kind, default=0.0):
    def get(self):
        _root, _P, sf, v = _wall(key)
        if sf is None:
            return False if kind in ('bool', 'b2on', 'clean') else 0
        if kind == 'int1':
            return max(0, int(v or 0) - 1) if v is not None else 0
        if kind in ('bool', 'b2on', 'clean'):
            return bool(v)
        if v is None:
            return float(default(sf.p) if callable(default) else default)
        return float(v)

    def set(self, v):
        from ..core import walls as WL
        from . import select
        root, P, sf, _old = _wall(key)
        if sf is None:
            return
        touch = None
        if kind == 'int1':
            walls = selected_walls(P, _current()[2], sf) if key in MULTI_WALL_KEYS else [sf]
            if len(walls) > 1:                                      # fork: all selected walls; those that show the value already (a missing one shows 0) are left alone
                todo = [w for w in walls if max(0, int(w.p.get(key) or 0) - 1) != int(v)]
                if not todo:
                    return
                for w in todo:
                    WL.setWallProp(P, w, key, int(v) + 1)
                return _after_slide(root)
            if int(v) + 1 == sf.p.get(key):
                return
            WL.setWallProp(P, sf, key, int(v) + 1)
            return _after_slide(root)
        elif kind == 'bool':
            WL.setWallProp(P, sf, key, bool(v))
        elif kind == 'b2on':
            WL.setSecondSurface(P, sf, bool(v))
        elif kind == 'clean':
            _r, _P, sel = _current()
            walls = select.walls_of(P, sel)
            if sf not in walls:
                walls.append(sf)
            WL.setClean(P, walls, bool(v)); touch = [c for w in walls for c in (w.a, w.b)]   # the loops of these locks go straight across (surfDirty, 8793)
        else:
            from ..core import effects as E
            walls = selected_walls(P, _current()[2], sf) if key in MULTI_WALL_KEYS else [sf]
            if len(walls) > 1:                                      # fork: all selected walls; compared exactly (the sheet's "values differ" does too), a missing value is 0
                todo = [w for w in walls if float(w.p.get(key) or 0) != f32(v)]
                if not todo:
                    return
                for w in todo:
                    WL.setWallProp(P, w, key, f32(v))
                return _after_slide(root)
            if key in ('tfade', 'toff') and float(sf.p.get(key) or 0) == f32(v):
                return
            if field_same(sf.p.get(key), f32(v)):
                return
            acts = key not in ('bfade', 'jfade', 'tfade', 'toff') or E.fadeActs(P, sf, key)
            was = sf.dirty
            WL.setWallProp(P, sf, key, f32(v))
            if not acts:
                sf.dirty = was                                      # (a dimmed fade: the grid would come out the same — lot ux8, part 2)
            return _after_slide(root, acts)
        _after_set(root, P, touch)
    return get, set


# ---- fork.16: the Patch sheet (core/patches.py): views on the LAST selected patch ----
def _patch():
    """fork.16: (root, P, patch) for the last selected patch, or (None, None, None)"""
    from . import select
    root, P, sel = _current()
    it = select.last_item(P, sel) if P is not None else None
    return (root, P, it) if it is not None and it.type == 'patch' else (None, None, None)


def selected_patches(P, sel, last):
    """fork.16 review C7: the patches a field of the Patch sheet reaches: every selected patch (the shown one, `last`,
    included, once), in selection order — as the wall Shape sliders reach every selected wall (fork.3)"""
    pts = [x for x in (P.items.get(i) for i in sel.items) if x is not None and x.type == 'patch']
    if last is not None and last not in pts:
        pts.append(last)
    return pts


PATCH_TOOL_BUSY = 'Finish the Patch tool first: Enter confirms, Esc cancels'


def _patch_prop(key, kind):
    """fork.16: get / set of a Patch property (rows, cols, bulge, flip): shown for the last selected patch, set on every
    selected patch through patches.setPatchProp (review C7); a patch the value does not suit (the 3-sided rule) is left
    as it was and live.notify says so. Bulge, a slider, saves once its drag ends (_after_slide, as the walls' Bulge);
    the others save at once (_after_set). Ignored while the Patch tool runs (review C1: the tool owns the patch then)."""
    def get(self):
        root, P, pt = _patch()
        if pt is None:
            return False if kind == 'bool' else (0.0 if kind == 'float' else 0)
        if kind == 'int' and pt.match:
            from . import live
            rows, cols, _, _ = live.patch_match_info(root, P, pt)
            return rows if key == 'rows' else cols
        v = getattr(pt, key)
        if kind == 'bool':
            return bool(v)
        if kind == 'float':
            return float(v)
        return int(v)

    def set(self, v):
        from ..core import patches
        from . import live, wording
        root, P, pt = _patch()
        if pt is None:
            return
        val = bool(v) if kind == 'bool' else f32(v) if kind == 'float' else int(v)
        from . import state
        if state.has('patch_tool'):                                 # (review C1: patch_tool.DRAW, the modal running)
            live.notify(bpy.context, PATCH_TOOL_BUSY)
            return
        todo = [q for q in selected_patches(P, _current()[2], pt) if (bool(getattr(q, key)) != val if kind == 'bool' else
                not field_same(q.bulge, val) if kind == 'float' else int(getattr(q, key)) != val)]
        if not todo:
            return
        bad = []
        for q in todo:
            if kind == 'int' and q.match and key in live.patch_match_info(root, P, q)[2]:
                bad.append(patches.MATCH_FIXED.format(what='Rows' if key == 'rows' else 'Columns'))
                continue
            msg = patches.setPatchProp(P, q, key, val)
            if msg:
                bad.append(msg)
        if bad:
            live.notify(bpy.context, wording.core(bad[0]) + (f' ({len(bad)} of {len(todo)} selected patches left as they were)' if len(todo) > 1 else ''))
        if len(bad) == len(todo):
            return
        if kind == 'float':
            return _after_slide(root)                               # (the drag of the slider: one save when it ends)
        _after_set(root, P)
    return get, set


def _get_smooth(self):
    root, P, sel = _current()
    a = P.anchors.get(sel.last_anchor) if P is not None and sel.anchors else None
    return a.smooth if a is not None else 1.0


def _set_smooth(self, v):
    from ..core import edit
    from . import select
    root, P, sel = _current()
    anchors = [a for a in select.anchors_of(P, sel) if not a.man] if P is not None else []   # (fork: handles edited by hand keep Smoothness 1)
    if not anchors:
        return
    v = f32(v)                                                      # the slider's float32 as the short decimal the original would store
    if any(a.smooth != v for a in anchors):
        edit.setSmooth(P, anchors, v)
        _after_slide(root)


def _curve_prop(key):
    def get(self):
        root, P, sel = _current()
        if P is None or not sel.items:
            return 0.0
        it = P.items.get(sel.items[len(sel.items) - 1])
        v = getattr(it, key, None) if it is not None and it.type == 'curve' else None
        return float(v) if v is not None else 0.0

    def set(self, v):
        from ..core import curves as CM, edit
        from . import select
        root, P, sel = _current()
        cs = select.curves_of(P, sel) if P is not None else []
        if not cs:
            return
        v = f32(v)
        if all((getattr(c, key, None) or 0.0) == v for c in cs):
            return
        if key == 'asm':
            CM.evenAnchors(P, cs, v)
        else:
            edit.setCurveProp(P, cs, key, v)
        _after_slide(root)
    return get, set


# ---- the selected group (3.6; since 15/10/2026 the last selected item when it is a group, chosen in the HairMesh
# Outliner as in the original, ops_groups.selected_group — its panel is renderProps 8645-8689), and the Conversion panel (9028-9130): the
# sliders over the ticked groups (setConv), the project's X-Ray. Every setter saves the model (one undo step), keeps
# the collections in step and rebuilds the preview inside the same step.
GUIDE_MODE_ITEMS = (('auto', 'Auto', 'Show curves and anchors only while working with something inside this group (free curves stay visible with the label)', 'NONE', 0),
                    ('show', 'Show', 'Curves and anchors are always shown', 'NONE', 1),
                    ('hide', 'Hide', 'Curves and anchors are hidden', 'NONE', 2))
SYM_AXIS_ITEMS = (('x', 'X', 'Mirror across the X plane through the head center', 'NONE', 0),
                  ('y', 'Y', 'Mirror across the Y plane through the head center (the vertical axis, Z in Blender)', 'NONE', 1),
                  ('z', 'Z', 'Mirror across the Z plane through the head center (the depth axis, -Y in Blender)', 'NONE', 2))
TIP_MODE_ITEMS = (('point', 'Point', 'All columns meet in one vertex', 'NONE', 0),
                  ('gradual', 'Gradual', 'One column is removed per loop towards the tip (one triangle per loop)', 'NONE', 1))
# the original's slider titles (475-481)
CONV_DESC = {'step': 'Distance between neighboring loops along the lock (0: the default, the head height / 24). Set it from the height of the active object with the button beside. With nothing ticked it is the project loop step: the step of the locks outside every group and of new groups, the one the groups are compared with (≠), and how close welded trunks of two locks must be to share a loop (a tenth of it)',
             'dev': 'How much a loop\'s size may differ from the loop step, by the curvature: a step of 10 and Deviation 50% give loops from 5 to 15 (shorter on bends, longer on straight parts or where loops must line up). Gaps longer than step × (1 + deviation) always get extra loops',
             'straighten': 'Fixes sharp diagonal loops: loop edges are turned square to their walls. A narrow strip between close curves is kept straight across first — the slant left goes into the wide walls. Higher — more places are fixed and more strongly',
             'loopOrient': 'Set the direction of the loops: 0 — horizontal (aligned across locks); 1 — perpendicular to the lock. Steep parts stay aligned across locks either way',
             'tipMode': 'Point: all columns meet in one vertex. Gradual: one column is removed per loop towards the tip (one triangle per loop)',
             'relax': 'Evens out the loop spacing along every curve (guide and shared loops stay in place)',
             'mergeTrunks': 'Where locks run along welded curves (a common trunk), Convert welds their coincident vertices and removes the double walls: facing walls both go, same-facing walls keep one. The live preview welds the touching edges of those locks too',
             'mergeDist': 'Set how far apart vertices of locks welded along a trunk may lie to be welded into one. Auto: a quarter of the loop step (0 or the button beside). Lock tips are never welded. Convert and the live preview read it with Merge Shared Trunks on',
             # (1.0.3: the checkbox #detailProxy, hair-modeler.clean.html:574 there)
             'proxy': 'Place the loops of a lock with detail on it (a dent, a groove, curves forking inside it: X / Y) as on the simple tube around the detail, and carry them over to the detailed curves: straight rings instead of chevrons. Loops get up to 15% denser there. Places where locks part (welded trunks, forks) are not touched; a simple tube is built as before'}


def _group():
    """(root, P, the selected group or None); (None, None, None) without a project"""
    from . import select
    root, P, sel = _current()
    if P is None:
        return None, None, None
    return root, P, select.selected_group(P, sel)


@slow.timed('a field of the Group sheet')
def _after_group(root, P, touch=None):
    from . import live, ops_groups, select, session
    session.save_project(root, P)
    ops_groups.sync_collections(bpy.context, root, P)
    if touch:
        live.touch(root, touch)                                     # S.surfDirty, limited to the locks of these curves
    live.update(bpy.context, root)
    select.redraw(bpy.context)


def _conv_touch(P, g, key, scope):
    """(the curves whose locks a conversion parameter changes, whether to update the preview): the
    locks that read the group (and, from the Conversion tab, the ticked groups and those inside them, else the
    project defaults; its step is the project loop step too, which the trunk backfill reads, 2726) — effects.convTouch.
    Nothing to rebuild for a value no lock reads (part 2 of the lot ux8: the dimmed sliders of a group without walls
    of its own rebuilt its 59 curves). Merge Shared Trunks and Merge Distance refill the mesh with the cached rows."""
    from ..core import effects as E
    if key in ('mergeTrunks', 'mergeDist'):
        return [], True
    every = lambda: [c.id for c in P.curves()]                      # noqa: E731
    if scope == 'group':
        t = E.convTouch(P, {g.id}, {key})
        return (every() if t is None else t), bool(t is None or t or P.conv)   # (3.7: a pending conversion reads every value: regenConversion, 13191)
    targets = G.convTargets(P)
    project = key == 'step' or not targets                          # setConv (13186): S takes it (the step always)
    t = E.convTouch(P, {x.id for x in targets}, {key}, project=project)
    return (every() if t is None else t), bool(t is None or t or project or P.conv)


def _get_group_name(self):
    _r, _P, g = _group()
    return g.name if g is not None else ''


def _set_group_name(self, v):
    root, P, g = _group()
    if g is None:
        return
    if G.renameItem(P, g, v):                                       # the outliner's rename (8278)
        G.panelsRendered(P, g.id)
        _after_group(root, P)


def shown_color(P, g):
    """the color a group's swatch shows: its own, or — while a group above covers it (the swatch is locked) — the
    color of that group, the one its curves and walls show (tintOf 754; part 2 of the manual test of the lot ux5:
    the locked swatch showed the child's own color). The child's own color stays stored and comes back when the
    group above loses its color."""
    from . import draw
    if g is None or g.type != 'group':
        return draw.hex_rgb(G.DEFAULT_COLOR)
    cov = G.colorCoveredBy(P, g)
    c = draw.hex_rgb((cov or g).color) if (cov or g).color else None
    return c or draw.hex_rgb(G.DEFAULT_COLOR)


def _get_group_color(self):
    _r, P, g = _group()
    return shown_color(P, g)


def _set_group_color(self, v):
    root, P, g = _group()
    if g is None:
        return
    css = '#%02x%02x%02x' % tuple(max(0, min(255, round(x * 255))) for x in v)
    G.setColor(P, g, css); G.panelsRendered(P, g.id)
    _after_group(root, P)


def _sym_weld_dist_get(self):
    """fork.12: the group's Weld Seam distance (project units): its own, else the auto one (convert.seamWeldDefault)"""
    from ..core import convert as CV
    _r, P, g = _group()
    if g is None:
        return 0.0
    d = (g.sym or {}).get('weldDist')
    return float(d) if d else CV.seamWeldDefault(P)


def _sym_weld_dist_set(self, v):
    root, P, g = _group()
    if g is None:
        return
    if abs(v - _sym_weld_dist_get(self)) <= SAME_TOL * max(1.0, abs(v)):
        return
    G.setSym(P, g, weldDist=f32(v) if v > 0 else 0.0); G.panelsRendered(P, g.id)
    _after_group(root, P)


def _group_flag(what):
    """get / set of the group panel's switches: 'visible', 'container' / 'loose' (labels), 'sym_on', 'ticked'"""
    def get(self):
        _r, P, g = _group()
        if g is None:
            return False
        if what == 'visible':
            return bool(g.visible)
        if what in ('container', 'loose'):
            return G.labelOn(P, g, what)
        if what == 'sym_on':
            return G.symInfo(P, g)[0]
        if what == 'sym_weld':                                      # fork.12 (missing: on)
            return (g.sym or {}).get('weld') is not False
        return g.id in P.settings.convChecked                        # ticked

    def set(self, v):
        root, P, g = _group()
        if g is None:
            return
        if what == 'visible':
            g.visible = bool(v); P.rev += 1
        elif what in ('container', 'loose'):
            G.setLabel(P, g, what, v); G.panelsRendered(P, g.id)    # S.surfDirty (8662) regenerates the conversion: the row tables don't read the labels
        elif what == 'sym_on':
            G.setSym(P, g, on=v); G.panelsRendered(P, g.id)
        elif what == 'sym_weld':                                    # fork.12: Weld Seam
            G.setSym(P, g, weld=v); G.panelsRendered(P, g.id)         # symChanged (14066): the live meshes show the mirror (live.rebuild); the tables don't read sym
        else:
            G.tickGroup(P, g, bool(v))                                # the conversion list's checkbox (9036)
            t = G.convTargets(P)
            if t:
                G.groupConv(P, t[0])                                 # syncConvUI
        _after_group(root, P)
    return get, set


def _group_enum(what):
    """get / set of the group's enums: 'guides' (GUIDE_MODE_ITEMS), 'sym_axis' (SYM_AXIS_ITEMS)"""
    items = GUIDE_MODE_ITEMS if what == 'guides' else SYM_AXIS_ITEMS

    def get(self):
        _r, P, g = _group()
        if g is None:
            return 0
        v = (g.guides or 'auto') if what == 'guides' else G.symInfo(P, g)[1]
        return next((it[4] for it in items if it[0] == v), 0)

    def set(self, v):
        root, P, g = _group()
        if g is None:
            return
        key = items[v][0]
        if what == 'guides':
            G.setGuidesMode(P, g, key); G.panelsRendered(P, g.id); _after_group(root, P)
        else:
            G.setSym(P, g, axis=key); G.panelsRendered(P, g.id); _after_group(root, P)
    return get, set


SAME_TOL = 1e-6                                                     # a slider's float32 read back through its text field's six decimals (1b of 21/10/2026)


UNIT = '_unit'                                                     # the display twin of a measure, in Blender's unit
UNIT_ECHO = 5e-6                                                    # a length field's edit text: six significant digits of the unit it shows


def _current_root():
    from . import session
    try:
        return session.find_root(bpy.context)
    except Exception:                                               # (drawing must never raise)
        return None


def unit_echo(shown, v):
    """True when `v` is what a length field showing `shown` (Blender units) gives back confirmed untouched: the value
    itself, or its edit text read back — six significant digits in the unit it shows (unit_as_string with
    UI_PRECISION_FLOAT_MAX), no more than six decimals of a fixed unit (Scene > Units > Length); with the unit system
    None, the plain field's text (coords.field_same)"""
    if v == shown or field_same(shown, v):
        return True
    tol = UNIT_ECHO * abs(shown)
    try:
        us = bpy.context.scene.unit_settings
        fixed = LENGTH_UNITS.get(us.length_unit) if us.system != 'NONE' else None
        if fixed is not None and us.scale_length > 0:
            tol = max(tol, 5e-7 * fixed[0] / us.scale_length)
    except Exception:
        pass
    return abs(v - shown) <= tol * (1.0 + 1e-9)


def unit_twin(prop, get=None, set=None, root_of=_current_root):
    """the display twin of a measure kept in the project's units (`prop`, a FloatProperty with get / set): shown in
    Blender's unit (unit='LENGTH', 3 significant digits: what the root Empty's scale makes of it, coords.root_scale),
    written back over that scale through the measure's own set (f32, the same value does nothing, the deferred
    rebuild). The value it shows given back writes nothing. `get` / `set`: for a measure without them (a setting
    stored on its data)"""
    kw = prop.keywords
    get = get or kw['get']
    set = set or kw['set']

    def tget(self):
        return get(self) * root_scale(root_of())

    def tset(self, v):
        s = root_scale(root_of())
        if unit_echo(get(self) * s, v):
            return
        set(self, v / s)
    return FloatProperty(name=kw.get('name', ''), description=kw.get('description', ''), min=kw.get('min', 0.0), unit='LENGTH',
                         precision=LENGTH_PRECISION, get=tget, set=tset)


def add_unit_twins(cls, *attrs, accessors=None):
    """gives the PropertyGroup `cls` the display twin `<attr>_unit` of each measure (unit_twin), before it is
    registered; accessors: {attr: (get, set)} for a measure stored on its data"""
    ann = cls.__annotations__
    for a in attrs:
        ann[a + UNIT] = unit_twin(ann[a], *(accessors or {}).get(a, ()))


def measure(P, attr):
    """the property a sheet, a tab, a pie or a menu draws for a measure kept in the project's units: its display
    twin `attr + '_unit'`, in Blender's unit (unit_twin). Only the display: the value kept is the measure's"""
    return attr + UNIT


def length_text(v, root=None):
    """a length kept in the project's units written as a measure's field writes it (Scene > Units; the root Empty's
    scale): the loop step of Match Project and of the lists"""
    if root is None:
        root = _current_root()
    try:
        us = bpy.context.scene.unit_settings
        return coords_length_text(v * root_scale(root), us.system, us.length_unit, us.scale_length, us.use_separate)
    except Exception:                                               # (drawing must never raise)
        return f'{v:.3g}'


def _conv_prop(key, kind, scope):
    """get / set of a conversion parameter: scope 'group' = the active group's own conv (setGroupConv), 'ticked' =
    the Conversion panel over the ticked groups, else the project defaults (setConv, 13186). kind: 'float' (f32),
    'enum' (TIP_MODE_ITEMS), 'bool', 'dist' (the merge distance: shows mergeDistNow, 13159 — the auto value when
    none is set —; 0 sets it back to auto, None)."""
    def get(self):
        root, P, g = _group()
        if P is None or (scope == 'group' and g is None):
            return 0 if kind != 'bool' else False
        if kind == 'dist':
            return float(G.mergeDistNow(P))
        v = G.convShown(P, g)[key] if scope == 'group' else G.convValue(P, key)
        if kind == 'enum':
            return next((it[4] for it in TIP_MODE_ITEMS if it[0] == v), 0)
        if kind == 'bool':
            return G.proxyOn(v) if key == 'proxy' else bool(v)       # (the box shows what the tables do: 0 / null leave the proxy on)
        return float(v or 0)

    def set(self, v):
        from . import deferred, live
        root, P, g = _group()
        if P is None or (scope == 'group' and g is None):
            return
        val = f32(v) if kind == 'float' else (f32(v) if v > 0 else None) if kind == 'dist' else TIP_MODE_ITEMS[v][0] if kind == 'enum' else bool(v)
        if G.convUnchanged(P, key, val, g if scope == 'group' else None, tol=SAME_TOL, echo=field_same):
            return                                                  # 1b of 21/10/2026: the value it shows, confirmed again — nothing to rebuild
        if kind == 'dist' and G.distKeepsAuto(P, val, SAME_TOL, field_same):
            return                                                  # (lot 1.1a-2) the Auto value confirmed again: stays Auto
        if scope == 'group':
            G.setGroupConv(P, g, key, val)
        else:
            G.setConv(P, key, val)
        touch, build = _conv_touch(P, g, key, scope)
        live.touch(root, touch)                                     # S.surfDirty, limited to the locks of these curves
        deferred.changed(bpy.context, root, rebuild=build)          # regenConversion: rebuilt (when anything reads it) and saved — one undo step — when the slider stops or is let go
    return get, set


def _get_xray(self):
    _r, P, _s = _current()
    return float(P.settings.xray) if P is not None else 0.2


def _set_xray(self, v):
    from . import select, session
    root, P, _s = _current()
    if P is None:
        return
    P.settings.xray = f32(v); P.rev += 1                            # setXray (15772)
    session.save_project(root, P); select.redraw(bpy.context)


def _view_flag(key):
    """the Display switch `key` of the project's settings.view (#tglAnchors / #tglCurves, 15748-15749 of 1.0.3): kept in
    the file and the project's text, never an undo step of its own in the original (viewChanged 15829)"""
    def get(self):
        _r, P, _s = _current()
        return P is None or P.settings.view.get(key) is not False

    def set(self, v):
        from . import select, session
        root, P, _s = _current()
        if P is None or (P.settings.view.get(key) is not False) == bool(v):
            return
        P.settings.view[key] = bool(v); P.rev += 1
        session.save_project(root, P); select.redraw(bpy.context)
    return get, set


def _view_opacity(key):
    """the Display opacity `key` of settings.view (#opAnchors / #opCurves, 15750-15751: 0.05 to 1)"""
    def get(self):
        _r, P, _s = _current()
        return float(P.settings.view.get(key, 1.0)) if P is not None else 1.0

    def set(self, v):
        from . import select, session
        root, P, _s = _current()
        v = f32(v)
        if P is None or P.settings.view.get(key) == v:
            return
        P.settings.view[key] = v                                    # (draw-time only: P.rev stays, no batch is rebuilt)
        session.save_project(root, P); select.redraw(bpy.context)
    return get, set


def _get_guide_opacity(self):
    _r, P, _s = _current()
    return float(P.settings.guideOpacity) if P is not None and P.settings.guideOpacity is not None else 1.0


def _set_guide_opacity(self, v):
    from . import select, session
    root, P, _s = _current()
    if P is None:
        return
    P.settings.guideOpacity = f32(v); P.rev += 1                    # #opGuides (375, 11321)
    session.save_project(root, P); select.redraw(bpy.context)


# ---- the HairMesh Outliner's colour swatches (U1, 15/10/2026): a colour property needs a PropertyGroup to sit on, so
# the scene keeps one row per group (gid), kept in step by session.save_project / bind (sync_rows); the colour itself
# is a view on the model (get / set by gid), nothing is stored in the row but the id.
def _row_color_get(self):
    from . import select
    _r, P, _s = select.current(bpy.context)
    return shown_color(P, P.items.get(self.gid) if P is not None else None)


def _row_color_set(self, v):
    from . import select
    root, P, sel = select.current(bpy.context)
    g = P.items.get(self.gid) if P is not None else None
    if g is None or g.type != 'group':
        return
    css = '#%02x%02x%02x' % tuple(max(0, min(255, round(x * 255))) for x in v)
    G.setColor(P, g, css)
    sg = select.selected_group(P, sel)
    G.panelsRendered(P, sg.id if sg is not None else None)
    _after_group(root, P)


def _get_item_name(self):
    """the name of the last selected item (what the outliner's bar edits in place, 1d of 16/10/2026)"""
    from . import select
    _r, P, sel = select.current(bpy.context)
    it = select.last_item(P, sel) if P is not None else None
    return it.name if it is not None else ''


def _set_item_name(self, v):
    from . import select
    root, P, sel = select.current(bpy.context)
    it = select.last_item(P, sel) if P is not None else None
    if it is None:
        return
    if G.renameItem(P, it, v):                                      # the outliner's rename (8278): trimmed, empty keeps the name
        if it.type == 'group':
            G.panelsRendered(P, it.id)
        _after_group(root, P)                                       # the collection and the "<group> live" object follow the name


class HairMeshRow(PropertyGroup):
    gid: IntProperty(name='Group', description='The group shown in this row', default=-1)
    color: FloatVectorProperty(name='Group Color', default=(0x4a / 255.0, 0x7f / 255.0, 0xd6 / 255.0), description='The color of the curves and meshes of the group. A colored group above it covers it (the row then says "Color from" that group and the swatch, locked, shows that group’s color). Right click: Clear Group Color', subtype='COLOR_GAMMA', size=3, min=0.0, max=1.0, get=_row_color_get, set=_row_color_set)


class HairMeshExtraRow(PropertyGroup):
    """a line of the list of the Extras (ops_extra.HAIRMESH_UL_extras): a list needs a collection; nothing but the id"""
    xid: IntProperty(name='Extra', description='The Extra shown in this row', default=-1)


def sync_rows(hm, P):
    """one row per group of the project, in outliner order, and one per Extra (called where the model is saved; cheap)"""
    gids = [g.id for g in P.groups()]
    if [e.gid for e in hm.rows] != gids:
        hm.rows.clear()
        for gid in gids:
            hm.rows.add().gid = gid
    xids = [x.id for x in P.of_type('xmod')]
    if [e.xid for e in hm.xrows] != xids:
        hm.xrows.clear()
        for xid in xids:
            hm.xrows.add().xid = xid


def _anchor_coordinate(axis):
    from . import select

    def get(self):
        root, P, sel = _current()
        anchors = select.anchors_of(P, sel) if P is not None else []
        xyz = anchorcoords.position(root, anchors[-1], self.anchor_space) if anchors else None
        return xyz[axis] if xyz is not None else 0.0

    def set(self, value):
        root, P, sel = _current()
        if P is not None and anchorcoords.set_axis(root, P, select.anchors_of(P, sel), self.anchor_space, axis, value):
            _after_set(root, P)

    return FloatProperty(name='XYZ'[axis], description='Absolute coordinate of the last anchor in Blender units. All selected free anchors move by the same offset',
                         precision=6, step=1, options={'SKIP_SAVE'}, get=get, set=set)


class HairMeshShaderMaterial(PropertyGroup):
    source: bpy.props.PointerProperty(type=bpy.types.Material)
    copy: bpy.props.PointerProperty(type=bpy.types.Material)


class HairMeshSceneProps(PropertyGroup):
    subtool: EnumProperty(name='Sub-tool', description='The active sub-tool of the HairMesh tool', items=SUBTOOLS, default='SELECT', update=_leave_pencil, get_transform=_known_subtool)
    cut_mode: EnumProperty(name='Scissors', description='What the Scissors cut', items=CUT_MODES, default='CURVE', update=_redraw)   # (switched by hairmesh.set_cut_mode: the NURBS mode may start on the selected wall)
    guide_mode: EnumProperty(name='Guides', description='What the Guides sub-tool makes', items=GUIDE_MODES, default='LINE', update=_leave_pencil)   # (4.2; switched by hairmesh.set_guide_mode: leaving the Pencil drops its loop)
    # ours (the Draw page of the D): how the anchors the Draw sub-tool places are born (ops_draw.born)
    draw_anchors: EnumProperty(name='New Anchors', description='Set how the anchors placed by the Draw sub-tool are born', items=(
        ('SMOOTH', 'Smooth', 'The curve runs round through them (Smoothness 1)', 0), ('SHARP', 'Sharp', 'The curve makes a corner at them (Smoothness 0)', 1)), default='SMOOTH')
    # ours (the Freehand of the Draw page): ops_draw, core/freehand.py
    draw_mode: EnumProperty(name='Mode', description='Set how the Draw sub-tool makes a curve', items=(
        ('ANCHORS', 'Anchors', 'Place the anchors one click at a time', 0), ('FREEHAND', 'Freehand', 'Drag a stroke: it becomes one curve when the button is released', 1),
        ('LOCK', 'Lock', 'Draw a flat lock: the curve is its middle line, the circle at the cursor its width', 2),
        ('STRAND', 'Strand', 'Drag a stroke: it becomes a finished strand, a curve with the Strand Preset on it, as wide as the circle at the cursor', 3)), default='ANCHORS', update=_draw_mode_changed)   # (1.0.2: S.drawMode 'lock', 11364; the redraw arms the width circle: brush._arm)
    draw_project: EnumProperty(name='Project On', description='Set what a stroke lands on', items=(
        ('SURFACE', 'Surface', 'Land on what is nearest to the camera, the head or a mesh: add a layer over the hair', 0), ('HEAD', 'Head', 'Land on the head alone, through the meshes over it: draw close to the skull', 1)), default='SURFACE')
    draw_distance: FloatProperty(name='Distance from Head', description='Lift the finished curve off the surface it was drawn on, as a share of the model size (0: on the surface). The default is what a click of Anchors lifts', min=0.0, soft_max=10.0, max=100.0, default=1.2, precision=2, subtype='PERCENTAGE')
    draw_simplify: FloatProperty(name='Simplify', description='Follow the stroke with fewer anchors, for a smoother curve (0: the closest fit)', min=0.0, max=1.0, default=0.0, subtype='FACTOR')
    strand_smooth: FloatProperty(name='Smoothing', description='Smooth out the shake of the hand in a Strand stroke and follow it with fewer anchors (0: the closest)', min=0.0, max=1.0, default=0.5, subtype='FACTOR')   # fork.45
    # lot 1.4b, item 6 (the owner's request of 23/11): how many anchors a stroke makes, as Blender's Resample Curve asks
    draw_simplify_mode: EnumProperty(name='Simplify', description='Set how a stroke picks its anchors', items=(
        ('TOLERANCE', 'By Tolerance', 'Place anchors where the stroke bends, more of them where it bends more (Simplify sets how closely they follow it)', 0),
        ('COUNT', 'By Count', 'Spread a set number of anchors evenly along the stroke: the same count for a short or a long stroke, so a long one gets them far apart and a sharp turn between two anchors is rounded off', 1)), default='TOLERANCE')
    draw_count: IntProperty(name='Anchors', description='Set how many anchors a stroke makes, spread evenly along it', min=2, soft_max=50, max=500, default=8)
    crown_sym: BoolProperty(name='Symmetric', description="New crowns are symmetric across the head's center (X): either side drives the other. Moved, turned or scaled as a whole, a symmetric crown takes its mirror plane along. A new dome off the head's middle gets its group's Symmetry instead: its mirror shows on the other side", default=True, update=_redraw)   # (4.3: S.crownSym, 8963; Fork: the dome's part)
    # Fork (Nemy131/hairmesh): the Crown page's Dome (core/crowndome.py) — what a click makes, and the dome's size
    crown_click: EnumProperty(name='Click Creates', description='What a click on the head makes in the Crown sub-tool', items=(
        ('CROWN', 'Crown', 'The reference crown with its whorl on the clicked point (as it is on the top of the head: not turned to the head there)', 0),
        ('DOME', 'Dome', 'A dome of curves standing out of the head at the clicked point, turned to the head there: a top anchor, curves from it down to a closed rim that lies on the head. A group of plain curves, not a crown', 1)), default='CROWN', update=_crown_click_changed)
    dome_radius: FloatProperty(name='Radius', description="The dome's radius, as a share of the model size", min=1.0, soft_max=25.0, max=50.0, default=8.0, precision=1, subtype='PERCENTAGE', update=_redraw)
    dome_height: FloatProperty(name='Height', description="How far the dome's top stands off the head, in radii (1: half a sphere)", min=0.1, soft_max=2.0, max=4.0, default=1.0, precision=2, update=_redraw)
    dome_curves: IntProperty(name='Curves', description='How many curves run from the top of the dome down to its rim, evenly spread', min=4, max=16, default=8, update=_redraw)
    dome_walls: BoolProperty(name='Walls', description='Make a wall between each curve of the dome and the next, all the way round (a closed lock with its tip at the top): the dome shows as a surface and converts to a mesh', default=True, update=_redraw)
    rows: CollectionProperty(type=HairMeshRow, name='Outliner Rows')
    xrows: CollectionProperty(type=HairMeshExtraRow, name='Extra Rows')
    item_name: StringProperty(name='Name', description='The name of the selected item (the last one selected: a group, a curve, a wall...): type here to rename it', get=_get_item_name, set=_set_item_name)
    live_preview: BoolProperty(name='Live Preview', description='Show the walls between the curves as meshes (one "<group> live" object per group), rebuilt after every edit', default=True, update=_toggle_live)
    live_shader_source: bpy.props.PointerProperty(name='Shader From', description='Pick a mesh in this scene to copy its node material and Geometry Nodes modifiers', type=bpy.types.Object, poll=live_shader.source_poll)
    live_shader: BoolProperty(name='Live Shader', description='The live meshes show the preview material (the Live Shader buttons change it)', default=False, options=set())   # changed only by the operators
    live_shader_template: bpy.props.PointerProperty(type=bpy.types.Object, options={'HIDDEN'})
    live_shader_color_source: bpy.props.PointerProperty(type=bpy.types.Object, options={'HIDDEN'})
    live_shader_mats: CollectionProperty(type=HairMeshShaderMaterial, options={'HIDDEN'})
    live_shader_color: FloatVectorProperty(name='Hair Color', description='Change the base color of the preview material for all live groups', subtype='COLOR', size=3, min=0.0, soft_max=1.0, default=(1.0, 1.0, 1.0), update=live_shader.update_color)
    live_shader_wire: BoolProperty(name='Wireframe', description='Show the wireframe over the shaded live meshes', default=False, update=live_shader.update_wire)
    one_smoothing_group: BoolProperty(name='One Smoothing Group', description='Like smoothing group 1 in 3ds Max, smooth every face and clear all sharp edges on Live and Convert meshes. Walls that share no vertices keep a visible border', default=False, update=_toggle_smoothing)
    # an addition of this port (docs/features-adicionadas.md): the original always drags on the plane facing the camera
    drag_on_head: BoolProperty(name='Drag on Head', description='Dragged anchors follow the head surface under the cursor, lifted off it as the Draw tool places them (1.2 % of the model size); off the head they move on the plane facing the view. Shift still slides along a curve', default=False)
    # 3.8b: the anchor gizmo (the original's tools E / R / T, W, X / Y / Z: 4404-4708); the axes named as Blender shows them
    gizmo_mode: EnumProperty(name='Gizmo', description='The gizmo on the selected anchors (Select sub-tool)', items=(
        ('NONE', 'Off', 'No gizmo on the selected anchors'), ('TRANSLATE', 'Move', 'Arrows: move the selected anchors'),
        ('ROTATE', 'Rotate', 'Rings: turn the selected anchors about their median point'), ('SCALE', 'Scale', 'Boxes: scale the selected anchors about their median point')), default='NONE', update=_redraw)
    anchor_space: EnumProperty(name='Position Space', description='Set the space the position fields use', items=(
        ('WORLD', 'World', 'Blender world coordinates'), ('LOCAL', 'Root Local', 'Coordinates relative to the HairMesh root, independent of the curve gizmo')),
        default='WORLD', update=_redraw)
    anchor_align_mode: EnumProperty(name='Align To', description='Set what the selected anchors line up with', items=anchorcoords.ALIGN_MODES, default='LAST', update=_redraw)
    anchor_x: _anchor_coordinate(0)
    anchor_y: _anchor_coordinate(1)
    anchor_z: _anchor_coordinate(2)
    gizmo_space: EnumProperty(name='Gizmo Axes', description='Set the axes the gizmo works along', items=(('WORLD', 'World', 'The axes of the world'), ('LOCAL', 'Local', "The axes of the last anchor's curve and its groups")), default='WORLD', update=_redraw)
    gizmo_lock_x: BoolProperty(name='Lock X', description='The gizmo never moves the anchors along X (its X handles hide)', default=False, update=_redraw)
    gizmo_lock_y: BoolProperty(name='Lock Y', description='The gizmo never moves the anchors along Y (its Y handles hide)', default=False, update=_redraw)
    gizmo_lock_z: BoolProperty(name='Lock Z', description='The gizmo never moves the anchors along Z (its Z handles hide)', default=False, update=_redraw)
    sel_curves: StringProperty(name='Selected curves', description='JSON list of curve ids (the model, not objects)', default='[]', options={'HIDDEN'})
    sel_anchors: StringProperty(name='Selected anchors', description='JSON list of anchor ids', default='[]', options={'HIDDEN'})
    sel_strand: StringProperty(name='Selected strand anchors', description='JSON [modifier id, [strand anchor ids]] of the Strand Curve selection', default='', options={'HIDDEN'})  # fork.36: local ids
    edge_sel: StringProperty(name='Selected edges', description='S.edges of the Edges tool: JSON with the mesh id, its data token, the edges in order and the last picked one', default='', options={'HIDDEN'})
    wall_presets_json: StringProperty(name='Wall Presets', default='{}', options={'HIDDEN'})
    # the surface panel (3.5): the last selected wall
    wall_flip: BoolProperty(name='Bulge to the Other Side', description='The bulge goes to the other side of the wall', get=_wall_prop('flip', 'bool')[0], set=_wall_prop('flip', 'bool')[1])
    wall_clean: BoolProperty(name='Clean Topology', description='The loops on this wall go straight across it, evenly and parallel — the cleanest topology; where a slant is unavoidable it goes into the neighboring walls of the lock. Applies to all selected walls', get=_wall_prop('clean', 'clean')[0], set=_wall_prop('clean', 'clean')[1])
    wall_b2on: BoolProperty(name='Second Surface', description='A second wall between the same two curves with its own settings — together they make a closed lock (e.g. triangular). Available when Bulge is not 0', get=_wall_prop('b2on', 'b2on')[0], set=_wall_prop('b2on', 'b2on')[1])
    wall_b2flip: BoolProperty(name='Second: Bulge to the Other Side', description='The second surface bulges to the other side', get=_wall_prop('b2flip', 'bool')[0], set=_wall_prop('b2flip', 'bool')[1])
    # fork.16: the Patch sheet (the last selected patch)
    patch_rows: IntProperty(name='Rows', description='Quad rows of the patch (along sides 1 and 3 on a 4-sided patch; along sides 0 and 1 on a 3-sided patch). Applies to every selected patch; a 3-sided one the value does not suit is left as it was', min=1, max=128, soft_max=64, get=_patch_prop('rows', 'int')[0], set=_patch_prop('rows', 'int')[1])
    patch_cols: IntProperty(name='Columns', description='Quad columns of the patch (along sides 0 and 2 on a 4-sided patch; along side 2 on a 3-sided patch, even and fewer than twice the rows). Applies to every selected patch; a 3-sided one the value does not suit is left as it was', min=1, max=128, soft_max=64, get=_patch_prop('cols', 'int')[0], set=_patch_prop('cols', 'int')[1])
    patch_bulge: FloatProperty(name='Bulge', description='How much the interior of the patch bulges out along its normal (0: flat, negative: the other way). Applies to every selected patch', min=-1.0, max=1.0, subtype='FACTOR', get=_patch_prop('bulge', 'float')[0], set=_patch_prop('bulge', 'float')[1])
    patch_flip: BoolProperty(name='Flip', description='Flip the patch face winding (reverses the normal and the bulge direction). Applies to every selected patch', get=_patch_prop('flip', 'bool')[0], set=_patch_prop('flip', 'bool')[1])
    patch_match: BoolProperty(name='Match Walls', description="Sides that run along a wall of the same group take the wall's vertices, so Convert joins the whole edge; the count of that dimension then follows the wall. Applies to every selected patch", get=_patch_prop('match', 'bool')[0], set=_patch_prop('match', 'bool')[1])  # fork.18
    # the active group (3.6): the group panel of the original (8640-8690) over the active collection's group
    group_name: StringProperty(name='Name', description='The group name (its collection follows the model)', get=_get_group_name, set=_set_group_name)
    group_color: FloatVectorProperty(name='Marker Color', default=(0x4a / 255.0, 0x7f / 255.0, 0xd6 / 255.0), description='The color of the group: its curves and its live walls show it, and its converted meshes too in Viewport Shading > Color > Object (their materials are not changed). The topmost colored group above an item covers the colors below it: then the sheet says "Color from" that group and this swatch, locked, shows that group’s color (the group’s own comes back when that one is cleared). Clear Color (or a right click) takes the color away', subtype='COLOR_GAMMA', size=3, min=0.0, max=1.0, get=_get_group_color, set=_set_group_color)
    group_visible: BoolProperty(name='Visible', description='Show the group: its curves, anchors and live walls (the eye and the monitor of the collection itself belong to Blender and are not kept in step, since disabling the active collection would make it inactive)', get=_group_flag('visible')[0], set=_group_flag('visible')[1])
    group_guides: EnumProperty(name='Curves & Anchors', description='Auto: curves and anchors are shown only while working with something inside this group', items=GUIDE_MODE_ITEMS, get=_group_enum('guides')[0], set=_group_enum('guides')[1])
    group_container: BoolProperty(name='Container', description='Sub-groups inside are converted each on its own (never merged with each other)', get=_group_flag('container')[0], set=_group_flag('container')[1])
    group_loose: BoolProperty(name='Free Curves Visible', description='Curves joined to no wall and no modifier stay shown while the group is not worked on (Auto mode)', get=_group_flag('loose')[0], set=_group_flag('loose')[1])
    group_sym_on: BoolProperty(name='Symmetry', description='Mirror everything inside this group: the mirrored half shows live and goes into the mesh on Convert (a group converted inside one above it is mirrored by the Symmetry of that group there)', get=_group_flag('sym_on')[0], set=_group_flag('sym_on')[1])
    group_sym_weld: BoolProperty(name='Weld Seam', description='Join the two halves on the mirror plane without Apply Symmetry: every vertex within the Weld Distance of the plane goes onto it and is shared by both halves, live and in the converted mesh (fork)', get=_group_flag('sym_weld')[0], set=_group_flag('sym_weld')[1])
    group_sym_weld_dist: FloatProperty(name='Weld Distance', description='How close to the mirror plane a vertex is welded to its mirror image (0: back to the automatic distance, a tenth of the loop step)', min=0.0, soft_max=10000.0, precision=3, get=_sym_weld_dist_get, set=_sym_weld_dist_set)
    group_sym_axis: EnumProperty(name='Axis', description='The mirror axis (the plane goes through the head center)', items=SYM_AXIS_ITEMS, get=_group_enum('sym_axis')[0], set=_group_enum('sym_axis')[1])
    group_ticked: BoolProperty(name='Convert This Group', description='Ticked for conversion: the Conversion sliders edit it and Convert makes its mesh', get=_group_flag('ticked')[0], set=_group_flag('ticked')[1])
    # the project's view settings kept in the file (settings.xray, 11318): the curves and anchors drawn through the head
    settings_xray: FloatProperty(name='X-Ray', description='How much the curves and anchors show through the head and the walls (0: hidden behind them)', min=0.0, max=1.0, subtype='FACTOR', get=_get_xray, set=_set_xray)
    settings_show_anchors: BoolProperty(name='Anchors', description='Show every anchor; hidden, the selected ones too, and none can be clicked', get=_view_flag('showAnchors')[0], set=_view_flag('showAnchors')[1])
    settings_show_curves: BoolProperty(name='Curves', description='Show every curve; hidden, the selected ones too, and no curve or guide line can be clicked', get=_view_flag('showCurves')[0], set=_view_flag('showCurves')[1])
    settings_anchor_opacity: FloatProperty(name='Anchor Opacity', description='How much the anchors show in the viewport', min=0.05, max=1.0, step=5, precision=2, subtype='FACTOR', get=_view_opacity('anchorOpacity')[0], set=_view_opacity('anchorOpacity')[1])
    settings_curve_opacity: FloatProperty(name='Curve Opacity', description='How much the curves show in the viewport', min=0.05, max=1.0, step=5, precision=2, subtype='FACTOR', get=_view_opacity('curveOpacity')[0], set=_view_opacity('curveOpacity')[1])
    settings_guide_opacity: FloatProperty(name='Guide Opacity', description='How much the guide lines show in the viewport', min=0.05, max=1.0, step=5, precision=2, subtype='FACTOR', get=_get_guide_opacity, set=_set_guide_opacity)


class HairMeshSlideProps(PropertyGroup):
    """The sliders of the Anchor, Curve and Wall sheets (lot 4.8b, the owner's decision: what is heavy recalculates only
    when it ends; one step of these cost 30 to 300 ms, docs/fase-4-desempenho.md): on the WindowManager, as the conversion
    sliders, so deferred.py pushes one step with the model and the preview. Views on the model, nothing is stored here."""
    anchor_smooth: FloatProperty(name='Smoothness', description='Smoothness of the selected anchors (0: a corner, 1: a full arc); B + a left drag does the same in the viewport', min=0.0, max=1.0, subtype='FACTOR', get=_get_smooth, set=_set_smooth)
    curve_round: FloatProperty(name='Roundness', description='0: smooth spline (with 3 anchors a parabola); 1: every bend follows the circular arc through its anchors. Applies to all selected curves', min=0.0, max=1.0, subtype='FACTOR', get=_curve_prop('round')[0], set=_curve_prop('round')[1])
    curve_fair: FloatProperty(name='Smoothing', description="Moves the anchors' handles towards the smoothest curve through them (no curvature jumps). Frozen handles and anchors shared with other curves stay. Applies to all selected curves", min=0.0, max=1.0, subtype='FACTOR', get=_curve_prop('fair')[0], set=_curve_prop('fair')[1])
    curve_even: FloatProperty(name='Even Out Anchors', description='Moves the anchors so the curve runs smoothly: takes out the wobble of a wavy line and keeps its overall shape. Curve ends and anchors shared with other curves stay. Always from the positions before, so 0 goes back. Applies to all selected curves', min=0.0, max=1.0, subtype='FACTOR', get=_curve_prop('asm')[0], set=_curve_prop('asm')[1])
    wall_segs: IntProperty(name='Width Segments', description='Extra edges across the wall: 0 = one quad wide', min=0, max=11, get=_wall_prop('segs', 'int1')[0], set=_wall_prop('segs', 'int1')[1])
    wall_seg_off: FloatProperty(name='Segment Offset', description='Shifts the segment lines towards the first curve (−) or the second (+), keeping their proportions', min=-1.0, max=1.0, subtype='FACTOR', get=_wall_prop('segOff', 'float')[0], set=_wall_prop('segOff', 'float')[1])
    wall_seg_spread: FloatProperty(name='Spread from Center', description='Moves the segment lines towards the middle of the wall (−) or towards its edges (+)', min=-1.0, max=1.0, subtype='FACTOR', get=_wall_prop('segSpread', 'float')[0], set=_wall_prop('segSpread', 'float')[1])
    wall_bulge: FloatProperty(name='Bulge', description='How much the wall bulges out of its flat shape (0: flat, no volume; negative: the other way). It only shapes the wall with Width Segments 1 or more (one quad across has no inner edge to move); not 0, it makes the Second Surface available', min=-1.0, max=1.0, subtype='FACTOR', get=_wall_prop('bulge', 'float')[0], set=_wall_prop('bulge', 'float')[1])
    wall_b2segs: IntProperty(name='Second: Width Segments', description='Width segments of the second surface', min=0, max=11, get=_wall_prop('b2segs', 'int1')[0], set=_wall_prop('b2segs', 'int1')[1])
    wall_b2bulge: FloatProperty(name='Second: Bulge', description='Bulge of the second surface', min=-1.0, max=1.0, subtype='FACTOR', get=_wall_prop('b2bulge', 'float', lambda p: p.get('bulge') or 0)[0], set=_wall_prop('b2bulge', 'float')[1])
    wall_bfade: FloatProperty(name='Bulge Fade (Root)', description='Share of the lock length over which the bulge fades in from the crown (shorter — sharper)', min=0.02, max=1.0, subtype='FACTOR', get=_wall_prop('bfade', 'float', 0.2)[0], set=_wall_prop('bfade', 'float')[1])
    wall_jfade: FloatProperty(name='Bulge Fade (Junction)', description='Share of the lock length over which the bulge fades in from the junction (shorter — sharper)', min=0.02, max=1.0, subtype='FACTOR', get=_wall_prop('jfade', 'float', 0.3)[0], set=_wall_prop('jfade', 'float')[1])
    wall_tfade: FloatProperty(name='Bulge Fade (Tip)', description="Share of the lock length over which the bulge fades out towards the free tip, the end opposite the root or, otherwise, at the lock's last anchors (0 = no fade)", min=0.0, max=1.0, subtype='FACTOR', get=_wall_prop('tfade', 'float', 0.0)[0], set=_wall_prop('tfade', 'float')[1])
    wall_toff: FloatProperty(name='Tip Fade Offset', description='Share of the lock length, from the tip, kept without bulge before the tip fade begins (0 = the fade starts at the tip)', min=0.0, max=1.0, subtype='FACTOR', get=_wall_prop('toff', 'float', 0.0)[0], set=_wall_prop('toff', 'float')[1])


SLIDE_ATTRS = frozenset(HairMeshSlideProps.__annotations__)


class HairMeshConvProps(PropertyGroup):
    """The conversion sliders (1a of the manual test of 21/10/2026): on the WindowManager, so Blender pushes no undo
    step of its own when one is dragged — deferred.py rebuilds the locks when the value stops changing or the slider
    is let go, and pushes one step with the model and the preview (a Scene property's step comes right after the
    release, before any rebuild could). Views on the model, nothing is stored here."""
    # the selected group's own parameters (the group sheet, 8665-8689)
    group_step: FloatProperty(name='Loop Step', description=CONV_DESC['step'], min=0.0, soft_max=10000.0, precision=2, get=_conv_prop('step', 'float', 'group')[0], set=_conv_prop('step', 'float', 'group')[1])
    group_dev: FloatProperty(name='Deviation', description=CONV_DESC['dev'], min=0.0, max=1.0, subtype='FACTOR', get=_conv_prop('dev', 'float', 'group')[0], set=_conv_prop('dev', 'float', 'group')[1])
    group_straighten: FloatProperty(name='Fix Sharp Angles', description=CONV_DESC['straighten'], min=0.0, max=1.0, subtype='FACTOR', get=_conv_prop('straighten', 'float', 'group')[0], set=_conv_prop('straighten', 'float', 'group')[1])
    group_loop_orient: FloatProperty(name='Loop Direction', description=CONV_DESC['loopOrient'], min=0.0, max=1.0, subtype='FACTOR', get=_conv_prop('loopOrient', 'float', 'group')[0], set=_conv_prop('loopOrient', 'float', 'group')[1])
    group_tip_mode: EnumProperty(name='Tips', description=CONV_DESC['tipMode'], items=TIP_MODE_ITEMS, get=_conv_prop('tipMode', 'enum', 'group')[0], set=_conv_prop('tipMode', 'enum', 'group')[1])
    group_relax: FloatProperty(name='Relax Loop Spacing', description=CONV_DESC['relax'], min=0.0, max=1.0, subtype='FACTOR', get=_conv_prop('relax', 'float', 'group')[0], set=_conv_prop('relax', 'float', 'group')[1])
    group_merge_trunks: BoolProperty(name='Merge Shared Trunks', description=CONV_DESC['mergeTrunks'], get=_conv_prop('mergeTrunks', 'bool', 'group')[0], set=_conv_prop('mergeTrunks', 'bool', 'group')[1])
    group_proxy: BoolProperty(name='Detail Proxy', description=CONV_DESC['proxy'], get=_conv_prop('proxy', 'bool', 'group')[0], set=_conv_prop('proxy', 'bool', 'group')[1])   # (ours, as Merge Shared Trunks: the original has the Conversion tab's box alone, CONV_UI 13176 in 1.0.3)
    # the Conversion panel (9028-9130): the sliders edit the ticked groups (and the groups nested in them), else the project defaults
    conv_step: FloatProperty(name='Loop Step', description=CONV_DESC['step'], min=0.0, soft_max=10000.0, precision=2, get=_conv_prop('step', 'float', 'ticked')[0], set=_conv_prop('step', 'float', 'ticked')[1])
    conv_dev: FloatProperty(name='Deviation', description=CONV_DESC['dev'], min=0.0, max=1.0, subtype='FACTOR', get=_conv_prop('dev', 'float', 'ticked')[0], set=_conv_prop('dev', 'float', 'ticked')[1])
    conv_straighten: FloatProperty(name='Fix Sharp Angles', description=CONV_DESC['straighten'], min=0.0, max=1.0, subtype='FACTOR', get=_conv_prop('straighten', 'float', 'ticked')[0], set=_conv_prop('straighten', 'float', 'ticked')[1])
    conv_loop_orient: FloatProperty(name='Loop Direction', description=CONV_DESC['loopOrient'], min=0.0, max=1.0, subtype='FACTOR', get=_conv_prop('loopOrient', 'float', 'ticked')[0], set=_conv_prop('loopOrient', 'float', 'ticked')[1])
    conv_tip_mode: EnumProperty(name='Tips', description=CONV_DESC['tipMode'], items=TIP_MODE_ITEMS, get=_conv_prop('tipMode', 'enum', 'ticked')[0], set=_conv_prop('tipMode', 'enum', 'ticked')[1])
    conv_relax: FloatProperty(name='Relax Loop Spacing', description=CONV_DESC['relax'], min=0.0, max=1.0, subtype='FACTOR', get=_conv_prop('relax', 'float', 'ticked')[0], set=_conv_prop('relax', 'float', 'ticked')[1])
    conv_merge_trunks: BoolProperty(name='Merge Shared Trunks', description=CONV_DESC['mergeTrunks'], get=_conv_prop('mergeTrunks', 'bool', 'ticked')[0], set=_conv_prop('mergeTrunks', 'bool', 'ticked')[1])
    conv_proxy: BoolProperty(name='Detail Proxy', description=CONV_DESC['proxy'], get=_conv_prop('proxy', 'bool', 'ticked')[0], set=_conv_prop('proxy', 'bool', 'ticked')[1])   # 1.0.3: the checkbox #detailProxy (574, setConv 14274 there)
    conv_merge_dist: FloatProperty(name='Merge Distance', description=CONV_DESC['mergeDist'], min=0.0, soft_max=10000.0, precision=2, get=_conv_prop('mergeDist', 'dist', 'ticked')[0], set=_conv_prop('mergeDist', 'dist', 'ticked')[1])   # 1.0.2 (557): a measure, not a slider


add_unit_twins(HairMeshConvProps, 'group_step', 'conv_step', 'conv_merge_dist')
add_unit_twins(HairMeshSceneProps, 'group_sym_weld_dist')            # fork.12
CONV_ATTRS = frozenset(HairMeshConvProps.__annotations__)


def prop_name(attr):
    """the name of a property of the menus (an icon-only toggle's text in the list menu)"""
    from .ops_guides import GUIDE_ATTRS, HairMeshGuideProps
    cls = HairMeshConvProps if attr in CONV_ATTRS else HairMeshSlideProps if attr in SLIDE_ATTRS else HairMeshGuideProps if attr in GUIDE_ATTRS else HairMeshSceneProps
    p = cls.bl_rna.properties.get(attr)
    return p.name if p is not None else attr


def data_of(context, attr, hm=None):
    """where a property of the menus lives: the conversion sliders and the guide's panel (4.2) on the WindowManager,
    the rest on the Scene"""
    if attr in CONV_ATTRS:
        return context.window_manager.hairmesh_conv
    if attr in SLIDE_ATTRS:
        return context.window_manager.hairmesh_slide           # (lot 4.8b: the sheets' sliders)
    if attr.startswith('guide_') and attr != 'guide_mode':
        return context.window_manager.hairmesh_guide
    if attr in ('crown_rings', 'crown_whorl'):
        return context.window_manager.hairmesh_crown           # (4.3: the crown's panel)
    from .ops_profile import PROFILE_ATTRS, TUBE_ATTRS
    if attr in PROFILE_ATTRS:
        return context.scene.hairmesh_profile                  # (4.6: the Profile tab)
    if attr in TUBE_ATTRS:
        return context.window_manager.hairmesh_tube            # (4.6: the sheet of a Profile modifier)
    from .ops_tubeanchor import TUBE_ANCHOR_ATTRS
    if attr in TUBE_ANCHOR_ATTRS:
        return context.window_manager.hairmesh_tube_anchor
    from .ops_strand import STRAND_ATTRS                            # fork.36: Profile modifier's strand sheet
    if attr in STRAND_ATTRS:
        return context.window_manager.hairmesh_strand
    from .ops_extra import XMOD_ATTRS
    if attr in XMOD_ATTRS:
        return context.window_manager.hairmesh_xmod            # (4.7b: the sheet of an Extra)
    from .brush import BRUSH_ATTRS
    if attr in BRUSH_ATTRS:
        return context.window_manager.hairmesh_brush           # (4.7b: the brush's settings)
    from .ops_rib import RIB_ATTRS
    if attr in RIB_ATTRS:
        return context.window_manager.hairmesh_rib             # (the flat lock's sheets)
    from .ops_topology import TOPO_DEF_ATTRS, TOPO_ITEM_ATTRS
    if attr in TOPO_DEF_ATTRS:
        return context.scene.hairmesh_topo                     # (4.4: the Topology tab's settings for new items)
    if attr in TOPO_ITEM_ATTRS:
        return context.window_manager.hairmesh_topo            # (4.4: the sheet of a Cap / Fill holes / Density)
    return hm if hm is not None else context.scene.hairmesh


def register():
    bpy.utils.register_class(HairMeshRow)
    bpy.utils.register_class(HairMeshExtraRow)
    bpy.utils.register_class(HairMeshShaderMaterial)
    bpy.utils.register_class(HairMeshSceneProps)
    bpy.utils.register_class(HairMeshConvProps)
    bpy.utils.register_class(HairMeshSlideProps)
    bpy.types.Scene.hairmesh = bpy.props.PointerProperty(type=HairMeshSceneProps)
    bpy.types.WindowManager.hairmesh_conv = bpy.props.PointerProperty(type=HairMeshConvProps)
    bpy.types.WindowManager.hairmesh_slide = bpy.props.PointerProperty(type=HairMeshSlideProps)


def unregister():
    del bpy.types.WindowManager.hairmesh_slide
    del bpy.types.WindowManager.hairmesh_conv
    del bpy.types.Scene.hairmesh
    bpy.utils.unregister_class(HairMeshSlideProps)
    bpy.utils.unregister_class(HairMeshConvProps)
    bpy.utils.unregister_class(HairMeshSceneProps)
    bpy.utils.unregister_class(HairMeshShaderMaterial)
    bpy.utils.unregister_class(HairMeshExtraRow)
    bpy.utils.unregister_class(HairMeshRow)
