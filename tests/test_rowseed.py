# SPDX-License-Identifier: GPL-3.0-or-later
"""The row tables kept by content (core/rowseed.py): a Convert that takes them back makes the very meshes of one that
builds everything, whatever is in the scene. Without bpy:
"<Blender 5.3>/5.3/python/bin/python.exe" -X utf8 tests/test_rowseed.py"""
import copy
import sys
import unittest

sys.dont_write_bytecode = True
from test_strand_convert import at, bits, flat, group, line, project, strand, wall  # noqa: E402  (sets sys.path)
from hairmesh.core import conversion as CONV, edit, rows, rowseed, scene, tube, walls as WL  # noqa: E402
from hairmesh.core.rowbase import RowBuild  # noqa: E402


def session(P):
    """what the live preview does: the walls' tables, then every modifier's plan, both kept"""
    scene.settle(P)
    ctx = RowBuild(P); ctx.SEEDS = 'keep'
    T = rows.buildRowTables(P, ctx=ctx).T
    for t in P.tubes():
        tube.tubePlan(P, t)
    return T


def meshes(P, T):
    made, _ = CONV.startConversion(P, T)
    return [(P.items[P.items[i].parent].name, bits(P.items[i].data)) for i in made]


def base(step=0.4):
    P = project(step); g = group(P, 'G'); h = group(P, 'H')
    wall(P, g, 0.0); _s, a, b = wall(P, g, 2.0)
    c = line(P, g, [a.anchors[0], a.anchors[1], (3.4, 0.7, 0.5), (3.6, 0.1, 0.6)])   # (a branch welded to the wall)
    WL.makeSurface(P, b, c)
    for i in range(3):
        strand(P, h if i else g, at(5.0 + i), bend=15)
    strand(P, g, at(9.0), profile='Quad', bend=30, extras=(('twist', {}),))
    flat(P, h, at(11.0))
    return P, g, h


def first(P, t):
    return next(iter(P.of_type(t)))


VARIANTS = {
    'plain': lambda P, g, h: None,
    'group step': lambda P, g, h: g.conv.update(step=0.27),
    'project straighten': lambda P, g, h: setattr(P.settings, 'straighten', 0.2),
    'group relax': lambda P, g, h: h.conv.update(relax=0.7, dev=0.9, loopOrient=0.1),
    'proxy off': lambda P, g, h: setattr(P.settings, 'proxy', False),
    'head': lambda P, g, h: (setattr(P.S, 'headH', 1.7), setattr(P.S, 'scale', 2.0)),
    'clean': lambda P, g, h: first(P, 'surface').p.update(clean=True),
    'wall gone': lambda P, g, h: edit.deleteItem(P, first(P, 'surface').id),
    'own step': lambda P, g, h: [t.p.update(step=0.2) for t in P.tubes()[:2]],
    'density': lambda P, g, h: edit.addItem(P, 'tip', h.id, {'p': {'dens': 3, 'v': 2}, 'mask': {}}),
    'even loops': lambda P, g, h: edit.addItem(P, 'even', h.id, {'p': {'str': 1}}),
    'moved': lambda P, g, h: [(setattr(c.anchors[2].pos, 'x', c.anchors[2].pos.x + 0.07), setattr(c, 'dirty', True)) for c in P.curves()],
}


class Same(unittest.TestCase):
    def run_variants(self, step):
        """each variant converted after the session saw the scene before AND after the change: a table of the state
        before it must not be taken for the state after"""
        taken = {}
        for name, change in VARIANTS.items():
            with self.subTest(name, step=step):
                P, g, h = base(step); rowseed.clear(); tube._PLAN_CACHE.clear()
                for x in (g, h):
                    x.conv = {'step': 0.4} if step else None
                session(P)
                if g.conv is None:
                    g.conv = {}
                if h.conv is None:
                    h.conv = {}
                change(P, g, h); P.gen += 1
                T = session(P); Q = copy.deepcopy(P)
                n = rowseed.STATS['taken']
                got = meshes(P, T); taken[name] = rowseed.STATS['taken'] - n
                rowseed.clear(); scene.settle(Q)
                want = meshes(Q, rows.buildRowTables(Q).T)
                self.assertTrue(want and all(m[1][1] for m in want))
                self.assertEqual(got, want)
        return taken

    def test_with_a_step(self):
        taken = self.run_variants(0.4)
        self.assertGreater(taken['plain'], 5); self.assertGreater(taken['moved'], 5)

    def test_without_a_step(self):
        self.run_variants(None)

    def test_bounded(self):
        P, *_ = base(); rowseed.clear(); was = rowseed.MAX_LOCKS
        try:
            rowseed.MAX_LOCKS = 3; session(P)
            self.assertLessEqual(rowseed._count[0], 3)
            self.assertEqual(rowseed._count[0], sum(len(v[1]) for v in rowseed._seeds.values()))
        finally:
            rowseed.MAX_LOCKS = was; rowseed.clear()

    def test_holds_no_curve(self):
        """what is kept leads to no curve: a curve holds its samples and its project, for each state the user went through"""
        P, *_ = base(); rowseed.clear(); session(P)
        curve = type(P.curves()[0]); seen = set(); found = []; todo = list(rowseed._seeds.values())
        self.assertTrue(todo)
        while todo:
            x = todo.pop()
            if id(x) in seen:
                continue
            seen.add(id(x))
            if isinstance(x, curve):
                found.append(x.id)
            elif isinstance(x, dict):
                todo += list(x.keys()) + list(x.values())
            elif isinstance(x, (list, tuple, set)):
                todo += x
            elif type(x).__module__.startswith('hairmesh'):
                for k in type(x).__mro__:
                    s = getattr(k, '__slots__', ())
                    todo += [getattr(x, n) for n in ((s,) if isinstance(s, str) else s) if n != '__weakref__' and hasattr(x, n)]
                todo += list(getattr(x, '__dict__', {}).values())
        self.assertEqual(found, [])

    def test_take_is_a_copy(self):
        """a table taken back twice: a loop put into one is not in the other"""
        P, *_ = base(); rowseed.clear(); session(P); got = []
        for _i in range(2):
            ctx = RowBuild(P); ctx.SEEDS = 'take'; ctx.LOCK_CACHE = {None: None}
            got.append(rows.buildRowTables(P, changed=(), ctx=ctx).T)
        n = rowseed.STATS['taken']; self.assertGreater(n, 0)
        i = next(iter(got[0])); k = len(got[1][i].rows)
        got[0][i].rows.append(None)
        self.assertEqual(len(got[1][i].rows), k)


if __name__ == '__main__':
    unittest.main(verbosity=2)
