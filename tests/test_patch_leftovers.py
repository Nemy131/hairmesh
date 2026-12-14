# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.24: Patch review regressions.
import json
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import edit, edit as ED0, hairmesh_io as IO, migrate as MG, patches as PT, walls as WL   # noqa: E402
from hairmesh.core.vec3 import V3                                   # noqa: E402


def check(name, ok, detail=None):
    if not ok:
        raise AssertionError(f"{name} {detail!r}" if detail is not None else name)
    print('PASS', name, flush=True)


def square(n=2):
    P = edit.new_project()
    return P, square_into(P, n)


def square_into(P, n=3):
    corners = [edit.newAnchor(P, V3(x, 1.5, z)) for x, z in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    cs = []
    for a, b in zip(corners, corners[1:] + corners[:1]):
        c = edit.makeCurve(P, None)
        middle = [edit.newAnchor(P, a.pos.clone().lerp(b.pos, i / (n - 1))) for i in range(1, n - 1)]
        c.anchors = [a, *middle, b]; c.dirty = True
        cs.append(c)
    return cs


# fork.20 reference for traversal order, ties and pruning.
def recursiveLoop(P, cs):
    """the loop search of fillHole (hair-modeler.clean.html:4299), taken out of it as it was (fork.13) so a Patch
    (core/patches.py) finds its boundary the same way: the shortest simple closed loop along the segments of the curves
    `cs` (each with 2+ anchors) that uses every one of them. Returns (Pth, V) — the loop's anchors and V[i], the curve
    from Pth[i] to Pth[i + 1] (the last back to Pth[0]) — or None when there is none."""
    adj = {}                                                        # anchor -> [{to, c}], a Map keyed by the Anchor itself

    def add(a, b, c):
        adj.setdefault(a, []).append({'to': b, 'c': c})
    for c in cs:
        for k in range(len(c.anchors) - 1):
            add(c.anchors[k], c.anchors[k + 1], c); add(c.anchors[k + 1], c.anchors[k], c)

    def ln(a, b):
        return a.pos.distanceTo(b.pos)
    best = None; count = 0; steps = 0

    # every simple cycle (bounded search): anchors path + the curve of each step
    def dfs(start, path, via, L):
        nonlocal best, count, steps
        if count > 20000:
            return
        steps += 1
        if steps > 300000 or (best is not None and L >= best['L']):
            return
        v = path[len(path) - 1]
        for e in adj.get(v, []):
            to = e['to']; c = e['c']
            if len(path) > 1 and to is path[len(path) - 2] and c is via[len(via) - 1]:
                continue
            L2 = L + ln(v, to)
            if to is start and len(path) >= 3:
                count += 1
                cv = set(via); cv.add(c)
                if all(x in cv for x in cs) and (best is None or L2 < best['L']):
                    best = {'path': list(path), 'via': [*via, c], 'L': L2}
                continue
            if to in path:
                continue
            path.append(to); via.append(c); dfs(start, path, via, L2); path.pop(); via.pop()
    for s in dict.fromkeys(a for c in cs for a in c.anchors):
        dfs(s, [s], [], 0)
    if best is None:
        return None
    return best['path'], best['via']


for n in (2, 3, 6):
    P, cs = square(n)
    cs[1].anchors.reverse()
    check(f'X14: same path and curves ({n})', WL.findLoop(P, cs) == recursiveLoop(P, cs))
    check(f'X14: open chain ({n})', WL.findLoop(P, cs[:-1]) == recursiveLoop(P, cs[:-1]))

P, cs = square(260)
loop = WL.findLoop(P, cs)
check('X14: long square', loop is not None and len(loop[0]) == 4 * 259)
pt, msg = PT.makePatch(P, cs, rows=2, cols=2)
check('X14: long square makes a patch', pt is not None and msg is None)


def savedPatch(P):
    data = json.loads(IO.project_file_text(P))
    return data, next(o for o in data['items'] if o['type'] == 'patch')


def rejects(P, key, value):
    data, rec = savedPatch(P)
    rec[key] = value
    try:
        IO.load_project_text(json.dumps(data))
    except IO.ProjectFormatError as e:
        return key in str(e)
    return False


P, cs = square()
pt, msg = PT.makePatch(P, cs, rows=2, cols=2)
pt.dirty = False
rev = P.rev
for v in (1e308, float('nan'), float('inf'), -float('inf'), -1.01, 1.01, -1e308):
    check(f'X15: reject edit {v}', PT.setPatchProp(P, pt, 'bulge', v) == PT.BAD_BULGE
          and pt.bulge == 0 and not pt.dirty and P.rev == rev)
for v in (float('nan'), float('inf'), -float('inf')):
    check(f'X15: reject saved bulge {v}', rejects(P, 'bulge', v))
for v, want in ((1e308, 1.0), (1.01, 1.0), (-1.01, -1.0), (-1e308, -1.0), (0.5, 0.5)):
    data, rec = savedPatch(P)
    rec['bulge'] = v
    got = IO.load_project_text(json.dumps(data)).items[pt.id].bulge
    check(f'X15: saved bulge {v} opens clamped to {want}', got == want and type(got) is float)
for v in (-1.0, 1.0):
    check(f'X15: allow limit {v}', PT.setPatchProp(P, pt, 'bulge', v) is None and pt.bulge == v)
    loaded = IO.load_project_text(IO.project_file_text(P))
    check(f'X15: load and build limit {v}', loaded.items[pt.id].bulge == v and PT.patchData(loaded, loaded.items[pt.id]) is not None)
pt.bulge = 1e308
check('X15: invalid in-memory bulge produces no mesh', PT.patchData(P, pt) is None)
# a bulge in range whose displacement leaves single precision: no mesh rather than infinite vertices
P2 = ED0.new_project()
big = [ED0.newAnchor(P2, V3(x * 3e38, 0, z * 3e38)) for x, z in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
bcs = []
for a, b in zip(big, big[1:] + big[:1]):
    c = ED0.makeCurve(P2, None); c.anchors = [a, b]; c.dirty = True; bcs.append(c)
bpt, msg = PT.makePatch(P2, bcs, rows=2, cols=2)
check('X15: huge patch builds flat', bpt is not None and PT.patchData(P2, bpt) is not None)
bpt.bulge = 1.0
check('X15: overflowing displacement produces no mesh', PT.patchData(P2, bpt) is None)


# R7: match / flip are bools (or 0 / 1) in a file; anything else is a ProjectFormatError.
P, cs = square()
pt, msg = PT.makePatch(P, cs, rows=2, cols=2)
for key in ('match', 'flip'):
    for v in (None, 'false', 'true', 2, 0.5, [], {}):
        check(f'R7: reject {key} {v!r}', rejects(P, key, v))
for key, v, want in (('match', 0, False), ('match', 1, True), ('flip', 1, True), ('flip', False, False), ('match', True, True)):
    data, rec = savedPatch(P)
    rec[key] = v
    got = getattr(IO.load_project_text(json.dumps(data)).items[pt.id], key)
    check(f'R7: accept {key} {v!r}', got is want)
data, rec = savedPatch(P)
rec.pop('match', None); rec.pop('flip', None)
loaded = IO.load_project_text(json.dumps(data)).items[pt.id]
check('R7: absent match / flip keep their defaults', loaded.match is True and loaded.flip is False)


# X16: a duplicated converted mesh keeps its source patches (and crowns) like its source walls.
from hairmesh.core import duplicate as DP, edit as ED, model as M, weld as WD   # noqa: E402

P, cs = square()
pt, msg = PT.makePatch(P, cs, rows=2, cols=2)
mesh = ED.addItem(P, 'mesh', None, {'data': M.MeshData(pos=[V3(0, 0, 0), V3(1, 0, 0), V3(0, 1, 0)], faces=[[0, 1, 2]]),
                                    'pending': False, 'srcSurfs': [77], 'srcCrowns': [78], 'srcPatches': [pt.id]})
made, new_sel, _ = DP.duplicateSelection(P, [mesh.id], [])
copies = [it for it in P.items.values() if it.type == 'mesh' and it is not mesh]
check('X16: duplicate keeps srcPatches', len(copies) == 1 and copies[0].srcPatches == [pt.id]
      and copies[0].srcSurfs == [77] and copies[0].srcCrowns == [78] and copies[0].srcPatches is not mesh.srcPatches)


# X11: without a head the frame is refitted on load; a saved patch keeps its winding and bulge side.
def positions(P, pt):
    d = PT.patchData(P, pt)
    return [(round(p.x, 9), round(p.y, 9), round(p.z, 9)) for p in d.pos], [list(f) for f in d.faces]


P, cs = square(3)
check('X11: test project has no head', P.head is None)
pt, msg = PT.makePatch(P, cs, rows=2, cols=2)
check('X11: patch made without a head stores its centre', pt.orient == [P.S.center.x, P.S.center.y, P.S.center.z])
PT.setPatchProp(P, pt, 'bulge', 0.25)
before = positions(P, pt)
text = IO.project_file_text(P)
loaded = IO.load_project_text(text)
lp = loaded.items[pt.id]
check('X11: the frame really moved on load', loaded.S.center.toArray() != P.S.center.toArray())
check('X11: same vertices and winding after save / load', positions(loaded, lp) == before)
check('X11: second save is identical', IO.project_file_text(loaded) == text)
mid = max(before[0], key=lambda p: abs(p[1] - 1.5))
check('X11: bulge moved the interior off the plane', abs(mid[1] - 1.5) > 0.1)
# an older file (no orient) is pinned to the centre it opens with, so the next reload keeps it
data, rec = savedPatch(P)
rec.pop('orient')
old = IO.load_project_text(json.dumps(data))
check('X11: older file gets the opening centre', old.items[pt.id].orient == old.S.center.toArray())
first = positions(old, old.items[pt.id])
for a in old.anchors.values():
    a.pos.x += 0.5                                                  # (the box, so the refitted centre, moves)
for c in old.curves():
    c.dirty = True
again = IO.load_project_text(IO.project_file_text(old))
check('X11: older file stable on the next reload', again.S.center.toArray() != old.S.center.toArray()
      and positions(again, again.items[pt.id])[1] == first[1])
# a bad orient in a file is a format error
for v in ('x', [1, 2], [1, 2, float('nan')], [1, True, 2]):
    check(f'X11: reject orient {v!r}', rejects(P, 'orient', v))


# X13: welding middle anchors of two opposite sides pinches the loop: the patch is removed, as other broken patches.
P, cs = square(3)
pt, msg = PT.makePatch(P, cs, rows=2, cols=2)
check('X13: patch valid and editable before weld', PT.validPatch(P, pt) and PT.patchLoop(P, pt) is not None)
WD.weldInto(P, cs[0].anchors[1], cs[2].anchors[1])
check('X13: pinched patch removed on weld', pt.id not in P.items)
check('X13: validPatch agrees with patchLoop', all(PT.validPatch(P, p) == (PT.patchLoop(P, p) is not None) for p in P.patches()))
P, cs = square(3)
pt, msg = PT.makePatch(P, cs, rows=2, cols=2)
pinched = M.Patch(id=0, type='patch', name='', sides=[dict(sd) for sd in pt.sides], rows=2, cols=2)
for c in cs:                                                        # (the same pinch, without the weld cleaning it up)
    c.anchors = [cs[0].anchors[1] if a is cs[2].anchors[1] else a for a in c.anchors]
check('X13: validPatch rejects a pinched loop', not PT.validPatch(P, pinched) and PT.patchLoop(P, pinched) is None)

# X11 (review M1): a patch brought in by Migrate into a project without a head keeps the centre it gets there.
S = edit.new_project()
scs = square_into(S)
far = edit.makeCurve(S, None); far.anchors = [edit.newAnchor(S, V3(0, -8, 0)), edit.newAnchor(S, V3(0.5, -8, 0))]; far.dirty = True
spt, msg = PT.makePatch(S, scs, rows=2, cols=2); PT.setPatchProp(S, spt, 'bulge', 0.25)
data = json.loads(IO.project_file_text(S))
for o in data['items']:
    o.pop('orient', None)                                           # (as a file made before fork.24)
T = edit.new_project()
r = MG.migrateData(T, data, 'src', wrap=False)
tp = next(iter(T.patches()))
check('X11: migrated patch gets the current centre', r.ok and tp.orient == T.S.center.toArray())
first = positions(T, tp)
for c in T.curves():
    if len(c.anchors) == 2:
        for a in c.anchors:
            a.pos.y = 12                                            # (the refitted frame on the next open moves)
        c.dirty = True
L = IO.load_project_text(IO.project_file_text(T))
check('X11: migrated patch stable on reopen', L.S.center.toArray() != T.S.center.toArray()
      and positions(L, next(iter(L.patches())))[1] == first[1]
      and positions(L, next(iter(L.patches())))[0] == first[0])
# a session's own text (load=False, undo / redo) is not pinned to the refitted frame; session._parse pins it later
data = json.loads(IO.project_file_text(T))
for o in data['items']:
    o.pop('orient', None)
U = IO.project_from_dict(data, 'x', strip=(), load=False)
check('X11: load=False leaves orient to the session', all(p.orient is None for p in U.patches()))
IO.pinOrient(U)
check('X11: pinOrient uses the frame it is given', all(p.orient == U.S.center.toArray() for p in U.patches()))

# Final review 1: a copied group of patches only keeps its mesh when the original group is converted again.
from hairmesh.core import conversion as CNV, groups as GR, symmetry as SYM   # noqa: E402

P = edit.new_project()
g = GR.createGroup(P, None, 'Patches')
gcs = square_into(P)
for c in gcs:
    c.parent = g.id
P.childrenOf(None)[:] = [i for i in P.childrenOf(None) if i not in {c.id for c in gcs}]
P.childrenOf(g.id).extend(c.id for c in gcs)
gpt, msg = PT.makePatch(P, gcs, rows=2, cols=2)
m0 = ED.addItem(P, 'mesh', g.id, {'data': M.MeshData(pos=[V3(0, 0, 0), V3(1, 0, 0), V3(0, 1, 0)], faces=[[0, 1, 2]]),
                                  'pending': False, 'srcSurfs': [], 'srcPatches': [gpt.id]})
DP.duplicateSelection(P, [g.id], [])
m1 = next(it for it in P.items.values() if it.type == 'mesh' and it is not m0)
pend = ED.addItem(P, 'mesh', g.id, {'data': None, 'pending': True, 'srcSurfs': [], 'srcPatches': [gpt.id]})
check('Final 1: the copy is not converted here', m1.parent != g.id and m1.srcPatches == [gpt.id] and not CNV.convertedHere(P, m1))
check('Final 1: reconverting the original replaces only its own mesh',
      CNV.replacedBy(P, m0, [pend.id]) and not CNV.replacedBy(P, m1, [pend.id]))
check('Final 1: the original mesh is converted here', CNV.convertedHere(P, m0))
# its patch (with its curves) moved to another group, a broken patch left behind: that group's conversion replaces it
P = edit.new_project()
g = GR.createGroup(P, None, 'G'); h = GR.createGroup(P, None, 'H')
q1cs = square_into(P); q2cs = square_into(P)
for c in [*q1cs, *q2cs]:
    c.parent = g.id
P.childrenOf(None)[:] = [i for i in P.childrenOf(None) if P.items[i].type == 'group']
P.childrenOf(g.id).extend(c.id for c in [*q1cs, *q2cs])
q1, _ = PT.makePatch(P, q1cs, rows=2, cols=2); q2, _ = PT.makePatch(P, q2cs, rows=2, cols=2)
q2.rows = 0                                                         # (broken: never converted)
mg = ED.addItem(P, 'mesh', g.id, {'data': None, 'pending': False, 'srcSurfs': [], 'srcPatches': [q1.id]})
for it in (q1, *q1cs):
    P.childrenOf(g.id).remove(it.id); it.parent = h.id; P.childrenOf(h.id).append(it.id)
ph = ED.addItem(P, 'mesh', h.id, {'data': None, 'pending': True, 'srcSurfs': [], 'srcPatches': [q1.id]})
check('Final 1: moved patch with a broken one left behind: replaced', not PT.validPatch(P, q2) and CNV.replacedBy(P, mg, [ph.id]))


# Final review 2: Apply Symmetry mirrors the bulge side even when the outward test cannot tell (centre in the plane).
def mirror_case(y, orient):
    P = edit.new_project()
    g = GR.createGroup(P, None, 'Left')
    cor = [edit.newAnchor(P, V3(x, y, z)) for x, z in ((2, -1), (4, -1), (4, 1), (2, 1))]
    cs = []
    for a, b in zip(cor, cor[1:] + cor[:1]):
        c = edit.makeCurve(P, g.id); c.anchors = [a, edit.newAnchor(P, a.pos.clone().lerp(b.pos, 0.5)), b]; c.dirty = True; cs.append(c)
    pt, msg = PT.makePatch(P, cs, rows=2, cols=2)
    pt.orient = orient
    PT.setPatchProp(P, pt, 'bulge', 0.25)
    GR.setSym(P, g, on=True, axis='x')
    SYM.applySymmetry(P, g)
    mp = next(p for p in P.patches() if p is not pt)
    d0 = PT.patchData(P, pt); d1 = PT.patchData(P, mp)
    c0 = max(d0.pos, key=lambda p: abs(p.y - y)); c1 = max(d1.pos, key=lambda p: abs(p.y - y))
    return P, c0, c1


for y, orient in ((0.5, None), (0.5, [0.0, 0.5, 0.0]), (1.5, [0.0, 1.5, 0.0]), (1.5, [0.0, 0.0, 0.0]), (1.5, None)):
    P, c0, c1 = mirror_case(y, orient)
    cx = P.S.center.x
    check(f'Final 2: mirrored bulge on the same side (y={y}, orient={orient})',
          abs(c1.y - c0.y) < 1e-9 and abs((2 * cx - c0.x) - c1.x) < 1e-9 and abs(c1.z - c0.z) < 1e-9, (c0.toArray(), c1.toArray()))


# Final review 3: an older file with a pinched patch: no grid anywhere (Live as Convert and Edit Patch).
P, cs = square(3)
pt, msg = PT.makePatch(P, cs, rows=2, cols=2)
data = json.loads(IO.project_file_text(P))
rec = next(o for o in data['items'] if o['type'] == 'patch')
a_from, a_to = cs[0].anchors[1].id, cs[2].anchors[1].id
for o in data['items']:
    if o['type'] == 'curve':
        o['anchors'] = [a_to if x == a_from else x for x in o['anchors']]
data['anchors'] = [r for r in data['anchors'] if r['id'] != a_from]
L = IO.load_project_text(json.dumps(data))
lp = L.items[pt.id]
check('Final 3: pinched patch from a file: no grid, not valid, not editable',
      PT.patchData(L, lp) is None and not PT.validPatch(L, lp) and PT.patchLoop(L, lp) is None)


# Final review 4 / 5: a far but finite orient is used as stored; Migrate does not overflow on a huge one.
P, cs = square(3)
pt, msg = PT.makePatch(P, cs, rows=2, cols=2)
PT.setPatchProp(P, pt, 'bulge', 0.25)
for far, side in (([0.0, -1e39, 0.0], 1), ([0.0, 1e39, 0.0], -1)):
    pt.orient = far
    top = max(PT.patchData(P, pt).pos, key=lambda p: abs(p.y - 1.5))
    check(f'Final 4: orient {far[1]:g} is used', (top.y - 1.5) * side > 0.1, top.toArray())
data = json.loads(IO.project_file_text(P))
rec = next(o for o in data['items'] if o['type'] == 'patch')
text = json.dumps(data).replace(json.dumps(rec['orient']), '[0, 1' + '0' * 400 + ', 0]')
T = edit.new_project()
try:
    r = MG.migrateData(T, json.loads(text), 'src', wrap=False)
    ok = not r.ok
except IO.ProjectFormatError:
    ok = True
except OverflowError:
    ok = False
check('Final 5: huge orient is refused, not an overflow', ok)

print('ALL PASS', flush=True)
