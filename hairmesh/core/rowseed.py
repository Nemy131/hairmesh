# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Riel
"""The row tables of a component of locks, kept under what its build read with every id replaced by its rank. The preview
of a Profile modifier builds the lock Convert will make in a project of its own (tube._runPlan); the live walls have
their tables in the session; Convert builds all of them again in a copy of the project (strandmesh). The three name the
same curves by other ids. No table reads an id but to tell two things apart or to put them in order, so two components
whose content agrees once the ids are ranks have the same tables, bit for bit, and those built first serve the other.

- canon(): the content, or None for a component this module does not vouch for: anything of rowhist's fingerprint that
  reaches past the component (a Density over it, a guide that crosses it, an Even loops item or a Proxy shell anywhere)
  or a build that records (a trace, merge options). None costs a build, as before.
- Only a build that asks takes tables back (RowBuild.SEEDS 'take': Q of a Convert, thrown away after it); the session's
  tables are only read, its Rebuild button builds everything.
- Kept by content, so nothing ever has to be invalidated; at most MAX_LOCKS locks, the oldest used go first.

Pure: no bpy."""
import copy
import hashlib
import json

from .guides import guideOn
from .hairmesh_io import defaultStep
from .js import js_or, truthy
from .model import CONV_KEYS
from .rowbase import RowTable, convOf, settings_conv
from .rowhist import _sample_digest
from .trace import get_trace

MAX_LOCKS = 4096
_seeds = {}                                                         # content digest -> (the curve ids in rank order, [(LOCK_CACHE entry without its geometry, rowKinds)] in the component's order)
_count = [0]
STATS = {'kept': 0, 'taken': 0}


def clear():
    _seeds.clear(); _count[0] = 0


class Canon:
    """canon() for the components of one project as it is now (what they share is read once)"""

    def __init__(self, P, ctx, cache):
        self.P = P; self.cache = cache
        self.ok = (get_trace() is None and ctx.DBG['trace'] is None and not ctx.DBG['mergeOpts']
                   and not any(it.type in ('shell', 'even') for it in P.items.values()))
        if not self.ok:
            return
        self.step = defaultStep(P)
        S = P.S; conv = settings_conv(P)
        conv['step'] = js_or(conv['step'], self.step)               # (levelH)
        self.head = [conv, self.step, S.headH, S.yRef, S.scale, S.center.x, S.center.y, S.center.z]
        self.byA = P.anchor_curves()
        self.place = {c.id: i for i, c in enumerate(P.curves())}
        self.walls = {}
        for i, s in enumerate(P.surfaces()):
            w = (i, s.a, s.b, bool(s.p.get('clean')))
            self.walls.setdefault(s.a, []).append(w)
            if s.b != s.a:
                self.walls.setdefault(s.b, []).append(w)
        self.guided = {h.get('c') for g in P.guides() if guideOn(P, g) for h in g.hits}
        self.convs = {}                                             # group id -> (its conv as groupConv fills it, a Density in it or above)

    def _group(self, g):
        got = self.convs.get(g.id)
        if got is None:
            P = self.P; conv = dict(g.conv) if g.conv else {}
            tip = False; p = g
            while p is not None and not tip:                        # (density.tipOf)
                tip = any((x := P.items.get(i)) is not None and x.type == 'tip' for i in p.children or ())
                p = P.parentOf(p)
            if conv.get('step') is None:
                if truthy(conv.get('density')):
                    conv['step'] = P.S.headH / conv['density']
                elif truthy(P.settings.step):
                    conv['step'] = P.settings.step
                else:
                    tip = True                                      # (filling it moves the default step of the others: not vouched for)
            got = self.convs[g.id] = ([conv[k] if k in conv else getattr(P.settings, k) for k in CONV_KEYS], tip)
        return got

    def canon(self, locks):
        """(digest, the curve ids in rank order) of a component, `locks`: the curves of each of its locks; or None"""
        if not self.ok:
            return None
        P = self.P; seen = {}; stack = [c for cs in locks for c in cs]
        for c in stack:
            seen[c.id] = c
        while stack:                                                # (every curve reached through shared anchors: rowhist.component_fp)
            for a in stack.pop().anchors:
                for h in self.byA.get(a.id, ()):
                    if h.id not in seen:
                        seen[h.id] = h; stack.append(h)
        if not self.guided.isdisjoint(seen):
            return None
        ids = sorted(seen); rank = {i: k for k, i in enumerate(ids)}
        arank = {i: k for k, i in enumerate(sorted({a.id for c in seen.values() for a in c.anchors}))}
        walls = {w[0]: w for i in ids for w in self.walls.get(i, ())}
        try:
            curves = []
            for i in sorted(ids, key=self.place.__getitem__):       # (curves() order)
                c = seen[i]
                one = [rank[i], c.closed, c.ring, c.junc, c.conn, c.para, truthy(c.path), c.bend, _sample_digest(self.cache, c), []]
                for a in c.anchors:
                    q = a.pos
                    one[9].append((arank[a.id], q.x, q.y, q.z, a.sec, [arank[x] for x in a.pass_] if a.pass_ else None, a.att.key() if a.att is not None else None))
                curves.append(one)
            made = [(rank[walls[i][1]], rank[walls[i][2]], walls[i][3]) for i in sorted(walls)]
            of = []
            for cs in locks:
                g = P.parentOf(cs[0])
                while g is not None and g.type != 'group':
                    g = P.parentOf(g)
                conv, no = self._group(g) if g is not None else (self.head[0], False)
                if no:
                    return None
                of.append(([rank[c.id] for c in cs], conv))
            text = json.dumps([self.head, curves, made, of], separators=(',', ':'))   # (no default: a value of another kind is not vouched for)
        except (KeyError, TypeError, ValueError):
            return None
        return hashlib.blake2b(text.encode(), digest_size=20).digest(), ids


def keep(canon, entries, kinds):
    """the tables just built of a component: `entries`, the LOCK_CACHE entry of each lock, `kinds`: DBG's rowKinds"""
    fp, ids = canon
    old = _seeds.pop(fp, None)
    if old is not None:                                             # (the same content: the same tables)
        _seeds[fp] = old
        return
    out = []
    for e in entries:
        L = copy.copy(e['L'])                                       # (nobody builds on a lock taken back: its whole component is. The heavy part stays with who built it)
        L.Ps = []; L.sp = []; L.Pidx = L.spIdx = L.planes = L.ringB = L.rowSrc = L.segSet = None; L.allPts = []; L.grids = {}
        L.secs_ = L.places_ = None
        cs = L.cs; L.cs = []                                        # (the curves hold their samples and their whole project; take() puts those of its own in)
        out.append(({**e, 'L': L, 'rowOf': []}, [kinds.get(c.id) for c in cs], [c.id for c in cs]))
    _seeds[fp] = (ids, out); _count[0] += len(out); STATS['kept'] += len(out)
    while _count[0] > MAX_LOCKS and len(_seeds) > 1:
        _count[0] -= len(_seeds.pop(next(iter(_seeds)))[1])


def take(P, canon, keys, kinds):
    """[entry] of the component's locks `keys` from the tables kept for its content, for the curves of P; or None"""
    fp, ids = canon
    got = _seeds.pop(fp, None)
    if got is None:
        return None
    _seeds[fp] = got
    now = dict(zip(got[0], ids)); out = []
    for key, (e, ks, cids) in zip(keys, got[1]):
        cs = [P.items[now[i]] for i in cids]
        L = copy.copy(e['L']); L.cs = cs; L.key = key; L.grids = {}; L.allPts = []
        comps = {}
        te = []
        for i, v in e['T']:                                         # (lists of its own: the points are read only, as those of any table)
            comp = comps.get(id(v.comp))
            if comp is None:
                comp = comps[id(v.comp)] = copy.copy(v.comp)
                for k in ('cent', 'sh', 'shSet', 'shPl', 'sec_'):
                    x = getattr(comp, k, None)
                    if x is not None:
                        setattr(comp, k, list(x))
            te.append([now[i], RowTable(rows=list(v.rows), comp=comp)])
        d = e['dbg']
        out.append({**e, 'L': L, 'T': te, 'dbg': {**d, 'curves': [now[i] for i in d['curves']], 'ref': now[d['ref']] if d['ref'] is not None else None}})
        for c, k in zip(cs, ks):
            kinds[c.id] = k
        convOf(P, cs[0])                                            # (what building it does to its group's conv: rowhist's recall)
    STATS['taken'] += len(out)
    return out
