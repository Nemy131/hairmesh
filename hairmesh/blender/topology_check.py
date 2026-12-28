# SPDX-License-Identifier: GPL-3.0-or-later
"""Manual checks of visible Live faces. Reports and overlays are session-only."""
from collections import Counter

import bpy
from bpy.app.handlers import persistent
from bpy.props import IntProperty

from ..core import edit
from ..core.vec3 import Vec3
from . import draw, live, owner, pick, select, session, state
from .coords import from_blender

KINDS = {
    'GAP': ('Seam gap', 'Red', (1, .05, .05, 1)),
    'FLIP': ('Winding', 'Orange', (1, .36, .02, 1)),
    'JOIN': ('Bad join', 'Pink', (1, .08, .7, 1)),
    'QUAD': ('Distorted quad', 'Yellow', (1, .9, .03, 1)),
    'OVERLAP': ('Possible overlap', 'Purple', (.48, .11, 1, 1)),
    'MIRROR': ('Mirror mismatch', 'Cyan', (.02, .9, 1, 1)),
}
PAGE = 8
DRAW = 'topology_check'
_result = {}


@persistent
def _reset(*_args):
    _result.clear()
    state.remove(DRAW)


def _visible(ob, P):
    group = P.items.get(ob.get('hairmesh_group_id'))
    space = bpy.context.space_data
    return (ob.type == 'MESH' and (group is None or edit.isVisible(P, group))
            and (ob.visible_get(viewport=space) if getattr(space, 'type', '') == 'VIEW_3D' else ob.visible_get()))


def _stamp(root, P, objects):
    # Keep the draw-time check proportional to the Live object count, never the face count.
    return (P.rev, live.revision(root), bpy.context.scene.hairmesh.live_preview,
            tuple((ob.as_pointer(), ob.data.as_pointer(), _visible(ob, P),
                   len(ob.data.vertices), len(ob.data.polygons), ob.data.get(live.SHOWN_KEY))
                  for ob in objects))


def current(root, P):
    """Return the last applicable report. Never resurrect one after a revision or visibility change."""
    if not _result or root is None or root.name != _result['root']:
        return None
    try:
        if P is _result['project'] and _stamp(root, P, _result['objects']) == _result['stamp']:
            return _result['report']
    except (ReferenceError, AttributeError):
        pass
    _result.clear()
    return None


def _mesh(ob):
    me = ob.data
    attr = me.attributes.get(live.FACE_ATTR)
    if (attr is None or attr.domain != 'FACE' or attr.data_type != 'INT'
            or len(attr.data) != len(me.polygons)):
        raise ValueError(f'Rebuild Live Preview to restore face IDs on {ob.name}')
    return ([Vec3(*from_blender(*v.co)) for v in me.vertices],
            [tuple(f.vertices) for f in me.polygons], [a.value for a in attr.data])


def _page():
    start = _result['page'] * PAGE
    return range(start, min(start + PAGE, len(_result['report'].issues)))


def _draw():
    ctx = bpy.context
    if not _result or not ctx.region_data or not owner.visible(ctx) or not draw.overlays_on(ctx):
        return
    root = session.find_root(ctx)
    st = session.runtime(root) if root else None
    report = current(root, st.get('P') if st else None)
    if report is None:
        return
    project = pick.region_projector(ctx.region, ctx.region_data, root.matrix_world)
    scale = pick.line_scale(ctx)
    # Bound the work even on a badly damaged mesh. The page and its overlay always agree.
    for index in _page():
        issue = report.issues[index]
        points = [project(p) for p in issue.points]
        color = KINDS[issue.kind][2]
        width = scale * (5 if index == _result['focus'] else 3)
        for a, b in zip(points, points[1:]):
            if a and b and -1 <= a[2] <= 1 and -1 <= b[2] <= 1:
                draw.polyline2d(ctx.region, (a, b), color, width)
        # A tiny gap or a lone vertex also needs a visible mark.
        if points and points[0] and -1 <= points[0][2] <= 1:
            x, y = points[0][:2]
            r = width * 2
            draw.polyline2d(ctx.region, [(x-r, y), (x, y+r), (x+r, y), (x, y-r), (x-r, y)], color, width)


class HAIRMESH_OT_topology_check(bpy.types.Operator):
    """Check visible Live meshes and show the results in Sidebar > HairMesh > Topology Check"""
    bl_idname = 'hairmesh.topology_check'
    bl_label = 'Check Topology'

    @classmethod
    def poll(cls, context):
        return owner.visible(context) and session.find_root(context) is not None

    def execute(self, context):
        from ..core.topology_check import inspect
        root, P, _sel = select.current(context)
        _reset()
        select.redraw(context)
        if P is None or not context.scene.hairmesh.live_preview:
            self.report({'WARNING'}, 'Enable Live Preview on a readable HairMesh project')
            return {'CANCELLED'}
        objects = list(live.live_objects(root).values())
        try:
            meshes = [_mesh(ob) for ob in objects if _visible(ob, P) and ob.data.polygons]
        except ValueError as exc:
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}
        if not meshes:
            self.report({'WARNING'}, 'No visible Live faces to check')
            return {'CANCELLED'}
        ids = {iid for _, _, owners in meshes for iid in owners}
        grids = {i: g for i, g in live.picking_grids(root, P)[0].items() if i in ids}
        patches = {i: data for i, (_, data) in live.patch_previews(root, P).items() if i in ids and data}
        # After reopening, the Live faces survive but Fill candidates and Cap sources are transient.
        if any(getattr(P.items.get(i), 'type', '') in ('skin', 'cap') for i in ids):
            live.topo_previews(root, P)
        T = getattr(session.state(root, P).get('rows'), 'T', None)
        report = inspect(P, meshes, grids, patches, T)
        _result.update(root=root.name, project=P, objects=objects, stamp=_stamp(root, P, objects),
                       report=report, counts=Counter(i.kind for i in report.issues), page=0, focus=-1)
        if report.issues and not bpy.app.background:
            state.add(DRAW, bpy.types.SpaceView3D, _draw)
        self.report({'INFO'}, f'{len(report.issues)} issues, {report.open_edges} open edges. Sidebar > HairMesh > Topology Check')
        return {'FINISHED'}


def _skin_curves(P, item):
    # Hole candidates store two anchor paths. A single shared junction does not make
    # a branch part of the hole, so match consecutive anchor pairs in either direction.
    edges = set()
    for candidate in item.cands:
        if candidate['kind'] == 'pair':
            yield candidate['ca'].id
            yield candidate['cb'].id
        elif candidate['kind'] == 'hole':
            for path in (candidate['X'], candidate['Y']):
                edges.update(frozenset((a.id, b.id)) for a, b in zip(path, path[1:]))
    if edges:
        for curve in P.curves():
            if curve.parent != item.parent or curve.ring or curve.conn or curve.junc:
                continue
            if any(frozenset((a.id, b.id)) in edges for a, b in zip(curve.anchors, curve.anchors[1:])):
                yield curve.id


def _related(P, owners):
    ids = []
    for iid in owners:
        item = P.items.get(iid)
        if item is None:
            continue
        if item.type == 'surface':
            ids.extend((item.a, item.b))
        elif item.type == 'patch':
            ids.extend(s.get('c') for s in item.sides)
        elif item.type == 'tube':
            ids.append(item.src)
        elif item.type == 'skin':
            ids.extend(_skin_curves(P, item))
        elif item.type == 'cap':
            for wid in item.srcSurfs or ():
                wall = P.items.get(wid)
                if wall and wall.type == 'surface':
                    ids.extend((wall.a, wall.b, wid))
        elif item.type == 'crown':
            ids.extend((item.part, item.low))
    return list(dict.fromkeys(i for i in [*ids, *owners] if i in P.items))


def _frame(context, root, P, points):
    from .ops_select import frame_view
    from .patch_tool import _view3d
    area = _view3d(context)
    if not area or not points:
        return
    region = next((r for r in area.regions if r.type == 'WINDOW'), None)
    if region:
        if len(points) > 1 and points[0].equals(points[-1]):
            points = points[:-1]
        center = Vec3()
        for p in points:
            center.add(p)
        center.divideScalar(len(points))
        radius = max(.025 * P.S.scale, 1.5 * max(center.distanceTo(p) for p in points))
        with context.temp_override(area=area, region=region):
            frame_view(context, root, center, radius)


class HAIRMESH_OT_topology_focus(bpy.types.Operator):
    """Select related HairMesh items and frame this issue"""
    bl_idname = 'hairmesh.topology_focus'
    bl_label = 'Focus Topology Issue'
    bl_options = {'UNDO'}
    index: IntProperty(description='The issue to focus, by its place in the report', default=-1, options={'SKIP_SAVE'})

    def execute(self, context):
        root, P, sel = select.current(context)
        report = current(root, P)
        if report is None or not 0 <= self.index < len(report.issues):
            self.report({'WARNING'}, 'Run Check Topology again')
            return {'CANCELLED'}
        issue = report.issues[self.index]
        _result.update(page=self.index // PAGE, focus=self.index)
        sel.items, sel.anchors = _related(P, issue.owners), []
        select.store(context.scene.hairmesh, sel)
        _frame(context, root, P, issue.points)
        select.redraw(context)
        return {'FINISHED'}


class HAIRMESH_OT_topology_page(bpy.types.Operator):
    """Display another page of issues and its overlay"""
    bl_idname = 'hairmesh.topology_page'
    bl_label = 'Topology Results Page'
    page: IntProperty(description='The page of issues to show', default=0, options={'SKIP_SAVE'})

    def execute(self, context):
        report = current(*select.current(context)[:2])
        if not report or not 0 <= self.page * PAGE < len(report.issues):
            return {'CANCELLED'}
        _result['page'] = self.page
        select.redraw(context)
        return {'FINISHED'}


class HAIRMESH_OT_topology_clear(bpy.types.Operator):
    """Discard the topology report and hide the overlay"""
    bl_idname = 'hairmesh.topology_clear'
    bl_label = 'Clear Topology Check'

    def execute(self, context):
        _reset()
        select.redraw(context)
        return {'FINISHED'}


class HAIRMESH_PT_topology_check(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'HairMesh'
    bl_label = 'Topology Check'
    bl_order = 4

    @classmethod
    def poll(cls, context):
        return session.find_root(context) is not None

    def draw(self, context):
        row = self.layout.row(align=True)
        row.operator('hairmesh.topology_check', icon='VIEWZOOM')
        if not _result:
            return
        root, P, _sel = select.current(context)
        report = current(root, P)
        if report is None:
            return
        row.operator('hairmesh.topology_clear', text='', icon='X')
        self.layout.label(text=f'{len(report.issues)} issues, {report.open_edges} open edges')
        for kind, count in _result['counts'].items():
            label, color, _ = KINDS[kind]
            self.layout.label(text=f'{count}  {label} ({color})')
        pages = (len(report.issues) + PAGE - 1) // PAGE
        page = _result['page']
        if pages > 1:
            row = self.layout.row(align=True)
            if page:
                row.operator('hairmesh.topology_page', text='', icon='TRIA_LEFT').page = page - 1
            row.label(text=f'{page+1} / {pages}')
            if page + 1 < pages:
                row.operator('hairmesh.topology_page', text='', icon='TRIA_RIGHT').page = page + 1
        for index in _page():
            issue = report.issues[index]
            names = ', '.join(P.items[i].name for i in issue.owners if i in P.items)
            self.layout.operator('hairmesh.topology_focus', text=f'{index+1}. {KINDS[issue.kind][0]}  {names}',
                                 depress=index == _result['focus']).index = index


_CLASSES = (HAIRMESH_OT_topology_check, HAIRMESH_OT_topology_focus, HAIRMESH_OT_topology_page,
            HAIRMESH_OT_topology_clear, HAIRMESH_PT_topology_check)


def register():
    for cls in _CLASSES:
        bpy.utils.register_class(cls)
    for event in ('undo_pre', 'redo_pre', 'load_pre'):
        getattr(bpy.app.handlers, event).append(_reset)


def unregister():
    _reset()
    for event in ('undo_pre', 'redo_pre', 'load_pre'):
        getattr(bpy.app.handlers, event).remove(_reset)
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
