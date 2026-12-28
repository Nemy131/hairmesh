# SPDX-License-Identifier: GPL-3.0-or-later
# The previews of the Profile modifiers kept while only their eye changes (blender/live.py: _tube_shape): always the
# surface a build from nothing gives, through edits, Convert, undo and a file opened again. Needs bpy, no window. Blender
# 5.3.0 only, with a temporary BLENDER_USER_RESOURCES (its temporary folder is left):
#   "<Blender 5.3>/blender.exe" -b --factory-startup --python-exit-code 1 --python tests/test_speed_live.py
import os
import shutil
import sys
import tempfile
import traceback

import bpy

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_strand_convert_live as H

m, state, check = H.m, H.state, H.check
made = []                                                           # the modifiers rebuildTube was called for


def scene():
    def make(P):
        a = H.group(P, 'A'); H.wall(P, a, 0.0)
        H.strand(P, a, 3.0, bend=15); H.strand(P, a, 5.0); H.strand(P, a, 7.0, step=0.3)
    return H.build(make)


def look():
    """(what the previews are now, what a build from nothing gives), as text that tells every bit"""
    root, P = state(); live = m('blender.live'); st = m('blender.session').state(root, P)
    def said():
        got = live.tube_previews(root, P)
        return repr([(t.id, got[t.id][1], t.cl, t.dirty) for t in P.tubes()])
    now = said(); kept = st.pop('tube_prev'); fresh = said(); st['tube_prev'] = kept
    return now, fresh


def same(name):
    now, fresh = look()
    check(f'{name}: as built from nothing', now == fresh and 'None, None' not in now, f'{len(now)} characters')
    return now


def eye(on, which=None):
    root, P = state()
    for t in P.tubes()[:which]:
        t.visible = on
    made.clear(); H.commit(root, P, [])


def test_eye():
    scene(); first = same('built')
    eye(False); check('hidden: nothing is computed', not made, made); same('hidden')
    eye(True); check('shown: nothing is computed', not made, made)
    check('shown: the first surfaces', same('shown') == first)


def test_edits():
    scene(); first = same('built')
    eye(False)
    root, P = state(); t = P.tubes()[0]; c = P.items[t.src]; c.anchors[1].pos.x += 0.3; made.clear(); H.commit(root, P, [c.id])
    did = set(made); check('a curve moved while hidden: its surface alone', same('moved') != first and did == {t.id}, did)
    eye(True, 1); second = same('moved, shown')
    root, P = state(); t = P.tubes()[1]; t.p['r1'] = 0.3; made.clear(); H.commit(root, P, [])
    did = set(made); check('a radius changed: its surface alone', same('radius') != second and did == {t.id}, did)
    root, P = state(); t = P.tubes()[2]; t.p['step'] = 0.15; t.visible = not t.visible; made.clear(); H.commit(root, P, [])
    same('a loop step and the eye at once')
    root, P = state(); P.settings.step = 0.2; H.commit(root, P, []); same('the loop step of the project')


def test_undo():
    scene(); bpy.ops.ed.undo_push(message='Scene'); first = same('built')
    H.op('convert'); bpy.ops.ed.undo_push(message='Convert'); same('converted')
    H.op('confirm_conversion'); bpy.ops.ed.undo_push(message='Confirm'); same('confirmed')
    root, P = state(); c = P.items[P.tubes()[0].src]; c.anchors[2].pos.z += 0.4; H.commit(root, P, [c.id]); bpy.ops.ed.undo_push(message='Move'); same('moved')
    for _ in range(3):
        bpy.ops.ed.undo()
    check('undo three times: the first surfaces', same('undone') == first)
    for _ in range(3):
        bpy.ops.ed.redo()
    same('redone')


def test_file(tmp):
    scene(); eye(False, 1); same('built')
    root, _P = H.reopen(os.path.join(tmp, 'kept.blend')); m('blender.live').update(bpy.context, root); same('opened again'); eye(True); same('opened again, shown')
    scene(); same('another scene, the same numbers')


def test_progress():
    """the status bar after an announced row build (no window here: what it would say is caught)"""
    scene(); root, P = state(); live = m('blender.live'); st = m('blender.session').state(root, P); said = []; wm = []
    class WM:
        def __getattr__(self, name):
            return lambda *a: wm.append((name, *a))
    was = live._say, live._draw_now, live.WARN_AT
    live._say = lambda context, text, header=True, status=None: said.append((text, status is not None)); live._draw_now = lambda rec: None
    try:
        for warn, on in ((0.0, True), (60.0, False)):
            live.WARN_AT = warn; st.pop('tube_prev'); said.clear(); wm.clear()
            rec = live._said[root.name] = {'context': None, 'progress': True, 'wm': WM(), 'n': 5}
            live.tube_previews(root, P); live._said.clear()
            check(f'strands counted after {warn:g} s', (said == [('HairMesh: building the surface of 3 modifiers…', True)] * len(said) and len(said) in (1, 2)
                  and wm[:2] == [('progress_end',), ('progress_begin', 0, 3)] and wm[-1] == ('progress_update', 2) and rec['n'] == 5) if on else not said and not wm, (said, wm))
    finally:
        live._say, live._draw_now, live.WARN_AT = was; live._said.clear()
    same('after the count')


def main():
    tmp = tempfile.mkdtemp(prefix='hm_speed_'); pr = bpy.context.preferences; pr.use_preferences_save = False
    shutil.copytree(H.SRC, os.path.join(tmp, 'repo', 'hairmesh'), ignore=shutil.ignore_patterns('__pycache__'))
    repo = pr.extensions.repos.new(name=H.REPO, module=H.REPO, custom_directory=os.path.join(tmp, 'repo'), source='USER')
    repo.use_custom_directory = True
    bpy.ops.preferences.addon_enable(module=H.MODULE)
    TB = m('core.tube'); build = TB.rebuildTube
    TB.rebuildTube = lambda P, t, *a, **k: (made.append(t.id), build(P, t, *a, **k))[1]
    for fn, *args in ((test_eye,), (test_edits,), (test_undo,), (test_file, tmp), (test_progress,)):
        try:
            fn(*args)
        except Exception:
            check(f'{fn.__name__} ran', False, traceback.format_exc())
    bad = [n for ok, n in H.RESULTS if not ok]
    print(f'SUMMARY pass {len(H.RESULTS) - len(bad)} / fail {len(bad)}', bad, flush=True)
    if bad or not H.RESULTS:
        sys.exit(1)


if __name__ == '__main__':
    main()
