# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.45: the strand presets' storage, operators, menu and rows (the presets themselves:
# test_strand_preset.py). Needs bpy, no window. Blender 5.3.0 only, with a temporary BLENDER_USER_RESOURCES:
#   "<Blender 5.3>/blender.exe" -b --factory-startup --python-exit-code 1 --python tests/test_strand_preset_ui.py
import sys
sys.dont_write_bytecode = True
import copy
import importlib
import json
import math
import os
import shutil
import tempfile
import traceback
from types import SimpleNamespace as NS
from unittest.mock import patch

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('HM_SRC') or os.path.join(os.path.dirname(HERE), 'hairmesh')
REPO = 'strand_preset_test'
MODULE = f'bl_ext.{REPO}.hairmesh'
RESULTS = []


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('PASS' if ok else 'FAIL', name, '|', detail, flush=True)


def m(name):
    return importlib.import_module(f'{MODULE}.{name}')


def ui():
    return m('blender.ops_strandpreset')


def prefs():
    return m('blender.prefs')


def raw():
    return bpy.context.preferences.addons[MODULE].preferences.strand_presets


def set_raw(text):
    bpy.context.preferences.addons[MODULE].preferences.strand_presets = text


def state():
    root = m('blender.session').find_root(bpy.context)
    return root, m('blender.session').get_project(root)


def scene(n=3):
    """n curves side by side, in a group; no preset saved, the default one picked"""
    bpy.ops.wm.read_homefile(use_empty=True)
    set_raw('[]')
    edit, V3 = m('core.edit'), m('core.vec3').V3
    P = edit.new_project()
    g = edit.addItem(P, 'group', None)
    for x in range(n):
        c = edit.makeCurve(P, g.id)
        c.anchors = [edit.newAnchor(P, V3(x + 0.15 * (i % 2), 2.0 - 0.6 * i, 0.1 * i)) for i in range(4)]
    root, _stats = m('blender.scene_build').build_project(bpy.context, P, import_head=False, curve_objects=False)
    bpy.context.view_layer.objects.active = root
    m('blender.live').update(bpy.context, root)
    return state()


def pick(*items):
    m('blender.select').store(bpy.context.scene.hairmesh, m('core.selection').Selection([i.id for i in items], []))


def picked():
    return list(m('blender.select').load(bpy.context.scene.hairmesh).items)


def op(name, /, **kw):
    return next(iter(getattr(bpy.ops.hairmesh, name)(**kw)))


def poll(name):
    return getattr(bpy.ops.hairmesh, name).poll()


def tube_of(P, c):
    return next((t for t in P.tubes() if t.src == c.id), None)


def width(P, t):
    return m('core.strand_presets').halfWidth(P, t)


def saved_as(name, **kw):
    r = op('save_strand_preset', name=name, **kw)
    return r == 'FINISHED'


# ---------------- tests ----------------

def test_registered():
    scene()
    SP = m('core.strand_presets')
    ids = [i[0] for i in ui().preset_items(None, bpy.context)]
    check('six built-in presets, by key', ids == [SP.PREFIX + p['name'] for p in SP.BUILTINS] and len(ids) == 6, ids)
    pp = bpy.context.scene.hairmesh_profile
    check('the default is picked, nothing stored', pp.strand_preset == SP.DEFAULT and ui().KEY not in pp.keys())
    pp.strand_preset = 'builtin:Twintail'
    check('a pick is kept by its key', pp[ui().KEY] == 'builtin:Twintail' == ui().current_key(bpy.context)
          and ui().current_preset(bpy.context)['name'] == 'Twintail')
    check('the items are not made again while the names stay', ui().preset_items(None, bpy.context)[0] is ui()._ITEMS[0]
          and ui().preset_items(None, bpy.context) is ui().preset_items(None, bpy.context))


def test_polls():
    _root, P = scene()
    pick()
    check('nothing selected: no Save, no Apply', not poll('save_strand_preset') and not poll('apply_strand_preset'))
    check('a built-in preset is not deleted', not poll('delete_strand_preset'))
    pick(P.curves()[0])
    check('a plain curve: Apply only', not poll('save_strand_preset') and poll('apply_strand_preset'))
    try:
        op('save_strand_preset', name='x'); said = ''
    except RuntimeError as exc:
        said = str(exc)
    check('Save says what it needs', ui().NEED_STRAND in said, said)


def test_save():
    _root, P = scene(); c = P.curves()[0]
    pick(c); op('apply_strand_preset', name='builtin:Side Lock'); _root, P = state(); c = P.curves()[0]; t = tube_of(P, c)
    pr = bpy.context.preferences
    pr.is_dirty = False
    check('saved from the modifier', saved_as('  Side one ') and prefs().strand_preset_names() == ['Side one'], raw()[:80])
    check('the preferences are marked changed', pr.is_dirty)
    check('it is picked', ui().current_key(bpy.context) == 'Side one')
    want = ui().SP.capture(P, t, 'Side one')
    check('the stored record is the capture', json.loads(raw()) == [want] == prefs().strand_presets(), want)
    pick(c)
    check('saved from its curve', saved_as('Side two') and [q['name'] for q in prefs().strand_presets()] == ['Side one', 'Side two'])
    was = raw(); pr.is_dirty = False
    check('the same name is refused', not saved_as('Side one') and raw() == was and not pr.is_dirty)
    t.p['r0'] *= 0.5
    check('Overwrite Existing replaces it', saved_as('Side one', overwrite=True) and len(json.loads(raw())) == 2
          and next(q for q in prefs().strand_presets() if q['name'] == 'Side one')['p']['r0'] < want['p']['r0'])
    was = raw()
    check('bad names are refused', not any(saved_as(n) for n in ('', '   ', 'a\nb', 'builtin:Mine')) and raw() == was)
    check("a built-in's name is the user's too", saved_as('Bangs') and ui().current_key(bpy.context) == 'Bangs')
    items = {i[0]: i[1] for i in ui().preset_items(None, bpy.context)}
    check('... told apart in the menu', items['Bangs'] == 'Bangs (User)' and items['builtin:Bangs'] == 'Bangs' and items['Side two'] == 'Side two', items)
    pp = bpy.context.scene.hairmesh_profile
    pp.strand_preset = 'builtin:Bangs'
    check('... and picked apart', ui().current_preset(bpy.context) == ui().SP.find('builtin:Bangs') and not poll('delete_strand_preset'))
    pp.strand_preset = 'Bangs'
    check('Delete removes the picked one', op('delete_strand_preset') == 'FINISHED' and 'Bangs' not in prefs().strand_preset_names()
          and pp.strand_preset == ui().SP.DEFAULT and len(prefs().strand_presets()) == 2)
    got = prefs().strand_presets()[0]; got['p']['r0'] = 99
    check('a list handed out is a copy', prefs().strand_presets()[0]['p']['r0'] != 99)


def test_unreadable_kept():
    _root, P = scene(); c = P.curves()[0]
    pick(c); op('apply_strand_preset', name='builtin:Wisp'); _root, P = state()
    good = {**copy.deepcopy(ui().SP.find('builtin:Wisp')), 'name': 'Good'}
    odd = [{'v': 99, 'name': 'Newer', 'shape': {'a': [1, 2]}}, None, 7, 'text', [], {}, {**good, 'name': 'builtin:Wisp'}, {**good, 'name': ' Good'},
           {**good, 'name': 5}, {**good, 'profs': [[[0, 0]]]}, {**good, 'p': {**good['p'], 'r1': float('nan')}}, {**good, 'p': None}, {k: v for k, v in good.items() if k != 'name'},
           {**good, 'name': 'Closed', 'k': [True, [[0.0, 1.0], [0.5, 1.4], [1.0, 1.0]], [], []]}]   # (a closed lock's values that meet: nothing between the last and the first)
    stored = json.dumps([*odd[:6], good, *odd[6:]])
    set_raw(stored)
    check('only what can be read is listed', prefs().strand_preset_names() == ['Good'], prefs().strand_preset_names())
    check('reading writes nothing', raw() == stored)
    same = lambda a, b: json.dumps(a) == json.dumps(b)              # (a NaN is not equal to itself)
    pick(P.curves()[0])
    check('Save keeps the others as they were', saved_as('Mine') and same(json.loads(raw())[:-1], json.loads(stored)) and prefs().strand_preset_names() == ['Good', 'Mine'])
    check('Overwrite too', saved_as('Good', overwrite=True) and same(json.loads(raw())[:-2], odd))
    check('Delete too', op('delete_strand_preset') == 'FINISHED' and same(json.loads(raw())[:-1], odd) and prefs().strand_preset_names() == ['Mine'])
    check('Delete of a name not there writes nothing', prefs().delete_strand_preset('Newer') is False and same(json.loads(raw())[:-1], odd))
    validate = ui().SP.validate

    def strict(q):
        if q['name'] == 'Mine':
            raise ZeroDivisionError('test')
        return validate(q)
    set_raw(json.dumps([good, {**good, 'name': 'Mine'}]))
    with patch.object(ui().SP, 'validate', strict):
        check('whatever a record raises, it alone is left out', prefs().strand_preset_names() == ['Good'] and ui().current_key(bpy.context) == ui().SP.DEFAULT
              and len(ui().preset_items(None, bpy.context)) == 7)
    ap = bpy.context.preferences.addons[MODULE].preferences; aside = ''; save = ui().HAIRMESH_OT_save_strand_preset.execute
    for text in ('{broken', '{"a": 1}', 'null', '[' * 100000):
        set_raw(text)
        check(f'a list that cannot be read: nothing listed, nothing written: {text[:10]}', prefs().strand_presets() == [] and raw() == text
              and ui().current_key(bpy.context) == ui().SP.DEFAULT and ap.strand_presets_unread == aside)
        try:
            prefs().save_strand_preset({**good, 'name': 'builtin:Mine'}); refused = False
        except ValueError:
            refused = True
        check('... a refused Save sets nothing aside', refused and raw() == text and ap.strand_presets_unread == aside)
        aside = f'{aside}\n{text}' if aside else text
        bpy.context.preferences.is_dirty = False
        said = []
        done = save(NS(name='Mine', overwrite=False, report=lambda *a: said.append(a)), bpy.context)   # (a stand-in: it hears the report)
        check('... Save starts a new list, sets the old one aside and says so', done == {'FINISHED'} and prefs().strand_preset_names() == ['Mine'] == [q['name'] for q in json.loads(raw())]
              and ap.strand_presets_unread == aside and bpy.context.preferences.is_dirty and said[0][0] == {'WARNING'} and 'could not be read' in said[0][1], said)
    check('the next Save sets nothing aside', saved_as('Next') and prefs().strand_preset_names() == ['Mine', 'Next'] and ap.strand_presets_unread == aside)
    ap.strand_presets_unread = ''
    set_raw('[]')
    try:
        prefs().save_strand_preset({**good, 'name': 'builtin:Mine'}); refused = False
    except ValueError:
        refused = True
    check('prefs refuse a built-in key by themselves', refused and raw() == '[]')


def test_fallback():
    """registered by hand, with no preferences: the list lives for the session"""
    _root, P = scene(); pick(P.curves()[0]); op('apply_strand_preset', name='builtin:Wisp')
    pr = bpy.context.preferences; pr.is_dirty = False
    with patch.object(prefs(), 'get', lambda context=None: None):
        ok = saved_as('Session') and prefs().strand_preset_names() == ['Session']
        check('without preferences: saved for the session', ok and raw() == '[]' and not pr.is_dirty)
        check('... and deleted', op('delete_strand_preset') == 'FINISHED' and prefs().strand_presets() == [])


def test_apply():
    root, P = scene(); a, b, c = P.curves()
    pick(a, b); bpy.ops.ed.undo_push(message='Scene')
    check('Apply to two curves', op('apply_strand_preset', name='builtin:Ridge Lock') == 'FINISHED')
    bpy.ops.ed.undo_push(message='Apply')
    _root, P = state(); ta, tb = (tube_of(P, x) for x in P.curves()[:2])
    check('... a modifier each, selected', ta and tb and tube_of(P, P.curves()[2]) is None and picked() == [ta.id, tb.id], picked())
    check('... and in the saved model', '"tube"' in m('blender.session')._text(root, 'hairmesh_text').as_string())
    bpy.ops.ed.undo(); _root, P = state()
    check('one undo step', not P.tubes() and picked() == [a.id, b.id], picked())
    bpy.ops.ed.redo(); _root, P = state(); a = P.curves()[0]; ta = tube_of(P, a)
    check('redo', len(P.tubes()) == 2)
    for k in ('r0', 'r1', 'r2'):
        ta.p[k] *= 1.7
    w = width(P, ta); tid = ta.id
    pick(ta); op('apply_strand_preset', name='builtin:Twintail'); _root, P = state(); ta = P.items[tid]
    twin = ui().SP.find('builtin:Twintail')
    check('a modifier is changed in place and keeps its width', abs(width(P, ta) / w - 1) < 1e-9 and ta.p['tipLen'] == twin['p']['tipLen']
          and len(P.tubes()) == 2 and len(ta.profile) == len(twin['profs'][0]), width(P, ta) / w)
    pick(P.curves()[2]); bpy.context.scene.hairmesh_profile.strand_preset = 'builtin:Bangs'
    check('no name: the picked preset', op('apply_strand_preset') == 'FINISHED')
    _root, P = state()
    check('... Bangs', tube_of(P, P.curves()[2]).p['tipLen'] == ui().SP.find('builtin:Bangs')['p']['tipLen'])
    n = m('core.hairmesh_io').snapshot(P)
    for name in ('Diamond Lock', 'builtin:Gone', 'nobody'):
        check(f'an unknown name is refused: {name}', op('apply_strand_preset', name=name) == 'CANCELLED')
    check('... and changes nothing', m('core.hairmesh_io').snapshot(state()[1]) == n)

    def broken(P, ids, *_a):
        P.items[tid].p = {}
        raise exc
    for exc in (ValueError('No good'), KeyError('oops')):
        with patch.object(ui().SP, 'applyPreset', broken):
            try:
                r = op('apply_strand_preset', name='builtin:Wisp')
            except RuntimeError:
                r = 'RAISED'
        check(f'stopped half way ({type(exc).__name__}): the model is as before', r == ('CANCELLED' if isinstance(exc, ValueError) else 'RAISED')
              and m('core.hairmesh_io').snapshot(state()[1]) == n, r)


def test_head():
    """with a head the rotation is counted from its surface: saved from one side, applied on the other"""
    _root, P = scene(1)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1.0)
    check('a head', op('set_head') == 'FINISHED')
    root, P = state(); edit, V3 = m('core.edit'), m('core.vec3').V3
    pos = edit.head_trimesh(P).pos; r = max(q.length() for q in pos)
    for a in (0.3, 2.0):
        c = edit.makeCurve(P, None)
        c.anchors = [edit.newAnchor(P, V3(math.sin(t) * math.cos(a + 2 * t), math.cos(t), math.sin(t) * math.sin(a + 2 * t)).multiplyScalar(1.02 * r)) for t in (0.2, 0.7, 1.2)]
    m('blender.session').save_project(root, P); m('core.curves').rebuild_dirty(P)
    one, two = P.curves()[-2:]
    turn = lambda P, c: ui().SP.surfaceTurn(P, c, m('blender.pick').head_outward(P), width(P, tube_of(P, c)))
    pick(one); op('apply_strand_preset', name='builtin:Diamond Lock'); _root, P = state(); t = tube_of(P, one); one = P.items[one.id]
    d = turn(P, one)
    check('applied turned to the head', max(map(abs, d)) > 1 and all(abs(t.p[f'rot{i}'] - d[i]) < 1e-6 for i in range(3)), d)
    t.p['rot1'] += 10
    pick(t); saved_as('On the head'); p = prefs().strand_presets()[0]['p']
    check('saved without that turn', [round(p[f'rot{i}'], 6) for i in range(3)] == [0, 10, 0], p)
    pick(P.items[two.id]); op('apply_strand_preset', name='On the head'); _root, P = state(); t = tube_of(P, two); d = turn(P, P.items[two.id])
    check('applied on the other side', all(abs((t.p[f'rot{i}'] - d[i] - (0, 10, 0)[i] + 180) % 360 - 180) < 1e-6 for i in range(3)), d)


def test_extras_and_files(tmp):
    """a strand with an Extra, saved and given to a curve of another file; the pick is kept in the .blend"""
    _root, P = scene(); pick(P.curves()[0]); op('apply_strand_preset', name='builtin:Diamond Lock'); root, P = state()
    TB = m('core.tube'); t = P.tubes()[0]
    TB.addExtra(P, [t.id], 'twist'); m('blender.session').save_project(root, P)
    pick(t)
    check('saved with its Extra', saved_as('Twisted') and [x['kind'] for x in prefs().strand_presets()[0]['x']] == ['twist'], prefs().strand_presets()[0]['x'])
    path = os.path.join(tmp, 'pick.blend')
    bpy.ops.wm.save_as_mainfile(filepath=path)
    keep = raw(); scene(1); set_raw(keep); _root, P = state()
    check('another file starts with the default', ui().current_key(bpy.context) == ui().SP.DEFAULT)
    pick(P.curves()[0]); op('apply_strand_preset', name='Twisted'); _root, P = state(); t2 = P.tubes()[0]
    check('the Extra comes with the strand', [x.kind for x in TB.extrasOf(P, t2)] == ['twist'] and t2.profile == t.profile)
    record = copy.deepcopy(prefs().strand_presets())
    t2.profile[0][0] = 9.0; TB.extrasOf(P, t2)[0].p.clear(); t2.p.clear()
    check('an edit of the strand leaves the preset', prefs().strand_presets() == record)
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    check('the pick is in the .blend', ui().current_key(bpy.context) == 'Twisted')
    set_raw('[]')
    check('gone from the preferences: the default', bpy.context.scene.hairmesh_profile.strand_preset == ui().SP.DEFAULT == ui().current_key(bpy.context)
          and bpy.context.scene.hairmesh_profile[ui().KEY] == 'Twisted')
    set_raw(keep)
    check('back again: picked again', ui().current_key(bpy.context) == 'Twisted')


class Layout:
    """records what a menu draws"""
    def __init__(self):
        self.rows = []

    def separator(self):
        self.rows.append('---')

    def operator(self, idname, text='', icon='NONE'):
        self.rows.append([text, NS()]); return self.rows[-1][1]


def test_rows():
    _root, P = scene(); T = m('blender.tool'); PR = m('blender.ops_profile'); ctx = bpy.context
    room = T.ROOM
    pick(); rows = PR.profile_tab_rows(ctx, room)
    menu = [i for i in T.flat_items(rows) if i[0] == 'menu']
    check('the Profile page has the menu, dimmed with no curve', len(menu) == 1 and menu[0][1] == 'HAIRMESH_MT_strand_presets' and menu[0][4] == {'active': False}, menu)
    pick(P.curves()[0]); op('apply_strand_preset', name='builtin:Bangs'); _root, P = state(); t = P.tubes()[0]
    sheet = PR.tube_rows(ctx, P, t, room)
    names = [i[1] for i in T.flat_items(sheet)]
    check('the sheet has Save and Apply once', names.count('hairmesh.save_strand_preset') == 1 and names.count('HAIRMESH_MT_strand_presets') == 1)
    check('... in one row that fits', len(ui().sheet_rows(ctx, P, t, room)) == 1)
    field = ui().preset_menu_field(ctx)
    check('the Draw row: the menu, Save and Delete', [i[1] for i in T.flat_items([[field]])] == ['Strand Preset:', 'strand_preset', 'hairmesh.save_strand_preset', 'hairmesh.delete_strand_preset'], T.flat_items([[field]]))
    for what, rs in (('page', rows), ('sheet', sheet), ('Draw row', T.align_fields([[field]]))):
        cut = T.clipped(ctx, rs, room)
        check(f'no text is cut: {what}', not cut, cut)
        check(f'the list menu names every button: {what}', all(T.item_text(i) for i in T._list_items(rs) if i[0] in ('op', 'menu')))
    saved_as('Bangs'); lay = Layout()
    bpy.types.HAIRMESH_MT_strand_presets.draw(NS(layout=lay), ctx)
    check('the menu: the built-in ones, then the saved', [r if r == '---' else (r[0], r[1].name) for r in lay.rows[-3:]] == [('Wisp', 'builtin:Wisp'), '---', ('Bangs (User)', 'Bangs')], lay.rows)


def test_off_and_on():
    bpy.ops.preferences.addon_disable(module=MODULE)
    check('disabled: nothing left', not hasattr(bpy.types, 'HAIRMESH_MT_strand_presets') and not hasattr(bpy.types.Scene, 'hairmesh_profile'))
    bpy.ops.preferences.addon_enable(module=MODULE)
    scene()
    check('enabled again', bpy.context.scene.hairmesh_profile.strand_preset == ui().SP.DEFAULT)


def main():
    tmp = tempfile.mkdtemp(prefix='hm_strandpreset_')
    pr = bpy.context.preferences
    pr.use_preferences_save = False                                 # (and nothing here saves them)
    try:
        shutil.copytree(SRC, os.path.join(tmp, 'repo', 'hairmesh'), ignore=shutil.ignore_patterns('__pycache__'))
        repo = pr.extensions.repos.new(name=REPO, module=REPO, custom_directory=os.path.join(tmp, 'repo'), source='USER')
        repo.use_custom_directory = True
        bpy.ops.preferences.addon_enable(module=MODULE)
        for fn, *args in ((test_registered,), (test_polls,), (test_save,), (test_unreadable_kept,), (test_fallback,), (test_apply,), (test_head,),
                          (test_extras_and_files, tmp), (test_rows,), (test_off_and_on,)):
            try:
                fn(*args)
            except Exception:
                check(f'{fn.__name__} ran', False, traceback.format_exc())
        config = bpy.utils.user_resource('CONFIG')
        check('the preferences were not saved', not os.path.exists(os.path.join(config, 'userpref.blend')), config)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    bad = [n for ok, n in RESULTS if not ok]
    print(f'SUMMARY pass {len(RESULTS) - len(bad)} / fail {len(bad)}', bad, flush=True)
    if bad or not RESULTS:
        sys.exit(1)


if __name__ == '__main__':
    main()
