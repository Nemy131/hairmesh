# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.45: Draw > Strand through the operators (the curve and the preset themselves:
# test_strand_stroke.py, test_strand_preset.py; the drag in a window: bl_live_strand_draw_test.py). Needs bpy, no window.
# Blender 5.3.0 only, with a temporary BLENDER_USER_RESOURCES:
#   "<Blender 5.3>/blender.exe" -b --factory-startup --python-exit-code 1 --python tests/test_strand_draw_live.py
import sys
sys.dont_write_bytecode = True
from collections import Counter
import importlib
import json
import math
import os
import shutil
import tempfile
import traceback
from unittest.mock import patch

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('HM_SRC') or os.path.join(os.path.dirname(HERE), 'hairmesh')
REPO = 'strand_draw_test'
MODULE = f'bl_ext.{REPO}.hairmesh'
R = 0.12
RESULTS = []


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('PASS' if ok else 'FAIL', name, '|', detail, flush=True)
    return ok


def m(name):
    return importlib.import_module(f'{MODULE}.{name}')


def state():
    root = m('blender.session').find_root(bpy.context)
    return root, m('blender.session').get_project(root)


def text():
    return bpy.data.texts[state()[0]['hairmesh_text']].as_string()


def scene():
    """an empty project on a round head of radius 1 (P.S.scale 2)"""
    bpy.ops.wm.read_homefile(use_empty=True)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24, radius=1.0)
    assert bpy.ops.hairmesh.new_project(name='Strands', use_head=True) == {'FINISHED'}
    hm = bpy.context.scene.hairmesh
    hm.subtool = 'DRAW'; hm.draw_mode = 'STRAND'
    bpy.ops.ed.undo_push(message='Scene')
    return state()


# ---------------- the strokes, in the model space (y up, z to the front) ----------------

def polar(f, n=61):
    out = []
    for i in range(n):
        a, b = f(i / (n - 1))
        out.append((math.sin(a) * math.sin(b), math.cos(a), math.sin(a) * math.cos(b)))
    return out, list(out)


def crown():
    ps = []
    for i in range(61):
        p = (-0.1 + 0.9 * i / 60, 0.8, 0.55); k = math.hypot(*p)
        ps.append(tuple(x / k for x in p))
    return ps, list(ps)


def twintail():
    ps, ns = polar(lambda u: (0.6 + 0.9 * u, 1.4 + 0.1 * u))
    x, y, z = ps[-1]
    for i in range(1, 50):
        ps.append((x + 0.15 * math.sin(2 * i / 49), y - 1.6 * i / 49, z)); ns.append(None)
    return ps, ns


STROKES = {'down': lambda: polar(lambda u: (0.3 + 1.6 * u, 2.6 + 0.2 * math.sin(3 * u))), 'crown': crown,
           'bangs': lambda: polar(lambda u: (0.35 + 1.1 * u, 0.1 + 0.5 * u * u)), 'twintail': twintail}


def draw(stroke='down', preset='builtin:Diamond Lock', radius=R, group=-1, **more):
    """as the drag's release does, with its undo step; returns (the operator's answer, the curve, the modifier)"""
    before = set(state()[1].items)
    pts, normals = STROKES[stroke]()
    d = {'mode': 'STRAND', 'pts': pts, 'normals': normals, 'radius': radius, 'preset': preset, **more}
    try:
        r = bpy.ops.hairmesh.draw_curve('EXEC_DEFAULT', True, stroke_json=json.dumps({k: v for k, v in d.items() if v is not None}), group=group)
    except RuntimeError as exc:                                     # (an ERROR report)
        r = str(exc).strip()
    P = state()[1]; new = [P.items[i] for i in P.items if i not in before]
    c = next((i for i in new if i.type == 'curve'), None); t = next((i for i in new if i.type == 'tube'), None)
    return r, c, t


def presets():
    SP = m('core.strand_presets')
    return [SP.PREFIX + q['name'] for q in SP.BUILTINS]


def rings(P, t, n=65):
    return m('core.tube').tubeRings(P, t, P.items[t.src], n)


def above(P, points):
    """the least signed distance of the points to the head: under 0 is inside it"""
    nearest = m('blender.pick').head_outward(P); low = math.inf
    for p in points:
        q, n = nearest(p)
        low = min(low, p.clone().sub(q).dot(n))
    return low


def mesh_faults(data):
    """(edges without two faces, faces of 5 corners or more, clean_mesh's list)"""
    edges = Counter(frozenset((f[i], f[i - 1])) for f in data.faces for i in range(len(f)))
    return sum(n != 2 for n in edges.values()), sum(len(f) > 4 for f in data.faces), m('core.meshdata').mesh_problems([p.toArray() for p in data.pos], data.faces)


# ---------------- tests ----------------

def test_every_preset():
    """6 presets x 4 strokes: the parts, the width, off the head, turned to it, undo and redo; then Convert of them all"""
    SP = m('core.strand_presets')
    _root, P = scene()
    low = math.inf; most = 0; wide = 0; steps = 0; turned = 0; gap = 0
    for key in presets():
        for stroke in STROKES:
            G = m('core.edit').addItem(P, 'group', None); G.name = f'{key[8:]} {stroke}'
            if G.id not in P.settings.convChecked:
                P.settings.convChecked.append(G.id)
            root, P = state(); m('blender.session').save_project(root, P); bpy.ops.ed.undo_push(message='Group')
            t0 = text()
            r, c, t = draw(stroke, key, group=G.id)
            _root, P = state()
            if not (r == {'FINISHED'} and c is not None and t is not None and t.src == c.id and c.parent == t.parent == G.id):
                check(f'{G.name}: a curve and its modifier', False, r); continue
            wide = max(wide, abs(SP.halfWidth(P, t) / R - 1)); most = max(most, len(c.anchors))
            rs = rings(P, t); low = min(low, above(P, (q for ring in rs for q in ring))); gap = max(gap, above(P, rs[0]))
            if SP.surfaceTurn(P, c, m('blender.pick').head_outward(P), R) == tuple(t.p[k] for k in ('rot0', 'rot1', 'rot2')):
                turned += 1
            t1 = text()
            bpy.ops.ed.undo(); undone = text() == t0
            bpy.ops.ed.redo(); redone = text() == t1
            steps += undone and redone
            _root, P = state()
    n = 6 * len(STROKES)
    check('every strand: the width asked for', wide < 1e-6, f'{wide:.2e}')
    check('every strand: out of the head', low > 0, f'{low:.4f} at the least')
    check('every strand: the inner side of the root about Distance from Head off it', gap < 2 * 0.012 * P.S.scale, f'{gap:.4f} at the most')
    check('every strand: 8 anchors or fewer', most <= 8, most)
    check('every strand: turned to the head', turned == n, turned)
    check('every strand: one undo step, one redo step', steps == n, f'{steps} of {n}')
    assert bpy.ops.hairmesh.convert() == {'FINISHED'}
    _root, P = state()
    made = [P.items[i].data for i in P.conv['entries']]
    faults = [mesh_faults(d) for d in made]
    check('Convert: a closed mesh of quads and triangles for each', len(made) == n and all(f == (0, 0, []) for f in faults), faults)


def test_selection_and_group():
    root, P = scene()
    r, c, t = draw()
    hm = bpy.context.scene.hairmesh
    check('the new curve is the selection', r == {'FINISHED'} and json.loads(hm.sel_curves) == [c.id])
    live = [o for o in bpy.data.objects if o.get('hairmesh_type') == 'live' and o.type == 'MESH' and len(o.data.polygons)]
    check('the Live mesh shows it', live)
    hm.strand_smooth = 1.0; _r, c1, _t = draw(); hm.strand_smooth = 0.0; _r, c0, _t = draw(); hm.strand_smooth = 0.5
    check('Smoothing is read', len(c1.anchors) <= len(c0.anchors) and [a.pos.toArray() for a in c1.anchors] != [a.pos.toArray() for a in c0.anchors])
    hm.draw_anchors = 'SHARP'; _r, c, _t = draw(); hm.draw_anchors = 'SMOOTH'
    check('New Anchors: Sharp', all(a.smooth == 0 for a in c.anchors))
    _r, c, t = draw(); _root, P = state(); low = above(P, (a.pos for a in c.anchors))
    hm.draw_distance = 5.0; _r, c, t = draw(); _root, P = state(); far = above(P, (a.pos for a in c.anchors))
    hm.draw_distance = 1.2
    check('Distance from Head lifts it', abs(far - low - 0.038 * P.S.scale) < 0.02, f'{low:.4f} {far:.4f}')


def test_picked_preset():
    """no "preset" in the JSON: the one of the page"""
    scene(); SP = m('core.strand_presets')
    bpy.context.scene.hairmesh_profile.strand_preset = 'builtin:Twintail'
    _r, _c, t = draw(preset=None)
    check('the preset picked on the page', t is not None and t.profile == SP.find('builtin:Twintail')['profs'][0], t and t.profile)


def test_saved_preset():
    """a strand with values at the anchors and Extras, saved, then drawn somewhere else"""
    TA = m('core.tubeanchor'); SP = m('core.strand_presets'); TB = m('core.tube')
    root, P = scene()
    _r, c, t = draw('down', 'builtin:Side Lock'); root, P = state(); c = P.items[c.id]; t = P.items[t.id]
    t.p = TA.edited(c, t.p, [c.anchors[1].id], s=1.4, r=25)
    x = TB.newExtra(P, t, 'twist'); x.p['deg'] = 90
    TB.newExtra(P, t, 'noise')
    t.dirty = True; m('blender.session').save_project(root, P)
    m('blender.select').store(bpy.context.scene.hairmesh, m('core.selection').Selection([t.id], []))
    bpy.ops.ed.undo_push(message='Extras')
    said = bpy.ops.hairmesh.save_strand_preset('EXEC_DEFAULT', True, name='Mine')
    check('saved, and picked', said == {'FINISHED'} and bpy.context.scene.hairmesh_profile.strand_preset == 'Mine')
    for stroke in STROKES:
        t0 = text(); before = set(state()[1].items)
        r, c, t = draw(stroke, None, radius=0.2); _root, P = state()
        kinds = [i.kind for i in TB.extrasOf(P, t)] if t is not None else None
        check(f'drawn with it, {stroke}: Extras, values at anchors, the width', r == {'FINISHED'} and sorted(kinds) == ['noise', 'twist'] and TA.pack(P.items[t.src], t.p) is not None
              and abs(SP.halfWidth(P, t) / 0.2 - 1) < 1e-6, f'{r} {kinds}')
        bpy.ops.ed.undo()
        check(f'drawn with it, {stroke}: one undo step, the pick stays', text() == t0 and set(state()[1].items) == before and bpy.context.scene.hairmesh_profile.strand_preset == 'Mine')
    _root, P = state(); m('core.curves').rebuild_dirty(P)
    q = SP.capture(P, P.tubes()[0], 'Mine', m('blender.pick').head_outward(P))
    saved = m('blender.prefs').strand_presets(bpy.context)[0]
    check('the first strand still gives the saved preset', json.dumps(q, sort_keys=True) == json.dumps(saved, sort_keys=True))
    bpy.ops.hairmesh.delete_strand_preset()


def test_reopen(tmp):
    scene()
    draw('twintail', 'builtin:Twintail'); draw('bangs', 'builtin:Bangs')
    _root, P = state(); t0 = text(); was = [[q.toArray() for q in ring] for t in P.tubes() for ring in rings(P, t)]
    path = os.path.join(tmp, 'strands.blend')
    bpy.ops.wm.save_as_mainfile(filepath=path); m('blender.session').forget()
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    root, P = state(); m('core.curves').rebuild_dirty(P)
    now = [[q.toArray() for q in ring] for t in P.tubes() for ring in rings(P, t)]
    off = max((abs(a - b) for x, y in zip(was, now) for p, q in zip(x, y) for a, b in zip(p, q)), default=math.inf)
    check('reopened: the same project, the same strands', text() == t0 and len(was) == len(now) and off < 1e-9, off)
    check('reopened: the mode and the preset', bpy.context.scene.hairmesh.draw_mode == 'STRAND')
    bpy.context.view_layer.objects.active = root
    r, _c, _t = draw('down')
    check('reopened: the next stroke', r == {'FINISHED'} and len(state()[1].tubes()) == 3, r)


def test_nothing_half_made():
    root, _P = scene(); _r, c0, _t = draw(); t0 = text(); had = set(state()[1].items); SP = m('core.strand_presets')
    hm = bpy.context.scene.hairmesh
    shown = lambda: sorted(len(o.data.vertices) for o in bpy.data.objects if o.get('hairmesh_type') == 'live' and o.type == 'MESH')
    live0 = shown()
    for name, more in (('no radius', {'radius': None}), ('radius 0', {'radius': 0}), ('radius -1', {'radius': -1}), ('radius NaN', {'radius': math.nan}),
                       ('radius inf', {'radius': math.inf}), ('one point', {'pts': [[0, 1, 0]] * 3, 'normals': [None] * 3}),
                       ('an unknown preset', {'preset': 'Nobody'}), ('a built-in name without its prefix', {'preset': 'Wisp'})):
        r, c, t = draw(**more)
        check(f'{name}: nothing made', r != {'FINISHED'} and c is None and t is None and text() == t0 and set(state()[1].items) == had, r)
    build = SP.build

    def bad(*a, **k):
        build(*a, **k)
        raise RuntimeError('test')
    with patch.object(SP, 'build', bad):
        r, c, t = draw()
    check('an error after the strand was made: the model as before', r != {'FINISHED'} and text() == t0 and set(state()[1].items) == had, r)
    LIVE = m('blender.live'); session = m('blender.session'); update = LIVE.update; save = session.save_project

    def after(fn, times):
        """fn, then an error, the first `times` calls"""
        left = [times]

        def f(*a, **k):
            fn(*a, **k)
            if left[0]:
                left[0] -= 1
                raise RuntimeError('test')
        return f
    for name, where, what, fn in (('an error after the strand was saved', session, 'save_project', after(save, 1)),
                                  ('an error in the Live mesh, made already', LIVE, 'update', after(update, 1)),
                                  ('an error in the Live mesh, also on the way back', LIVE, 'update', after(update, 9))):
        hm.sel_curves = json.dumps([c0.id]); hm.sel_anchors = json.dumps([c0.anchors[0].id])
        with patch.object(where, what, fn):
            r, c, t = draw()
        check(f'{name}: the saved model and the selection as before', r != {'FINISHED'} and c is None and text() == t0 and set(state()[1].items) == had
              and json.loads(hm.sel_curves) == [c0.id] and json.loads(hm.sel_anchors) == [c0.anchors[0].id], r)
        if 'also' in name:
            LIVE.update(bpy.context, root)
        check(f'{name}: the Live mesh too', shown() == live0, (shown(), live0))
    r, c, t = draw()
    check('the next stroke works', r == {'FINISHED'} and len(state()[1].items) == len(had) + 2)


def test_symmetry():
    root, P = scene()
    g = m('core.edit').addItem(P, 'group', None); g.name = 'Side'; P.settings.convChecked.append(g.id)
    g.sym = {'on': True, 'axis': 'x'}
    m('blender.session').save_project(root, P); bpy.ops.ed.undo_push(message='Group')
    r, c, t = draw('twintail', 'builtin:Twintail', group=g.id); root, P = state()
    check('Symmetry: one strand in the group', r == {'FINISHED'} and c.parent == g.id and len(P.tubes()) == 1, r)
    xs = [v.co.x for o in bpy.data.objects if o.get('hairmesh_type') == 'live' and o.type == 'MESH' for v in o.data.vertices]
    check('Symmetry: the Live mesh on both sides', xs and abs(max(xs) + min(xs)) < 1e-4 and max(xs) > 0.9, (min(xs, default=0), max(xs, default=0)))
    assert bpy.ops.hairmesh.convert() == {'FINISHED'}
    _root, P = state(); d = P.items[P.conv['entries'][0]].data
    check('Symmetry: Convert, closed on both sides', mesh_faults(d) == (0, 0, []) and min(p.x for p in d.pos) < -0.9 and max(p.x for p in d.pos) > 0.9, mesh_faults(d))
    bpy.ops.hairmesh.cancel_conversion()
    m('blender.select').store(bpy.context.scene.hairmesh, m('core.selection').Selection([g.id], []))
    assert bpy.ops.hairmesh.apply_symmetry() == {'FINISHED'}
    _root, P = state(); ts = P.tubes(); m('core.curves').rebuild_dirty(P)
    lows = [above(P, (q for ring in rings(P, t) for q in ring)) for t in ts]
    check('Symmetry applied: two strands, both out of the head', len(ts) == 2 and min(lows) > 0 and abs(lows[0] - lows[1]) < 1e-3, lows)


def test_no_head():
    """no head: the profile is not turned, and the strand is made"""
    bpy.ops.wm.read_homefile(use_empty=True)
    assert bpy.ops.hairmesh.new_project(name='Bare', use_head=False) == {'FINISHED'}
    bpy.context.scene.hairmesh.draw_mode = 'STRAND'
    r, _c, t = draw(normals=[None] * 61)
    check('no head: a strand with no turn', r == {'FINISHED'} and [t.p[k] for k in ('rot0', 'rot1', 'rot2')] == [0, 0, 0], r)


def main():
    tmp = tempfile.mkdtemp(prefix='hm_stranddraw_')
    pr = bpy.context.preferences
    pr.use_preferences_save = False
    try:
        shutil.copytree(SRC, os.path.join(tmp, 'repo', 'hairmesh'), ignore=shutil.ignore_patterns('__pycache__'))
        repo = pr.extensions.repos.new(name=REPO, module=REPO, custom_directory=os.path.join(tmp, 'repo'), source='USER')
        repo.use_custom_directory = True
        bpy.ops.preferences.addon_enable(module=MODULE)
        for fn, *args in ((test_every_preset,), (test_selection_and_group,), (test_picked_preset,), (test_saved_preset,), (test_reopen, tmp),
                          (test_nothing_half_made,), (test_symmetry,), (test_no_head,)):
            try:
                fn(*args)
            except Exception:
                check(f'{fn.__name__} ran', False, traceback.format_exc())
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    bad = [n for ok, n in RESULTS if not ok]
    print(f'SUMMARY pass {len(RESULTS) - len(bad)} / fail {len(bad)}', bad, flush=True)
    if bad or not RESULTS:
        sys.exit(1)


if __name__ == '__main__':
    main()
