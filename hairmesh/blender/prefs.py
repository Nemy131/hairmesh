# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Riel
"""Add-on preferences: the credit to the original's author, the shortcuts, editable in place (the user's copies in
wm.keyconfigs.user, drawn with rna_keymap_ui like HardOps does), two switches to turn them off, and a button back to
the defaults, and the Updates notice (blender/updates.py). Fork (Nemy131/hairmesh): that box has no Enable Updates button
(the original's one registered the original repository and could overwrite this fork); it says where new builds are."""
import copy
import json

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty, StringProperty
from bpy.types import AddonPreferences

from ..core import profedit as PE, strand_presets as SP
from . import icons, keymaps, updates

PACKAGE = __package__.rsplit('.', 1)[0]                             # 'hairmesh' in the repo, 'bl_ext.<repo>.hairmesh' installed
_syncing = False
# the original this add-on ports (also the tagline of blender_manifest.toml)
CREDIT = 'Port of Stylized HairMesh Creator by catarackta'
CREDIT_URL = 'https://catarackta.netlify.app/'


def get(context=None):
    """The preferences, or None when the add-on is not enabled as an add-on (tests)."""
    a = (context or bpy.context).preferences.addons.get(PACKAGE)
    return a.preferences if a is not None else None


def _on_global(self, context):
    if not _syncing:
        keymaps.set_active('global', self.global_shortcut)


def _on_tool(self, context):
    if not _syncing:
        keymaps.set_active('tool', self.tool_shortcuts)


class HAIRMESH_OT_keymap_restore(bpy.types.Operator):
    """Restore every HairMesh shortcut to its default key and turn it back on"""
    bl_idname = 'hairmesh.keymap_restore'
    bl_label = 'Restore Default Shortcuts'
    bl_options = {'REGISTER', 'INTERNAL'}

    def execute(self, context):
        global _syncing
        missing = keymaps.restore_defaults()
        prefs = get(context)
        if prefs is not None:
            _syncing = True
            try:
                prefs.global_shortcut = True
                prefs.tool_shortcuts = True
            finally:
                _syncing = False
        if missing:
            self.report({'WARNING'}, 'Could not bring back: ' + ', '.join(f'{idname} ({keymaps.event_label(ev)})' for idname, ev, _p in missing)
                        + '. Preferences > Keymap > 3D View > Restore puts the whole keymap back')
        else:
            self.report({'INFO'}, 'HairMesh shortcuts restored')
        return {'FINISHED'}


def _redraw_colors(self, context):
    from . import draw
    draw.invalidate()
    for w in context.window_manager.windows:
        for a in w.screen.areas:
            if a.type == 'VIEW_3D':
                a.tag_redraw()


class HAIRMESH_OT_selection_colors_reset(bpy.types.Operator):
    """Restore the selection colors to their defaults (a lime green curve, red anchors, a white ring on the last anchor)"""
    bl_idname = 'hairmesh.selection_colors_reset'
    bl_label = 'Reset Selection Colors'
    bl_options = {'REGISTER', 'INTERNAL'}

    def execute(self, context):
        p = get(context)
        if p is not None:
            for k in SEL_COLOR_PROPS:
                p.property_unset(k)
        _redraw_colors(None, context)
        return {'FINISHED'}


TABS = (('SELECTION', 'Selection', 'Show the properties and actions of the selection, and the settings of the sub-tool', 'PROPERTIES', 0),
        ('MODIFIERS', 'Modifiers', 'Show the modifiers: Profile, Extra and Topology, with their brushes', 'MODIFIER', 4),
        ('CONVERSION', 'Conversion', 'Show the ticked groups, the loop step, the sliders and Convert', 'MOD_REMESH', 1),
        ('OPTIONS', 'Viewport', 'Show what the viewport shows and how it reacts: the live preview, Drag on Head, the X-Ray, the guides', 'VIEW3D', 3),
        ('PROJECT', 'Project', 'Show the head and the save, import and new actions', 'FILE', 2))   # Project last (1a of the manual test of the lot ux5; the numbers kept: saved preferences stay valid)
_tabs = {}


def tab_items(_self=None, _context=None):
    """the items of menu_tab: a function, because an image has its icon number only after icons.register. They stay
    in _tabs (Blender keeps the strings of a dynamic enum by pointer)"""
    v = icons.get('selection')
    if v not in _tabs:
        _tabs[v] = [(k, n, d, v if k == 'SELECTION' and v else i, nr) for k, n, d, i, nr in TABS]
    return _tabs[v]


class HairMeshPreferences(AddonPreferences):
    bl_idname = PACKAGE

    global_shortcut: BoolProperty(name='Global Shortcut (Shift+Alt+H)', description='Toggle the HairMesh tool from anywhere in the 3D View', default=True, update=_on_global)
    tool_shortcuts: BoolProperty(name='Tool Shortcuts', description='Turn on the keys that work only while the HairMesh tool is active (D, O, 1 / 2 / 3, K, C, Q, Shift+RMB...)', default=True, update=_on_tool)
    # the tab the HairMesh Menu (D) shows, remembered between openings and sessions (U5, 15/10/2026: as BoxCutter's
    # Box Helper keeps its shape type in its preferences); the items are tool.TABS
    menu_tab: EnumProperty(name='HairMesh Menu Tab', description='Set the tab the HairMesh Menu opens on (the last one used)', items=tab_items, default=0)
    # U2 (15/10/2026): the Curves & anchors mode of the groups the add-on creates (the original: Auto, the curves of a
    # lock shown only while the group is worked on; Show keeps every curve on screen)
    new_group_guides: EnumProperty(name='Curves of New Groups', description="Set the Curves & Anchors mode a new group starts with: Auto (a lock's curves show only while something inside the group is selected) or Show (always shown)",
                                   items=(('auto', 'Auto', 'Show the curves only while something inside the group is selected'), ('show', 'Show', 'Show the curves all the time')), default='auto')
    # U1 part 2 (16/10/2026): the original opens the groups above the active item on F and on a drop only; this keeps
    # them open while the item is selected (an addition of the port)
    # lot 1.3b (F3): Solo, kept between sessions as the original keeps it (localStorage); ops_isolate
    solo: BoolProperty(name='Solo', description='Show only the working group, switching as the selection moves to another group', default=False)
    # fork.38: the overlay's Wireframe followed by the anchors, the curves and the previews' wire (wire_sync.py)
    sync_viewport_wireframe: BoolProperty(name='Sync with Viewport Wireframe', description="The viewport overlay's Wireframe (also the ` key of Max PolyTools) shows / hides the anchors, the curves and the preview meshes' wire together", default=True)
    outliner_open_on_select: BoolProperty(name='Outliner: Open Groups on Select', description='Keep the groups above the selected item open in the HairMesh Outliner while it is selected (the Reveal button does it once)', default=False)
    # part 2 of the lot of 16/10/2026: the blocks of the sheets (group / curve / wall / anchors) the user opened or
    # closed, remembered between openings of the HairMesh Menu and between sessions (tool.block_open)
    # 3.8c (the owner's request): the selection colors (draw.SEL_DEFAULT; 3.8e: the anchors red)
    sel_curve_color: FloatVectorProperty(name='Selected Curve', description='Set the color of a selected curve (drawn thicker, over the others)', subtype='COLOR_GAMMA', size=3, min=0.0, max=1.0, default=(0xb4 / 255.0, 1.0, 0x1e / 255.0), update=_redraw_colors)
    sel_anchor_color: FloatVectorProperty(name='Selected Anchors', description='Set the color of every selected anchor (the size of the others)', subtype='COLOR_GAMMA', size=3, min=0.0, max=1.0, default=(1.0, 0.0, 0.0), update=_redraw_colors)
    last_anchor_mark: FloatVectorProperty(name='Last Anchor Ring', description='Set the color of the ring around the last selected anchor', subtype='COLOR_GAMMA', size=3, min=0.0, max=1.0, default=(1.0, 1.0, 1.0), update=_redraw_colors)
    sheet_blocks: StringProperty(name='Sheet Blocks', description='Remember the blocks of the Selection sheets the user opened or closed (JSON {block key: open})', default='{}', options={'HIDDEN'})
    # 4.6 (D4.1's table: the user's presets in the preferences, not in localStorage): the Profile tab's own presets
    profile_presets: StringProperty(name='Profile Presets', description="Keep the user's own profile presets, from Save Preset in the Profile tab (JSON [{name, pts}])", default='[]', options={'HIDDEN'})
    strand_presets: StringProperty(name='Strand Presets', description="Keep the user's own strand presets, from Save Strand Preset (JSON list, core/strand_presets.py)", default='[]', options={'HIDDEN'})   # fork.45
    strand_presets_unread: StringProperty(name='Unread Strand Presets', description='Keep a strand_presets text that could not be read, set aside by the next Save Strand Preset (one per line)', default='', options={'HIDDEN'})   # fork.45
    profile_window_size: FloatProperty(default=1.0, options={'HIDDEN'})
    profile_window_u: FloatProperty(default=-1.0, options={'HIDDEN'})
    profile_window_v: FloatProperty(default=-1.0, options={'HIDDEN'})

    def draw(self, context):
        draw_preferences(self, self.layout, context)


_presets_fallback = ['[]']                                         # (the add-on registered by hand, as in the tests: no preferences)
_strands_fallback = ['[]']                                         # fork.45: the same for the strand presets
_strands_read = [None, []]                                          # fork.45: the text read last and its records (the menus ask at every draw)
_window_fallback = PE.AUTO_WINDOW
_window_readonly = False
_WINDOW_PROPS = ('profile_window_size', 'profile_window_u', 'profile_window_v')


def profile_window(context=None):
    if not _window_readonly:
        try:
            p = get(context)
            if p is not None:
                return PE.window_settings(*(getattr(p, k) for k in _WINDOW_PROPS))
        except (AttributeError, ReferenceError, RuntimeError):       # no preferences or an older registration
            pass
    return _window_fallback


def save_profile_window(settings, context=None):
    global _window_fallback, _window_readonly
    settings = PE.window_settings(*settings)
    before = profile_window(context)
    if settings == before:
        return
    _window_fallback = settings
    if _window_readonly:
        return
    try:
        p = get(context)
        if p is None or not all(hasattr(p, k) for k in _WINDOW_PROPS):
            return
        for k, old, new in zip(_WINDOW_PROPS, before, settings):
            if old != new:
                setattr(p, k, new)
        prefs = (context or bpy.context).preferences
        if not prefs.is_dirty:                                      # direct RNA writes may leave it clean
            prefs.is_dirty = True
    except (AttributeError, ReferenceError, RuntimeError, TypeError, ValueError, OverflowError):
        _window_readonly = True                                     # keep the user's last choice for this session


def user_profiles(context=None):
    """port of userProfiles (9587): the user's own profile presets, [{'name', 'pts'}] (only well-formed ones)"""
    p = get(context)
    try:
        lst = json.loads((p.profile_presets if p is not None else _presets_fallback[0]) or '[]')
    except ValueError:
        return []
    return [q for q in lst if isinstance(q, dict) and q.get('name') and isinstance(q.get('pts'), list)] if isinstance(lst, list) else []


def save_user_profiles(lst, context=None):
    """port of saveUserProfiles (9588): into the preferences (saved with them)"""
    s = json.dumps(lst, separators=(',', ':'))
    p = get(context)
    if p is not None:
        p.profile_presets = s
    else:
        _presets_fallback[0] = s


# ---- fork.45: the strand presets ----

def strand_preset_name(value):
    """a name a preset can be saved under, stripped; ValueError with the reason"""
    name = value.strip()
    if not name or not name.isprintable():
        raise ValueError('Enter a strand preset name without control characters')
    if name.startswith(SP.PREFIX):
        raise ValueError(f'A strand preset name cannot start with "{SP.PREFIX}"')
    return name


def _strand_records(context):
    """[(the record as stored, the valid preset or None)]; ValueError when the text is not a list of records at all"""
    p = get(context)
    raw = (p.strand_presets if p is not None else _strands_fallback[0]) or '[]'
    if raw != _strands_read[0]:
        try:
            lst = json.loads(raw)
        except (ValueError, RecursionError):
            lst = None
        _strands_read[:] = raw, [(r, _strand_valid(r)) for r in lst] if isinstance(lst, list) else None
    if _strands_read[1] is None:
        raise ValueError('The saved strand presets in the add-on preferences cannot be read')
    return _strands_read[1]


def _strand_valid(record):
    try:
        q = SP.validate(record)
        return q if strand_preset_name(q['name']) == q['name'] else None
    except Exception:                                               # (whatever a stored record does to the checks: it alone is left out)
        return None


def _strand_named(context):
    try:
        return {q['name']: q for _r, q in _strand_records(context) if q is not None}
    except ValueError:
        return {}


def strand_preset_names(context=None):
    return list(_strand_named(context))


def strand_presets(context=None):
    """the user's own strand presets, copies; a record that cannot be read (a newer version's) is not listed"""
    return copy.deepcopy(list(_strand_named(context).values()))


def _save_strand_records(records, context):
    s = json.dumps(records, separators=(',', ':'))
    p = get(context)
    if p is None:
        _strands_fallback[0] = s
        return
    p.strand_presets = s
    (context or bpy.context).preferences.is_dirty = True            # (direct RNA writes may leave it clean)


def save_strand_preset(preset, context=None):
    """adds a preset; one of the same name goes. The records that cannot be read are written back as they are. A list that
    cannot be read at all goes to strand_presets_unread and a new one starts: then True. ValueError when the preset or
    its name is no good"""
    new = SP.validate(preset)
    if strand_preset_name(new['name']) != new['name']:
        raise ValueError('A strand preset name cannot start or end with a space')
    try:
        records = _strand_records(context); aside = False
    except ValueError:
        records = []; aside = True
        p = get(context)
        if p is not None:
            p.strand_presets_unread = '\n'.join(filter(None, (p.strand_presets_unread, p.strand_presets)))
    _save_strand_records([r for r, q in records if q is None or q['name'] != new['name']] + [new], context)
    return aside


def delete_strand_preset(name, context=None):
    """True when there was a preset of that name"""
    records = _strand_records(context)
    kept = [r for r, q in records if q is None or q['name'] != name]
    if len(kept) == len(records):
        return False
    _save_strand_records(kept, context)
    return True


def open_on_select(context=None):
    """the "open groups on select" preference (off when the add-on is registered by hand, as in the tests)"""
    p = get(context)
    return bool(p.outliner_open_on_select) if p is not None else False


SEL_COLOR_PROPS = ('sel_curve_color', 'sel_anchor_color', 'last_anchor_mark')
MODES_UNITS = 6.0                                                   # Auto / Show of Curves of New Groups, side by side: their texts whole and no more


def title_row(box, title, icon):
    """the first row of a box of the page: its title on the left, and the place of its one action on the right, where a
    button keeps the width of its text (a plain row stretched it over half the page)"""
    row = box.row()
    row.label(text=title, icon=icon)
    right = row.row()
    right.alignment = 'RIGHT'
    return right


def draw_preferences(p, layout, context):
    """the add-on's page: every button at the width of its text, the two modes of Curves of New Groups beside their
    name, the three selection colors on one line, each at its own width"""
    draw_credit(layout)
    updates.draw(layout, context, title_row)
    col = layout.column()
    col.prop(p, 'global_shortcut')
    col.prop(p, 'tool_shortcuts')
    col.prop(p, 'outliner_open_on_select')
    col.prop(p, 'sync_viewport_wireframe')                         # fork.38:
    row = col.row()
    row.alignment = 'LEFT'                                          # (the name, then Auto / Show at the width of their texts: expanded, they took the whole page)
    row.label(text='Curves of New Groups:')
    modes = row.row(align=True)
    modes.ui_units_x = MODES_UNITS                                  # (in a row that sizes by content an expanded enum still takes ten units a button)
    modes.prop(p, 'new_group_guides', expand=True)
    box = layout.box()
    title_row(box, 'Selection Colors', 'RESTRICT_SELECT_OFF').operator(HAIRMESH_OT_selection_colors_reset.bl_idname, text='Reset to Defaults', icon='LOOP_BACK')
    row = box.row()
    row.alignment = 'LEFT'
    for k in SEL_COLOR_PROPS:
        row.prop(p, k)
    draw_shortcuts(layout, context)


def draw_credit(layout):
    title_row(layout.box(), CREDIT, 'INFO').operator('wm.url_open', text='catarackta.netlify.app', icon='URL').url = CREDIT_URL


def draw_shortcuts(layout, context):
    """The editable list of the add-on's shortcuts (the user's copies), as HardOps draws its own: one
    rna_keymap_ui.draw_kmi row per item, plus the Restore Defaults button."""
    import rna_keymap_ui
    box = layout.box()
    title_row(box, 'Shortcuts', 'KEYINGSET').operator(HAIRMESH_OT_keymap_restore.bl_idname, text='Restore Defaults', icon='LOOP_BACK')
    box.label(text='Edit them here or in Preferences > Keymap; changes are saved with the preferences.')
    box.label(text='The tool keys apply only while the HairMesh tool is active.')
    kc = context.window_manager.keyconfigs.user
    last_km = None
    for km, kmi, (km_name, idname, event, props) in keymaps.user_items(kc):
        if km_name != last_km:
            box.separator(factor=0.5)
            heading = {keymaps.GLOBAL_KM: 'Always', keymaps.TOOL_KM: 'While the Tool Is Active', keymaps.GENERIC_KM: 'While the Tool Is Active, Over the Sidebar Too'}.get(km_name, km_name)
            box.label(text=heading, icon='TOOL_SETTINGS')
            last_km = km_name
        if km is None or kmi is None:
            row = box.row()
            row.alert = True
            row.label(text=f'{idname} ({keymaps.event_label(event)}): removed; Restore Defaults brings it back', icon='ERROR')
            continue
        box.context_pointer_set('keymap', km)
        rna_keymap_ui.draw_kmi([], kc, km, kmi, box, 0)


_CLASSES = (HAIRMESH_OT_keymap_restore, HAIRMESH_OT_selection_colors_reset, HairMeshPreferences)


def register():
    for cls in _CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
