# SPDX-License-Identifier: GPL-3.0-or-later
"""Live Shader in Blender 5.3.0. Run with tests/run_live.ps1 in an isolated UI process. No example file needed."""
from contextlib import contextmanager
import json
import os
from statistics import median
import sys
import tempfile
from time import perf_counter
from unittest.mock import patch

import bpy
import numpy as np
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hm_live import run, check, m, state, commit, undo, redo, reopen, redraw, ov, ev, press, view3d

BASE = (0.25, 0.5, 0.125, 0.75)
HAIR = (0.625, 0.125, 0.5)
KEY = 'hairmesh_live_shader'


def hm():
    return bpy.context.scene.hairmesh


def space():
    return view3d()[0].spaces.active


def previews():
    return m('blender.live').live_objects(state()[0])


def copies():
    return [mat for mat in bpy.data.materials if mat.get('hairmesh_live_shader_material')]


def counts():
    return tuple(len(ids) for ids in (bpy.data.materials, bpy.data.objects, bpy.data.meshes)) + (sum(len(o.modifiers) for o in bpy.data.objects),)


def shader(action):
    with ov():
        result = getattr(bpy.ops.hairmesh, 'live_shader_' + action)('EXEC_DEFAULT', not bpy.app.background)
    check('Live Shader ' + action, result == {'FINISHED'}, result)


def inputs(mod):
    return {i.name: getattr(mod.properties.inputs, i.identifier) for i in mod.node_group.interface.items_tree
            if i.item_type == 'SOCKET' and i.in_out == 'INPUT'}


def source():
    me = bpy.data.meshes.new('Body')
    me.from_pydata([(2, 0, 0), (3, 0, 0), (2, 0, 1)], [], [(0, 1, 2)])
    ob = bpy.data.objects.new('Body', me)
    bpy.context.scene.collection.objects.link(ob)
    col = me.color_attributes.new('Col', 'FLOAT_COLOR', 'POINT')
    col.data.foreach_set('color', np.array(BASE * 3, dtype=np.float32))
    base = bpy.data.materials.new('Toon')
    outline = bpy.data.materials.new('Outline ink')
    me.materials.append(base)
    tree = base.node_tree
    tree.nodes.clear()
    group = bpy.data.node_groups.new('Toon group', 'ShaderNodeTree')
    group.interface.new_socket(name='BaseColor', in_out='INPUT', socket_type='NodeSocketColor')
    group.interface.new_socket(name='Shader', in_out='OUTPUT', socket_type='NodeSocketShader')
    bsdf = group.nodes.new('ShaderNodeBsdfDiffuse')
    group.links.new(group.nodes.new('NodeGroupInput').outputs[0], bsdf.inputs['Color'])
    group.links.new(bsdf.outputs[0], group.nodes.new('NodeGroupOutput').inputs[0])
    node = tree.nodes.new('ShaderNodeGroup')
    node.node_tree = group
    node.inputs['BaseColor'].default_value = BASE
    tree.links.new(node.outputs[0], tree.nodes.new('ShaderNodeOutputMaterial').inputs['Surface'])

    gn = bpy.data.node_groups.new('Shell', 'GeometryNodeTree')
    for name, kind in [('Geometry', 'Geometry'), ('Outline Material', 'Material'), ('Base Material', 'Material'),
                       ('Colors', 'String'), ('Enabled', 'Bool'), ('Width', 'Float')]:
        gn.interface.new_socket(name=name, in_out='INPUT', socket_type='NodeSocket' + kind)
    gn.interface.new_socket(name='Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry')
    src = gn.nodes.new('NodeGroupInput')
    move = gn.nodes.new('GeometryNodeSetPosition')
    move.inputs['Offset'].default_value = (0, 0.025, 0)
    flip = gn.nodes.new('GeometryNodeFlipFaces')
    ink = gn.nodes.new('GeometryNodeSetMaterial')
    join = gn.nodes.new('GeometryNodeJoinGeometry')
    gn.links.new(src.outputs['Geometry'], move.inputs[0])
    gn.links.new(move.outputs[0], flip.inputs[0])
    gn.links.new(flip.outputs[0], ink.inputs[0])
    gn.links.new(src.outputs['Outline Material'], ink.inputs['Material'])
    gn.links.new(src.outputs['Geometry'], join.inputs[0])
    gn.links.new(ink.outputs[0], join.inputs[0])
    gn.links.new(join.outputs[0], gn.nodes.new('NodeGroupOutput').inputs[0])
    mod = ob.modifiers.new('Outline', 'NODES')
    mod.node_group = gn
    mod.show_render = False
    sockets = inputs(mod)
    for key, value in [('Outline Material', outline), ('Base Material', base), ('Colors', 'Col'), ('Enabled', True)]:
        sockets[key].value = value
    sockets['Width'].type = 'ATTRIBUTE'
    sockets['Width'].attribute_name = 'Col'
    hm().live_shader_source = ob
    return ob


def value(x):
    if isinstance(x, bpy.types.ID):
        return x.name_full
    if isinstance(x, str) or not hasattr(x, '__len__'):
        return x
    return tuple(x)


def nodes(tree):
    return ([(n.name, n.type, tuple(n.location), value(getattr(n, 'node_tree', None)),
              [(s.identifier, value(getattr(s, 'default_value', None))) for s in n.inputs]) for n in tree.nodes],
            [(l.from_node.name, l.from_socket.identifier, l.to_node.name, l.to_socket.identifier) for l in tree.links],
            [(s.name, s.identifier, s.in_out, value(getattr(s, 'default_value', None))) for s in tree.interface.items_tree if s.item_type == 'SOCKET'])


def mesh(ob):
    me = ob.data
    return (ob.name, me.name, [tuple(v.co) for v in me.vertices], [tuple(e.vertices) for e in me.edges],
            [(tuple(p.vertices), p.material_index, p.use_smooth) for p in me.polygons], [value(mat) for mat in me.materials],
            [(a.name, a.domain, a.data_type, [tuple(c.color) for c in a.data]) for a in me.color_attributes],
            me.color_attributes.active_color_name, me.color_attributes.default_color_name, ob.show_wire,
            [(mod.name, mod.type, mod.persistent_uid, mod.show_viewport, mod.show_render) for mod in ob.modifiers], ob.get(KEY))


def fingerprint():
    """Byte comparison of the fixture's geometry, colors, materials, graph wiring, defaults and modifier inputs.
    ID user counts and memory addresses deliberately stay out (scene pointers and undo change those)."""
    ob = hm().live_shader_source
    mod = ob.modifiers[0]
    sockets = inputs(mod)
    mats = [ob.data.materials[0], sockets['Outline Material'].value]
    data = (mesh(ob), [(mat.name, tuple(mat.diffuse_color), mat.use_fake_user, mat.get('hairmesh_live_shader_material'), nodes(mat.node_tree)) for mat in mats],
            nodes(next(n.node_tree for n in mats[0].node_tree.nodes if n.type == 'GROUP')), nodes(mod.node_group),
            [(k, s.type, value(getattr(s, 'value', None)), getattr(s, 'attribute_name', None)) for k, s in sockets.items()])
    return json.dumps(data, sort_keys=True).encode()


def wall(P, name, x=0.0):
    edit, groups, V3 = m('core.edit'), m('core.groups'), m('core.vec3').V3
    g = groups.createGroup(P, None, name)
    groups.setGroupConv(P, g, 'step', 0.12)
    curves = []
    for dx in (x, x + 0.6):
        c = edit.makeCurve(P, g.id)
        c.anchors = [edit.newAnchor(P, V3(dx, y, 0)) for y in (0.0, 0.6, 1.2)]
        curves.append(c)
    m('core.walls').makeSurface(P, *curves)
    return g.id, curves[1].id


def white(ob):
    a = ob.data.color_attributes.get('Col')
    if not a or a.domain != 'POINT' or a.data_type != 'FLOAT_COLOR' or not len(a.data) == len(ob.data.vertices) > 0:
        return False
    buf = np.empty(len(a.data) * 4, dtype=np.float32)
    a.data.foreach_get('color', buf)
    return np.all(buf == 1.0)


def applied(ob):
    t = hm().live_shader_template
    if not t or KEY not in ob or len(ob.modifiers) != 1 or not ob.data.materials:
        return False
    mod = ob.modifiers[0]
    rec = json.loads(ob[KEY])
    sockets = inputs(mod)
    return (rec['token'] == t['hairmesh_live_shader_token'] and rec['mods'][0][0] == mod.persistent_uid and mod.name == 'Outline'
            and mod.node_group == t.modifiers[0].node_group and mod.show_viewport and not mod.show_render
            and sockets['Base Material'].value == ob.data.materials[0] == t.data.materials[0] and ob.data.materials[0] in copies()
            and sockets['Outline Material'].value in copies() and sockets['Outline Material'].value != ob.data.materials[0]
            and sockets['Enabled'].value and sockets['Colors'].value == 'Col' and sockets['Width'].type == 'ATTRIBUTE'
            and sockets['Width'].attribute_name == 'Col' and ob.show_wire == hm().live_shader_wire and white(ob))


def clean():
    return (not hm().live_shader and not hm().live_shader_template and not hm().live_shader_mats and not copies()
            and not any(o.get('hairmesh_type') == 'live_shader' for o in bpy.data.objects)
            and all(KEY not in o and not o.modifiers and 'Col' not in o.data.color_attributes
                    and all(mat.get('hairmesh_wall_color') for mat in o.data.materials) for o in previews().values()))


def options(label):
    tool = m('blender.tool')
    with ov():
        ctx = bpy.context
        rows = tool.options_rows(ctx)
        items = tool.named_fields(tool._list_items(rows[1:2]))
        fields = {it[1]: it for it in items if it[0] == 'prop'}
        ops = {it[1]: it for it in items if it[0] == 'op'}
        on = hm().live_shader
        toggle = ops['hairmesh.live_shader_off' if on else 'hairmesh.live_shader_on']
        update = ops['hairmesh.live_shader_update']
        reasons = [it[4]['why'] for it in items if it[0] == 'op' and it[1] == 'hairmesh.why']
        check('Viewport rows ' + label, rows == tool.popup_tabs(ctx)['OPTIONS'] and rows[1][0][2] == 'Live Shader'
              and tool.item_need(ctx, fields['live_shader_source']) > 0 and toggle[5]['depress'] == on
              and (len(update) == 5) == bpy.ops.hairmesh.live_shader_update.poll()
              and (len(fields['live_shader_color']) == 3) == bool(m('blender.live_shader').color_socket(hm()))
              and (len(fields['live_shader_wire']) == 3) == on
              and len(reasons) == sum(len(it) == 4 for it in fields.values()) + sum(len(it) == 6 and not it[5].get('active', True) for it in (toggle, update)))


def panel():
    drawn = []

    def draw(self, context):
        m('blender.ui').HAIRMESH_PT_options.draw(self, context)
        drawn.append(True)

    with ov():
        bpy.context.window_manager.popup_menu(draw, title='Viewport')
    yield from redraw()
    check('Viewport panel draws', drawn)
    press('ESC')
    yield from redraw()


def drag(cid):
    root, P = state()
    live = m('blender.live')
    c = P.items[cid]
    a = c.anchors[1]
    start = a.pos.z
    samples = []
    with ov():
        for i in range(10):
            a.pos.z = start + (0.035 if i % 2 == 0 else 0)
            c.dirty = True
            P.rev += 1
            t = perf_counter()
            live.update(bpy.context, root, commit=False)
            bpy.context.view_layer.update()
            samples.append((perf_counter() - t) * 1000)
    return median(samples[2:])


def rebuild():
    root, P = state()
    with ov():
        m('blender.live').rebuild(bpy.context, root, P)
        bpy.context.view_layer.update()


def exercise(gid, cid, before):
    root, P = state()
    second, _ = wall(P, 'Second', 1.0)
    commit(root, P, items=[second])
    check('New group uses the same copies', applied(previews()[second]) and len(copies()) == 2)
    with ov():
        check('Already on', bpy.ops.hairmesh.live_shader_on() == {'CANCELLED'})
    hm().live_shader_color = HAIR
    hm().live_shader_wire = True
    check('Hair Color writes only the copy and keeps alpha', tuple(m('blender.live_shader').color_socket(hm()).default_value) == (*HAIR, BASE[3])
          and fingerprint() == before and all(o.show_wire for o in previews().values()))
    hm().live_shader_wire = False
    total = counts()
    for i in range(3):
        token = hm().live_shader_template['hairmesh_live_shader_token']
        shader('update')
        check(f'Update {i+1} replaces without growth', counts() == total and all(applied(o) for o in previews().values())
              and hm().live_shader_template['hairmesh_live_shader_token'] != token and fingerprint() == before
              and tuple(m('blender.live_shader').color_socket(hm()).default_value[:3]) == HAIR, counts())

    ob = previews()[gid]
    uid = ob.modifiers[0].persistent_uid
    mat = ob.data.materials[0]
    P.items[gid].color = '#448811'
    commit(root, P, items=[gid])
    rebuild()
    key = ob.data[m('blender.live').SHOWN_KEY]                        # the fixture commit invalidates all wall grids
    attr = ob.data.color_attributes['Col']
    attr.data[0].color = BASE                                      # a write of white on a cache hit would erase this
    for _ in range(4):
        rebuild()
    check('Group tint and repeated rebuild leave slot, UID and existing colors alone', counts() == total and ob.data.materials[0] == mat
          and ob.modifiers[0].persistent_uid == uid and ob.data[m('blender.live').SHOWN_KEY] == key and tuple(attr.data[0].color) == BASE)
    attr.data[0].color = (1, 1, 1, 1)
    n = len(ob.data.vertices)
    m('core.groups').setSym(P, P.items[gid], on=True, axis='x', weld=True, weldDist=0.01)
    commit(root, P, items=[gid])
    check('Weld Seam and Symmetry cover all final vertices in white', n < len(ob.data.vertices) < 2 * n and white(ob), (n, len(ob.data.vertices)))
    bpy.context.view_layer.update()
    evaluated = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
    check('Outline doubles faces', len(evaluated.data.polygons) == 2 * len(ob.data.polygons) > 0)
    with ov():
        bpy.context.view_layer.objects.active = ob
        try:
            refused = bpy.ops.hairmesh.set_head() == {'CANCELLED'}
        except RuntimeError as e:
            refused = 'Pick the head mesh' in str(e)
        finally:
            bpy.context.view_layer.objects.active = root
    check('Set Head refuses Live', refused and not P.head and ob.get('hairmesh_type') == 'live')
    on = drag(cid)
    hm().live_preview = False
    options('preview hidden')
    shader('off')
    check('OFF restores hidden previews, wires and tint', clean() and all(o.hide_viewport and o.show_wire for o in previews().values())
          and ob.data.materials[0].get('hairmesh_wall_color') == '#448811' and fingerprint() == before)
    check('OFF restores the view', space().shading.type == 'SOLID')
    detached = previews()[second]
    detached.parent = None
    detached.show_wire = False
    detached.data.color_attributes.new('Col', 'BYTE_COLOR', 'CORNER')
    detached.modifiers.new('Keep this modifier', 'SMOOTH')
    shader('on')
    check('ON includes hidden and parentless groups', ob.hide_viewport and applied(ob) and detached.hide_viewport
          and detached.data.materials[0] == ob.data.materials[0] and len(detached.modifiers) == 2)
    space().shading.type = 'WIREFRAME'
    shader('off')
    check('OFF respects a user switch', space().shading.type == 'WIREFRAME')
    check('OFF preserves existing attributes, user modifier and individual wire setting', KEY not in detached and not detached.show_wire
          and detached.data.color_attributes['Col'].data_type == 'BYTE_COLOR' and len(detached.modifiers) == 1 and detached.modifiers[0].type == 'SMOOTH')
    detached.parent = root
    detached.modifiers.remove(detached.modifiers[0])
    detached.data.color_attributes.remove(detached.data.color_attributes['Col'])
    space().shading.type = 'SOLID'
    hm().live_preview = True
    off = drag(cid)
    check('C9 Drag median including depsgraph', on < 3 * off + 3, f'ON {on:.3f} ms / OFF {off:.3f} ms')


@contextmanager
def extras():
    """Keep the harness window and its project. Remove only IDs introduced by this case."""
    scene = bpy.context.scene
    source_ob = hm().live_shader_source
    data = bpy.data
    pools = (data.objects, data.collections, data.meshes, data.materials, data.node_groups, data.texts,
             data.cameras, data.lights, data.worlds, data.actions)
    before = {item.session_uid for pool in (*pools, data.scenes) for item in pool}
    try:
        yield
    finally:
        bpy.context.window.scene = scene
        hm().live_shader_source = source_ob
        for other in list(data.scenes):
            if other.session_uid not in before:
                data.scenes.remove(other)
        added = [item for pool in pools for item in pool if item.session_uid not in before]
        if added:
            data.batch_remove(added)
        bpy.context.view_layer.update()


def reasons():
    tool = m('blender.tool')
    with ov():
        items = tool.named_fields(tool._list_items(tool.options_rows(bpy.context)[1:2]))
        return [it[4]['why'] for it in items if it[0] == 'op' and it[1] == 'hairmesh.why']


class Reporter:
    def __init__(self):
        self.reports = []

    def report(self, level, text):
        self.reports.append((level, text))

    def warned(self, name):
        return any('WARNING' in level and name in text for level, text in self.reports)


def mesh_cases(gid):
    ls, live = m('blender.live_shader'), m('blender.live')
    ob = previews()[gid]
    me = ob.data
    with extras():
        shader('on')
        other = bpy.data.objects.new('Shared', me)
        before = mesh(other)
        old = hm().live_shader_template
        with patch.object(ls.errorlog, 'record'):
            result = ls.HAIRMESH_OT_live_shader_update.execute(Reporter(), bpy.context)
        check('B1 Shared Update rolls back', result == {'CANCELLED'} and hm().live_shader_template == old
              and me.get(ls.TOKEN) == old[ls.TOKEN] and mesh(other) == before and len(copies()) == 2)
        shader('off')
        check('B1 Shared data survives OFF', mesh(other) == before and not ob.modifiers and me.get(ls.TOKEN))
        rebuild()
        check('B7 Rebuild skips shared tint', mesh(other) == before)
        bpy.data.objects.remove(other)
        rebuild()
        check('B1 Single user can release again', KEY not in ob and ls.TOKEN not in me)
        other = bpy.data.objects.new('Shared tint', me)
        before = list(me.materials)
        live.tint_live(ob, None if before else '#448811')
        check('B7 Direct tint skips shared data', list(me.materials) == before)
        bpy.data.objects.remove(other)

    with extras():
        shader('on')
        ob.data = bpy.data.meshes.new('Replacement')
        ob.data.color_attributes.new('Col', 'FLOAT_COLOR', 'POINT')
        before = list(ob.data.materials)
        shader('off')
        check('B7 Data swap removes only the outline', not ob.modifiers and 'Col' in ob.data.color_attributes
              and list(ob.data.materials) == before and ls.TOKEN not in ob.data)
        ob.data = me
        rebuild()

    with extras():
        former = bpy.data.materials.new('User slot zero')
        last = bpy.data.materials.new('User slot one')
        me.materials.clear()
        me.materials.append(former)
        me.materials.append(last)
        shader('on')
        check('B2 Former slot is an ID pointer', me.get(ls.FORMER) == former and me.materials[1] == last)
        shader('update')
        base = me.materials[0]
        user = base.copy()
        me.materials.append(base)
        me.materials.append(user)
        shader('off')
        check('B2 Restore by ID in place', list(me.materials) == [former, last, former, user]
              and ls.FORMER not in me and ls.APPLIED not in me and ls.TOKEN not in me)
        me.materials.clear()

    with extras():
        _, P = state()
        old = P.items[gid].color
        P.items[gid].color = '#128844'
        rebuild()
        name = me.materials[0].name
        shader('on')
        check('B2 Keep group tint until OFF', me.get(ls.FORMER) == bpy.data.materials.get(name) and me.get(ls.FORMER) is not None)
        P.items[gid].color = None
        shader('off')
        check('B2 Drop unused group tint after OFF', ls.FORMER not in me and not me.materials and name not in bpy.data.materials)
        shader('on')
        last = bpy.data.materials.new('Added later')
        me.materials.append(last)
        shader('off')
        check('B2 New slot stays at index one', list(me.materials) == [None, last])
        me.materials.clear()
        P.items[gid].color = old
    rebuild()

    with extras():
        shader('on')
        entry = hm().live_shader_mats.add()
        entry.copy = me.materials[0]
        shader('off')
        check('B6 Duplicate copy is retired once', clean())
        attrs = me.color_attributes
        check('L1 Last shader color clears both names', not attrs and not attrs.active_color_name and not attrs.default_color_name)
        attrs.new(live.PAINT_ATTR, 'FLOAT_COLOR', 'POINT')
        live._paint_clear(me)
        check('L1 Last paint color clears both names', not attrs and not attrs.active_color_name and not attrs.default_color_name)


def damage_cases(gid):
    ls = m('blender.live_shader')
    ob = previews()[gid]
    with extras():
        shader('on')
        t = hm().live_shader_template
        t.data.materials.clear()
        before = mesh(ob)
        with patch.object(ls, 'sync_live_shader') as sync, patch.object(ls, 'release_live_shader') as release, \
                patch.object(m('blender.live'), 'tint_live') as tint:
            rebuild()
        check('M2 Damaged template freezes shading', not (sync.called or release.called or tint.called)
              and mesh(ob) == before and any('Damaged' in r for r in reasons()))
        shader('update')
        check('M2 Update repairs template', applied(ob) and len(copies()) == 2)
        shader('off')
        check('M2 OFF after repair', clean())

    with extras():
        shader('on')
        group = ob.modifiers[0].node_group
        original = group.name
        group.name = 'Renamed shell'
        replacement = group.copy()
        replacement.name = original
        ob.modifiers[0].node_group = replacement
        uid = ob.modifiers[0].persistent_uid
        shader('off')
        check('B4-A Same name cannot replace group identity', len(ob.modifiers) == 1
              and ob.modifiers[0].persistent_uid == uid and ob.modifiers[0].node_group == replacement)
        if ob.modifiers:
            ls._remove_modifier(ob, ob.modifiers[0])
        replacement.name = 'Test replacement'
        group.name = original

    with extras():
        src = source()
        shader('on')
        ink = inputs(ob.modifiers[0])['Outline Material'].value
        kept = bpy.data.meshes.new('User mesh')
        kept.materials.append(ink)
        bpy.data.node_groups.remove(src.modifiers[0].node_group)
        shader('off')
        check('M1 Deleted group leaves no empty modifier', all(not o.modifiers for o in previews().values()))
        check('C2 Remove phantom users and keep real ones', copies() == [ink] and kept.materials[0] == ink)

    with extras():
        src = source()
        shader('on')
        bpy.data.node_groups.remove(src.modifiers[0].node_group)
        shader('off')
        check('C2 No orphan material inputs', clean())

    with extras():
        shader('on')
        bad = bpy.data.objects.new('Broken record', bpy.data.meshes.new('Bad'))
        bpy.context.scene.collection.objects.link(bad)
        bad['hairmesh_type'] = 'live'
        bad[KEY] = '{'
        op = Reporter()
        ls.HAIRMESH_OT_live_shader_off.execute(op, bpy.context)
        check('M5 Broken JSON warns with the name', op.warned(bad.name))
        shader('on')
        check('M5 Broken JSON allows reapply', len(bad.modifiers) == 1 and json.loads(bad[KEY])['token'] == bad.data[ls.TOKEN])
        shader('off')


def input_cases(gid):
    ls = m('blender.live_shader')
    with extras():
        src = source()
        layer = inputs(src.modifiers[0])['Enabled']
        layer.type = 'LAYER'
        layer.layer_name = 'Line art'
        tree = src.data.materials[0].node_tree
        first = next(n for n in tree.nodes if n.type == 'OUTPUT_MATERIAL')
        first.target = 'CYCLES'
        out = tree.nodes.new('ShaderNodeOutputMaterial')
        out.target = 'EEVEE'
        bsdf = tree.nodes.new('ShaderNodeBsdfDiffuse')
        bsdf.inputs['Color'].default_value = (*HAIR, 1)
        tree.links.new(bsdf.outputs[0], out.inputs['Surface'])
        shader('on')
        check('M3 Use EEVEE output', tuple(hm().live_shader_color) == HAIR and first.is_active_output)
        check('M4 LAYER mode and name', all(s.type == 'LAYER' and s.layer_name == 'Line art'
              for s in (inputs(o.modifiers[0])['Enabled'] for o in (hm().live_shader_template, previews()[gid]))))
        identifier = next(i.identifier for i in src.modifiers[0].node_group.interface.items_tree if i.name == 'Width')

        def missing_input(obj, name, *default):
            if name == identifier:
                raise AttributeError(name)
            return getattr(obj, name, *default)

        op = Reporter()
        with patch.object(ls, 'getattr', missing_input, create=True), patch.object(ls.errorlog, 'record'):
            ls.HAIRMESH_OT_live_shader_update.execute(op, bpy.context)
        check('M4 Report skipped input by name', op.warned('Width'))
        tree.links.new(tree.nodes.new('ShaderNodeBsdfTransparent').outputs[0], out.inputs['Surface'])
        shader('update')
        check('C4 Transparent color is not hair color', ls.color_socket(hm()) is None)
        shader('off')

    shader('on')
    hm().live_shader_color = HAIR
    shader('off')
    shader('on')
    check('추가 Same source remembers Hair Color', tuple(hm().live_shader_color) == HAIR
          and tuple(ls.color_socket(hm()).default_value[:3]) == HAIR)
    shader('off')
    hm().live_shader_color = (0.5, 0.25, 0.25)
    shader('on')
    check('추가 Color set while off is used', tuple(ls.color_socket(hm()).default_value[:3]) == (0.5, 0.25, 0.25))
    shader('off')
    with extras():
        src = source()
        shader('on')
        check('추가 Different source starts at its color', tuple(hm().live_shader_color) == BASE[:3]
              and hm().live_shader_color_source == src)
        shader('off')


def copied_scenes():
    ls = m('blender.live_shader')
    first = bpy.context.scene
    win = bpy.context.window
    for mode in ('LINK_COPY', 'FULL_COPY'):
        with extras():
            shader('on')
            old = hm().live_shader_template
            with ov():
                bpy.ops.scene.new(type=mode)
            shader('off')
            win.scene = first
            lives = [o for o in first.objects if o.get('hairmesh_type') == 'live']
            check('B5 OFF before Update ' + mode, hm().live_shader_template == old and ls.color_socket(hm()) is not None
                  and len(copies()) == 2 and lives and all(applied(o) for o in lives))
            shader('off')
        for edit_first in (False, True):
            with extras():
                shader('on')
                old = hm().live_shader_template
                color = ls.color_socket(hm())
                color.default_value = BASE
                with ov():
                    bpy.ops.scene.new(type=mode)
                second = bpy.context.scene
                edit, keep = (first, second) if edit_first else (second, first)
                label = mode + (' original' if edit_first else ' copy')
                win.scene = edit
                hm().live_shader_color = HAIR
                check('B5 Shared color locked ' + label, tuple(color.default_value) == BASE
                      and ls.color_socket(hm()) is None and 'Copied scene: Update From Source first' in reasons())
                shader('update')
                fresh = hm().live_shader_template
                check('B5 Update separates ' + label, fresh != old and keep.hairmesh.live_shader_template == old
                      and tuple(ls.color_socket(hm()).default_value[:3]) == HAIR and tuple(color.default_value) == BASE)
                hm().live_shader_color = (0.5, 0.25, 0.25)
                check('B5 Independent color ' + label, tuple(color.default_value) == BASE
                      and tuple(ls.color_socket(hm()).default_value[:3]) == (0.5, 0.25, 0.25))
                shader('off')
                win.scene = keep
                lives = [o for o in keep.objects if o.get('hairmesh_type') == 'live']
                check('B5 OFF preserves other scene ' + label, hm().live_shader_template == old and len(copies()) == 2
                      and lives and all(applied(o) for o in lives))
                shader('off')
                check('B5 Last OFF ' + label, not copies() and all(not o.modifiers for o in lives))


def view_cases():
    # Use two existing 3D spaces without opening another window. Only the lookup is simulated.
    ls = m('blender.live_shader')
    first, a = bpy.context.scene, space()
    b = next(area.spaces.active for screen in bpy.data.screens for area in screen.areas
             if area.type == 'VIEW_3D' and area.spaces.active != a)
    modes = a.shading.type, b.shading.type
    win = bpy.context.window
    with extras():
        other = bpy.data.scenes.new('Another view')
        other.collection.objects.link(hm().live_shader_source)
        other.hairmesh.live_shader_source = hm().live_shader_source
        try:
            a.shading.type, b.shading.type = 'SOLID', 'WIREFRAME'
            with patch.object(ls, '_view', lambda ctx: a if ctx.scene == first else b):
                shader('on')
                win.scene = other
                shader('on')
                shader('off')
                check('M6 OFF restores only its scene', b.shading.type == 'WIREFRAME' and a.shading.type == 'MATERIAL')
                win.scene = first
                shader('off')
                check('M6 First scene keeps its return view', a.shading.type == 'SOLID')
                ls._preview(bpy.context)                            # the view change that survives Undo of ON
                shader('on')
                shader('off')
                check('C5 Already in Material Preview forgets old view', a.shading.type == 'MATERIAL')
        finally:
            a.shading.type, b.shading.type = modes


def append_cases(rename=False):
    root, _ = state()
    tag = ' after a group rename' if rename else ''
    live, session = m('blender.live'), m('blender.session')
    with tempfile.TemporaryDirectory(prefix='hm_append_') as folder:
        path = os.path.join(folder, 'project.blend')
        shader('on')
        group = next(iter(previews().values())).modifiers[0].node_group
        old_name = group.name
        if rename:
            group.name = 'Renamed outline'
            rebuild()
        names = [root.name, *(o.name for o in previews().values())]
        with ov():
            bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
        shader('off')
        for action in ('off rebuild', 'on rebuild', 'direct ON', 'direct OFF'):
            with extras():
                on = action in ('on rebuild', 'direct OFF')
                if on:
                    shader('on')
                with bpy.data.libraries.load(path, link=False) as (_, dst):
                    dst.objects = names[:]
                project, *lives = dst.objects
                for ob in dst.objects:
                    bpy.context.scene.collection.objects.link(ob)
                bpy.context.view_layer.update()
                renamed = lives and all(len(o.modifiers) == 1 and o.modifiers[0].node_group.name != json.loads(o[KEY])['mods'][0][1]
                                        for o in lives)
                if action.endswith('rebuild'):
                    with ov():
                        live.rebuild(bpy.context, project, session.get_project(project))
                    check('C1 ' + action + tag, all(len(o.modifiers) == int(on) and (KEY in o) == on for o in lives))
                if not on:
                    shader('on')
                if action != 'direct OFF':
                    check('C1 One outline ' + action + tag, all(applied(o) for o in lives))
                shader('off')
                check('C1 No outline ' + action + tag, renamed and all(not o.modifiers and KEY not in o and 'Col' not in o.data.color_attributes
                      and not any(mat and mat.get('hairmesh_live_shader_material') for mat in o.data.materials) for o in lives))
                session.forget(project.name)
        group.name = old_name


def tint_without_shader(gid):
    """Live Shader off: the group colour only ever touches its own slot."""
    live = m('blender.live')
    ob = previews()[gid]
    me = ob.data
    with extras():
        me.materials.clear()
        user, extra = bpy.data.materials.new('User first'), bpy.data.materials.new('User second')
        me.materials.append(user)
        live.tint_live(ob, '#448811')
        check('Tint keeps a user material in slot 0', list(me.materials) == [user])
        me.materials.clear()
        me.use_fake_user = True
        live.tint_live(ob, '#448811')
        check('Tint works on a mesh with a fake user', len(me.materials) == 1 and me.materials[0].get(live.WALL_MAT_KEY) == '#448811')
        me.use_fake_user = False
        me.materials.append(extra)
        live.tint_live(ob, None)
        check('Clearing the tint keeps other slots in place', list(me.materials) == [None, extra])
        me.materials.clear()
    rebuild()


def review(gid):
    mesh_cases(gid)
    damage_cases(gid)
    input_cases(gid)
    copied_scenes()
    view_cases()
    append_cases()
    append_cases(rename=True)
    tint_without_shader(gid)
    check('Review fixtures leave the first scene clean', clean())


def converted():
    with ov():
        check('Convert', bpy.ops.hairmesh.convert('EXEC_DEFAULT', not bpy.app.background) == {'FINISHED'})
        check('Confirm', bpy.ops.hairmesh.confirm_conversion('EXEC_DEFAULT', not bpy.app.background) == {'FINISHED'})
    meshes = [o for o in bpy.context.scene.objects if o.get('hairmesh_type') == 'mesh']
    meshes[0].data.materials.append(bpy.data.materials.new('User material'))
    before = [mesh(o) for o in meshes]
    for action in ('on', 'off'):
        shader(action)
        check('Converted meshes unchanged ' + action, [mesh(o) for o in meshes] == before)
    with ov():
        bpy.ops.hairmesh.conversion_view(mode='LIVE')                 # Confirm leaves empty Live meshes in Baked view


def brush_case(gid, cid):
    root, P = state()
    tube = m('core.tube')
    profile = tube.newTube(P, P.items[cid], [(1, 0), (0, 1), (-1, 0), (0, -1)])
    extras, _ = tube.addExtra(P, [profile.id], 'mask')
    xid = extras[0].id
    commit(root, P, items=[xid])
    space().shading.color_type = 'OBJECT'
    shader('on')
    brush = m('blender.brush')
    live = m('blender.live')
    with ov():
        ctx = bpy.context
        ctx.region_data.view_location = root.matrix_world @ Vector((0.6, 0, 0.6))
        ctx.region_data.view_distance = 6
        brush.props(ctx).brush_radius = 800
        check('Start weight brush in Material Preview', space().shading.type == 'MATERIAL'
              and bpy.ops.hairmesh.brush('INVOKE_DEFAULT', kind='WEIGHT', weight='MASK') == {'RUNNING_MODAL'})
    yield from redraw()

    def painting():
        s = space().shading
        return s.type == 'SOLID' and s.color_type == 'VERTEX' and previews()[gid].data.color_attributes.active_color_name == live.PAINT_ATTR

    check('Weight colors take over', painting())
    shader('off')
    check('OFF while painting changes the return view', painting() and brush.owner_shading(space()) == 'SOLID')
    shader('on')
    check('ON while painting defers Material Preview', painting() and brush.owner_shading(space()) == 'MATERIAL')
    ev('MOUSEMOVE', 'NOTHING')
    yield from redraw()
    ev('LEFTMOUSE', 'PRESS')
    yield from redraw()
    ev('LEFTMOUSE', 'RELEASE')
    yield from redraw()
    check('Dab paints mask and keeps paint active', any(state()[1].items[xid].mask) and painting())
    ev('Z', 'PRESS', ctrl=True)
    ev('Z', 'RELEASE', ctrl=True)
    yield from redraw(10)
    ev('MOUSEMOVE', 'NOTHING', view3d()[1].width // 2 + 3)
    yield from redraw(10)
    check('Undo while painting takes the dab back and keeps paint active', not any(state()[1].items[xid].mask or ()) and painting() and white(previews()[gid]),
          (painting(), previews()[gid].data.color_attributes.active_color_name, state()[1].items[xid].mask))
    with tempfile.TemporaryDirectory(prefix='hm_shader_') as folder:
        path = os.path.join(folder, 'painting.blend')
        with ov():
            result = bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
        check('After save the brush owns the view again', result == {'FINISHED'} and painting())
        press('ESC')
        yield from redraw()
        attrs = previews()[gid].data.color_attributes
        check('Brush ends in Material Preview with valid active color', space().shading.type == 'MATERIAL' and space().shading.color_type == 'OBJECT'
              and live.PAINT_ATTR not in attrs and attrs.active_color_name == 'Col' and attrs.render_color_index >= 0)
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
        yield from redraw(10)
        check('Saved file contains the owner shading', space().shading.type == 'MATERIAL' and space().shading.color_type == 'OBJECT')
        rebuild()
        shader('off')
        check('OFF after loading keeps Material Preview', clean() and space().shading.type == 'MATERIAL')


def missing_source():
    root, P = state()
    shader('on')
    ob = hm().live_shader_source
    with ov():
        bpy.context.view_layer.objects.active = ob
        with bpy.context.temp_override(selected_objects=[ob], selected_editable_objects=[ob]):
            bpy.ops.object.delete(use_global=False)
        bpy.context.view_layer.objects.active = root
        check('Source removed from scene disables Update', not bpy.ops.hairmesh.live_shader_update.poll() and hm().live_shader)
    options('source gone')
    rebuild()
    gid, _ = wall(P, 'After deletion', 2.0)
    commit(root, P, items=[gid])
    check('Template still shades new and old groups', gid in previews() and all(applied(o) for o in previews().values()))
    shader('off')
    check('Clean OFF without source', clean())


def test():
    options('no source')
    root, P = state()
    ob = source()
    plain = bpy.data.objects.new('No color input', bpy.data.meshes.new('Plain'))
    bpy.context.scene.collection.objects.link(plain)
    plain.data.materials.append(bpy.data.materials.new('No shader inputs'))
    plain.data.materials[0].node_tree.nodes.clear()
    hm().live_shader_source = plain
    space().shading.type = 'SOLID'
    shader('on')
    options('no editable color')
    shader('off')
    hm().live_shader_source = ob
    shader('on')
    check('One unlinked template without previews', not previews() and len(copies()) == 2 and not hm().live_shader_template.users_collection)
    shader('off')
    gid, cid = wall(P, 'Fringe')
    hm().live_shader_color_source = None                            # as before the first ON
    hm().live_shader_color = HAIR
    commit(root, P, items=[gid])
    options('source selected')
    before = fingerprint()
    shader('on')
    check('ON copies the source, leaves smoothing off', applied(previews()[gid]) and tuple(hm().live_shader_color) == BASE[:3]
          and fingerprint() == before and not hm().one_smoothing_group and space().shading.type == 'MATERIAL')
    root, P = yield from undo()
    check('Undo ON restores slots, modifiers, copies and settings', clean() and tuple(hm().live_shader_color) == HAIR and previews()[gid].show_wire)
    root, P = yield from redo()
    check('Redo ON restores state and inputs', hm().live_shader and applied(previews()[gid]) and tuple(hm().live_shader_color) == BASE[:3]
          and len(copies()) == len(hm().live_shader_mats) == 2)
    m('core.edit').deleteItem(P, gid)
    commit(root, P)
    check('Last group deleted, recipe survives', not previews() and len(copies()) == 2 and hm().live_shader_template)
    root, P = yield from undo()
    check('Undo group deletion restores the owned modifier', applied(previews()[gid]))
    options('on')
    yield from panel()
    exercise(gid, cid, before)
    yield from brush_case(gid, cid)
    space().shading.type = 'SOLID'
    shader('on')
    ids = {k: ob.modifiers[0].persistent_uid for k, ob in previews().items()}
    root, P = yield from reopen()
    rebuild()
    check('Reopen preserves UIDs without duplicates', ids == {k: ob.modifiers[0].persistent_uid for k, ob in previews().items()}
          and all(applied(o) for o in previews().values()) and len(copies()) == 2)
    shader('off')
    check('Reopen then OFF cleans all owned data', clean() and space().shading.type == 'MATERIAL')
    review(gid)
    converted()
    missing_source()


if __name__ == '__main__':
    run(test)
