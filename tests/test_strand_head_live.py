# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.45: Draw > Strand on heads as files bring them: every face there twice, the second time
# turned, so that the closest face looks in or out by chance, also as triangles cut the other way; inside out; few faces; the
# shell of an outline; an open neck; parts that go through each other; another head in the same project. pick.head_outward
# on every face, then strokes through the operator (without bpy: test_strand_stroke.py). Needs bpy, no window.
# Blender 5.3.0 only, with a temporary BLENDER_USER_RESOURCES:
#   "<Blender 5.3>/blender.exe" -b --factory-startup --python-exit-code 1 --python tests/test_strand_head_live.py
import sys
sys.dont_write_bytecode = True
import importlib
import json
import math
import os
import shutil
import tempfile
import traceback

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('HM_SRC') or os.path.join(os.path.dirname(HERE), 'hairmesh')
REPO = 'strand_head_test'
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


def ball(n, rows, size=1.0, turned=False, neck=1.0, rough=0.0, at=(0, 0, 0), cut=None):
    """a ball of quads, z up: `turned` inside out, open under -`neck`, its corners moved in and out by `rough`; `cut` 0 or 1:
    of triangles, the quads cut along the one or the other diagonal"""
    vs = [(0, 0, size)] + [(size * math.sin(b) * math.cos(a), size * math.sin(b) * math.sin(a), size * math.cos(b))
                           for b in (math.pi * j / rows for j in range(1, rows)) for a in (2 * math.pi * i / n for i in range(n))] + [(0, 0, -size)]
    k = lambda j, i: 1 + (j - 1) * n + i % n                        # noqa: E731
    fs = [(0, k(1, i), k(1, i + 1)) for i in range(n)] + [(len(vs) - 1, k(rows - 1, i + 1), k(rows - 1, i)) for i in range(n)]
    fs += [(k(j, i), k(j + 1, i), k(j + 1, i + 1), k(j, i + 1)) for j in range(1, rows - 1) for i in range(n)]
    fs = [f for f in fs if neck >= 1 or min(vs[i][2] for i in f) >= -neck * size]
    if cut is not None:
        fs = [t for f in fs for t in ([f] if len(f) == 3 else [(f[cut], f[cut + 1], f[cut + 2]), (f[cut], f[cut + 2], f[(cut + 3) % 4])])]
    vs = [tuple(x * (1 + rough * math.sin(977 * i)) + d for x, d in zip(v, at)) for i, v in enumerate(vs)]
    return vs, [f[::-1] for f in fs] if turned else fs


BALL = {'n': 48, 'rows': 24}; TURNED = {**BALL, 'turned': True}; LOW = {'n': 12, 'rows': 6}; NECK = {'neck': 0.8}; ROUGH = {'rough': 0.002}
# name: the layers of the head, the first is the skin
HEADS = {'one side': (BALL,),
         'two sides': (BALL, TURNED),
         'two sides, uneven quads': ({**BALL, **ROUGH}, {**TURNED, **ROUGH}),   # (the quads of the two sides are cut the other way)
         'two sides of triangles, cut the other way': ({**BALL, **ROUGH, 'cut': 0}, {**TURNED, **ROUGH, 'cut': 1}),
         'few faces, two sides': (LOW, {**LOW, 'turned': True}),
         'few faces, two sides of triangles, cut the other way': ({**LOW, 'rough': 0.02, 'cut': 0}, {**LOW, 'rough': 0.02, 'turned': True, 'cut': 1}),
         'an open neck, two sides': ({**BALL, **NECK}, {**TURNED, **NECK}),
         **{f'the shell of an outline, {k}': (BALL, {**TURNED, 'size': k}) for k in (1.005, 1.01, 1.02, 1.05)},
         'two sides and a shell': (BALL, TURNED, {**TURNED, 'size': 1.02})}
# these for the sides of the faces alone
PARTS = {'inside out': (TURNED,),
         'two sides, quads and triangles cut the other way': ({**BALL, **ROUGH}, {**TURNED, **ROUGH, 'cut': 1}),
         'few faces, inside out': ({**LOW, 'turned': True},),
         'an open neck, inside out': ({**TURNED, 'neck': 0.5},),
         'a thick shell, both ways': (BALL, {**TURNED, 'size': 1.05}, {**BALL, 'size': 1.06}),
         'ears and an eye in the skin': (BALL, {**LOW, 'size': 0.25, 'at': (1, 0, 0)}, {**LOW, 'size': 0.25, 'at': (-1, 0, 0), 'turned': True}, {**LOW, 'size': 0.3, 'at': (0, -0.75, 0)})}


def mesh(vs, fs):
    """a new mesh object, the active one"""
    me = bpy.data.meshes.new('Head'); me.from_pydata(vs, [], fs); me.update()
    o = bpy.data.objects.new('Head', me); bpy.context.scene.collection.objects.link(o)
    bpy.context.view_layer.objects.active = o; o.select_set(True)


def joined(layers):
    vs, fs = [], []
    for layer in layers:
        v, f = ball(**layer)
        fs += [[i + len(vs) for i in q] for q in f]; vs += v
    return vs, fs


def scene(layers):
    bpy.ops.wm.read_homefile(use_empty=True)
    mesh(*joined(layers))
    assert bpy.ops.hairmesh.new_project(name='Strands', use_head=True) == {'FINISHED'}
    hm = bpy.context.scene.hairmesh
    hm.subtool = 'DRAW'; hm.draw_mode = 'STRAND'
    return state()


def test_sides(name, layers):
    """from the middle of every triangle, and a little to both sides of it: the normal looks away from the middle of its ball"""
    _root, P = scene(layers); near = m('blender.pick').head_outward(P); V3 = m('core.vec3').V3
    wrong = []; n = 0
    for j, layer in enumerate(layers):
        vs, fs = ball(**layer); vs = [V3(x, z, -y) for x, y, z in vs]; x, y, z = layer.get('at', (0, 0, 0)); mid = V3(x, z, -y)
        for f in fs:
            for k in range(1, len(f) - 1):
                q = vs[f[0]].clone().add(vs[f[k]]).add(vs[f[k + 1]]).multiplyScalar(1 / 3)
                out = q.clone().sub(mid).normalize()
                for off in (0, 5e-4, -5e-4):
                    n += 1; h = near(q.clone().addScaledVector(out, off))
                    if h is None or abs(h[1].length() - 1) > 1e-4 or h[1].dot(out) < 0.5 and h[0].distanceTo(q) < 1e-3:
                        wrong.append((j, f, k, off))
    check(f'{name}: every face knows its outer side', n and not wrong, f'{len(wrong)} wrong of {n} {wrong[:3]}')


def test_card():
    """a face with nothing behind it looks away from the head, whatever way it is turned; alone, as it is"""
    V3 = m('core.vec3').V3
    for turned in (False, True):
        for alone in (False, True):
            bpy.ops.wm.read_homefile(use_empty=True)
            vs, fs = ([], []) if alone else ball(**BALL)
            i = len(vs); vs = vs + [(-0.2, -1.1, -0.2), (0.2, -1.1, -0.2), (0.2, -1.1, 0.2), (-0.2, -1.1, 0.2)]   # (out to -y, the front)
            mesh(vs, fs + [[i + k for k in ((3, 2, 1, 0) if turned else (0, 1, 2, 3))]])
            bpy.ops.hairmesh.new_project(name='Strands', use_head=True); P = state()[1]; S = P.S.scale
            tm = m('core.edit').head_trimesh(P); q = tm.pos[-4].clone().lerp(tm.pos[-2], 0.3)
            n = m('blender.pick').head_outward(P)(q)[1]
            check(f'a card {"alone" if alone else "before the head"}{", turned" if turned else ""}', n.z * (-1 if alone and turned else 1) > 0.99, f'{n.toArray()} size {S:.2f}')


def test_once():
    """only the second of two layers is left out: a surface there once stays whole, and so does a small tetrahedron, whose four
    triangles are those of a quad cut both ways"""
    PK = m('blender.pick'); E = m('core.edit'); V3 = m('core.vec3').V3
    of = lambda P: (len(PK._Outward(E.head_trimesh(P)).tris), len(E.head_trimesh(P).index) // 3)   # noqa: E731
    for name, layers in {**HEADS, **PARTS}.items():
        kept, n = of(scene(layers)[1])
        want = n * 2 / 3 if name == 'two sides and a shell' else n / 2 if 'two sides' in name else n
        check(f'{name}: every face once', kept == want, f'{kept} of {n} triangles')
    bpy.ops.wm.read_homefile(use_empty=True)                        # a strip one quad wide: its rims are edges of two triangles as well
    quads = [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(6)]
    mesh([(0.2 * i, 0.004 * math.sin(5 * i + 2 * j), 0.2 * j * (1 + 0.5 * (i % 2))) for i in range(7) for j in (0, 1)],
         [t for a, b, c, d in quads for t in ((a, b, c), (a, c, d), (d, c, b), (d, b, a))])
    bpy.ops.hairmesh.new_project(name='Strands', use_head=True); P = state()[1]
    kept = PK._Outward(E.head_trimesh(P)).tris
    check('a strip, two sides cut the other way: one of them', len(kept) == 12 and all(len({*q} & {*t}) == 3 for q, t in zip(quads, kept[::2])), kept)
    r = 0.03
    for what, h, more in (('a tetrahedron', r * math.sqrt(2), ()), ('a flat tetrahedron', 0.3 * r, ()), ('a flat tetrahedron at the edge of a card', 0.7 * r, ((0, 1, 4),))):
        for turned in (False, True):
            bpy.ops.wm.read_homefile(use_empty=True)
            vs, fs = joined(HEADS['two sides of triangles, cut the other way']); i = len(vs); y = -1.2   # (before the face, its two diagonals `h` apart)
            tet = [(-r, y, 0), (0, y - h, -r), (r, y, 0), (0, y - h, r)]
            faces = [(0, 1, 2), (0, 2, 3), (0, 3, 1), (1, 3, 2)]
            mesh(vs + tet + [(-3 * r, y, -3 * r)], fs + [[i + k for k in (f[::-1] if turned else f)] for f in faces + list(more)])
            bpy.ops.hairmesh.new_project(name='Strands', use_head=True); P = state()[1]; near = PK.head_outward(P)
            q = [V3(x, z, -y) for x, y, z in tet]; mid = q[0].clone().add(q[1]).add(q[2]).add(q[3]).multiplyScalar(0.25); low = 1
            for f in faces:
                c = q[f[0]].clone().add(q[f[1]]).add(q[f[2]]).multiplyScalar(1 / 3); p, n = near(c)
                low = min(low, n.dot(c.clone().sub(mid).normalize()) if p.distanceTo(c) < 1e-4 else -1)
            kept, n = of(P)
            check(f'{what}{", turned" if turned else ""}: all of it, looking out', kept == n - len(fs) / 2 and low > 0, f'{kept} of {n} triangles, {low:.2f}')


def test_other_head():
    """another head in the same project: its own places and sides, not those of the head before"""
    V3 = m('core.vec3').V3; outward = m('blender.pick').head_outward
    root, P = scene((BALL,)); at = V3(0.3, 0.4, 3)
    for size, turned in ((2, True), (0.5, False), (1, True)):
        was = outward(P)(at)
        bpy.context.view_layer.objects.active = None; mesh(*ball(**BALL, size=size, turned=turned))
        done = bpy.ops.hairmesh.set_head(); now, P = state(); p, n = outward(P)(at)
        check(f'the head replaced by one of size {size}{", turned" if turned else ""}', done == {'FINISHED'} and now == root
              and abs(p.length() - size) < 0.01 * size and abs(was[0].length() - size) > 0.3 and n.dot(p) > 0.9 * size,
              f'{was[0].length():.3f} -> {p.length():.3f}, out {n.dot(p) / size:.3f}')


# ---------------- the strokes: directions from the middle of the head, in the model space (y up, z to the front) ----------------

def polar(f, n=61):
    return [(math.sin(a) * math.sin(b), math.cos(a), math.sin(a) * math.cos(b)) for a, b in (f(i / (n - 1)) for i in range(n))]


STROKES = {'down': polar(lambda u: (0.3 + 1.6 * u, 2.6 + 0.2 * math.sin(3 * u))), 'crown': [(-0.1 + 0.9 * i / 60, 0.8, 0.55) for i in range(61)],
           'bangs': polar(lambda u: (0.35 + 1.1 * u, 0.1 + 0.5 * u * u)), 'side': polar(lambda u: (0.5 + 1.2 * u, 1.4 + 0.1 * u))}


class Skin:
    """the skin of the head alone, for the tests: not what the add-on asks"""
    def __init__(self, layer):
        from mathutils.bvhtree import BVHTree
        vs, fs = ball(**layer)
        self.bvh = BVHTree.FromPolygons([(x, z, -y) for x, y, z in vs], fs)   # (Blender's space to the model's)

    def height(self, p):
        """of p over the skin, along the way from the middle"""
        from mathutils import Vector
        v = Vector((p.x, p.y, p.z))
        return v.length - self.bvh.ray_cast(Vector(), v.normalized())[3]

    def gap(self, p):
        from mathutils import Vector
        return self.bvh.find_nearest(Vector((p.x, p.y, p.z)))[3]


def drawn(P, dirs):
    """the stroke as the drag gives it: the hits of rays on the head"""
    FH = m('core.freehand'); V3 = m('core.vec3').V3; Ray = m('core.raycast').Ray
    pts, ns = [], []
    for d in dirs:
        d = V3(*d).normalize()
        p, n = FH.headHit(P, Ray(d.clone().multiplyScalar(5), d.clone().multiplyScalar(-1)))
        pts.append(p.toArray()); ns.append(n.toArray())
    return pts, ns


def middle(ring):
    return m('core.vec3').V3(*(sum(getattr(q, k) for q in ring) / len(ring) for k in 'xyz'))


def test_head(name, layers):
    SP = m('core.strand_presets'); V3 = m('core.vec3').V3; TB = m('core.tube')
    _root, P = scene(layers); skin = Skin(layers[0]); size = P.S.scale; out = outer_side()
    nearest = m('blender.pick').head_nearest(P)                    # (its normals are the file's)
    turned = 0; n = 0
    for dirs in STROKES.values():
        for d in dirs:
            p = V3(*d).normalize().multiplyScalar(1.02); n += 1
            turned += nearest(p)[1].dot(p) < 0
    if 'two sides' in name:
        check(f'{name}: the closest face does look in now and then', turned > n / 10, f'{turned} of {n}')
    inside = 0; total = 0; gap = 0; jump = 0; tilt = 0; back = 0; low = math.inf; failed = []
    for preset in SP.BUILTINS:
        for stroke, dirs in STROKES.items():
            pts, ns = drawn(P, dirs)
            had = set(P.items)
            r = bpy.ops.hairmesh.draw_curve('EXEC_DEFAULT', True, stroke_json=json.dumps(
                {'mode': 'STRAND', 'pts': pts, 'normals': ns, 'radius': R, 'preset': SP.PREFIX + preset['name']}))
            _root, P = state(); m('core.curves').rebuild_dirty(P)
            t = next((P.items[i] for i in P.items if i not in had and P.items[i].type == 'tube'), None)
            if r != {'FINISHED'} or t is None:
                failed.append((preset['name'], stroke, r)); continue
            rings = TB.tubeRings(P, t, P.items[t.src], 65)
            hs = [skin.height(q) for ring in rings for q in ring]
            inside += sum(h < 0 for h in hs); total += len(hs); low = min(low, *hs)
            ring = rings[0]
            gap = max(gap, min(skin.gap(ring[j - 1].clone().lerp(q, k / 16)) for j, q in enumerate(ring) for k in range(16)))
            jump = max(jump, abs(t.p['rot1'] - t.p['rot0']), abs(t.p['rot2'] - t.p['rot1']))
            prof = preset['profs'][0]                               # the outer side of every ring, by its points alone
            a = min(range(len(prof)), key=lambda j: prof[j][0]); b = max(range(len(prof)), key=lambda j: prof[j][0])
            for i in range(1, 60):
                x = rings[i][b].clone().sub(rings[i][a]); way = middle(rings[i + 1]).sub(middle(rings[i - 1]))
                tilt = max(tilt, abs(90 - math.degrees(x.angleTo(rings[i][a].clone().lerp(rings[i][b], 0.5)))),
                           0 if V3().crossVectors(way, x).dot(middle(rings[i])) * out > 0 else 180)
        if stroke == 'side' and t is not None:                      # Save: the rotation counted from the head again, that is none
            ap = bpy.context.preferences.addons[MODULE].preferences; ap.strand_presets = ''
            bpy.context.scene.hairmesh.sel_curves = json.dumps([t.id])
            bpy.ops.hairmesh.save_strand_preset('EXEC_DEFAULT', True, name='Mine')
            q = next((q for q in m('blender.prefs').strand_presets() if q['name'] == 'Mine'), None)
            back = max(back, 360 if q is None else max(abs(math.remainder(q['p'][k], 360)) for k in SP._ROT))
    few = 'few' in name
    check(f'{name}: a strand for every stroke', not failed, failed)
    check(f'{name}: 0.5 % of the points in the head at the most', total and inside / total <= 0.005, f'{100 * inside / max(total, 1):.2f} %, the lowest {low:.4f}')
    check(f'{name}: the root no farther than 2 x Distance from Head', gap <= 2 * 0.012 * size, f'{gap / (0.012 * size):.2f} x')
    check(f'{name}: the outer side out, all along', tilt < (25 if few else 8), f'{tilt:.1f} degrees')
    check(f'{name}: saved as a preset, no rotation of its own', back < 1e-3, f'{back:.6f} degrees')
    check(f'{name}: the rotation does not jump', jump < 60, f'{jump:.1f} degrees')


def test_apply(name, layers):
    """Freehand with Distance from Head 0, then Apply Strand Preset: the curve is on the head or a little in it"""
    SP = m('core.strand_presets'); TB = m('core.tube'); V3 = m('core.vec3').V3; worst = []
    scene(layers); hm = bpy.context.scene.hairmesh; hm.draw_mode = 'FREEHAND'; out = outer_side()
    for distance in (0, 0.1, 1.2):
        for simplify in (0, 0.4):
            hm.draw_distance = distance; hm.draw_simplify = simplify
            for stroke, dirs in STROKES.items():
                P = state()[1]; pts, ns = drawn(P, dirs); had = set(P.items)
                bpy.ops.hairmesh.draw_curve('EXEC_DEFAULT', True, stroke_json=json.dumps({'pts': pts, 'normals': ns}))
                P = state()[1]; c = next(P.items[i] for i in P.items if i not in had and P.items[i].type == 'curve')
                hm.sel_curves = json.dumps([c.id])
                bpy.ops.hairmesh.apply_strand_preset('EXEC_DEFAULT', True, name=SP.PREFIX + 'Ridge Lock')
                P = state()[1]; t = next(x for x in P.tubes() if x.src == c.id); rings = TB.tubeRings(P, t, P.items[c.id], 33)
                for i in range(1, 31):                              # (Ridge Lock: 0 and 1 are the flat inner side)
                    way = middle(rings[i + 1]).sub(middle(rings[i - 1])); x = rings[i][1].clone().sub(rings[i][0])
                    n = V3().crossVectors(way, x).multiplyScalar(out)
                    worst.append((math.degrees(n.angleTo(middle(rings[i]))), distance, simplify, stroke))
    check(f'{name}: Freehand, then Apply: the outer side out', worst and max(worst)[0] < (30 if 'few' in name else 12), max(worst))


def outer_side():
    """the sign of (the way of a lock) x (its section's +x) along its section's +y, on a plain curve (tube.py: x goes along
    the frame's B, y along N)"""
    TB = m('core.tube'); E = m('core.edit'); V3 = m('core.vec3').V3
    P = E.new_project(); g = E.addItem(P, 'group', None); c = E.makeCurve(P, g.id)
    c.anchors = [E.newAnchor(P, V3(0, -i, 0)) for i in range(3)]; m('core.curves').rebuild_dirty(P)
    f = TB.sweepFrames(P, c, 3)[1]
    return 1 if V3().crossVectors(f.T, f.B).dot(f.N) > 0 else -1


def main():
    tmp = tempfile.mkdtemp(prefix='hm_strandhead_')
    pr = bpy.context.preferences
    pr.use_preferences_save = False
    try:
        shutil.copytree(SRC, os.path.join(tmp, 'repo', 'hairmesh'), ignore=shutil.ignore_patterns('__pycache__'))
        repo = pr.extensions.repos.new(name=REPO, module=REPO, custom_directory=os.path.join(tmp, 'repo'), source='USER')
        repo.use_custom_directory = True
        bpy.ops.preferences.addon_enable(module=MODULE)
        runs = [(test_sides, a) for a in {**HEADS, **PARTS}.items()] + [(test_card, ()), (test_once, ()), (test_other_head, ())]
        runs += [(f, a) for a in HEADS.items() for f in (test_head, test_apply)]
        for f, a in runs:
            try:
                f(*a)
            except Exception:
                check(f'{f.__name__} {a[:1]} ran', False, traceback.format_exc())
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    bad = [n for ok, n in RESULTS if not ok]
    print(f'SUMMARY pass {len(RESULTS) - len(bad)} / fail {len(bad)}', bad, flush=True)
    if bad or not RESULTS:
        sys.exit(1)


if __name__ == '__main__':
    main()
