# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Riel
# Ported from Stylized HairMesh Creator 1.0.3 by catarackta (https://catarackta.netlify.app/), used with the author's permission.
"""The conversion flow (3.7): Convert makes one pending mesh item per ticked group, Confirm keeps them, Cancel takes
them away (startConversion / regenConversion / confirmConversion / cancelConversion, hair-modeler.clean.html:
10010-10032). The meshes are items of the project, as in the original (addItem('mesh'), named "<group> mesh"); the
original's S.conv = {entries, hidden} is P.conv, which goes in the file as S.conv does (snapshot 1218) and comes back
from it (restore 1265); restoreConv works out what is ours.

Ours (docs/features-adicionadas.md):
- `replaced`: Convert again on a group that already has a confirmed mesh (or over walls a confirmed mesh of another
  group was made from) hides that mesh while the new one is pending; Confirm deletes it (the original keeps both),
  Cancel shows it again — unless its walls are shown by then (Live during the preview).
- the incremental reconversion: a mesh's signature (meshSignature) names everything buildConvMesh reads besides the
  row tables' content — the revisions of its walls' grids stand for that, since a grid is computed again exactly
  when its lock is rebuilt or the wall changed (blender/live.py) —; regenConversion(only=...) and startConversion
  (reuse=...) skip the meshes whose signature did not change, which gives the same data a full rebuild gives
  (tests/test_blender_convert37).
- the Live / Baked view (setView / viewOf): the meshes shown and what they converted hidden, or the other way round —
  what the outliner's eyes would do, in one step.

Pure: no bpy. Every mesh data rebuilt gets a new `token` (the Blender side refills an object when its token differs)."""
import functools
import json
import uuid

from . import convert as CV
from . import edit
from . import model as M
from . import strandmesh as SM
from .curves import rebuildCurve
from .hairmesh_io import defaultStep
from .rowbase import settings_conv

SOURCE_TYPES = ['surface', 'curve', 'guide', 'crown', 'patch']      # what Convert hides (startConversion 10021; fork.16: +patch)


def new_token():
    return uuid.uuid4().hex[:16]


def meshes(P):
    return [it for it in P.items.values() if it.type == 'mesh']


def _build(P, mesh, T, crown_data, strands=None, ids=None):
    if SM.through(P, mesh, ids):                                    # fork.43: built in a copy of the project
        walls = SM.buildStrandMesh(P, mesh, strands, crown_data, ids=ids)
    else:
        CV.buildConvMesh(P, mesh, T, None, crown_data); walls = None
    mesh.token = new_token()
    mesh.srcOrder = sourceOrder(P, mesh, walls, T); mesh.away = None   # fork.41


def startConversion(P, T, crown_data=None, reuse=None, replace=True, strands=None):
    """port of startConversion (hair-modeler.clean.html:14243): (made, message). The caller has the row tables T
    built after the curves settled (the original's buildGroupMesh builds them itself: the same tables).
    `reuse(mesh)` (ours): (data, symBaked, token, srcOrder) of an earlier build with the same signature, or None — the
    mesh is not built again. `replace` (ours): the confirmed meshes of the converted groups are hidden until Confirm deletes
    them. `strands` (fork.43): the strandmesh.StrandBuilder the caller keeps between conversions (None: one for this
    Convert). Returns P.conv's entries made (empty: nothing converted, with the original's toast as the message)."""
    steps = startConversionSteps(P, T, crown_data, reuse, replace, strands)
    while True:
        try:
            next(steps)
        except StopIteration as e:
            return (P.conv['entries'] if P.conv else []), e.value


def startConversionSteps(P, T, crown_data=None, reuse=None, replace=True, strands=None):
    """startConversion one mesh at a time (a generator, for the modal's progress): yields (index, count, mesh)
    after each mesh is made; P.conv is set when it ends, and the generator returns the original's toast when nothing
    was converted. T may be a callable (built lazily, after the first yield: the modal says "building the row tables"
    meanwhile)."""
    gids = [i for i in P.settings.convChecked if i in P.items]
    if not gids:
        return 'Tick the groups to convert'
    if P.conv:
        cancelConversion(P)
    for c in P.curves():
        if c.dirty:
            rebuildCurve(P, c)
    checked = set(gids)
    srcs = SM.sources(P)                                            # fork.43
    plan = [(gid, *parts) for gid in gids if (parts := CV.convParts(P, gid, checked, srcs)) is not None]   # fork.16, fork.43
    if srcs and strands is None:
        strands = SM.StrandBuilder()
    conv = {'entries': [], 'hidden': [], 'replaced': [], 'shown': []}
    had = [m for m in meshes(P) if not m.pending]
    old = had if replace else []
    todo = [(gid, {'pending': True, 'srcSurfs': [s.id for s in surfs], 'srcCrowns': [k.id for k in crs],
                   'srcPatches': [p.id for p in pts], 'srcStrands': [s.id for s in sts]}) for gid, surfs, crs, pts, sts in plan]   # fork.16, fork.43
    ids = None
    if srcs:                                                        # fork.43: the strands of these meshes and of the confirmed ones that stay
        new = [M.MeshItem(id=0, type='mesh', name='', parent=gid, **kw) for gid, kw in todo]
        ids = {i for m in (*new, *(m for m in had if not replace or not _replaced(P, m, new))) for i in m.srcStrands or ()}
        P._memo['converting'] = ids                                 # (strandmesh.partners, for the signatures `reuse` takes)
        ids = SM.roster(P, new, ids)
    try:
        yield (0, len(plan), None)
        if callable(T):
            T = T()
        for n, (gid, kw) in enumerate(todo):
            mesh = edit.addItem(P, 'mesh', gid, kw)
            mesh.name = P.items[gid].name + ' mesh'
            got = reuse(mesh) if reuse is not None else None
            if got is not None:
                mesh.data, mesh.symBaked, mesh.token, *was = got
                CV.fillConvs(P, mesh)                               # (what building it would have done to the groups' conv)
                # fork.41; fork.43: the order of the walls and the way of their rows are known where they are made (in Q, also
                # for a mesh of walls alone that a flat lock of another group starts from): the earlier build's, the same as
                # its signature is. It has none, a mesh of an older version: not known where Q makes it
                was = (was and was[0]) or {}
                mesh.srcOrder = ({**sourceOrder(P, mesh, () if was else None, T), **{k: was[k] for k in ('of', 'mirror') if k in was}}
                                 if was or not SM.through(P, mesh, ids) else None)
            else:
                _build(P, mesh, T, crown_data, strands, ids)
            conv['entries'].append(mesh.id)
            for h in [*CV.collect(P, gid, checked, SOURCE_TYPES), *SM.shownWith(P, mesh)]:   # fork.43: the strands' displays too
                if h.visible:
                    h.visible = False; conv['hidden'].append(h.id)
            yield (n + 1, len(plan), mesh)
    finally:
        P._memo.pop('converting', None)
    if not conv['entries']:
        return CV.NO_WALLS                                          # (10023: "no NURBS surfaces"; walls in the port; fork.43: or strands)
    # ours: the confirmed meshes the new ones replace — a converted group's, and any other whose walls the new meshes
    # all cover (a sub-group's mesh, when the parent is converted with the sub-group unticked: two meshes over the same
    # walls otherwise, lot 3.7-estab). A mesh only partly covered (the parent's, when the sub-group alone is converted)
    # stays: deleting it on Confirm would lose its other walls (the original keeps both). A Shift+D copy elsewhere
    # stays too (convertedHere, 3.8b)
    for m in old:
        if replacedBy(P, m, conv['entries']):
            conv['replaced'].append(m.id)
            if m.visible:
                m.visible = False; conv['shown'].append(m.id)
    P.conv = conv
    _outliner(P)
    P.rev += 1
    return None


def restoreConv(P):
    """ours: a file with a conversion pending has the original's {entries, hidden} alone (restore, 1265). What Convert said
    of the confirmed meshes is worked out again: those the pending meshes replace, hidden, deleted by Confirm. The file
    does not say which of them were on screen: Cancel shows those whose walls are not on screen once what Convert hid
    is back (cancelConversion)."""
    c = P.conv
    if not c:
        return
    for m in meshes(P):
        if m.id not in c['entries'] and replacedBy(P, m, c['entries']):
            c['replaced'].append(m.id); c['shown'].append(m.id)
            m.visible = False


def _made_ids(m):
    """fork.16: the source item ids (walls, crowns, patches) recorded on mesh item m"""
    return (*(m.srcSurfs or ()), *(m.srcCrowns or ()), *(m.srcPatches or ()))


def _src_ids(m):
    """all of them (fork.43: with the strands)"""
    return (*_made_ids(m), *(m.srcStrands or ()))


def _alive(P, m):
    """the ids of m's sources that are still there (3.8a) — fork.43: and still strands: a flat lock made a plain curve
    is a source of nothing"""
    st = set(m.srcStrands or ())
    return [i for i in _src_ids(m) if i in P.items and (i not in st or SM.isStrand(P.items[i]))]


def _empty(m):
    """fork.43: a mesh built with no face (its walls or strands went while it was pending); no data read: not known"""
    return m.data is not None and not m.data.faces


def _empties(P, c, m):
    """fork.43: the pending meshes that were to replace the confirmed mesh m — its group's, those that share a source
    with it, there or gone — when none of them has a face: Confirm keeps m and drops them. Else []"""
    mine = set(_src_ids(m))
    es = [e for e in (P.items[i] for i in c['entries'] if i in P.items) if e.parent == m.parent or mine.intersection(_src_ids(e))]
    return es if all(_empty(e) for e in es) else []


def _sources(P, m):
    return [P.items[i] for i in _src_ids(m) if i in P.items]


def sourceCurves(P, m):
    """fork.41: the curves mesh m was made from: its walls', its crowns' (the connectors, the curves between them), its
    patches' and (fork.43) its strands' source curves"""
    from .crown import crownCurves
    ids = {}                                                        # (insertion-ordered)
    for s in _sources(P, m):
        if s.type == 'surface':
            ids.update(dict.fromkeys((s.a, s.b)))
        elif s.type == 'crown':
            ids.update(dict.fromkeys((s.part, s.low, *(r['c'].id for r in crownCurves(P, s)))))
        elif s.type == 'patch':
            ids.update(dict.fromkeys(sd['c'] for sd in s.sides))
    ids.update((c.id, None) for _it, c in SM.strandsOf(P, m))
    return [c for i in ids if (c := P.items.get(i)) is not None and c.type == 'curve']


def sourceLines(P, m):
    """fork.43: {curve id: anchors} mesh m lies along: its sourceCurves whole and, of a curve a flat lock starts from, the
    part the lock's edges run back along — what Convert to Curves & Walls gives the lock's own curves"""
    return {**(SM.trunks(P, m) if m.srcStrands else {}), **{c.id: c.anchors for c in sourceCurves(P, m)}}


def wallOrder(P, surfs, parent, T):
    """the walls of a mesh in the order buildConvMesh joins them (mergeUnits, lockGroups): [id, its curves, the columns of
    its surfaces] and, fork.43, '-' when its rows run from the tip to the root: a wall tied to another lock takes the way of
    that one (buildRowTables), and turned over as well it has the very faces it had, their vertices from its other end.
    '+': one row of faces, from the root (said, as any such wall of fork.41 and 42, which wrote no mark, may be either)"""
    def way(s, grid):
        c = P.items.get(s.a); t = T.get(s.a)
        if t is None or len(t.rows) < 2 or c is None or len(c.samples) < 2:
            return []
        r0, r1, root, tip = t.rows[0], t.rows[-1], c.samples[0].p, c.samples[-1].p   # (the rows can go on past the root, along a trunk)
        turned = r0.distanceTo(tip) + r1.distanceTo(root) < r0.distanceTo(root) + r1.distanceTo(tip)
        if len(t.rows) == 2:                                        # (one row of faces: turned over is enough)
            g = grid(); d = None if g else CV.surfaceData(P, s, T)
            turned ^= g.flip if g else d is not None and bool(d.faces) and d.faces[0][0] != 0
        return ['-'] if turned else ['+'] if len(t.rows) == 2 else []
    columns = lambda s: [max(1, CV.to_int32(CV.nullish(w.p.get('segs'), 0))) for w in CV.wallsOf([s])]   # (its second surface's too)
    out = []
    for u in CV.mergeUnits(P, surfs, parent) if surfs else ():
        for walls in CV.lockGroups(P, u):
            grid = functools.cache(lambda walls=walls: CV.lockGrid(P, CV.wallsOf(walls), T))   # (once for a lock, and only when it is asked)
            out += [[s.id, s.a, s.b, *columns(s), *way(s, grid)] for s in walls]
    return out


def sourceOrder(P, m, walls=None, T=None):
    """fork.41: what decides which vertex of mesh m is which, for its shape alone does not say it: 'of', the sources in
    the order buildConvMesh joins them (a Container and a shared curve change the walls', mergeUnits and lockGroups),
    each with its curves and, a wall, the columns of its surfaces (a closed lock is one grid of them all); 'curves', the anchors of each curve from its root (Reverse turns them round).
    `T`: the row tables the mesh is made with. fork.43: a mesh with strands: `walls`, its walls and those its strands became, as strandmesh.make names them; 'strands',
    what tells the edges of each apart (strandmesh.record). 'mirror', under a Symmetry: which vertices have an image of
    their own, as [first, end) runs — what lies in the mirror plane has none, so the images say nothing of whose they are.
    Without either: as in fork.41"""
    src = _sources(P, m)
    of = list(walls) if walls is not None else wallOrder(P, [s for s in src if s.type == 'surface'], m.parent, T)
    of += [[s.id, s.part, s.low] for s in src if s.type == 'crown']
    of += [[s.id, *(sd['c'] for sd in s.sides)] for s in src if s.type == 'patch']
    strands = SM.record(P, m) if m.srcStrands else []
    out = {'of': of, 'curves': [[i, [a.id for a in A]] for i, A in sourceLines(P, m).items()], **({'strands': strands} if strands else {})}
    if m.symBaked and m.data is not None and m.data.mirrored is not None:
        out['mirror'] = _runs(m.data.mirrored)
    return out


def _runs(ids):
    """ascending numbers as [first, end) runs"""
    out = []
    for i in ids:
        if out and out[-1][1] == i:
            out[-1][1] = i + 1
        else:
            out.append([i, i + 1])
    return out


def sameSources(a, b):
    """fork.41: whether two mesh items were made from the same sources laid out in the same way (sourceOrder): the
    vertices of each keep their place in the mesh only then (as many of another wall say nothing). None: the same
    sources, but one was made before fork.41 and does not say how (fork.43: or, under a Symmetry, before fork.43; or the
    rows of a wall run the other way in one, or fork.41 or 42 did not say which: wallOrder's '-' and '+'). The
    strands of a mesh are listed as the tree has their curves, which places no vertex: 'of' does"""
    if _made_ids(a) != _made_ids(b) or set(a.srcStrands or ()) != set(b.srcStrands or ()):
        return False
    if a.srcOrder is None or b.srcOrder is None:
        return None
    x, y = dict(a.srcOrder['curves']), dict(b.srcOrder['curves'])

    def same_way(i):                                                # (by the anchors in both: others may have been added or deleted)
        both = set(x[i]) & set(y[i])
        return len(both) > 1 and [k for k in x[i] if k in both] == [k for k in y[i] if k in both]
    ways = [[[v for v in r if v not in ('-', '+')] for r in m.srcOrder['of']] for m in (a, b)]   # fork.43
    if not (ways[0] == ways[1] and x.keys() == y.keys() and all(same_way(i) for i in x)
            and SM.sameStrands(a.srcOrder.get('strands') or [], b.srcOrder.get('strands') or [])):   # fork.43
        return False
    images = [m.srcOrder.get('mirror') if m.symBaked else [] for m in (a, b)]   # fork.43
    if None not in images and images[0] != images[1]:
        return False
    return None if None in images or a.srcOrder['of'] != b.srcOrder['of'] else True


def replacedBy(P, m, entries):
    """ours (3.7, lot 3.7-estab): the confirmed mesh m is replaced by the pending meshes `entries` — it is the mesh of
    a group they convert, or every source (wall, crown or patch; fork.16) it converted that still exists (3.8a: one cut
    in two, or deleted with its curve, covers nothing) is converted by them (a sub-group's mesh under a converted
    parent). A Shift+D copy is not (convertedHere)."""
    return _replaced(P, m, [P.items[i] for i in entries if i in P.items])


def _replaced(P, m, es):
    """replacedBy with the meshes themselves"""
    if m.parent in {e.parent for e in es}:
        return True
    alive = _alive(P, m)                                            # fork.16: walls + crowns + patches; fork.43: + strands
    covered = {s for e in es for s in _src_ids(e)}                  # fork.16
    return bool(alive) and covered.issuperset(alive) and convertedHere(P, m)


def _in_tree(P, item, gid):
    g = P.items.get(item.parent) if item.parent is not None else None
    while g is not None and g.id != gid:
        g = P.items.get(g.parent) if g.parent is not None else None
    return g is not None


def _kind(it):
    """fork.43: the kind of a mesh's source: its type, but 'rib' for a flat lock (a curve: the plain ones around it say
    nothing of a copy)"""
    return 'rib' if SM.isRib(it) else it.type


def _place(P, it):
    """fork.43: the item whose group a source counts in: a Profile modifier's source curve"""
    return (SM.curveOf(P, it) or it) if it.type == 'tube' else it


def convertedHere(P, m):
    """ours (3.8b): False for a Shift+D copy of a mesh. The copy names the walls of the group it was copied from
    (srcSurfs copied as they are, 9940) and sits over them on purpose: converting that group must not replace it (the
    original keeps both). Told apart from a mesh whose walls were moved to another group after converting (replaced
    by that group's conversion, lot 3.7-estab): the copy's group has walls of its own (the copies of the walls, a group
    duplicated), none of which it converted; the group the walls were moved out of has none left."""
    if m.parent is None:
        return True
    # fork.24: walls, crowns and patches alike (a copy now keeps srcCrowns / srcPatches too: a copied group of patches
    # only must not be taken for its original's mesh); the kinds the mesh was made from are the ones looked for
    srcs = [P.items[s] for s in _alive(P, m)]
    # (fork.43: a copied group's mesh names the copies of its strands but the original's walls: the walls tell)
    srcs = [s for s in srcs if not SM.isStrand(s)] or srcs
    if not srcs or any(_in_tree(P, _place(P, w), m.parent) for w in srcs):
        return True
    kinds = {_kind(s) for s in srcs}
    from .patches import validPatch                                 # (a broken patch is never converted: not a copy's content)
    if not kinds.isdisjoint(('tube', 'rib')) and any(_kind(it) in kinds and _in_tree(P, c, m.parent) for it, c in SM.sources(P)):   # fork.43
        return False
    return not any(it.type in kinds and it.type != 'tube' and _in_tree(P, it, m.parent) and (it.type != 'patch' or validPatch(P, it))
                   for it in P.items.values())


def regenConversion(P, T, crown_data=None, only=None, strands=None):
    """port of regenConversion (hair-modeler.clean.html:14259): the pending meshes built again — ours: `only(mesh)`
    False keeps a mesh whose signature did not change. Returns the meshes rebuilt."""
    if not P.conv:
        return []
    out = []
    if strands is None:
        strands = SM.StrandBuilder()                                # fork.43: one copy for every mesh (made only if one has strands)
    es = [P.items[i] for i in P.conv['entries'] if i in P.items]
    ids = None
    for m in es:
        if only is None or only(m):
            if ids is None:                                         # fork.43: the strands Convert took them with
                ids = SM.roster(P, es, SM.partners(P, m))
            _build(P, m, T, crown_data, strands, ids); out.append(m)
    if out:
        P.rev += 1
    return out


def _outliner(P):
    """what renderOutliner, at the end of startConversion / confirmConversion / cancelConversion, does to the model in
    1.0.2: nameServiceCurves (1154) — the service curves Convert hid are shown again (they have no eye)"""
    from .groups import nameServiceCurves
    nameServiceCurves(P)


def adoptions(P):
    """ours (lot 1.1d): {pending mesh id: the confirmed mesh id it takes the place of} for Confirm, one to one — the
    replaced mesh of the same group first (of two there, the one sharing the most walls), else one whose walls the
    pending mesh covers (replacedBy). The Blender layer gives the pending mesh the confirmed mesh's object
    (meshes.adopt): what the user put on it stays."""
    c = P.conv
    if not c:
        return {}
    entries = [P.items[i] for i in c['entries'] if i in P.items]
    replaced = [P.items[i] for i in c.get('replaced') or () if i in P.items and not _empties(P, c, P.items[i])]   # fork.43
    entries = [e for e in entries if not _empty(e)]
    out = {}
    for e in entries:                                               # (two passes: every mesh of the same group first,
        mine = set(_src_ids(e))                                     # the one sharing the most sources with it; a tie, the first; fork.16)
        same = [r for r in replaced if r.parent == e.parent and r.id not in out.values()]
        if same:
            out[e.id] = max(same, key=lambda r: len(mine.intersection(_src_ids(r)))).id
    for r in replaced:
        if r.id in out.values():
            continue
        alive = _alive(P, r)                                        # fork.16
        e = next((e for e in entries if e.id not in out and alive and set(_src_ids(e)).issuperset(alive)), None)
        if e is not None:
            out[e.id] = r.id
    return out


def keptBack(P):
    """fork.43: the confirmed meshes that Confirm would keep, as every pending mesh that is to replace them has no face"""
    return [m for i in (P.conv or {}).get('replaced') or () if (m := P.items.get(i)) is not None and _empties(P, P.conv, m)]


def confirmConversion(P):
    """port of confirmConversion (hair-modeler.clean.html:14260): the pending meshes kept; ours: the confirmed meshes
    they replace are deleted. Returns the count confirmed (0: nothing pending)."""
    if not P.conv:
        return 0
    c = P.conv
    n = 0
    for iid in c['entries']:
        m = P.items.get(iid)
        if m is not None:
            m.pending = False; n += 1
    P.conv = None
    # fork.43: a mesh whose replacements all came out with no face stays, and they go; the strands of a deleted one that
    # no mesh has now (dragged out of the converted groups) are shown again
    drop = {}; left = {}
    for iid in c.get('replaced') or ():
        m = P.items.get(iid)
        if m is None:
            continue
        none = _empties(P, c, m)
        if none:
            drop.update((e.id, e) for e in none)
            if iid in (c.get('shown') or ()):
                m.visible = True
        else:
            left.update((h.id, h) for h in SM.shownWith(P, m))
            edit.deleteItem(P, iid)
    for iid in drop:
        edit.deleteItem(P, iid); n -= 1
    if left:
        owners = {m.parent for m in meshes(P)}
        taken = {h.id for m in meshes(P) for h in meshSources(P, m, owners)}
        for iid, h in left.items():
            if iid not in taken:
                h.visible = True
    _outliner(P)
    P.rev += 1
    return n


def cancelConversion(P):
    """port of cancelConversion (hair-modeler.clean.html:14261): the pending meshes deleted, what Convert hid shown
    again (ours: not what a mesh on screen now converted) and, ours, the confirmed meshes they would have replaced
    (unless their walls are on screen by then)."""
    if not P.conv:
        return False
    c = P.conv; P.conv = None
    for iid in c['entries']:
        edit.deleteItem(P, iid)
    # ours (lot 1.0.3, seed 808382 of the stress): what Convert hid comes back unless a mesh on screen now converted it —
    # Baked while the preview was up showed a confirmed mesh only partly covered by the pending ones (the parent's, when
    # a sub-group alone was converted) over walls Convert had hidden; Cancel keeps that mesh shown and its walls hidden
    on_screen = [m for m in meshes(P) if edit.eyesOpen(P, m) and convertedHere(P, m)]   # (the eyes, never the isolation: this writes eyes)
    owners = {m.parent for m in meshes(P)}
    covered = {h.id for m in on_screen for h in meshSources(P, m, owners)}
    for iid in c['hidden']:
        it = P.items.get(iid)
        if it is not None and iid not in covered:
            it.visible = True
    # ours: a replaced mesh comes back unless walls (or crowns) it converted are on screen now — Live while the preview
    # was up showed them, and the mesh over its own walls was the mixed view of the manual test (lot 3.7-estab). Decided
    # after what Convert hid came back (lot 1.0.3): a mesh shown before Convert had its walls hidden then, so none of them
    # is among those; one whose walls were on screen with it (a mixed view, or every replaced mesh of a file reopened
    # with the preview up: restoreConv) stays hidden over them
    back = []
    for iid in c.get('shown') or ():
        it = P.items.get(iid)
        if it is not None and not any(P.items.get(s) is not None and edit.eyesOpen(P, P.items[s]) for s in _alive(P, it)):   # fork.16, fork.43
            back.append(it)
    for it in back:
        it.visible = True
    _outliner(P)
    P.rev += 1
    return True


# ---------------- ours: the incremental reconversion ----------------

def _conv_peek(P, it):
    """convOf (1596) without filling the group's conv (groupConv writes the defaults into it)"""
    p = P.parentOf(it) if it is not None else None
    while p:
        if p.type == 'group':
            c = dict(p.conv or {})
            for k in M.CONV_KEYS:
                c.setdefault(k, getattr(P.settings, k))
            if c.get('step') is None:
                c['step'] = ('density', c.get('density'), P.S.headH) if c.get('density') else defaultStep(P)
            return c
        p = P.parentOf(p)
    return settings_conv(P)


def _j(x):
    return json.dumps(x, sort_keys=True, default=str)


def crownSignature(P, k):
    """ours (lot 1.1e, issue #5): what crownData (crown.py, 6862) reads for crown k, so that a mesh made from a crown
    has a signature like any other — the crown's settings and loop step (crownStep: the step of its group's conv, the
    default step; nothing else of the conv), both connectors (their shape and their anchors, in order: connT), every curve with an end on a connector
    (crownCurves 6841, the loops at the lock curves' ends: its shape, the end anchors and what they are attached to), in
    curves() order, and the walls whose two curves start on the lower connector (their columns: segs, segPos) —
    shapes by the exact digest of the samples (rowhist). Reads nothing of the crown's eye (crownData does not)"""
    from .rowhist import _sample_digest
    part = P.items.get(k.part); low = P.items.get(k.low)
    if not part or not low:
        return [k.id, None]
    cache = {}

    def on(a, h):
        return (a.att is not None and a.att.c == h.id) or any(x is a for x in h.anchors)

    def end(a):
        return [a.id, [a.att.c, repr(a.att.t)] if a.att is not None else None, on(a, low), on(a, part)]
    curves = []; low_ends = set()
    for c in P.curves():
        A = c.anchors
        ends = [A[0], A[len(A) - 1]] if A else []
        conn = c is part or c is low
        touches = any(on(a, low) or on(a, part) for a in ends)
        if any(on(a, low) for a in ends):
            low_ends.add(c.id)
        if conn or touches:
            curves.append([c.id, bool(c.ring), bool(c.conn), len(A), _sample_digest(cache, c), [end(a) for a in ends], [a.id for a in A] if conn else None])
    walls = [[s.id, s.a, s.b, _j(s.p)] for s in P.surfaces() if s.a in low_ends and s.b in low_ends]
    p = k.p
    if isinstance(p.get('sym'), dict) and 'plane' in p['sym']:      # fork.44: crownData does not read the mirror plane
        p = {**p, 'sym': {key: v for key, v in p['sym'].items() if key != 'plane'}}
    return [k.id, k.part, k.low, _j(p), _j(_conv_peek(P, k).get('step')), repr(defaultStep(P)), curves, walls]   # (crownStep 6860: the step of its group's conv, else the default)


def patchSignature(P, pt):
    """fork.16: what patchData (patches.py) reads for patch pt — sides, counts, bulge, flip, side curves'
    sample digests and P.S.center — so a mesh with patches has a signature like crowns."""
    from .rowhist import _sample_digest
    cache = {}
    digests = [_sample_digest(cache, c) if (c := P.items.get(sd['c'])) is not None and c.type == 'curve' else None for sd in pt.sides]
    sig = [pt.id, _j(pt.sides), pt.rows, pt.cols, repr(pt.bulge), bool(pt.flip), digests, P.S.center.toArray()]
    if not pt.match:                                                # fork.18: keep the existing signature at the default
        sig.append(['match', False])
    if pt.orient is not None and list(pt.orient) != P.S.center.toArray():   # fork.24: only when it is not the centre already read
        sig.append(['orient', list(pt.orient)])
    return sig


def meshSignature(P, mesh, grid_rev, memo=None):
    """what buildConvMesh (14231) reads for this mesh, besides the row tables (whose share of it the revisions of the
    walls' grids stand for: `grid_rev`, wall id -> revision, bumped whenever the grid is computed again — or, lot 1.1e,
    wall id -> what the grid was computed from, by content: blender/live.py's grid_fp) and with what crownData reads
    for its crowns (crownSignature; lot 1.1e, issue #5: such a mesh had no signature and was rebuilt at every
    update). None when it cannot be said (a wall without a grid revision): rebuild. `memo` (speed only): a dict the
    caller keeps for several signatures of a P that does not change in between."""
    walls = []
    live = []
    for iid in mesh.srcSurfs:
        s = P.items.get(iid)
        if s is None or s.type != 'surface':
            walls.append(None)
            continue
        r = grid_rev.get(s.id)
        if r is None:
            return None
        live.append(s)
        cap = CV.capOf(P, s)
        walls.append((s.id, s.a, s.b, r, _j(s.p), _j(_conv_peek(P, P.items.get(s.a) or s)), _j(_conv_peek(P, s)), (cap.id, _j(cap.p)) if cap else None))
    g = P.items.get(mesh.parent)
    sym = CV.symOf(P, g) if g is not None else None
    units = CV.mergeUnits(P, live, mesh.parent) if live else []
    crowns = [crownSignature(P, k) if (k := P.items.get(i)) is not None and k.type == 'crown' else None for i in mesh.srcCrowns or ()]
    patches = [patchSignature(P, pt) if (pt := P.items.get(i)) is not None and pt.type == 'patch' else None for i in mesh.srcPatches or ()]   # fork.16
    strands = []
    memo = {} if memo is None else memo
    if id(mesh) in memo:                                            # (its other signature read it already: the grids are no part of it)
        strands = memo[id(mesh)]
        if strands is None:
            return None
    else:
        memo[id(mesh)] = None
        ids = SM.partners(P, mesh)
        if mesh.srcStrands or ids:                                  # fork.43: what it reads through the copy of the project
            try:
                if mesh.srcStrands or SM.touched(P, mesh, ids):
                    strands = [_j(SM.strandSignature(P, mesh, ids, memo))]
            except Exception:                                       # (a model the signature cannot read: built again)
                return None
        memo[id(mesh)] = strands
    return _j([walls, [[s.id for s in u] for u in units], [_conv_peek(P, u[0]) for u in units],
               _conv_peek(P, live[0]) if live else settings_conv(P), defaultStep(P),
               [sym, P.S.center.toArray()] if sym else None, *([crowns] if crowns else []), *([patches] if patches else []), *([['strands', *strands]] if strands else [])])


# ---------------- ours: the Live / Baked view ----------------

def meshSources(P, mesh, owners=None):
    """what a mesh converted, as startConversion's collect sees it (the walls, curves, guides, crowns and patches of its
    group, not descending into a sub-group that has a mesh of its own)"""
    if mesh.parent not in P.items:
        return []
    if owners is None:
        owners = {m.parent for m in meshes(P)}
    out = CV.collect(P, mesh.parent, owners, SOURCE_TYPES)
    # (lot 1.1a-2: the service curves left out — 1.0.2 shows them again at the end of Convert / Confirm / Cancel,
    # renderOutliner -> nameServiceCurves 1154: they have no eye, so the view neither counts nor hides them)
    out = [h for h in out if not (h.type == 'curve' and h.junc)]
    # (4.4, the owner's decision: the walls the mesh replaced — its srcSurfs — wherever they live now; a Shift+P took one
    # out of the converted group after the Confirm and Baked left it showing under the mesh: seed 3 of the stress)
    have = {h.id for h in out}
    out += [P.items[s] for s in (mesh.srcSurfs or ()) if s not in have and s in P.items and P.items[s].type == 'surface']
    have = {h.id for h in out}
    for p in (mesh.srcPatches or ()):                               # fork.16: source patches wherever they live now
        if p not in have and p in P.items and P.items[p].type == 'patch':
            have.add(p); out.append(P.items[p])
    # fork.43: its strands with their source curves, wherever they live now. A strand the mesh was not made from (a mesh of
    # an older version, a strand added since) keeps showing beside it
    mine = set(mesh.srcStrands or ())
    out = [h for h in out if not SM.isRib(h) or h.id in mine]
    have = {h.id for h in out}
    for h in SM.shownWith(P, mesh):
        if h.id not in have:
            have.add(h.id); out.append(h)
    return out


def hiddenStrands(P):
    """fork.43: the hidden strands of the groups with a mesh, in no mesh's own list (the file went through an older version,
    which drops that list): Live shows them again"""
    ms = _shown_meshes(P)
    if not ms:
        return []
    srcs = SM.sources(P)
    owners = {m.parent for m in ms}
    out = {it.id: it for m in ms if m.parent in P.items for it in SM.under(P, m.parent, owners, srcs) if not it.visible} if srcs else {}
    for m in ms:
        for i in m.srcStrands or ():
            out.pop(i, None)
    return list(out.values())


def _shown_meshes(P):
    replaced = set((P.conv or {}).get('replaced') or ())
    return [m for m in meshes(P) if m.id not in replaced]


def viewOf(P):
    """'baked' (every mesh shown, what they converted hidden), 'live' (the other way round), 'mixed', or None (no
    mesh)"""
    ms = _shown_meshes(P)
    if not ms:
        return None
    owners = {m.parent for m in ms}
    src = [h for m in ms for h in meshSources(P, m, owners)]
    if all(m.visible for m in ms) and not any(h.visible for h in src):
        return 'baked'
    if not any(m.visible for m in ms) and all(h.visible for h in src):
        return 'live'
    return 'mixed'


def setView(P, mode):
    """the Live / Baked buttons: 'baked' shows the meshes and hides what they converted, 'live' the other way round.
    Returns the count of items switched."""
    ms = _shown_meshes(P)
    owners = {m.parent for m in ms}
    baked = mode == 'baked'
    n = 0
    for m in ms:
        if m.visible != baked:
            m.visible = baked; n += 1
        for h in meshSources(P, m, owners):
            if h.visible == baked:
                h.visible = not baked; n += 1
    if not baked:
        for h in hiddenStrands(P):                                  # fork.43
            h.visible = True; n += 1
    if n:
        P.rev += 1
    return n
