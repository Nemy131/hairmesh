# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) fork.26: One Smoothing Group in Blender 5.3.0.
#   powershell -ExecutionPolicy Bypass -File tests/run_live.ps1 -Test tests/bl_live_one_smooth_test.py -Log <log>
# Environment: HM_SRC = the hairmesh add-on folder (default: ../hairmesh), HM_EXAMPLE = the Wolfcut .hairmesh,
# HM_SHOTS = a folder for before / after screenshots of the 3D View (optional).
# Output: "[LIVE] PASS|FAIL <check> | detail", then "[LIVE] SUMMARY 통과 n / 실패 m"; exit code 0 only when all passed.
import sys
sys.dont_write_bytecode = True
import importlib
import os
import shutil
import tempfile
import traceback

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('HM_SRC') or os.path.join(os.path.dirname(HERE), 'hairmesh')
EXAMPLE = os.environ.get('HM_EXAMPLE') or r'D:\work\아무거나\ZN\Stylized HairMesh Creator HTML V1.0.2\Examples\ExampleProject-Wolfcut.hairmesh'
SHOTS = os.environ.get('HM_SHOTS')
REPO_MOD = 'one_smooth_test'
OUR = f'bl_ext.{REPO_MOD}.hairmesh'

bpy.context.preferences.use_preferences_save = False
bpy.context.preferences.view.smooth_view = 0
RESULTS = []
ERRORS = []
TMP = None


def log(*a):
    print('[LIVE]', ' '.join(str(x) for x in a), flush=True)


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('[LIVE]', 'PASS' if ok else 'FAIL', name, '|', detail, flush=True)
    return ok


_hook0 = sys.excepthook


def _hook(t, v, tb):
    ERRORS.append(''.join(traceback.format_exception(t, v, tb)))
    _hook0(t, v, tb)


sys.excepthook = _hook

wm = bpy.context.window_manager
win = wm.windows[0]


def wait(n=3):
    for _ in range(n):
        yield


def view3d():
    areas = [a for a in win.screen.areas if a.type == 'VIEW_3D']
    area = max(areas, key=lambda a: a.width * a.height)
    return area, next(r for r in area.regions if r.type == 'WINDOW')


def ov(**kw):
    area, region = view3d()
    return bpy.context.temp_override(window=win, area=area, region=region, **kw)


def m(name):
    return importlib.import_module(f'{OUR}.{name}')


def ev(t, v, x, y, **k):
    """x, y: region pixels"""
    _a, r = view3d()
    win.event_simulate(type=t, value=v, x=int(round(r.x + x)), y=int(round(r.y + y)), **k)


def setup():
    global TMP
    TMP = tempfile.mkdtemp(prefix='one_smooth_')
    shutil.copytree(SRC, os.path.join(TMP, 'hairmesh'), ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    repo = bpy.context.preferences.extensions.repos.new(name=REPO_MOD, module=REPO_MOD, custom_directory=TMP, source='USER')
    if hasattr(repo, 'use_custom_directory'):
        repo.use_custom_directory = True
    with ov():
        bpy.ops.preferences.addon_enable(module=OUR)
    return OUR in bpy.context.preferences.addons


def project_state():
    session = m('blender.session')
    with ov():
        root = session.find_root(bpy.context)
    if root is None:
        root = next(o for o in bpy.context.scene.objects if o.get('hairmesh_text'))
        bpy.context.view_layer.objects.active = root
    return root, session.get_project(root)


def shot(name):
    if not SHOTS:
        return
    os.makedirs(SHOTS, exist_ok=True)
    with ov():
        try:
            bpy.ops.screen.screenshot_area(filepath=os.path.join(SHOTS, name + '.png'))
        except Exception as e:
            log('screenshot failed', repr(e))


def redraw():
    area, _r = view3d()
    area.tag_redraw()
    yield from wait(6)


def objects(kind='live', pending=None):
    return [ob for ob in bpy.data.objects if ob.get('hairmesh_type') == kind
            and (pending is None or ob.get('hairmesh_pending') == pending)]


def shading(label, on, kind='live', pending=None):
    obs = objects(kind, pending)
    wrong = [ob.name for ob in obs if any(p.use_smooth != on for p in ob.data.polygons)
             or (on and 'sharp_edge' in ob.data.attributes)]
    check(label, bpy.context.scene.hairmesh.one_smoothing_group == on
          and any(len(ob.data.polygons) for ob in obs) and not wrong, (len(obs), wrong))


def geometry():
    return {ob.name: (len(ob.data.vertices), len(ob.data.polygons),
                      ob.data.get(m('blender.live').SHOWN_KEY), ob.get('hairmesh_token'))
            for ob in objects() + objects('mesh')}


def wall_ids():
    return {v.value for ob in objects() if (attr := ob.data.attributes.get(m('blender.live').FACE_ATTR)) is not None
            for v in attr.data}


def gen_main():
    ok = setup()
    if not check('Enable fork', ok):
        return
    yield from wait(5)
    _a, _r = view3d()
    for _ in range(2):
        ev('ESC', 'PRESS', _r.width // 2, _r.height // 2); ev('ESC', 'RELEASE', _r.width // 2, _r.height // 2)
        yield from wait(5)
    with ov():
        r = bpy.ops.hairmesh.import_project(filepath=EXAMPLE)
    check('Import Wolfcut', r == {'FINISHED'}, str(r))
    yield from wait(5)
    tool = m('blender.tool')
    with ov():
        bpy.ops.wm.tool_set_by_id(name=tool.TOOL_ID)
    hm = bpy.context.scene.hairmesh
    hm.subtool = 'SELECT'
    yield from wait(10)
    root, P = project_state()
    check('Off by default', hm.one_smoothing_group is False)
    shading('Flat by default', False)
    yield from redraw()
    shot('one_smooth_off')
    before = geometry()
    me = next(ob.data for ob in objects() if len(ob.data.edges))
    edges = me.attributes.get('sharp_edge') or me.attributes.new('sharp_edge', 'BOOLEAN', 'EDGE')
    edges.data[0].value = True
    hm.one_smoothing_group = True
    yield from redraw()
    shading('Smooth Live faces without sharp edges', True)
    check('Live geometry and grid stamps unchanged', geometry() == before)
    shot('one_smooth_on')
    hm.one_smoothing_group = False
    shading('Flat again', False)
    check('Flat shading preserves geometry', geometry() == before)

    with ov():
        bpy.ops.ed.undo_push(message='Flat Live meshes')
        hm.one_smoothing_group = True
        bpy.ops.ed.undo_push(message='Smooth Live meshes')
    yield from wait()
    with ov():
        check('Undo toggle', bpy.ops.ed.undo() == {'FINISHED'})
    yield from wait(10)
    shading('Undo restores flat shading and option', False)
    with ov():
        check('Redo toggle', bpy.ops.ed.redo() == {'FINISHED'})
    yield from wait(10)
    shading('Redo restores smooth shading and option', True)

    hm = bpy.context.scene.hairmesh
    with ov():
        hm.live_preview = False
        hm.one_smoothing_group = False
        shading('Hidden Live meshes follow switch', False)
        # Simulate stale shading on a mesh whose grid stamp is still current.
        me = next(ob.data for ob in objects() if len(ob.data.polygons))
        me.attributes.remove(me.attributes['sharp_face'])
        hm.live_preview = True
    yield from redraw()
    shading('Flat after enabling Live Preview', False)
    hm.one_smoothing_group = True

    root, P = project_state()
    ids = wall_ids()
    wall = next(w for w in P.items.values() if w.id in ids and w.type == 'surface')
    anchor = P.items[wall.a].anchors[1]
    before = geometry()
    m('core.edit').moveAnchors(P, [anchor], m('core.vec3').V3(0.01 * P.S.scale, 0, 0))
    with ov():
        m('blender.session').save_project(root, P)
        m('blender.live').update(bpy.context, root)
    yield from redraw()
    check('Curve edit refilled a Live mesh', geometry() != before)
    shading('Smooth after curve edit', True)
    m('blender.select').store(hm, m('core.selection').Selection([wall.id], []))
    with ov():
        check('Duplicate a wall', bpy.ops.hairmesh.duplicate() == {'FINISHED'})
    yield from redraw()
    check('New wall has Live faces', bool(wall_ids() - ids))
    shading('New wall is smooth', True)

    with ov():
        check('Convert', bpy.ops.hairmesh.convert() == {'FINISHED'})
    yield from redraw()
    shading('Smooth pending meshes', True, 'mesh', True)
    root, P = project_state()
    me = next(ob.data for ob in objects('mesh', True) if len(ob.data.edges))
    me.attributes.new('sharp_edge', 'BOOLEAN', 'EDGE').data[0].value = True
    with ov():
        m('blender.meshes').sync(bpy.context, root, P)
    shading('Matching preview tokens still clear sharp edges', True, 'mesh', True)
    before = geometry()
    hm.one_smoothing_group = False
    shading('Flat pending meshes', False, 'mesh', True)
    hm.one_smoothing_group = True
    check('Pending geometry and tokens unchanged', geometry() == before)
    with ov():
        check('Confirm', bpy.ops.hairmesh.confirm_conversion() == {'FINISHED'})
    yield from redraw()
    shading('Confirm keeps smooth shading', True, 'mesh', False)
    before = geometry()
    hm.one_smoothing_group = False
    shading('Flat confirmed meshes', False, 'mesh', False)
    check('Confirmed geometry and tokens unchanged', geometry() == before)
    hm.one_smoothing_group = True
    shading('Smooth confirmed meshes', True, 'mesh', False)
    root, P = project_state()
    me = next(ob.data for ob in objects('mesh', False) if len(ob.data.edges))
    me.attributes.new('sharp_edge', 'BOOLEAN', 'EDGE').data[0].value = True
    with ov():
        m('blender.meshes').sync(bpy.context, root, P)
    check('Manual confirmed shading survives sync', 'sharp_edge' in me.attributes)
    hm.one_smoothing_group = False
    check('Turning off keeps sharp edges', 'sharp_edge' in me.attributes)
    hm.one_smoothing_group = True

    # the option changed while a confirmed mesh is in Edit Mode: that mesh and the others follow
    ob = next(ob for ob in objects('mesh', False) if ob.visible_get() and len(ob.data.polygons))
    active = bpy.context.view_layer.objects.active
    with ov():
        bpy.context.view_layer.objects.active = ob
        bpy.ops.object.mode_set(mode='EDIT')
    check('Edit Mode on a confirmed mesh', ob.data.is_editmode)
    for on in (False, True):
        hm.one_smoothing_group = on
        with ov():
            bpy.ops.object.mode_set(mode='OBJECT')
        shading(f'Switched {"on" if on else "off"} in Edit Mode', on, 'mesh', False)
        if not on:
            with ov():
                bpy.ops.object.mode_set(mode='EDIT')
    bpy.context.view_layer.objects.active = active

    # the user's own: a converted mesh without a token, and another scene's
    copy = ob.copy(); copy.data = ob.data.copy(); del copy['hairmesh_token']
    bpy.context.scene.collection.objects.link(copy)
    other = bpy.data.scenes.new('Other')
    far = ob.copy(); far.data = ob.data.copy(); other.collection.objects.link(far)
    hm.one_smoothing_group = False
    check("A mesh without a token stays the user's", all(p.use_smooth for p in copy.data.polygons))
    check('Another scene keeps its shading', all(p.use_smooth for p in far.data.polygons))
    hm.one_smoothing_group = True
    for o in (copy, far):
        me = o.data
        bpy.data.objects.remove(o); bpy.data.meshes.remove(me)
    bpy.data.scenes.remove(other)

    with ov():
        check('Convert again', bpy.ops.hairmesh.convert() == {'FINISHED'})
    yield from redraw()
    shading('Convert again follows option', True, 'mesh', True)

    with ov():                                                      # (Convert hides the walls: Live shows them again)
        bpy.ops.hairmesh.conversion_view(mode='LIVE')
    yield from redraw()
    path = os.path.join(TMP, 'saved.blend')
    with ov():
        bpy.ops.wm.save_as_mainfile(filepath=path, copy=True, check_existing=False)
        hm.one_smoothing_group = False
        bpy.ops.wm.open_mainfile(filepath=path)
    global win
    yield from wait(20)
    win = bpy.context.window_manager.windows[0]
    shading('Saved and reopened: Live', True)
    shading('Saved and reopened: converted', True, 'mesh', True)


def gen_all():
    try:
        yield from gen_main()
    except Exception:
        check('No exception', False, traceback.format_exc().replace('\n', ' / '))
    check('No unhandled exceptions', not ERRORS, ' || '.join(e[-400:] for e in ERRORS))
    yield


G_ = gen_all()


def finish():
    failed = [n for ok, n in RESULTS if not ok]
    if not RESULTS:
        failed = ['no checks ran']
    print(f'[LIVE] SUMMARY 통과 {len(RESULTS) - len(failed)} / 실패 {len(failed)}', flush=True)
    for n in failed:
        print(f'[LIVE]   failed: {n}', flush=True)
    if TMP and os.path.isdir(TMP):
        shutil.rmtree(TMP, ignore_errors=True)
    sys.stdout.flush(); sys.stderr.flush()
    os._exit(1 if failed else 0)


BUSY = [False]


def tick():
    if BUSY[0]:
        return 0.05
    BUSY[0] = True
    try:
        next(G_)
        return 0.05
    except StopIteration:
        finish()
    except Exception:
        check('No exception(tick)', False, traceback.format_exc().replace('\n', ' / '))
        finish()
    finally:
        BUSY[0] = False
    return None


bpy.app.timers.register(tick, first_interval=1.0, persistent=True)
