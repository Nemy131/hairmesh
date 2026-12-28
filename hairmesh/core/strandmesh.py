# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Riel
"""fork.43: Profile strands (`tube` modifiers) and the Flat Lock family (`curve.rib`) in the converted meshes, with
their originals kept. Convert to Curves & Walls runs for them on Q, a throw-away copy of the project; the mesh is built
from Q's row tables and only its data goes back to the project's mesh item.

- P (the user's project) is only read here: no id, no gen / rev, no conv of it changes (fillStrandConvs apart: what
  building a mesh of walls does to its groups' conv too). No cache of P's session is shared with Q.
- One Q serves every mesh of a Convert (StrandBuilder), and it is made only when a mesh with strands is built. Only the
  strands of the meshes of this Convert, and of the confirmed meshes that stay beside them, become walls in Q (partners,
  roster): one nobody converted is in no mesh and moves none.
- A mesh without strands never comes here, but for one whose walls a flat lock of these meshes starts from: the lock's
  edges run back along the walls' curves (a common trunk), so both meshes are made from the same tables (touched).
- A strand belongs to the group its source curve sits in — where its edges go —, never the modifier's own (they can be
  moved apart). One outside every group is not converted, like a curve there. sources / under are the only judges.
- strandSignature names what a mesh reads through Q, read from P alone (cheap: the menus ask while drawing).

Pure: no bpy."""
import copy
import dataclasses
import json

from .js import truthy
from .model import share_samples

ID_BASE = 1 << 40                                                   # the ids a strand's conversion makes in Q: one block per strand, by
NONE = ((), (), ())                                                 # (StrandBuilder.made of a strand that made nothing)
ID_SPAN = 1 << 20                                                   # its own id, so that the same strand gets the same ids in the next Q (rowhist)


# ---------------- the strands of a project ----------------

def isRib(it):
    return it is not None and it.type == 'curve' and bool(it.rib) and truthy(it.rib)


def isStrand(it):
    return it is not None and (it.type == 'tube' or isRib(it))


def curveOf(P, it):
    """the source curve of a strand item (a flat lock is its own), else None"""
    if it.type != 'tube':
        return it
    c = P.items.get(it.src)
    return c if c is not None and c.type == 'curve' else None


def sources(P):
    """[(strand item, its source curve)] of every strand Convert can make walls of, in file order: a Profile modifier
    with its curve, a curve with a flat lock / volume branch. A curve can hold several: each is a strand"""
    out = []
    for it in P.items.values():
        if it.type == 'tube':
            c = curveOf(P, it)
            if c is not None and len(c.anchors) >= 2 and len(it.profile or ()) >= 3:
                out.append((it, c))
        elif it.type == 'curve' and it.rib and truthy(it.rib) and len(it.anchors) >= 2:
            out.append((it, it))
    return out


def _grouped(P, c):
    from .effects import nearestGroup
    return nearestGroup(P, c) is not None


def outside(P):
    """the strands outside every group (not converted: the notice after Convert)"""
    return [it for it, c in sources(P) if not _grouped(P, c)]


def under(P, gid, checked, srcs=None):
    """the strands Convert finds under group `gid`: those whose source curve is there (not descending into ticked
    sub-groups), in the tree's order"""
    by = {}
    for it, c in (sources(P) if srcs is None else srcs):
        by.setdefault(c.id, []).append(it)
    if not by:
        return []
    from .convert import collect
    return [it for c in collect(P, gid, checked, ['curve']) for it in by.get(c.id, ())]


def _chosen(P, ids):
    """the strands (sources) of the ids; None: every one inside a group"""
    return [(it, c) for it, c in sources(P) if (_grouped(P, c) if ids is None else it.id in ids)]


def strandsOf(P, mesh):
    """[(strand item, its source curve)] of the strands a mesh was made from that are still strands — wherever they
    live now, as its walls: one dragged out of every group stays in the pending mesh, the next Convert leaves it out"""
    return _chosen(P, set(mesh.srcStrands)) if mesh.srcStrands else []


def partners(P, mesh):
    """the ids of the strands that are in some mesh of the state `mesh` belongs to: a pending one, the meshes of its
    conversion and the confirmed ones that stay; a confirmed one, the confirmed ones"""
    if 'converting' in P._memo:                                     # (startConversion, under way: P.conv comes at its end)
        return P._memo['converting']
    ms = [m for m in P.of_type('mesh') if m is not mesh]
    if not any(m.srcStrands for m in (mesh, *ms)):
        return set()
    if mesh.pending:
        es = [m for m in ms if m.pending]; ids = [mesh.id, *(m.id for m in es)]
        if P.conv:
            gone = set(P.conv.get('replaced') or ())
        else:
            from .conversion import replacedBy
            gone = {m.id for m in ms if not m.pending and replacedBy(P, m, ids)}
        ms = [m for m in ms if m.pending or m.id not in gone]
    else:
        ms = [m for m in ms if not m.pending]
    return {i for m in (mesh, *ms) for i in m.srcStrands or ()}


def roster(P, ms, ids):
    """the strands Q converts to build the meshes `ms`: their own, and those of `ids` (partners) on a curve that hangs
    together with theirs — the other ones change nothing of them"""
    own = {i for m in ms for i in m.srcStrands or ()}
    if ids <= own:
        return own
    srcs = _chosen(P, ids); near = set()
    for m in ms:
        near |= _reach(P, m, srcs).keys()
    return own | {it.id for it, c in srcs if c.id in near}


def touched(P, mesh, ids=None):
    """whether a flat lock or a volume branch of `ids` (partners) starts from the curves of a mesh's walls or crowns"""
    ids = partners(P, mesh) if ids is None else ids
    srcs = [(it, c) for it, c in _chosen(P, ids) if it is c and it.rib.get('ends')] if ids else []
    if not srcs:
        return False
    near = _reach(P, mesh, srcs)
    return any(c.id in near for _it, c in srcs)


def through(P, mesh, ids=None):
    """whether the mesh is built in Q"""
    return bool(strandsOf(P, mesh)) or touched(P, mesh, ids)


def inOrder(P, gid, checked, srcs):
    """the walls the mesh of group `gid` is made from in the order Convert takes them, the source curve of each strand
    standing for the walls it becomes: those come last in the curve's group, after its sub-groups — the flat locks
    first, then the modifiers (_convertAll)"""
    late = {}
    for it, c in sorted(srcs, key=lambda e: e[0].type == 'tube'):
        late.setdefault(c.parent, []).append(c)
    out = []

    def walk(g):
        for i in g.children:
            it = P.items[i]
            if it.type == 'surface':
                out.append(it)
            elif it.type == 'group' and i not in checked:
                walk(it)
        out.extend(late.get(g.id, ()))
    walk(P.items[gid])
    return out


def inTree(P, types):
    """the items of the given types in the tree's order, as Convert collects them, of all groups: a mesh, its walls and its
    strands can each have been moved elsewhere since, the mesh out of every group"""
    from .convert import collect
    return [x for i in P.roots for x in (collect(P, i, (), types) if P.items[i].type == 'group' else [P.items[i]] if P.items[i].type in types else ())]


def shownWith(P, mesh):
    """the items the view hides and shows for a mesh's strands: each modifier with its source curve, a flat lock's
    curve — wherever they live now. Never an Extra: its eye switches it off, for the conversion too"""
    out = []
    for i in mesh.srcStrands or ():
        it = P.items.get(i)
        if isStrand(it):
            c = curveOf(P, it)
            out += [it] if c is None or c is it else [it, c]
    return out


def relinked(P, c, fn):
    """Convert to Curves & Walls by its own button, fn() (its result is returned): every converted mesh made from a
    strand of curve c names the walls it became instead, so a pending mesh, Live / Baked and the next Convert go on with
    them. Of hidden strands whose mesh is on screen, the walls and curves come hidden too: they would lie on the mesh"""
    before = set(P.items)
    ids = {it.id: it.visible for it in P.items.values() if isStrand(it) and curveOf(P, it) is c}
    got = fn()
    gone = {i for i in ids if i not in P.items}
    if gone:
        new = [i for i in P.items if i not in before]
        walls = [i for i in new if P.items[i].type == 'surface']
        if P.conv and gone.intersection(P.conv.get('hidden') or ()):
            P.conv['hidden'] = [*P.conv['hidden'], *new]            # (Cancel shows them again, Baked or not)
        over = []
        for m in P.of_type('mesh'):
            if gone.intersection(m.srcStrands or ()):
                m.srcStrands = [i for i in m.srcStrands if i not in gone]
                m.srcSurfs = [*(m.srcSurfs or ()), *(w for w in walls if w not in (m.srcSurfs or ()))]
                over.append(m)
        if not any(ids[i] for i in gone):
            from .conversion import meshes, meshSources
            owners = {m.parent for m in meshes(P)}
            for h in [h for m in over if m.visible for h in meshSources(P, m, owners) if h.id not in before]:   # (what Baked hides, so Live shows them)
                h.visible = False
    return got


# ---------------- the copy ----------------

def projectCopy(P):
    """Q: the whole project copied, but for the converted meshes' data, the head and P's memos; no pending conversion, no
    isolation"""
    memo = {id(P._memo): None}
    if P.head is not None:
        memo[id(P.head)] = None
    for m in P.of_type('mesh'):
        if m.data is not None:
            memo[id(m.data)] = None
    Q = copy.deepcopy(P, share_samples(memo, P.curves()))
    Q._memo = {}; Q.conv = None; Q.iso = None
    return Q


# ---------------- the conversion ----------------

def _holders(P):
    """what _held looks for, gathered once for many curves: what each wall, patch, guide line and crown names, and per
    curve or anchor id the curves that use it"""
    named = set(); crowns = set(); on = {}; ran = {}
    for it in P.items.values():
        t = it.type
        if t == 'surface':
            named.add(it.a); named.add(it.b)
        elif t == 'curve':
            for a in it.anchors:
                on.setdefault(a.id, set()).add(it.id)
                if a.att is not None:
                    ran.setdefault(a.att.c, set()).add(it.id)
            for p in it.path or ():
                ran.setdefault(p[0], set()).add(it.id)
            if isRib(it):
                for i in it.rib.get('ends') or ():
                    on.setdefault(i, set()).add(it.id)
        elif t == 'patch':
            named.update(sd.get('c') for sd in it.sides)
        elif t == 'guide':
            if it.kind != 'disc':
                named.update(h.get('c') for h in it.hits)
        elif t == 'crown':
            crowns.add(it.part); crowns.add(it.low)
    return named, crowns, on, ran


_NONE = frozenset()


def _held(P, c, holders=None):
    """whether anything besides its own strands uses a source curve: a wall, a patch, a guide line, a crown (its
    connector, or a curve ending on it), an end attached to it, an edge curve running along it, or a curve or a rib
    sharing one of its anchors. Convert to Curves & Walls deletes the curve all the same, and what hangs on it (the user
    sees it happen); in Q such a curve stays, so what Convert made without the strand comes out as before."""
    if holders is not None:                                         # (_holders(P): the same tests, looked up)
        named, crowns, on, ran = holders
        return (c.id in named or c.id in crowns or any(a.att is not None and a.att.c in crowns for a in (c.anchors[0], c.anchors[-1]))
                or not ran.get(c.id, _NONE) <= {c.id} or any(not on.get(a.id, _NONE) <= {c.id} for a in c.anchors))
    if any(s.a == c.id or s.b == c.id for s in P.surfaces()):
        return True
    ends = (c.anchors[0], c.anchors[-1])
    ids = {a.id for a in c.anchors}
    for it in P.items.values():
        t = it.type
        if t == 'curve':
            if it is not c and (any(a.id in ids or (a.att is not None and a.att.c == c.id) for a in it.anchors)
                                or any(p[0] == c.id for p in it.path or ())
                                or (isRib(it) and ids.intersection(it.rib.get('ends') or ()))):
                return True
        elif t == 'patch':
            if any(sd.get('c') == c.id for sd in it.sides):
                return True
        elif t == 'guide':
            if it.kind != 'disc' and any(h.get('c') == c.id for h in it.hits):
                return True
        elif t == 'crown':
            if c.id in (it.part, it.low) or any(a.att is not None and a.att.c in (it.part, it.low) for a in ends):
                return True                                         # (an end welded on a connector: a shared anchor, above)
    return False


def _convertAll(Q, todo, flat, progress=None):
    """Convert to Curves & Walls on every strand of `todo` in Q: {strand id: (its edge curves, its walls, the profile
    corner of each edge — of a rib, its place among them)}. The ribs first (their edges run back along the curves they start from), then the modifiers; every original stays until
    all are made, and a source curve something else uses stays for good. No curve is settled in between: every strand is
    made from the shapes P shows. `flat`: the modifiers converted with their Bend Angle off. `progress`: fork.47,
    told (done, n) after each strand"""
    from . import tube as TU
    from .edit import deleteItem
    from .rib import ribConvert
    holders = _holders(Q); held = {c.id for _it, c in todo if _held(Q, c, holders)}
    for it, _c in todo:
        if it.type == 'tube':
            TU.ensureTubeRef(Q, it)                                 # (an old modifier without its automatic radius: read before any wall is added)
    made = {}
    for it, c in sorted(todo, key=lambda e: e[0].type == 'tube'):
        first = Q.uid = ID_BASE + it.id * ID_SPAN
        if it.type == 'tube':
            edges, _msg, info = TU._convertTube(Q, it, use=0.0 if it.id in flat else TU.bendOf(it.p), keep_src=True)
        else:
            edges, _msg = ribConvert(Q, c, keep=True); info = None
        made[it.id] = ([e.id for e in edges or ()], [i for i in range(first, Q.uid) if (w := Q.items.get(i)) is not None and w.type == 'surface'],
                       info['corners'] if info else list(range(len(edges or ()))))
        if progress is not None:
            progress(len(made), len(todo))
    Q.uid = max([Q.uid, *(ID_BASE + (it.id + 1) * ID_SPAN for it, _c in todo)])
    for it, c in todo:
        if it.type == 'tube':
            deleteItem(Q, it.id)
    for cid in {c.id: None for it, c in todo if made[it.id][0]}:
        if cid not in held:
            deleteItem(Q, cid)
    # a curve that shares its anchors with the new edges (a common trunk) takes another shape. Deleting a curve marks
    # them all, but when every source curve is held nothing was deleted
    shared = {a.id for es, *_w in made.values() for e in es for a in Q.items[e].anchors}
    for c in Q.curves():
        if not c.dirty and any(a.id in shared for a in c.anchors):
            c.dirty = True
    Q.gen += 1
    return made


def _tables(Q, history, samples, progress=None):
    """Q's row tables. `history` (rowhist.py): a component of locks built for the very same inputs in an earlier Q is
    taken back instead of built — what makes the update after an edit cheap. `progress`: fork.47, told (done, n) after
    each lock built"""
    from .rows import RowBuild, buildRowTables
    from .scene import settle, spread_changed
    settle(Q)                                                       # (no camera: the ribbons as the viewport shows them)
    ctx = RowBuild(Q)
    ctx.HISTORY = history; ctx.HIST_SAMPLES = samples; ctx.SEEDS = 'take'
    if progress is not None:
        ctx.PROGRESS = lambda done: progress(done, ctx.TO_BUILD)
    ctx.LOCK_CACHE = {None: None}                                   # (a cache without any lock of Q: every lock is new, and asks the history first)
    ctx = buildRowTables(Q, changed=(), ctx=ctx)
    if ctx.STALE_CURVES:                                            # (an old Tip item painted into a mask: as live.row_tables)
        ctx = buildRowTables(Q, changed=sorted(spread_changed(Q, sorted(ctx.STALE_CURVES))), ctx=ctx)
    return ctx


class StrandBuilder:
    """Q and its row tables for one Convert (or one update of a pending one), made at the first mesh that needs them.
    The Blender side keeps one builder per root between edits, for its history."""

    def __init__(self):
        self.history = {}
        self.samples = {}
        self.stats = {'copies': 0, 'builds': 0, 'restored': 0}
        self.clear()

    def clear(self):
        """before the meshes of a Convert / an update, and after them: the Q of that state goes, the history stays"""
        self.Q = self.T = self.ids = None; self.made = {}; self.flat = set()
        self.progress = None                                        # fork.47: progress(what, done, n) while Q is made: 'strand' or 'lock'
        return self

    def _run(self, P, step, flat, ids):
        from . import tube as TU
        Q = projectCopy(P)
        self.stats['copies'] += 1
        Q.settings.step = step                                      # (the default loop step of P: a strand's own step, on the walls it gets here, must not move it)
        if any(isRib(c) and (c.ribDirty or c.ribF is None) for c in Q.curves()):
            from .scene import settle
            settle(Q)                                               # (a ribbon not drawn yet)
        todo = _chosen(Q, ids)
        if flat is None:                                            # (tubePlan's own quick check, on the model as it is)
            flat = {it.id for it, c in todo if it.type == 'tube' and TU.bendOf(it.p) > 0 and TU._shellCovers(Q, it, c)}
        say = self.progress                                         # fork.47
        made = _convertAll(Q, todo, flat, say and (lambda done, n: say('strand', done, n)))
        ctx = _tables(Q, self.history, self.samples, say and (lambda done, n: say('lock', done, n)))
        self.stats['builds'] += 1; self.stats['restored'] += len(ctx.LOCKS_RESTORED)
        return Q, ctx, made, flat, todo

    def build(self, P, ids=None):
        """Q for the strands `ids` (roster); None: every one inside a group"""
        if self.Q is not None and self.ids == ids:
            return
        from . import tube as TU
        from .hairmesh_io import defaultStep
        step = defaultStep(P)
        Q, ctx, made, flat, todo = self._run(P, step, None, ids)
        # the angle convertTube itself settles on (tubePlan, _convertCovered), for every strand at once: a Bend Angle
        # under Even Loops or a Proxy Shell, or with no room for its loops, is converted at 0 degrees — in a second copy, as
        # the sections differ
        bent = [it.id for it, _c in todo if it.type == 'tube' and it.id not in flat and TU.bendOf(it.p) > 0 and made[it.id][0]]
        off = {i for i in bent if any(e in ctx.BEND_COVERED for e in made[i][0]) or ctx.BEND_STATE.get(made[i][0][0]) in (None, 'off')}
        if off:
            Q, ctx, made, flat, _t = self._run(P, step, flat | off, ids)
        self.Q = Q; self.ids = ids; self.T = ctx.T; self.made = made; self.flat = flat

    def data(self, P, mesh, crown_data=None, dbg=None, ids=None):
        """(data, symBaked) of a mesh item of P that has strands (make)"""
        return self.make(P, mesh, crown_data, dbg, ids)[:2]

    def make(self, P, mesh, crown_data=None, dbg=None, ids=None):
        """(data, symBaked, the walls in the order they are joined) of a mesh item of P that has strands, built in Q.
        `ids`: the roster of the whole conversion (None: what the mesh alone needs). The third is conversion.wallOrder in
        names that an edit of anything else leaves as they are (the ids Q gives do not: they count the anchors too): a
        wall of a strand is the strand's id, its edges '<strand id>.<profile corner>'"""
        from .conversion import wallOrder
        from .convert import buildConvMesh
        self.build(P, roster(P, [mesh], partners(P, mesh)) if ids is None else ids)
        Q = self.Q
        want = {i for i in mesh.srcSurfs or () if i in Q.items}
        for i in mesh.srcStrands or ():
            want.update(w for w in self.made.get(i, NONE)[1] if w in Q.items)
        walls = [s.id for s in inTree(Q, ['surface']) if s.id in want]
        qm = dataclasses.replace(mesh, data=None, srcSurfs=walls, srcCrowns=list(mesh.srcCrowns or ()), srcPatches=list(mesh.srcPatches or ()))
        buildConvMesh(Q, qm, self.T, dbg, crown_data)
        name = {}
        for i, (es, ws, corners) in self.made.items():
            name.update((w, i) for w in ws); name.update((e, f'{i}.{k}') for e, k in zip(es, corners))
        order = [[*(name.get(x, x) for x in row[:3]), *row[3:]] for row in wallOrder(Q, [Q.items[i] for i in walls], qm.parent, self.T)]
        return qm.data, qm.symBaked, order


def fillStrandConvs(P, mesh):
    """groupConv on the group of each strand of the mesh: what building a mesh does for the groups of its walls"""
    from .rowbase import convOf
    for _it, c in strandsOf(P, mesh):
        convOf(P, c)


def buildStrandMesh(P, mesh, builder, crown_data=None, dbg=None, ids=None):
    """buildConvMesh for a mesh item with strands: the groups' conv filled in P (before Q is made: the next Convert
    reads the very values this one did), its data and symBaked from Q. Returns the order of its walls (make)"""
    from .convert import fillConvs
    fillConvs(P, mesh)
    mesh.data, mesh.symBaked, order = (builder if builder is not None else StrandBuilder()).make(P, mesh, crown_data, dbg, ids)
    return order


# ---------------- how the strands are laid out in a mesh (conversion.sourceOrder) ----------------

def trunks(P, mesh):
    """{curve id: its anchors from the root to the one a flat lock or a volume branch of the mesh starts from}: the
    lock's edges run back along them (rib._trunk). A lock that starts at the root of a curve has no trunk there"""
    from .rib import ribEnds, ribHost
    out = {}
    for it, _c in strandsOf(P, mesh):
        for x in (ribEnds(P, it) or ()) if it.type != 'tube' else ():
            h = ribHost(P, x)
            i = next((i for i, a in enumerate(h.anchors) if a is x), 0) if h is not None else 0
            if i > 0 and i >= len(out.get(h.id, ())):               # (two on one curve: the farther)
                out[h.id] = h.anchors[:i + 1]
    return out


def record(P, mesh):
    """what says which edge of a strand is which besides its curves, for each strand of the mesh: [id, its source curve,
    the anchors a flat lock starts from, in order (None: free)] or [id, its source curve, the profile's points — of the
    three profiles, when they are there]: a corner has no name but its place in the list"""
    from .rib import ribEnds
    from .tube import _profsOk
    by = {it.id: (it, c) for it, c in strandsOf(P, mesh)}
    out = []
    for it, c in (by[i] for i in mesh.srcStrands or () if i in by):
        if it.type == 'tube':
            out.append([it.id, c.id, [[list(q) for q in A] for A in (it.profs if _profsOk(it) else [it.profile])]])
        else:
            e = ribEnds(P, it)
            out.append([it.id, c.id, [a.id for a in e] if e else None])
    return out


def sameStrands(a, b):
    """whether two records name the same edges. A profile may have changed shape: each point must still be nearer to its
    own old place than to the old place of another one. A point deleted and another added, the points turned round or
    another profile put in its place move the names along; so does an edit that cannot be told from them"""
    a, b = (sorted(r, key=lambda x: x[0]) for r in (a, b))          # (each by its strand: the order of the list places nothing)
    if [x[:2] for x in a] != [y[:2] for y in b]:
        return False
    for (*_x, u), (*_y, v) in zip(a, b):
        if not (u and v and isinstance(u[0], list) and isinstance(v[0], list)):   # (the anchors a flat lock starts from)
            if u != v:
                return False
            continue
        old, new = ([[x for A in (s if len(s) == 3 else s[:1] * 3) for x in A[i]] for i in range(len(s[0]))] for s in (u, v))
        if len(old) != len(new):
            return False
        for i, q in enumerate(new):
            d = [sum((x - y) ** 2 for x, y in zip(q, p)) for p in old]
            if any(d[j] <= d[i] * (1 + 1e-9) for j in range(len(old)) if old[j] != old[i]):
                return False
    return True


# ---------------- the signature ----------------

# what no conversion reads: names, eyes (Convert itself closes them), the JSON kept as read, and what is computed from
# the rest. Every other field of a strand's items goes in, one added later too
_SKIP = {'name', 'visible', 'raw', 'dirty', 'cl', 'anchors', 'ovr', 'samples', 'arc', 'sample_key', 'fair_cache', 'box_cache',
         'ribF', 'ribRings', 'ribX', 'rib_geom', 'rib_key', 'ribDirty'}


def _plain(x):
    """every number a float: a default is 0 where the file read again gives 0.0 (an undo reads it)"""
    if isinstance(x, int) and not isinstance(x, bool):
        return float(x)
    if isinstance(x, dict):
        return {k: _plain(v) for k, v in x.items()}
    return [_plain(v) for v in x] if isinstance(x, (list, tuple)) else x


def _fields(it):
    return [[f.name, _plain(getattr(it, f.name))] for f in dataclasses.fields(it) if f.name not in _SKIP]


def _vec(v):
    return [repr(_plain(x)) for x in (v.x, v.y, v.z)] if v is not None else None


def _curveKey(c):
    return [_fields(c), _plain([[a.id, _vec(a.pos), a.smooth, a.pass_, a.att.key() if a.att is not None else None, a.sec] for a in c.anchors]),
            [[i, _vec(o.in_), _vec(o.out)] for i, o in c.ovr.items()]]


def _reach(P, mesh, srcs):
    """{id: curve} of the curves whose locks can shape the mesh once the strands `srcs` are walls: those of its walls,
    crowns, patches and strands, the other curve of every wall on them (all the curves of a lock place its rows), what
    shares an anchor with them, the curve an end is attached to (that one alone: not the rest of its lock), what a flat lock starts from, the locks of an Even Loops item they are
    under; with a Proxy Shell in effect, all"""
    from .groups import curvesIn
    from .scene import _evenshell_on, _evenshell_sig
    byId = P.items
    onCurve = {}                                                    # anchor id -> its curves
    curves = P.curves()
    for c in curves:
        for a in c.anchors:
            onCurve.setdefault(a.id, []).append(c)
    across = {}                                                     # curve id -> the other curves of its walls
    for s in P.surfaces():
        across.setdefault(s.a, []).append(s.b); across.setdefault(s.b, []).append(s.a)
    seen = {}
    stack = []
    alone = set()                                                   # (reached by an attached end only)

    def add(c, attached=False):
        if c is not None and c.type == 'curve' and (c.id not in seen or c.id in alone and not attached):
            seen[c.id] = c; stack.append(c); (alone.add if attached else alone.discard)(c.id)
    if any(_evenshell_on(_evenshell_sig(k)) for k in P.shells()):   # (a Proxy Shell reaches every lock)
        for c in curves:
            add(c)
    for i in mesh.srcSurfs or ():
        s = byId.get(i)
        if s is not None and s.type == 'surface':
            add(byId.get(s.a)); add(byId.get(s.b))
    mine = set(mesh.srcStrands or ())
    for it, c in srcs:
        if it.id in mine:
            add(c)
    for i in mesh.srcPatches or ():
        pt = byId.get(i)
        if pt is not None and pt.type == 'patch':
            for sd in pt.sides:
                add(byId.get(sd['c']))
    conns = set()
    for i in mesh.srcCrowns or ():
        k = byId.get(i)
        if k is not None and k.type == 'crown':
            conns.update((k.part, k.low)); add(byId.get(k.part)); add(byId.get(k.low))
    if conns:
        for c in curves:
            if any(a.att is not None and a.att.c in conns for a in c.anchors):
                add(c)
    ribs = [(c, [h for i in (c.rib.get('ends') or ()) for h in onCurve.get(i, ())]) for it, c in srcs if it.type != 'tube']
    evens = []
    for k in P.evens():
        g = byId.get(k.parent)
        if g is not None and _evenshell_on(_evenshell_sig(k)):
            evens.append([c for c in (*curvesIn(P, g), *(byId.get(i) for i in k.mask or ())) if c is not None])
    while stack:                                                    # what can be welded to them, or shares an Even Loops item with them
        while stack:
            c = stack.pop()
            for i in () if c.id in alone else across.get(c.id, ()):
                add(byId.get(i))
            for a in c.anchors:
                for h in onCurve.get(a.id, ()):
                    if h is not c:
                        add(h)
                if a.att is not None:
                    add(byId.get(a.att.c), attached=True)
        for c, hosts in ribs:
            if c.id in seen or any(h.id in seen for h in hosts):
                for h in (c, *hosts):
                    add(h)
        for inside in evens:
            if any(c.id in seen for c in inside):
                for c in inside:
                    add(c)
    return seen


def strandSignature(P, mesh, ids=None, memo=None):
    """What a mesh reads through Q, from P (never changed) and by content alone (the same project text read again gives
    the same): the strands whose edges can meet its own (`ids`: partners), with every setting of theirs, and the shapes,
    groups, guides and modifiers their locks and the mesh's walls read (rowhist's fingerprint of a component, taken a
    little wider, less what cannot reach these curves: a plain curve or a group added beside them, a guide that crosses
    none, a Tip of another group). A strand of the mesh that is gone counts as a None in its place: the mesh is out of
    date then. `memo`: a dict the caller keeps while P stays as it is, for the signatures of several meshes."""
    from . import rowhist
    from .guides import guideOn
    from .scene import tables_signature
    from .tube import autoTubeRadius, onlyList, tubeConv
    srcs = _chosen(P, partners(P, mesh) if ids is None else ids)
    mine = set(mesh.srcStrands or ())
    byId = P.items
    memo = {} if memo is None else memo
    if 'tables' not in memo:
        memo['tables'] = tables_signature(P); memo['holders'] = _holders(P)
    sig = memo['tables']; items = sig['items']
    seen = _reach(P, mesh, srcs)
    cache = {}
    shapes = rowhist._shapes(P, items, set(seen), cache)
    above = {g for g, _s in shapes[3]}                              # (every group above them, the mesh's own among them)
    far = {k.id for k in P.of_type('tip') if k.parent not in above}   # (tipOf: a lock takes a Tip of the groups above it)
    head, guides = rowhist.global_part(P, {**sig, 'items': {i: s for i, s in items.items() if i not in far}}, cache)

    def lone(s):                                                    # (a group without its children: `order` and `kids` name those that count)
        d = json.loads(s); d[3] = None
        return d
    shapes[3] = [(g, lone(s) if s is not None and byId[g].type == 'group' else s) for g, s in shapes[3]]
    groups = [byId[g] for g, _s in shapes[3] if byId[g].type == 'group']
    kids = [[g.id, bool(g.labels and g.labels.get('container')),
             [[x.id, x.visible, x.p] if x.type == 'cap' else items.get(x.id) for x in (byId.get(i) for i in g.children) if x is not None and x.type in ('cap', 'even', 'shell', 'tip')]]
            for g in groups]
    rings = [[g.id, g.p, g.off, guideOn(P, g), [[r, rowhist._sample_digest(cache, byId[r])] for r in g.rings or () if r in byId]] for g in P.guides() if g.kind == 'disc']
    hits = [[text, on] for g, text in guides if (on := [[h.get('c'), h.get('t')] for h in g.hits if h.get('c') in seen]) or g.kind == 'disc']
    xmods = {}
    for x in P.of_type('xmod'):
        xmods.setdefault(x.tube, []).append(x)
    strands = []
    for it, c in srcs:
        if c.id not in seen:
            continue
        one = [it.id, _held(P, c, memo['holders']), _curveKey(c)]
        if it.type == 'tube':
            one += [_fields(it), tubeConv(P, it), None if truthy(it.p.get('rRef')) else repr(autoTubeRadius(P, c)),
                    [[_fields(x), x.visible, onlyList(P, x)] for x in xmods.get(it.id, ())]]
        strands.append(one)
    alive = {it.id for it, _c in srcs}
    walls = set(mesh.srcSurfs or ())
    by = {c.id: it.id for it, c in srcs if it.id in mine}
    order = [x.id for x in inTree(P, ['surface', 'curve']) if x.id in walls or x.id in by]
    return [[i if i in alive else None for i in mesh.srcStrands or ()], order, head, hits, shapes, kids, rings, strands,
            repr(P.S.yRef), _vec(P.S.center), repr(P.S.scale)]
