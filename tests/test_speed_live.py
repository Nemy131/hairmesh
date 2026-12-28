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


def test_estimate():
    """the time said before a rebuild counts the surfaces of the Bend Angle modifiers it makes again (fork.47)"""
    def make(P):
        a = H.group(P, 'A'); H.wall(P, a, 0.0)
        for i in range(3):
            H.strand(P, a, 3.0 + 2 * i, bend=15)
        H.strand(P, a, 9.0, bend=0)
    H.build(make); root, P = state(); live = m('blender.live'); st = m('blender.session').state(root, P); ctx = st['rows']
    bent = [t for t in P.tubes() if t.p.get('bend')]; wall = P.surfaces()[0].a
    costs = live.tube_costs(P); was = dict(costs), dict(live._cost), live.WARN_AT
    check('each Bend Angle surface was timed', set(costs) == {t.id for t in bent} and live._cost['per_bend'] > 0, costs)
    try:
        live.WARN_AT = 0.0; live._cost.update(per_curve=0.01, per_bend=0.5); costs.clear(); costs[bent[0].id] = 2.0
        prev = st['tube_prev']; near = lambda a, b: a[:2] == b[:2] and abs(a[2] - b[2]) < 1e-9
        curve = 0.01 * len(P.curves())
        got = live._rebuild_plan(P, ctx, None, {}); check('everything: 2 s measured, the two others at the mean', near(got, (1, 3, curve + 3.0)), got)
        got = live._rebuild_plan(P, ctx, None, prev); check('every lock, the surfaces kept: the locks alone', near(got, (1, 0, curve)), got)
        got = live._rebuild_plan(P, ctx, None, None); check('the preview off: the locks alone', near(got, (1, 0, curve)), got)
        got = live._rebuild_plan(P, ctx, [wall], prev); check('a curve of a wall: its lock alone', near(got, (1, 0, 0.01)), got)
        was_r1 = bent[1].p['r1']; bent[1].p['r1'] = 0.31
        got = live._rebuild_plan(P, ctx, [wall], prev); check('and a setting of a modifier: its surface too', near(got, (1, 1, 0.51)), got)
        live.WARN_AT = 0.02
        got = live._rebuild_plan(P, ctx, [wall], prev); check('a short row build: the surfaces are looked at later', near(got, (0, 0, 0.01)), got)
        live.WARN_AT = 0.0; due = live._tubes_due(P, prev)[0]
        check('that surface alone', due == [bent[1]] and live._tubes_time(P, due) == 0.5, due)
        bent[1].p['r1'] = was_r1; bent[1].visible = False
        check('its eye alone: no surface', live._tubes_due(P, prev)[0] == [])
        bent[1].visible = True
        words = [live._rebuild_words(*x) for x in ((1, 0), (3, 1), (0, 12))]
        check('the words', words == ['1 lock', '3 locks and the surface of 1 modifier', 'the surface of 12 modifiers'], words)
        # what an operator's update() really makes again is what was announced
        plans = []; names = '_tell', '_may_say', '_say', '_draw_now', '_tube_reads'; old = {k: getattr(live, k) for k in names}; reads = []
        live._tell = lambda root, n, mods, sec: (plans.append((n, mods)), old['_tell'](root, n, mods, sec))
        live._may_say = lambda root: root.name in live._ui and root.name not in live._said   # (as with a window)
        live._say = lambda *a, **k: None; live._draw_now = lambda rec: None
        live._tube_reads = lambda P, t: (reads.append(t.id), old['_tube_reads'](P, t))[1]
        try:
            def edit(name, want, change):
                root, P = state(); ids = change(P); plans.clear(); made.clear(); H.commit(root, P, ids)
                did = [i for i in made if P.items[i].p.get('bend')]
                check(f'{name}: announced as made', plans == [want] and len(did) == want[1], (plans, did))
            def turn(P):
                t = next(t for t in P.tubes() if t.p.get('bend')); t.p['r1'] = 0.2; t.dirty = True
                return []
            def move(P):
                c = P.items[next(t for t in P.tubes() if t.p.get('bend')).src]; c.anchors[1].pos.x += 0.1
                return [c.id]
            edit('a radius', (0, 1), turn)
            edit('a moved curve', (0, 1), move)
            def group(P):
                H.named(P, 'A').conv = {**(H.named(P, 'A').conv or {}), 'step': 0.23}
                return []
            def project(P):
                H.named(P, 'A').conv = None; P.settings.step = 0.27
                return []
            edit('the loop step of the group', (0, 3), group)
            edit('the loop step of the project', (0, 3), project)
            root, P = state(); live.invalidate_rows(root); plans.clear(); made.clear(); live.update(bpy.context, root)
            did = [i for i in made if state()[1].items[i].p.get('bend')]
            check('Rebuild: the surfaces are kept', plans == [(1, 0)] and not did, (plans, did))
            plans.clear(); reads.clear(); live.update(bpy.context, root)
            check('nothing changed: nothing said, each modifier read once', not plans and sorted(reads) == sorted(t.id for t in P.tubes()), (plans, reads))
            # a surface that cannot be made is tried once, and announced once
            TB = m('core.tube'); build = TB.rebuildTube; bad = next(t.id for t in P.tubes() if t.p.get('bend'))
            def broken(P, t, *a, **k):
                if t.id == bad:
                    raise ValueError('test')
                return build(P, t, *a, **k)
            TB.rebuildTube = broken
            try:
                P.items[bad].p['r1'] = 0.17; plans.clear(); live.update(bpy.context, root); first = list(plans)
                plans.clear(); live.update(bpy.context, root); check('a surface that failed: said once', first == [(0, 1)] and not plans, (first, plans))
            finally:
                TB.rebuildTube = build
            P.items[bad].p['r1'] = 0.18; live.update(bpy.context, root)
            # a row build that fails leaves no operator behind in the tables
            row = live.RW.buildRowTables; seen = []
            def fails(P, changed=None, ctx=None):
                seen.append((ctx, ctx.PROGRESS is not None)); raise ValueError('test')
            live.RW.buildRowTables = fails
            try:
                P.items[wall].anchors[1].pos.x += 0.01; P.items[wall].dirty = True; live.touch(root, [wall]); live.update(bpy.context, root)
            finally:
                live.RW.buildRowTables = row
            check('a failed row build: the callback is dropped', seen and seen[0][1] and seen[0][0].PROGRESS is None, seen)
            check('nothing is left of the announcements', not live._ui and not live._said)
            live.invalidate_rows(root); live.update(bpy.context, root)
        finally:
            for k, f in old.items():
                setattr(live, k, f)
    finally:
        live._cost.update(was[1]); live.WARN_AT = was[2]
    same('after the estimates')


def test_convert_count(tmp, name='count', make=scene, strands=True):
    """the first Convert of an opened file through its modal's steps (no window here: what it would say is caught): the
    locks and the strands of the long step are counted, and the mesh is the one execute makes (fork.47)"""
    make(); path = os.path.join(tmp, f'{name}.blend'); H.reopen(path); H.op('convert'); want = H.bits(H.pending(state()[1]))
    m('blender.session').forget(); bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)   # (the same file again)
    root, P = state(); bpy.context.view_layer.objects.active = root; check('opened again: not converted', P.conv is None and not P.of_type('mesh')); live, CO = m('blender.live'), m('blender.convert_op'); said = []; drawn = []; cursors = []
    class Fake:
        """stands for the operator, whose class Blender alone can make an instance of"""
        report = lambda self, kind, text: said.append(text)
    for k, v in vars(CO.HAIRMESH_OT_convert).items():
        if callable(v) and not k.startswith('__'):
            setattr(Fake, k, v)
    class Any:
        def __getattr__(self, name):
            return lambda *a, **k: None
    class Window(Any):
        def cursor_set(self, name):
            cursors.append(name)
    class Context:
        window = Window(); window_manager = Any(); scene = bpy.context.scene; view_layer = bpy.context.view_layer
        class workspace:
            status_text_set = staticmethod(said.append)
    class Event:
        type = 'TIMER'
    def draw(context, name):
        drawn.append(name); live._held.add(name)                    # (as _draw_now: what a draw asks for meanwhile must build nothing)
        try:
            live.grids(*state())
        finally:
            live._held.discard(name)
    was = live.draw_now, CO.COUNT_EVERY; live.draw_now = draw; CO.COUNT_EVERY = 0.0
    try:
        op = Fake(); steps = op._start(bpy.context); check('opened again: cold', op.cold and steps is not None)
        op._timer = None; op.n = None; op._doing = 'HairMesh: converting,'
        for _ in range(20):
            if op.modal(Context, Event) != {'RUNNING_MODAL'}:
                break
    finally:
        live.draw_now, CO.COUNT_EVERY = was
    counts = [s for s in said if s and ('lock ' in s or 'strand ' in s) and '/' in s and '… (Esc' in s and 'building' not in s]
    check('the strands and the locks of the first step are counted', (any(' strand 1/3…' in s for s in counts) and any(' lock 1/' in s for s in counts) if strands
          else [s.split(', ')[1].split('…')[0] for s in counts] == ['lock 1/3', 'lock 2/3'])
          and all(s.startswith('HairMesh: converting 1/1: A mesh, ') for s in counts), said)
    check('each count is drawn, the wait cursor put back', len(drawn) == len(counts) and set(drawn) == {root.name} and cursors[:len(drawn)] == ['WAIT'] * len(drawn), (len(drawn), cursors))
    check('nothing is left behind', not live._counts and op.strands.progress is None and not live._held)
    check('the operator is not kept with the tables', m('blender.session').state(*state())['rows'].PROGRESS is None)
    check('the same mesh as without the counts', H.bits(H.pending(state()[1])) == want)


def walls():
    """three locks and no strand: the row tables of the project alone"""
    def make(P):
        a = H.group(P, 'A')
        for x in (0.0, 3.0, 6.0):
            H.wall(P, a, x)
    return H.build(make)


def main():
    tmp = tempfile.mkdtemp(prefix='hm_speed_'); pr = bpy.context.preferences; pr.use_preferences_save = False
    shutil.copytree(H.SRC, os.path.join(tmp, 'repo', 'hairmesh'), ignore=shutil.ignore_patterns('__pycache__'))
    repo = pr.extensions.repos.new(name=H.REPO, module=H.REPO, custom_directory=os.path.join(tmp, 'repo'), source='USER')
    repo.use_custom_directory = True
    bpy.ops.preferences.addon_enable(module=H.MODULE)
    TB = m('core.tube'); build = TB.rebuildTube
    TB.rebuildTube = lambda P, t, *a, **k: (made.append(t.id), build(P, t, *a, **k))[1]
    for fn, *args in ((test_eye,), (test_edits,), (test_undo,), (test_file, tmp), (test_progress,), (test_estimate,), (test_convert_count, tmp), (test_convert_count, tmp, 'walls', walls, False)):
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
