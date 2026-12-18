# SPDX-License-Identifier: GPL-3.0-or-later
"""fork.36: selection, scene storage and projected picks without Blender."""
import json
import os
import sys
import unittest
from types import ModuleType, SimpleNamespace as NS
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import curves, edit, tube as TB, tubesub as SUB
from hairmesh.core.selection import Selection
from hairmesh.core.vec3 import V3


def adapters():
    package = ModuleType('hairmesh.blender')
    package.__path__ = [os.path.join(sys.path[0], 'hairmesh', 'blender')]
    props = NS(BoolProperty=dict, EnumProperty=dict, IntProperty=dict)
    types = NS(PropertyGroup=object, Operator=object)
    stubs = {'hairmesh.blender': package, 'bpy': NS(types=types), 'bpy.props': props, 'bpy.types': types}
    for name in ('session', 'deferred', 'live', 'owner'):
        stubs['hairmesh.blender.' + name] = ModuleType(name)
    with patch.dict(sys.modules, stubs):
        from hairmesh.blender import select, strands, ops_strand
    return select, strands, ops_strand


select, strands, ops = adapters()


class StrandSelection(unittest.TestCase):
    def test_click(self):
        s = Selection(anchors=[99])
        self.assertIsNone(s.strand)
        self.assertEqual(s.strand_ids, [])
        self.assertTrue(s.click_strand(8, 1))
        self.assertTrue(s.click_strand(8, 2, shift=True))
        self.assertTrue(s.click_strand(8, 1))
        self.assertEqual(s.strand, (8, [2, 1]))
        self.assertEqual(s.anchors, [])
        self.assertTrue(s.click_strand(8, 3))
        self.assertEqual(s.strand_ids, [3])
        self.assertTrue(s.click_strand(9, 4, shift=True))
        self.assertEqual(s.strand, (9, [4]))
        self.assertTrue(s.click_strand(9, 3, ctrl=True))
        self.assertFalse(s.click_strand(9, 4, ctrl=True))
        self.assertEqual(s.strand_ids, [3])
        self.assertFalse(s.click_strand(9, 3, ctrl=True))
        self.assertIsNone(s.strand)
        self.assertEqual(s.items, [9])

    def test_add_replace_copy(self):
        s = Selection([3], [4])
        s.select_strand(8, [2, 1, 2])
        self.assertTrue(s.strand_ok())
        s.select_strand(8, [1, 3, 3], add=True)
        other = s.copy()
        self.assertEqual(other.strand, (8, [2, 1, 3]))
        other.strand_ids.pop()
        self.assertEqual(s.strand_ids, [2, 1, 3])
        s.select_strand(8, [4])
        self.assertEqual(s.strand_ids, [4])
        s.select_strand(9, [1], add=True)
        self.assertEqual(s.strand, (9, [1]))
        s.select_strand(9, [])
        self.assertIsNone(s.strand)
        self.assertEqual(s.items, [9])

    def test_rule(self):
        for items, anchors, ids in (([], [], [1]), ([8, 9], [], [1]), ([9], [], [1]), ([8], [1], [1]), ([8], [], [])):
            self.assertFalse(Selection(items, anchors, (8, ids)).strand_ok())

    def test_main_selection(self):
        for method, args in (('click_anchor', (1,)), ('select_item', (8,)), ('box', ([1], True)), ('box', ([],)),
                             ('cycle_all', ({'anchors': [1]},)), ('paint', ([9], 'add')), ('paint', ([8], 'remove')),
                             ('circle', ([1],)), ('circle', ([], [9]))):
            with self.subTest(method=method, args=args):
                s = Selection([8], [], (8, [2]))
                getattr(s, method)(*args)
                self.assertIsNone(s.strand)
        s = Selection([8], [], (8, [2]))
        s.box([], True)
        self.assertFalse(s.paint([8], 'add'))
        self.assertFalse(s.circle([4], deselect=True))
        self.assertEqual(s.strand, (8, [2]))

    def test_prune(self):
        p = {'sub': {'v': 1, 'a': [[1, .5, 0, 0, 0], [2, 1., 0, 0, 0]]}}
        t = NS(type='tube', p=p)
        P = NS(items={8: t}, curves=lambda: [])
        s = Selection([8], [], (8, [2, 9, 1]))
        self.assertEqual(s.prune(P).strand, (8, [2, 1]))
        t.p = SUB.switched(p, False)
        self.assertEqual(s.prune(P).strand_ids, [2, 1])
        self.assertIsNone(Selection([8], [], (8, [9])).prune(P).strand)
        for P.items in ({8: NS(type='curve', p=p)}, {8: NS(type='tube', p={})}, {}):
            self.assertIsNone(s.copy().prune(P).strand)


class SceneStorage(unittest.TestCase):
    def test_round_trip(self):
        hm = NS(sel_curves='[8]', sel_anchors='')
        self.assertIsNone(select.load(hm).strand)
        select.store(hm, Selection([8], [], (8, [2, 1])))
        self.assertEqual(json.loads(hm.sel_strand), [8, [2, 1]])
        s = select.load(hm)
        self.assertEqual(s.strand, (8, [2, 1]))
        self.assertIsNone(select.gizmo_targets(None, s))
        s.items.append(7)
        select.store(hm, s)
        self.assertEqual(hm.sel_strand, '')

    def test_invalid(self):
        for raw in ('', '{', 'null', '{}', '[8]', '[8, []]', '[8, 1]', '[8, [false, 0.1]]', '[true, [2]]',
                    '["8", [2]]', '[9, [2]]', '[8, [1], 2]'):
            with self.subTest(raw=raw):
                hm = NS(sel_curves='[8]', sel_anchors='[]', sel_strand=raw)
                s = select.load(hm)
                self.assertIsNone(s.strand)
                select.store(hm, s)
                self.assertEqual(hm.sel_strand, '')
        hm = NS(sel_curves='[8]', sel_anchors='[3]', sel_strand='[8, [1, false, 2.5, 3]]')
        self.assertIsNone(select.load(hm).strand)
        hm.sel_anchors = ''
        self.assertEqual(select.load(hm).strand, (8, [1, 3]))


class Viewport(unittest.TestCase):
    def setUp(self):
        self.view = NS(P=NS(S=NS(scale=5)), project=lambda p: p.toArray() if p else None, px=lambda n: 1.5 * n)
        line = [V3(0, 0, 0), V3(20, 0, 1), V3(25, 0, 2)]
        self.t = NS(id=8)
        self.S = NS(line=line, share=[0, .8, 1], at={1: line[0], 2: line[1], 3: line[2]})

    def test_shown(self):
        P = edit.new_project()
        c = edit.makeCurve(P, None)
        c.anchors = [edit.newAnchor(P, V3(0, y, 0)) for y in (0, 1, 2)]
        P.gen += 1
        curves.rebuild_dirty(P)
        t = TB.newTube(P, c, TB.builtinProfile('Diamond'))
        t.p = SUB.switched(SUB.made(P, t, 4), False)
        for s in (Selection([c.id]), Selection([t.id]), Selection(anchors=[c.anchors[0].id])):
            shown = strands.shown(P, s)
            self.assertEqual([it.id for it, _, _ in shown], [t.id])
            self.assertIs(strands.shown(P, s.copy()), shown)
        t.visible = False; P.rev += 1
        self.assertEqual(strands.shown(P, s), [])

    def test_pick_and_line(self):
        v = self.view
        self.assertTrue(strands.strand_wins(10, None, v))
        self.assertTrue(strands.strand_wins(7.5, 3, v))
        self.assertFalse(strands.strand_wins(7.51, 3, v))
        self.assertIsNone(strands.screen_d(v, None, 0, 0))
        self.assertIsNone(strands.screen_d(v, self.S.line[-1], 25, 0))
        with patch.object(strands, 'shown', return_value=[(self.t, None, self.S)]):
            self.assertEqual(strands.pick(v, None, 20, 15), (15, self.t, 2))
            self.assertIsNone(strands.pick(v, None, 20, 16))
            d, t, share, p = strands.pick_line(v, None, 5, 10)
            self.assertEqual((d, t, share), (10, self.t, .2))
            self.assertEqual(p.toArray(), [5, 0, .25])
            self.assertIsNone(strands.pick_line(v, None, 5, 11))

    def test_box_and_frame(self):
        v = self.view
        extra = NS(at={4: V3(1, 0, 0), 5: V3(5, 0, 0), 6: V3(3, 0, 0)})  # fork.36: 3 anchors beat self.S's 2 (z<=1)
        rect = (-1, -1, 26, 1)
        s = Selection([8, 9])
        with patch.object(strands, 'shown', return_value=[(self.t, None, self.S), (NS(id=9), None, extra)]):
            self.assertFalse(ops.boxed(v, s, rect, False, [1]))
            self.assertTrue(ops.boxed(v, s, rect, False, []))
            self.assertEqual(s.strand, (9, [4, 5, 6]))
            center, r = strands.frame_box(v.P, s)
            self.assertEqual(center.toArray(), [3, 0, 0])
            self.assertAlmostEqual(r, 2.4)
            s.click_strand(8, 2)
            self.assertTrue(ops.boxed(v, s, rect, True, [1]))
            self.assertEqual(s.strand, (8, [2, 1]))
            # fork.36: z == 1 is included in boxed (matches screen_d).
            s.select_strand(8, [1])
            self.assertTrue(ops.boxed(v, s, (19, -1, 21, 1), True, [1]))
            self.assertEqual(s.strand, (8, [1, 2]))
            self.assertFalse(ops.boxed(v, s, (0, 10, 10, 20), False, []))


class StrandSheet(unittest.TestCase):
    def test_strand_rows_empty_and_missing(self):
        # fork.36: empty v1 sub shows Remove (not Add); missing or non-v1 sub shows Add.
        tool_stub = NS(
            GAP='GAP',
            block=lambda key, title, icon, inner, *a: ('block', key, inner),
            buttons=lambda ctx, *items: ('buttons', items),
            dim_op=lambda item, enabled: ('dim', item, enabled),
            field=lambda label, *items: ('field', label, items),
            why_item=lambda text: ('why', text),
        )
        pkg = ModuleType('hairmesh.blender')
        pkg.tool = tool_stub
        ctx = NS(scene=NS(hairmesh=NS(sel_curves='[8]', sel_anchors='', sel_strand='')))
        P = NS(of_type=lambda kind: [])

        def ops_in(tree):
            if isinstance(tree, tuple) and tree and tree[0] == 'op':
                return [tree[1]]
            if isinstance(tree, (list, tuple)):
                return [op for x in tree for op in ops_in(x)]
            return []

        with patch.dict(sys.modules, {'hairmesh.blender': pkg, 'hairmesh.blender.tool': tool_stub}):
            for p in ({'sub': {'v': 1, 'a': []}}, {'sub': {'v': 1, 'a': [['bad']]}}):
                out = ops.strand_rows(ctx, P, NS(id=8, p=p))
                found = ops_in(out)
                self.assertIn('hairmesh.strand_remove', found)
                self.assertNotIn('hairmesh.strand_add', found)
                self.assertNotIn('hairmesh.strand_reset', found)
            for p in ({}, {'sub': {'v': 2, 'a': []}}):
                out = ops.strand_rows(ctx, P, NS(id=8, p=p))
                found = ops_in(out)
                self.assertIn('hairmesh.strand_add', found)
                self.assertNotIn('hairmesh.strand_remove', found)
            out = ops.strand_rows(ctx, P, NS(id=8, p={'sub': {'v': 1, 'a': [[1, 1.0, 0, 0, 0]]}}))
            found = ops_in(out)
            self.assertIn('hairmesh.strand_remove', found)
            self.assertIn('hairmesh.strand_reset', found)
            self.assertNotIn('hairmesh.strand_add', found)

    def test_set_count_slider_no_drift_and_invalidation(self):
        # fork.36: stepping strand_count 8->...->20->...->8 resamples from drag-start base; external edits or ended() reset it.
        P = edit.new_project()
        c = edit.makeCurve(P, None)
        c.anchors = [edit.newAnchor(P, V3(0, y, 0)) for y in (0, 1, 2)]
        P.gen += 1
        curves.rebuild_dirty(P)
        t = TB.newTube(P, c, TB.builtinProfile('Diamond'))
        offs = {1: (0.04, -0.02, 0.01), 2: (0.09, -0.06, 0.03), 3: (-0.05, 0.08, -0.02),
                5: (0.11, 0.04, -0.05), 6: (-0.08, -0.07, 0.04), 8: (0.05, 0.06, -0.01)}
        base = t.p = SUB.placed(SUB.made(P, t, 8), offs)
        root = NS(name='Root')
        ctx = NS(scene=NS(hairmesh=NS(sel_curves=f'[{t.id}]', sel_anchors='', sel_strand='')))
        ends = [0]
        self.addCleanup(ops._SLIDE.clear)
        ops._SLIDE.clear()

        with (patch.object(ops.bpy, 'context', ctx, create=True),
              patch.object(ops.deferred, 'ended', side_effect=lambda: ends[0], create=True),
              patch.object(ops.deferred, 'changed', lambda _ctx, _root: None, create=True),
              patch.object(ops, '_selected', return_value=(root, P, t))):
            for v in (*range(9, 21), *range(19, 7, -1)):
                ops._set_count(None, v)
            want = SUB.rows(SUB.resampled(base, 8, False))
            got = SUB.rows(t.p)
            self.assertEqual(len(got), len(want))
            for r1, r2 in zip(got, want, strict=True):
                for a, b in zip(r1[1:], r2[1:], strict=True):
                    self.assertAlmostEqual(a, b, delta=1e-9)

            # External replacement of t.p invalidates the saved base.
            t.p = base
            ops._SLIDE.clear()
            ops._set_count(None, 12)
            t.p = SUB.reset(t.p)
            ops._set_count(None, 8)
            for r in SUB.rows(t.p):
                self.assertEqual(r[2:], (0.0, 0.0, 0.0))

            # Ending the deferred interaction invalidates the saved base.
            t.p = base
            ops._SLIDE.clear()
            ops._set_count(None, 12)
            mid = t.p
            ends[0] += 1
            ops._set_count(None, 8)
            want_mid = SUB.rows(SUB.resampled(mid, 8, False))
            for r1, r2 in zip(SUB.rows(t.p), want_mid, strict=True):
                for a, b in zip(r1[1:], r2[1:], strict=True):
                    self.assertAlmostEqual(a, b, delta=1e-12)
            self.assertGreater(max(abs(a - b) for r1, r2 in zip(SUB.rows(t.p), want) for a, b in zip(r1[2:], r2[2:])), 1e-6)


if __name__ == '__main__':
    unittest.main(verbosity=2)
