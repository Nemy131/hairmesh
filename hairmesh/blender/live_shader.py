# SPDX-License-Identifier: GPL-3.0-or-later
"""Live Shader. Only the three undoable operators own the scene's copies. The unlinked template holds the resolved
modifier inputs even with no previews left, or after deleting the source. A refill costs just the missing colours.
Nothing here evaluates geometry or writes to a node group (the groups still belong to the source)."""
from collections import deque
from contextlib import ExitStack
import json
import re
import uuid

import bpy
import numpy as np

from . import errorlog, owner

KEY = 'hairmesh_live_shader'
MAT_KEY = 'hairmesh_live_shader_material'
TOKEN = 'hairmesh_live_shader_token'
APPLIED = 'hairmesh_live_shader_applied'
FORMER = 'hairmesh_live_shader_former'
HAD_SLOT = 'hairmesh_live_shader_had_slot'
COLORS = 'hairmesh_live_shader_colors'
OFF_REASON = 'Turn on Live Shader first'
_views = {}                                                         # scene session uid -> space pointer -> former shading type


def base_material(ob):
    return next((s.material for s in ob.material_slots if s.material and s.material.node_tree), None)


def source_poll(self, ob):
    return (ob is not None and ob.type == 'MESH' and ob.get('hairmesh_type') not in ('live', 'mesh', 'live_shader')
            and self.id_data.objects.get(ob.name) == ob and base_material(ob) is not None)


def source_reason(h):
    ob = h.live_shader_source
    if ob is not None and h.id_data.objects.get(ob.name) != ob:
        return 'The source left this scene. Pick another mesh in Shader From'
    return '' if source_poll(h, ob) else 'Pick a mesh with a node material in Shader From'


def color_name(name):
    return ''.join(name.lower().split()) in ('basecolor', 'color')


def color_input(tree):
    """Nearest usable input upstream of Surface. Mix, reroute and linked colour inputs all lead on to their sources."""
    if tree is None:
        return None
    out = tree.get_output_node('EEVEE') if hasattr(tree, 'get_output_node') else None
    if out is None:
        out = next((n for n in tree.nodes if n.type == 'OUTPUT_MATERIAL' and n.is_active_output), None)
    surface = out.inputs.get('Surface') if out else None
    todo = deque(link.from_node for link in surface.links) if surface else deque()
    seen = set()
    while todo:
        node = todo.popleft()
        key = node.as_pointer() if hasattr(node, 'as_pointer') else id(node)
        if key in seen:
            continue
        seen.add(key)
        if node.type == 'GROUP' or ('BSDF' in node.type and node.type != 'BSDF_TRANSPARENT'):
            for socket in node.inputs:
                if socket.type == 'RGBA' and not socket.is_linked and color_name(socket.name):
                    return socket
        todo.extend(link.from_node for socket in node.inputs for link in socket.links)
    return None


def _names(value):
    return isinstance(value, list) and all(isinstance(n, str) and n for n in value)


def template_valid(ob):
    if not (ob and ob.get('hairmesh_type') == 'live_shader' and ob.get(TOKEN) and ob.type == 'MESH' and ob.data
            and ob.data.get(TOKEN) == ob[TOKEN] and ob.data.materials and ob.data.materials[0]
            and ob.data.materials[0].get(MAT_KEY) == ob[TOKEN] and ob.data.materials[0].node_tree
            and all(m.node_group for m in ob.modifiers if m.type == 'NODES')):
        return False
    try:
        return _names(json.loads(ob.get(COLORS, '')))
    except (TypeError, ValueError, RecursionError):
        return False


def shared_template(h):
    return any(scene != h.id_data and scene.hairmesh.live_shader_template == h.live_shader_template
               for scene in bpy.data.scenes)


def color_socket(h):
    t = h.live_shader_template
    if h.live_shader and template_valid(t) and not shared_template(h):
        return color_input(t.data.materials[0].node_tree)


def update_color(self, context):
    socket = color_socket(self)                                     # (None while off: the next ON from the same source uses the value)
    if socket is not None and tuple(socket.default_value[:3]) != tuple(self.live_shader_color):
        socket.default_value = (*self.live_shader_color, socket.default_value[3])


def writable(ob):
    me = ob.data
    return (ob.type == 'MESH' and ob.get('hairmesh_type') == 'live' and ob.is_editable and not ob.library
            and not ob.override_library and me is not None and me.is_editable and not me.library
            and not me.override_library and me.users - me.use_fake_user == 1 and not me.is_editmode)


def _lives(scene):
    return [ob for ob in scene.objects if ob.get('hairmesh_type') == 'live' and ob.type == 'MESH'
            and ob.is_editable and not ob.library and not ob.override_library]


def _wire_allowed(ob):
    # fork.38: False while the overlay's Wireframe keeps this project's previews without wire (wire_sync.py). Imported
    # here: tests/test_live_shader.py loads this module alone
    try:
        from . import wire_sync
        return wire_sync.wire_allowed_for(ob)
    except Exception:
        return True


def update_wire(self, context):
    if self.live_shader:
        for ob in _lives(self.id_data):
            want = bool(self.live_shader_wire) and _wire_allowed(ob)    # fork.38:
            if writable(ob) and ob.show_wire != want:
                ob.show_wire = want


def _remove_modifier(ob, mod):
    # In 5.3 removing just the modifier leaves the ID inputs' user counts behind (deleting the object does not).
    # Release the links on our modifier first. Never clear a user count on the material itself.
    if mod.node_group:
        for item in mod.node_group.interface.items_tree:
            if item.item_type == 'SOCKET' and item.in_out in ('INPUT', 'BOTH'):
                try:
                    socket = getattr(mod.properties.inputs, item.identifier)
                    if isinstance(getattr(socket, 'value', None), bpy.types.ID):
                        socket.value = None
                except Exception:
                    errorlog.record(f'Live Shader: releasing {mod.name} / {item.name}')
    ob.modifiers.remove(mod)


def _modifier(ob, source, material, skipped):
    """5.3 stores input modes and values in RNA, indexed by interface identifier, including sockets inside panels."""
    mod = ob.modifiers.new(source.name, 'NODES')
    try:
        mod.node_group = source.node_group
        mod.show_viewport = source.show_viewport
        mod.show_render = source.show_render
        for item in mod.node_group.interface.items_tree:
            if item.item_type != 'SOCKET' or item.in_out not in ('INPUT', 'BOTH'):
                continue
            try:
                src = getattr(source.properties.inputs, item.identifier)
                dst = getattr(mod.properties.inputs, item.identifier)
                mode = getattr(src, 'type', 'VALUE')
                if mode == 'ATTRIBUTE':
                    dst.type = mode
                    dst.attribute_name = src.attribute_name
                    continue
                if mode == 'LAYER':
                    dst.type = mode
                    dst.layer_name = src.layer_name
                    continue
                if not hasattr(src, 'value'):
                    continue                                        # Geometry
                if mode != 'VALUE':
                    raise ValueError(f'Unsupported input mode {mode}')
                if hasattr(dst, 'type'):
                    dst.type = mode
                value = src.value
            except Exception:
                skipped.add(item.name)
                errorlog.record(f'Live Shader: reading {source.name} / {item.name}')
                continue
            if isinstance(value, bpy.types.Material):
                value = material(value)                             # a failed material copy cancels the whole operation
            try:
                dst.value = value
            except Exception:
                skipped.add(item.name)
                errorlog.record(f'Live Shader: setting {source.name} / {item.name}')
        return mod
    except Exception:
        _remove_modifier(ob, mod)
        raise


def _nodes(ob):
    return [m for m in ob.modifiers if m.type == 'NODES' and m.node_group] if ob else []


def _record(ob):
    try:
        state = json.loads(ob.get(KEY, '{}'))
        if (isinstance(state, dict) and isinstance(state.get('token'), str) and state['token']
                and isinstance(state.get('wire'), bool) and _names(state.get('colors'))
                and isinstance(state.get('mods'), list)
                and all(isinstance(r, list) and len(r) == 2 and type(r[0]) is int and isinstance(r[1], str)
                        for r in state['mods'])
                and len({r[0] for r in state['mods']}) == len(state['mods'])):
            return state
    except (TypeError, ValueError, RecursionError):
        pass
    return {}


def matches(mod, record, expected=None, by_name=None):
    """Only a missing or foreign template permits an Append-renamed group to match by name."""
    if mod is None or mod.type != 'NODES' or mod.persistent_uid != record[0]:
        return False
    group = mod.node_group
    if group is None or group == expected:
        return True
    if by_name is None:
        by_name = expected is None
    return by_name and re.sub(r'\.\d{3}$', '', group.name) == re.sub(r'\.\d{3}$', '', record[1])


def _owned(ob, state, template):
    valid = template_valid(template)
    recipe = _nodes(template) if valid else []
    by_name = not valid or state.get('token') != template[TOKEN]
    stack = {m.persistent_uid: m for m in ob.modifiers}
    for i, record in enumerate(state.get('mods', [])):
        mod = stack.get(record[0])
        expected = recipe[i].node_group if i < len(recipe) else None
        yield mod if matches(mod, record, expected, by_name) else None


def _valid_colors(attrs):
    if len(attrs):
        if attrs.get(attrs.active_color_name) is None:
            attrs.active_color_name = attrs[0].name
        if attrs.render_color_index < 0 or attrs.render_color_index >= len(attrs):
            attrs.render_color_index = 0
    else:
        attrs.active_color_name = attrs.default_color_name = ''


def _remove_colors(me, names):
    attrs = me.color_attributes
    for name in names:
        a = attrs.get(name)
        if a and a.data_type == 'FLOAT_COLOR' and a.domain == 'POINT':
            attrs.remove(a)
    _valid_colors(attrs)


def _white(me, name):
    attrs = me.color_attributes
    active, render = attrs.active_color_name, attrs.default_color_name
    a = attrs.new(name, 'FLOAT_COLOR', 'POINT')
    try:
        if a.name != name:
            raise ValueError(f'Another attribute already uses "{name}"')
        a.data.foreach_set('color', np.ones(len(a.data) * 4, dtype=np.float32))
        if active != attrs.active_color_name and attrs.get(active):
            attrs.active_color_name = active                        # in particular, the weight brush
        if render != attrs.default_color_name and attrs.get(render):
            attrs.default_color_name = render
        _valid_colors(attrs)
    except Exception:
        attrs.remove(a)
        attrs.active_color_name, attrs.default_color_name = active, render
        raise


def _remember(data, key, value, undo):
    if key in data:
        if data[key] == value:
            return
        undo.callback(data.__setitem__, key, data[key])
    else:
        undo.callback(data.__delitem__, key)
    data[key] = value


def _prepare(ob, template, previous, wire, undo, skipped):
    """Stage additions before retiring anything, including on Update. A missing modifier alone keeps the others' UIDs."""
    if not writable(ob):
        raise ValueError(f'The preview mesh "{ob.name}" is shared or not editable')
    me = ob.data
    old = _record(ob)
    recipe = _nodes(template)
    same = old.get('token') == template[TOKEN]
    owned = list(_owned(ob, old, previous))
    mods = []
    added = []
    for i, src in enumerate(recipe):
        mod = owned[i] if same and i < len(owned) else None
        if mod is None or mod.node_group != src.node_group:
            mod = _modifier(ob, src, lambda mat: mat, skipped)       # template inputs already point to the copies
            undo.callback(_remove_modifier, ob, mod)
            added.append((mod, src.name, i))
        mods.append(mod)
    names = json.loads(template[COLORS])
    colors = list(old.get('colors', [])) if me.get(TOKEN) == old.get('token') else []
    for name in names:
        if ob.data.color_attributes.get(name) is None:
            _white(ob.data, name)
            undo.callback(_remove_colors, ob.data, [name])
            if name not in colors:
                colors.append(name)
    state = dict(token=template[TOKEN], mods=[[m.persistent_uid, m.node_group.name] for m in mods],
                 colors=[n for n in colors if n in names], wire=old.get('wire', ob.show_wire or not _wire_allowed(ob)))   # fork.38: a wire hidden by the overlay counts as on
    mats = me.materials
    base = template.data.materials[0]
    # ID properties follow remapping on Append and Full Copy, even without the original scene.
    if HAD_SLOT not in me:
        _remember(me, HAD_SLOT, bool(mats), undo)
        if mats and mats[0]:
            _remember(me, FORMER, mats[0], undo)
    _remember(me, TOKEN, template[TOKEN], undo)
    old_base = me.get(APPLIED)
    _remember(me, APPLIED, base, undo)
    if old_base and old_base != base:
        for i in range(1, len(mats)):
            if mats[i] == old_base:
                undo.callback(mats.__setitem__, i, old_base)
                mats[i] = base
    if not mats:
        mats.append(base)
        undo.callback(mats.pop, index=0)
    elif mats[0] != base:
        undo.callback(mats.__setitem__, 0, mats[0])
        mats[0] = base
    wire = bool(wire) and _wire_allowed(ob)                         # fork.38: (state['wire'] keeps the value before)
    if ob.show_wire != wire:
        undo.callback(setattr, ob, 'show_wire', ob.show_wire)
        ob.show_wire = wire
    if old != state:
        _remember(ob, KEY, json.dumps(state), undo)
    gone = set(colors) - set(state['colors'])
    return ob, [m for m in owned if m and m not in mods], added, mods, gone


def _retire(ob, remove, added, mods, gone):
    for mod in remove:
        _remove_modifier(ob, mod)
    for mod, name, i in reversed(added):
        if mod.name != name:
            mod.name = name
        # A repaired modifier goes before the next surviving one, not after the whole stack.
        if i + 1 < len(mods):
            a, b = ob.modifiers.find(mod.name), ob.modifiers.find(mods[i + 1].name)
            if a > b:
                ob.modifiers.move(a, b)
    if gone:
        _remove_colors(ob.data, gone)


def sync_live_shader(ob, h):
    if not writable(ob):
        return
    with ExitStack() as undo:
        plan = _prepare(ob, h.live_shader_template, h.live_shader_template, h.live_shader_wire, undo, set())
        undo.pop_all()
    _retire(*plan)


def release_live_shader(ob, template):
    """Return whether the caller may tint this mesh. The stack belongs to the object even after a data swap."""
    if KEY not in ob:
        return writable(ob)
    if ob.get('hairmesh_type') != 'live' or ob.library or ob.override_library or not ob.is_editable:
        return False
    state = _record(ob)
    for mod in list(_owned(ob, state, template)):
        if mod:
            _remove_modifier(ob, mod)
    if state:
        wire = bool(state['wire']) and _wire_allowed(ob)            # fork.38:
        if ob.show_wire != wire:
            ob.show_wire = wire
    me = ob.data
    if not state or not writable(ob) or me.get(TOKEN) != state['token']:
        return False
    mats = me.materials
    base = me.get(APPLIED)
    for i in reversed(range(len(mats))):
        if base and mats[i] == base:
            if not me.get(HAD_SLOT) and i == len(mats) - 1:
                mats.pop(index=i)
            else:
                mats[i] = me.get(FORMER)
    for key in (FORMER, HAD_SLOT, APPLIED, TOKEN):
        if key in me:
            del me[key]
    _remove_colors(me, state['colors'])
    del ob[KEY]
    return True


def _discard(template, copies):
    """Only our unlinked, unreferenced data. A copy a user kept on another mesh stays there."""
    candidates = {mat for mat in copies if mat and mat.get(MAT_KEY) and not mat.library and not mat.override_library
                  and not mat.use_fake_user and not mat.asset_data}
    if template and not template.library and template.users == 0 and template.get('hairmesh_type') == 'live_shader' and template.get(TOKEN):
        me, token = template.data, template[TOKEN]
        bpy.data.objects.remove(template, do_unlink=False)
        if me and not me.library and me.users == 0 and me.get(TOKEN) == token:
            bpy.data.meshes.remove(me, do_unlink=False)
    # A deleted node group hides the input sockets. Removing its modifier can leave phantom users in 5.3.
    if candidates:
        users = bpy.data.user_map(subset=candidates)
        unused = [mat for mat in candidates if mat in users and not users[mat]]
        for mat in unused:
            bpy.data.materials.remove(mat, do_unlink=True)


def _build(source, copies, skipped):
    from . import live
    token = uuid.uuid4().hex

    def material(src):
        if src not in copies:
            mat = copies[src] = src.copy()
            mat[MAT_KEY] = token
            if mat.asset_data:
                mat.asset_clear()
            mat.use_fake_user = False
            mat.name = f'{src.name} (HairMesh Live)'
            if live.WALL_MAT_KEY in mat:
                del mat[live.WALL_MAT_KEY]
        return copies[src]

    me = bpy.data.meshes.new('HairMesh Live Shader')
    try:
        t = bpy.data.objects.new(me.name, me)
    except Exception:
        bpy.data.meshes.remove(me)
        raise
    t['hairmesh_type'] = 'live_shader'
    t[TOKEN] = me[TOKEN] = token
    try:
        me.materials.append(material(base_material(source)))
        t[COLORS] = json.dumps([a.name for a in source.data.color_attributes if a.name != live.PAINT_ATTR])
        for mod in _nodes(source):
            _modifier(t, mod, material, skipped)
        return t
    except Exception:
        _discard(t, [])
        raise


def _store(h, template, pairs):
    h.live_shader_template = template
    h.live_shader_mats.clear()
    for source, copy in pairs:
        entry = h.live_shader_mats.add()
        entry.source, entry.copy = source, copy


def _view(context):
    if bpy.app.background:
        return None
    sp = context.space_data
    if sp and sp.type == 'VIEW_3D':
        return sp
    if context.window:
        area = max((a for a in context.window.screen.areas if a.type == 'VIEW_3D'), key=lambda a: a.width * a.height, default=None)
        return area.spaces.active if area else None


def _preview(context):
    from . import brush
    sp = _view(context)
    if sp:
        former = brush.owner_shading(sp)
        uid = context.scene.session_uid
        if former == 'MATERIAL':
            _views.get(uid, {}).pop(sp.as_pointer(), None)
        else:
            _views.setdefault(uid, {})[sp.as_pointer()] = former
            brush.set_owner_shading(sp, 'MATERIAL')


def _restore_views(scene):
    from . import brush
    views = _views.pop(scene.session_uid, {})
    if views:
        for screen in bpy.data.screens:
            for area in screen.areas:
                for sp in area.spaces:
                    former = views.get(sp.as_pointer())
                    if former and sp.type == 'VIEW_3D' and brush.owner_shading(sp) == 'MATERIAL':
                        brush.set_owner_shading(sp, former)


def _replace(op, context):
    h = context.scene.hairmesh
    previous = h.live_shader_template
    pairs = [(p.source, p.copy) for p in h.live_shader_mats]
    copies = {}
    skipped = set()
    template = None
    try:
        with ExitStack() as undo:
            template = _build(h.live_shader_source, copies, skipped)
            plans = [_prepare(ob, template, previous, h.live_shader_wire, undo, skipped) for ob in _lives(context.scene)]
            socket = color_input(template.data.materials[0].node_tree)
            undo.callback(_store, h, previous, pairs)
            _store(h, template, copies.items())
            undo.callback(setattr, h, 'live_shader_color_source', h.live_shader_color_source)
            if not h.live_shader and h.live_shader_color_source != h.live_shader_source and socket is not None:
                undo.callback(setattr, h, 'live_shader_color', tuple(h.live_shader_color))
                h.live_shader_color = socket.default_value[:3]
            h.live_shader_color_source = h.live_shader_source if socket is not None else None
            undo.callback(setattr, h, 'live_shader', h.live_shader)
            h.live_shader = True
            update_color(h, context)
            undo.pop_all()
    except Exception as e:
        errorlog.record('Live Shader: copying the source')
        _discard(template, copies.values())
        op.report({'ERROR'}, f'Could not copy the shader. {e}')
        return {'CANCELLED'}
    for plan in plans:
        _retire(*plan)
    _discard(previous, [copy for _, copy in pairs])
    from . import live
    live.purge_wall_materials()
    if skipped:
        op.report({'WARNING'}, 'Could not copy shader inputs: ' + ', '.join(sorted(skipped)))
    return {'FINISHED'}


def _off(op, context):
    from . import live, session
    scene = context.scene
    h = scene.hairmesh
    h.live_shader = False
    t = h.live_shader_template
    copies = [p.copy for p in h.live_shader_mats]
    failed = []
    for ob in _lives(scene):
        try:
            # Linked scene copies can even share the object. Leave it showing the remaining scene's shader.
            other = next((s.hairmesh for s in ob.users_scene if s != scene and s.hairmesh.live_shader), None)
            if other is not None:
                if template_valid(other.live_shader_template):
                    sync_live_shader(ob, other)
                continue
            if not release_live_shader(ob, t):
                failed.append(ob.name)
                continue
            root = ob.parent if session.is_root(ob.parent) else scene.objects.get(ob.get('hairmesh_root', ''))
            tint = live.group_tint(session.get_project(root), ob.get('hairmesh_group_id')) if session.is_root(root) else None
            live.tint_live(ob, tint)
        except Exception as e:
            failed.append(ob.name)
            errorlog.record('Live Shader: restoring group colors')
            print(f'HairMesh Live Shader: could not restore {ob.name!r}: {e!r}')
    live.purge_wall_materials()
    _store(h, None, [])
    _discard(t, copies)
    _restore_views(scene)
    if failed:
        op.report({'WARNING'}, 'Could not restore Live meshes: ' + ', '.join(failed))


class _Shader(bpy.types.Operator):
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        if not owner.visible(context) or not context.scene:
            return False
        why = cls.reason(context.scene.hairmesh)
        if why:
            cls.poll_message_set(why)
        return not why

    @classmethod
    def description(cls, context, properties):
        return cls.reason(context.scene.hairmesh) or cls.__doc__


class HAIRMESH_OT_live_shader_on(_Shader):
    """Preview all live groups with copies of the mesh's node materials and Geometry Nodes modifiers"""
    bl_idname = 'hairmesh.live_shader_on'
    bl_label = 'Live Shader'

    @staticmethod
    def reason(h):
        return '' if h.live_shader else source_reason(h)

    def execute(self, context):
        if context.scene.hairmesh.live_shader:
            self.report({'INFO'}, 'Live Shader is already on')
            return {'CANCELLED'}
        result = _replace(self, context)
        if 'FINISHED' in result:
            _preview(context)
        return result


class HAIRMESH_OT_live_shader_update(_Shader):
    """Copy the materials and Geometry Nodes modifiers again and keep the hair color"""
    bl_idname = 'hairmesh.live_shader_update'
    bl_label = 'Update From Source'

    @staticmethod
    def reason(h):
        return source_reason(h) if h.live_shader else OFF_REASON

    def execute(self, context):
        return _replace(self, context)


class HAIRMESH_OT_live_shader_off(_Shader):
    """Remove the preview shader and show group colors again"""
    bl_idname = 'hairmesh.live_shader_off'
    bl_label = 'Turn Off Live Shader'

    @staticmethod
    def reason(h):
        return '' if h.live_shader else OFF_REASON

    def execute(self, context):
        _off(self, context)
        return {'FINISHED'}


@bpy.app.handlers.persistent
def _on_load(_):
    _views.clear()


CLASSES = (HAIRMESH_OT_live_shader_on, HAIRMESH_OT_live_shader_off, HAIRMESH_OT_live_shader_update)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.app.handlers.load_post.append(_on_load)


def unregister():
    _views.clear()
    bpy.app.handlers.load_post.remove(_on_load)
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
