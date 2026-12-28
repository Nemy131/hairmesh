# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Riel
"""Convert, Confirm, Cancel and the Live / Baked view (3.7, the original's flow: startConversion / confirmConversion /
cancelConversion, hair-modeler.clean.html:10010-10039). The project in the .blend is the source: Convert adds one
pending mesh item per ticked group (core/conversion.py) and the "<group> mesh" objects follow the items
(meshes.sync, through live.update), with the session's row tables (incremental), reusing the data of a mesh whose
signature did not change (the incremental reconversion, ours).

In the viewport Convert runs as a modal, one mesh per timer tick, so the status bar says what it is doing
("Converting 5/14: Base Main mesh") and the cursor counts; the locks and strands a long tick builds (the first one, above
all after opening a file) are counted in the status bar meanwhile (fork.47). Esc gives up with nothing changed (the model
is read again from its text). In background mode, and from scripts, execute does it in one go."""
import time

import bpy
from bpy.props import EnumProperty

from ..core import conversion as CONV
from ..core import convert as CV
from ..core import crown as CR
from ..core import strandmesh as SM
from ..core.hairmesh_io import ProjectFormatError
from . import live, meshes, owner, session, slow

find_root = session.find_root
load_project_from_blend = session.get_project


def collection_of_group(root_col, gid):
    stack = [root_col]
    while stack:
        col = stack.pop()
        if col.get('hairmesh_id') == gid:
            return col
        stack.extend(col.children)
    return root_col


def nothing_to_convert(P):
    """why Convert would make no mesh, in the original's words (startConversion 14243: "Tick the groups to convert";
    10023: "The ticked groups contain no walls" — walls, in the port; fork.43: or strands), else None"""
    if not [g for g in P.settings.convChecked if g in P.items]:
        return 'Tick the groups to convert (the Conversion tab)'
    if not CV.conversionPlan(P):
        n = len(SM.outside(P))                                      # fork.43
        return CV.NO_WALLS + (f'. {strands_outside(n)}' if n else '')
    return None


def strands_outside(n):
    """fork.43: what Convert says of the strands outside every group"""
    return f'{n} strand{"" if n == 1 else "s"} outside any group {"was" if n == 1 else "were"} not converted: drag {"its curve" if n == 1 else "their curves"} into a group'


def _project(context):
    root = find_root(context)
    if root is None:
        return None, None
    try:
        return root, session.get_project(root)
    except (ValueError, ProjectFormatError):
        return root, None


NO_PROJECT = 'No HairMesh project in the scene: start one with New Project... or Import .hairmesh... (the tool header, or D > Project)'


def _has_project(cls, context):
    """poll: a project in the scene, else the reason (dimmed with it)"""
    if find_root(context) is not None:
        return True
    cls.poll_message_set(NO_PROJECT)
    return False


def _why_tooltip(context, fn, doc):
    """a dynamic description: why the button does nothing now (part 1 of the lot ux7), else its own text"""
    try:
        _root, P = _project(context)
        why = fn(P) if P is not None else NO_PROJECT
    except Exception:                                               # (a tooltip must never raise)
        why = None
    return why or doc


def _kept_text(names):
    """fork.43: the meshes that stay because the new ones have no faces (Confirm would lose them)"""
    return f'No faces came out for {", ".join(names)}: the earlier {"mesh stays" if len(names) == 1 else "meshes stay"}' if names else ''


def _done_report(n, seconds, stats, outside=0, kept=()):
    reused = stats.get('reused', 0)
    how = f' ({stats.get("built", n)} built, {reused} unchanged)' if reused else ''
    return f'HairMesh: {n} mesh{"" if n == 1 else "es"} converted in {seconds:.1f} s{how}. Orange = preview: Confirm or Cancel (D > Conversion)' + (f'. {strands_outside(outside)}' if outside else '') + (f'. {_kept_text(kept)}' if kept else '')   # fork.43


COUNT_EVERY = 1.0                                                   # fork.47: seconds between two counts said inside one step (each one a forced draw)


class HAIRMESH_OT_convert(bpy.types.Operator):
    """Convert the ticked groups into quad meshes: a preview (orange) to Confirm or Cancel. The walls, curves and strands converted are hidden; Live / Baked switches the view"""
    bl_idname = 'hairmesh.convert'
    bl_label = 'Convert HairMesh Groups'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return owner.visible(context) and _has_project(cls, context)

    @classmethod
    def description(cls, context, properties):
        """part 1 of the lot ux7: why Convert, dimmed, would make nothing"""
        def why(P):
            w = nothing_to_convert(P)
            return f'Nothing to convert now: {w[0].lower()}{w[1:]}' if w else None
        return _why_tooltip(context, why, cls.__doc__)

    def _start(self, context):
        """the checks, then the generator of startConversion: (root, P, steps) or None (reported)"""
        self.root = find_root(context)
        try:
            P = load_project_from_blend(self.root)
        except (ValueError, ProjectFormatError) as e:
            self.report({'ERROR'}, f'Could not read the project: {e}')
            return None
        why = nothing_to_convert(P)
        if why:                                                     # the original's toasts (startConversion 14243, 10023): before any table is built
            self.report({'INFO'}, why)
            return None
        self.P = P
        self.t0 = time.perf_counter()
        self.reuse, self.stats = meshes.reuser(self.root, P)         # (the earlier meshes captured now: startConversion cancels a pending conversion first)
        self.cold = (session.runtime(self.root) or {}).get('rows') is None
        self.strands = meshes.strand_builder(self.root)             # fork.43
        self.steps = CONV.startConversionSteps(P, lambda: meshes.tables(self.root, P), CR.crownData, self._reuse, replace=True, strands=self.strands)
        return self.steps

    def _reuse(self, mesh):
        return self.reuse(mesh)

    def _finish(self, context, msg):
        P = self.P
        self.strands.clear()                                        # fork.43
        if msg:
            self.report({'INFO'}, msg)
            session.forget_model(self.root.name)                    # (cancelConversion may have run: the text still holds the state before)
            return {'CANCELLED'}
        made = [P.items[i] for i in P.conv['entries']]
        with slow.part('signatures'):
            meshes.remember(self.root, P, made)
        session.save_project(self.root, P)
        meshes.just_built(self.root, P, made)                       # (a crown's mesh has no signature: not rebuilt by the live.update below, 3.8a)
        with slow.part('the preview and the objects (live.update)'):
            live.update(context, self.root)
        self.report({'INFO'}, _done_report(len(made), time.perf_counter() - self.t0, self.stats, len(SM.outside(P)), [m.name for m in CONV.keptBack(P)]))
        return {'FINISHED'}

    def execute(self, context):
        steps = self._start(context)
        if steps is None:
            return {'CANCELLED'}
        with slow.part('the meshes built (startConversion)') as what:
            while True:
                try:
                    next(steps)
                except StopIteration as e:
                    msg = e.value
                    break
            what[0] = f'{self.stats.get("built", 0)} built, {self.stats.get("reused", 0)} reused'
        return self._finish(context, msg)

    # ---- the viewport: one mesh per tick, the progress said ----
    def invoke(self, context, event):
        if bpy.app.background or context.window is None:
            return self.execute(context)
        steps = self._start(context)
        if steps is None:
            return {'CANCELLED'}
        wm = context.window_manager
        self._timer = wm.event_timer_add(0.01, window=context.window)
        wm.modal_handler_add(self)
        self.n = None; self._doing = 'HairMesh: converting,'
        context.window.cursor_set('WAIT')
        self._say(context, 'HairMesh: converting…')
        return {'RUNNING_MODAL'}

    def _say(self, context, text):
        try:
            context.workspace.status_text_set(text)
        except Exception:
            pass

    def _count(self, context, what, done, n):
        """fork.47: inside one step (the row tables, the strands of every mesh): how many locks or strands are built, said
        every COUNT_EVERY seconds, less often where drawing the window is slow"""
        now = time.perf_counter()
        if now < self._next_count or done >= n:
            return
        self._say(context, f'{self._doing} {what} {done}/{n}… (Esc stops)')
        live.draw_now(context, self.root.name)
        try:
            context.window.cursor_set('WAIT')                       # (the forced draw may put the arrow back)
        except Exception:
            pass
        t = time.perf_counter()
        self._next_count = t + max(COUNT_EVERY, 20 * (t - now))

    def _end(self, context):
        wm = context.window_manager
        wm.event_timer_remove(self._timer)
        self.strands.clear()                                        # fork.43
        if self.n:
            wm.progress_end()
        self._say(context, None)
        try:
            context.window.cursor_set('DEFAULT')
        except Exception:
            pass

    def modal(self, context, event):
        if event.type == 'ESC':
            self._end(context)
            session.forget_model(self.root.name)                    # nothing changed: the model as its text holds it
            self.report({'INFO'}, 'Conversion stopped: nothing changed')
            return {'CANCELLED'}
        if event.type != 'TIMER':
            return {'RUNNING_MODAL'}                                # (the model is half-made: no other edit meanwhile)
        self._next_count = time.perf_counter() + COUNT_EVERY        # fork.47
        self.strands.progress = lambda what, done, n: self._count(context, what, done, n)
        try:
            with slow.part('a mesh built (startConversion)'), live.counting(self.root.name, lambda done, n: self._count(context, 'lock', done, n)):   # (3.8a: the step's line said "nothing of the add-on's own")
                i, n, mesh = next(self.steps)
        except StopIteration as e:
            self._end(context)
            return self._finish(context, e.value)
        except Exception as e:
            self._end(context)
            session.forget_model(self.root.name)
            self.report({'ERROR'}, f'Conversion failed, nothing changed: {e!r}')
            return {'CANCELLED'}
        wm = context.window_manager
        if self.n is None and n:
            self.n = n
            wm.progress_begin(0, n)
        if self.n:
            wm.progress_update(i)
        if i < n:
            name = self._next_name(i)
            first = ' (building the row tables first: a few seconds after opening the file)' if i == 0 and self.cold else ''
            self._doing = f'HairMesh: converting {i + 1}/{n}: {name},'   # fork.47
            self._say(context, f'HairMesh: converting {i + 1}/{n}: {name}{first}… (Esc stops)')
        else:
            self._say(context, f'HairMesh: {n} mesh{"" if n == 1 else "es"} converted, making the objects…')
        return {'RUNNING_MODAL'}

    def _next_name(self, i):
        if not hasattr(self, '_names'):
            self._names = [g.name + ' mesh' for g, _w, _c in CV.conversionPlan(self.P)]   # fork.16: includes patch-only groups
        return self._names[i] if i < len(self._names) else ''


def _no_pending(P):
    return None if P is None or P.conv else 'No conversion is pending: Convert first (D > Conversion)'


class HAIRMESH_OT_confirm_conversion(bpy.types.Operator):
    """Keep the converted meshes: the preview becomes the hair mesh; a mesh of these groups from an earlier conversion is updated in place (its object keeps its name, modifiers, materials and collection; while it comes from the same walls and strands in the same order, no curve reversed, and has the same vertices and faces, its UV maps, vertex groups, attributes and shape keys too; vertices and faces edited by hand go back to the result)"""
    bl_idname = 'hairmesh.confirm_conversion'
    bl_label = 'Confirm HairMesh Conversion'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return owner.visible(context) and _has_project(cls, context)

    @classmethod
    def description(cls, context, properties):
        return _why_tooltip(context, _no_pending, cls.__doc__)

    def execute(self, context):
        root, P = _project(context)
        if P is None or not P.conv:
            self.report({'INFO'}, _no_pending(P) or 'No HairMesh project')
            return {'CANCELLED'}
        pairs = {new: P.items[old] for new, old in CONV.adoptions(P).items()}   # (before Confirm forgets what each pending mesh replaces)
        kept = _kept_text([m.name for m in CONV.keptBack(P)])                   # fork.43
        n = CONV.confirmConversion(P)
        meshes.adopt(context, root, P, pairs)                                   # (lot 1.1d: the user's object of a replaced mesh stays; fork.41: refilled only when it must)
        session.save_project(root, P)
        live.update(context, root)
        self.report({'INFO'}, f'Conversion confirmed: {n} mesh{"" if n == 1 else "es"}' + (f'. {kept}' if kept else ''))
        return {'FINISHED'}


class HAIRMESH_OT_cancel_conversion(bpy.types.Operator):
    """Drop the converted preview: its meshes are deleted and the walls, curves and strands come back"""
    bl_idname = 'hairmesh.cancel_conversion'
    bl_label = 'Cancel HairMesh Conversion'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return owner.visible(context) and _has_project(cls, context)

    @classmethod
    def description(cls, context, properties):
        return _why_tooltip(context, lambda P: None if P is None or P.conv else 'Nothing to cancel: no conversion is pending', cls.__doc__)

    def execute(self, context):
        root, P = _project(context)
        if P is None or not P.conv:
            self.report({'INFO'}, 'Nothing to cancel: no conversion is pending')
            return {'CANCELLED'}
        n = len(P.conv['entries']); words = view_words(P)
        CONV.cancelConversion(P)
        session.save_project(root, P)
        live.update(context, root)
        self.report({'INFO'}, f'Conversion cancelled: {n} preview mesh{"" if n == 1 else "es"} removed, the {words} are back')
        return {'FINISHED'}


VIEWS = (('LIVE', 'Live', 'Show the walls, curves and strands the meshes were converted from, hide the meshes', 'MOD_LATTICE', 0),
         ('BAKED', 'Baked', 'Show the converted meshes, hide the walls, curves and strands they were converted from', 'MESH_DATA', 1))


def view_words(P):
    """fork.43: what Live shows and Baked hides"""
    return 'walls, curves and strands' if any(x.srcStrands for x in CONV.meshes(P)) else 'walls and curves'


def view_why(P, mode):
    """why the Live / Baked button does nothing now, else None"""
    if P is None:
        return NO_PROJECT
    v = CONV.viewOf(P)
    if v is None:
        return 'No converted meshes yet: Convert first (D > Conversion)'
    if v == mode.lower() and not (mode == 'LIVE' and CONV.hiddenStrands(P)):   # fork.43: Live brings those back
        return (f'Already Live: the {view_words(P)} are shown, the meshes hidden' if mode == 'LIVE'
                else f'Already Baked: the meshes are shown, their {view_words(P)} hidden')
    return None


class HAIRMESH_OT_conversion_view(bpy.types.Operator):
    """Switch the view. Live: the walls, curves and strands shown, the converted meshes hidden. Baked: the meshes shown, what they were converted from hidden"""
    bl_idname = 'hairmesh.conversion_view'
    bl_label = 'HairMesh Live / Baked'
    bl_options = {'REGISTER', 'UNDO'}

    mode: EnumProperty(name='View', description='Show what the meshes were converted from, or the meshes', items=VIEWS, default='BAKED')

    @classmethod
    def poll(cls, context):
        return owner.visible(context) and _has_project(cls, context)

    @classmethod
    def description(cls, context, properties):
        mode = properties.mode
        return _why_tooltip(context, lambda P: view_why(P, mode), dict((v[0], v[2]) for v in VIEWS)[mode])

    def execute(self, context):
        root, P = _project(context)
        why = view_why(P, self.mode)
        if why:
            self.report({'INFO'}, why)
            return {'CANCELLED'}
        CONV.setView(P, self.mode.lower())
        session.save_project(root, P)
        live.update(context, root)
        n = len(CONV.meshes(P))
        self.report({'INFO'}, f'Live: {n} mesh{"" if n == 1 else "es"} hidden, the {view_words(P)} shown' if self.mode == 'LIVE'
                    else f'Baked: {n} mesh{"" if n == 1 else "es"} shown, the {view_words(P)} hidden')
        return {'FINISHED'}


CLASSES = (HAIRMESH_OT_convert, HAIRMESH_OT_confirm_conversion, HAIRMESH_OT_cancel_conversion, HAIRMESH_OT_conversion_view)
