# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared harness for one isolated Blender 5.3.0 UI process per test.

Launch with --factory-startup --enable-event-simulate --python tests/bl_live_X_test.py
and a temporary Blender user directory. In that script::

    import os, sys
    sys.dont_write_bytecode = True
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from hm_live import run, m, state, commit, saved, check, redraw, undo, redo, reopen

    def test():
        root, P = state()
        gid = m('core.groups').createGroup(P, None, 'Sample').id
        commit(root, P, items=[gid])
        yield from redraw()
        check('Group saved', gid in saved().items)
        root, P = yield from undo()
        check('Group undone', gid not in P.items)
        root, P = yield from redo()
        check('Group redone', gid in P.items)
        root, P = yield from reopen()
        check('Group reloaded', gid in P.items)

    run(test)

Use "with ov():" for operators, leaving the block before yielding. Events use
region pixels, e.g. ev('WHEELUPMOUSE', 'PRESS'), press('ESC'), yield from redraw().
Reacquire RNA references after undo, redo or reopening. saved() decodes the
stored HairMesh text without saving or changing the current project.
"""
import importlib
import os
import shutil
import sys
import tempfile
import time
import traceback

import bpy

_REPO = 'hm_live_test'
_MODULE = f'bl_ext.{_REPO}.hairmesh'
_SRC = os.environ.get('HM_SRC') or os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'hairmesh')
_results = []
_errors = []
_tmp = None


def check(name, ok, detail=''):
    ok = bool(ok)
    _results.append((name, ok))
    print('[LIVE]', 'PASS' if ok else 'FAIL', name, '|', detail, flush=True)
    return ok


def m(name):
    return importlib.import_module(f'{_MODULE}.{name}')


def _window():
    return bpy.context.window_manager.windows[0]


def view3d():
    areas = (a for a in _window().screen.areas if a.type == 'VIEW_3D')
    area = max(areas, key=lambda a: a.width * a.height)
    return area, next(r for r in area.regions if r.type == 'WINDOW')


def ov(**kwargs):
    area, region = view3d()
    return bpy.context.temp_override(window=_window(), area=area, region=region, **kwargs)


def ev(t, value, x=None, y=None, **mods):
    _, region = view3d()
    x = region.width // 2 if x is None else round(x)
    y = region.height // 2 if y is None else round(y)
    _window().event_simulate(type=t, value=value, x=region.x + x, y=region.y + y, **mods)


def press(t, x=None, y=None, **mods):
    ev(t, 'PRESS', x, y, **mods)
    ev(t, 'RELEASE', x, y, **mods)


def wait(n=3):
    for _ in range(n):
        yield


def redraw(n=6):
    view3d()[0].tag_redraw()
    yield from wait(n)


def wait_settings():
    pending = m('blender.deferred').pending
    deadline = time.monotonic() + 5
    while pending():
        if time.monotonic() > deadline:
            raise TimeoutError('HairMesh settings still pending')
        yield
    yield from redraw()


def state():
    session = m('blender.session')
    with ov():
        root = session.find_root(bpy.context)
        if root is None:
            raise RuntimeError('HairMesh project root missing')
        return root, session.get_project(root)


def saved():
    root, _ = state()
    text = bpy.data.texts[root['hairmesh_text']]
    return m('core.hairmesh_io').load_project_text(text.as_string())


def _finished(result, action):
    if result != {'FINISHED'}:
        raise RuntimeError(f'{action} returned {result}')


def commit(root, P, items=(), anchors=(), push=True):
    """Save fixture edits and ordered selection. Set push=False to omit the undo checkpoint."""
    selection = m('core.selection').Selection(list(items), list(anchors))
    m('core.curves').rebuild_dirty(P)
    with ov():
        context = bpy.context
        sync = m('blender.ops_groups').sync_collections
        result = m('blender.select').commit(context, root, P, selection, full=True,
                                            after_save=lambda: sync(context, root, P))
        _finished(result, 'commit')
        if push:
            _finished(bpy.ops.ed.undo_push(message='HairMesh fixture'), 'undo_push')


def undo():
    with ov():
        _finished(bpy.ops.ed.undo(), 'undo')
    yield from redraw(10)
    return state()


def redo():
    with ov():
        _finished(bpy.ops.ed.redo(), 'redo')
    yield from redraw(10)
    return state()


def reopen():
    """Save and reopen a temporary .blend. Do not hold a context override across the load."""
    yield from wait_settings()
    path = os.path.join(_tmp.name, 'roundtrip.blend')
    with ov():
        _finished(bpy.ops.wm.save_as_mainfile(filepath=path, check_existing=False), 'save_as_mainfile')
    yield from wait()
    _finished(bpy.ops.wm.open_mainfile(filepath=path, load_ui=False), 'open_mainfile')
    yield from wait(10)
    yield from redraw()
    return state()


def _suite(test):
    global _tmp
    if bpy.app.version != (5, 3, 0):
        raise RuntimeError(f'Expected Blender 5.3.0, got {bpy.app.version}')
    prefs = bpy.context.preferences
    prefs.use_preferences_save = False
    prefs.view.smooth_view = 0
    _tmp = tempfile.TemporaryDirectory(prefix='hm_live_')
    shutil.copytree(_SRC, os.path.join(_tmp.name, 'hairmesh'),
                    ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    repo = prefs.extensions.repos.new(name=_REPO, module=_REPO, custom_directory=_tmp.name, source='USER')
    if hasattr(repo, 'use_custom_directory'):
        repo.use_custom_directory = True
    with ov():
        _finished(bpy.ops.preferences.addon_enable(module=_MODULE), 'addon_enable')
    if _MODULE not in prefs.addons:
        raise RuntimeError('HairMesh was not enabled')
    cube = bpy.context.scene.objects.get('Cube')
    if cube is not None:
        cube.hide_set(True)
    yield from wait(5)
    for _ in range(2):
        press('ESC')
        yield from wait(5)
    with ov():
        _finished(bpy.ops.hairmesh.new_project(name='Live test', use_head=False), 'new_project')
    yield from wait(5)
    with ov():
        _finished(bpy.ops.wm.tool_set_by_id(name=m('blender.tool').TOOL_ID), 'tool_set_by_id')
        hm = bpy.context.scene.hairmesh
        hm.subtool = 'SELECT'
        hm.live_preview = True
    yield from redraw(10)
    yield from test()
    yield from redraw()
    if not _results:
        check('No test checks ran', False)


def _finish():
    check('처리되지 않은 예외 0건', not _errors, ' | '.join(_errors))
    if _tmp is not None:
        try:
            _tmp.cleanup()
        except OSError as exc:
            check('Temporary directory cleanup', False, exc)
    failed = [name for name, ok in _results if not ok]
    print(f'[LIVE] SUMMARY 통과 {len(_results) - len(failed)} / 실패 {len(failed)}', flush=True)
    for name in failed:
        print('[LIVE]   failed:', name, flush=True)
    sys.stderr.flush()
    os._exit(int(bool(failed)))


def run(test):
    """Schedule a zero-argument generator function and exit Blender with its result."""
    previous = sys.excepthook

    def hook(kind, value, tb):
        _errors.append(''.join(traceback.format_exception(kind, value, tb)))
        previous(kind, value, tb)

    sys.excepthook = hook
    suite = _suite(test)
    busy = False

    def tick():
        nonlocal busy
        if busy:
            return 0.05
        busy = True
        try:
            next(suite)
            return 0.05
        except StopIteration:
            _finish()
        except Exception:
            check('Unhandled test exception', False, traceback.format_exc())
            _finish()
        finally:
            busy = False

    bpy.app.timers.register(tick, first_interval=1.0, persistent=True)
