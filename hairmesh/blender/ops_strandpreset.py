# SPDX-License-Identifier: GPL-3.0-or-later
"""fork.45: strand presets in Blender — the preset picked in Draw > Strand, Save / Delete / Apply and their menu.

A preset is a whole Profile modifier (sections, sizes as shares of its width, rotation, tip, Extras): core/strand_presets.py.
The user's own are kept in the add-on preferences (prefs.strand_presets). A preset is named by its key: 'builtin:<name>'
for a built-in one, its plain name for a saved one."""
import bpy
from bpy.props import BoolProperty, StringProperty

from ..core import curves as CM, strand_presets as SP, tube as TB
from . import owner, pick, prefs, select, session

KEY = 'strand_preset_key'                                           # (in Scene.hairmesh_profile, as preset_name)
MENU_ICON = 'PRESET'
NEED_STRAND = 'Select a Profile modifier or its curve first'
NEED_CURVE = 'Select a curve or a Profile modifier first'

_BUILTIN_KEYS = [SP.PREFIX + p['name'] for p in SP.BUILTINS]
_ITEMS = []                                                         # (kept alive: Blender reads the strings of a dynamic enum later)
_shown = [None]                                                     # the user names _ITEMS was made of


def _user_label(name):
    return f'{name} (User)' if SP.PREFIX + name in _BUILTIN_KEYS else name


def _keys(context):
    return _BUILTIN_KEYS + prefs.strand_preset_names(context)


def preset_items(_self, context):
    users = prefs.strand_preset_names(context)
    if _shown[0] != users:
        _ITEMS[:] = [(key, key[len(SP.PREFIX):], 'A built-in strand preset', 'MESH_DATA', i) for i, key in enumerate(_BUILTIN_KEYS)]
        _ITEMS.extend((name, _user_label(name), 'A saved strand preset (the add-on preferences)', 'USER', len(_BUILTIN_KEYS) + i)
                      for i, name in enumerate(users))
        _shown[0] = users
    return _ITEMS


def get_preset(_self):
    return _keys(bpy.context).index(current_key(bpy.context))


def set_preset(self, v):
    keys = _keys(bpy.context)
    if 0 <= v < len(keys):
        self[KEY] = keys[v]


def current_key(context):
    """the key of the preset picked in the Draw page; the default when it is gone (deleted, or saved on another PC)"""
    key = context.scene.hairmesh_profile.get(KEY, SP.DEFAULT)
    return key if key in _keys(context) else SP.DEFAULT


def known(context, key):
    return key in _keys(context)


def current_preset(context):
    return SP.find(current_key(context), prefs.strand_presets(context))


def _strand(context):
    """(root, project, the last selected Profile modifier or the one of the last selected curve)"""
    root, P, sel = select.current(context)
    for iid in reversed(sel.items) if P is not None else ():
        it = P.items[iid]
        t = it if it.type == 'tube' else next((x for x in P.tubes() if x.src == iid), None)
        if t is not None:
            return root, P, t
    return root, P, None


def _poll(context):
    return owner.visible(context) and session.find_root(context) is not None


# ---------------- operators ----------------

class HAIRMESH_OT_save_strand_preset(bpy.types.Operator):
    """Save the selected strand as a preset in the add-on preferences: its sections, thickness, rotation, tip and Extras, sized by its width"""
    bl_idname = 'hairmesh.save_strand_preset'
    bl_label = 'Save Strand Preset'
    bl_options = {'UNDO', 'INTERNAL'}                               # (the pick is on the Scene: without its step a Ctrl+Z of the next stroke would take it back)

    name: StringProperty(name='Name', description='The name the preset is listed under', default='My Strand', options={'SKIP_SAVE'})
    overwrite: BoolProperty(name='Overwrite Existing', description='Replace the saved preset with this exact name',
                            default=False, options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        if not _poll(context):
            return False
        if _strand(context)[2] is None:
            cls.poll_message_set(NEED_STRAND)
            return False
        return True

    def invoke(self, context, event):
        key = current_key(context)
        self.name = 'My Strand' if key.startswith(SP.PREFIX) else key
        self.overwrite = False
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        _root, P, t = _strand(context)
        if t is None:
            self.report({'INFO'}, NEED_STRAND)
            return {'CANCELLED'}
        try:
            name = prefs.strand_preset_name(self.name)
            if name in prefs.strand_preset_names(context) and not self.overwrite:
                self.report({'WARNING'}, 'Name already in use. Choose another name or enable Overwrite Existing')
                return {'CANCELLED'}
            CM.rebuild_dirty(P)
            aside = prefs.save_strand_preset(SP.capture(P, t, name, pick.head_outward(P)), context)
        except ValueError as exc:
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}
        context.scene.hairmesh_profile[KEY] = name
        select.redraw(context)
        if aside:
            self.report({'WARNING'}, f'Saved strand preset "{name}" in a new list: the old one could not be read and is kept in the preferences')
        else:
            self.report({'INFO'}, f'Saved strand preset "{name}"')
        return {'FINISHED'}


class HAIRMESH_OT_delete_strand_preset(bpy.types.Operator):
    """Delete the picked saved strand preset (the built-in presets and the strands made with it stay)"""
    bl_idname = 'hairmesh.delete_strand_preset'
    bl_label = 'Delete Strand Preset'
    bl_options = {'REGISTER', 'INTERNAL'}

    @classmethod
    def poll(cls, context):
        if not owner.visible(context):
            return False
        if current_key(context).startswith(SP.PREFIX):
            cls.poll_message_set('Pick a saved strand preset to delete (the built-in presets stay)')
            return False
        return True

    def execute(self, context):
        name = current_key(context)
        try:
            prefs.delete_strand_preset(name, context)
        except ValueError as exc:
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}
        context.scene.hairmesh_profile[KEY] = SP.DEFAULT
        select.redraw(context)
        self.report({'INFO'}, f'Strand preset "{name}" deleted')
        return {'FINISHED'}


class HAIRMESH_OT_apply_strand_preset(bpy.types.Operator):
    """Give the selected curves this whole strand: sections, thickness, rotation, tip and its Extras. A curve that has a Profile modifier keeps its width"""
    bl_idname = 'hairmesh.apply_strand_preset'
    bl_label = 'Apply Strand Preset'
    bl_options = {'REGISTER', 'UNDO'}

    name: StringProperty(name='Name', description="'builtin:<name>' for a built-in preset, else the name of a saved one; empty: the preset picked in Draw > Strand",
                         options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        from .ops_profile import _targets
        if not _poll(context):
            return False
        if not _targets(context):
            cls.poll_message_set(NEED_CURVE)
            return False
        return True

    def execute(self, context):
        key = self.name or current_key(context)
        if not known(context, key):                                 # (SP.find would fall back to the default)
            self.report({'WARNING'}, f'No strand preset named "{key}"')
            return {'CANCELLED'}
        root, P, sel = select.current(context)
        try:
            CM.rebuild_dirty(P)
            made, msg = SP.applyPreset(P, sel.items, SP.find(key, prefs.strand_presets(context)), pick.head_outward(P))
        except Exception as exc:
            session.forget_model(root.name)                         # (the model as its text holds it: no strand half changed)
            if not isinstance(exc, ValueError):
                raise
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}
        if not made:
            self.report({'INFO'}, msg)
            return {'CANCELLED'}
        sel.items = [t.id for t in made]; sel.anchors = []
        return select.finish(context, root, P, sel, self.report, msg)


class HAIRMESH_MT_strand_presets(bpy.types.Menu):
    bl_idname = 'HAIRMESH_MT_strand_presets'
    bl_label = 'Apply Strand Preset'

    def draw(self, context):
        for i, (key, label, _desc, icon, _n) in enumerate(preset_items(None, context)):
            if i == len(_BUILTIN_KEYS):
                self.layout.separator()
            self.layout.operator(HAIRMESH_OT_apply_strand_preset.bl_idname, text=label, icon=icon).name = key


# ---------------- the D and the N: rows ----------------

SAVE = ('op', 'hairmesh.save_strand_preset', 'Save Strand Preset', 'PRESET_NEW', {})
APPLY_MENU = ('menu', 'HAIRMESH_MT_strand_presets', 'Apply Strand Preset', MENU_ICON)


def preset_menu_field(context):
    """Draw > Strand: the preset the next stroke gets, Save and Delete joined to it as on the Profile page"""
    from .tool import ICON_BTN, field
    return field('Strand Preset', ('prop', 'strand_preset', ''),
                 (ICON_BTN, [(*SAVE[:2], '', *SAVE[3:], {'list_text': 'Save Strand Preset...'})]),
                 (ICON_BTN, [('op', 'hairmesh.delete_strand_preset', '', 'REMOVE', {}, {'list_text': 'Delete Strand Preset'})]))


def sheet_rows(context, _P, _t, room):
    """the sheet of a Profile modifier: save it, or give it a preset"""
    from .tool import button_rows
    return button_rows(context, [SAVE, APPLY_MENU], room)


def profile_page_item(context):
    """the Profile page: the menu, dimmed with no curve to apply to"""
    from .ops_profile import _targets
    from .tool import dim
    return (*APPLY_MENU, *dim(bool(_targets(context))))


CLASSES = (HAIRMESH_OT_save_strand_preset, HAIRMESH_OT_delete_strand_preset, HAIRMESH_OT_apply_strand_preset, HAIRMESH_MT_strand_presets)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
