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
        extra = NS(at={4: V3(1, 0, 0), 5: V3(5, 0, 0)})
        rect = (-1, -1, 26, 1)
        s = Selection([8, 9])
        with patch.object(strands, 'shown', return_value=[(self.t, None, self.S), (NS(id=9), None, extra)]):
            self.assertFalse(ops.boxed(v, s, rect, False, [1]))
            self.assertTrue(ops.boxed(v, s, rect, False, []))
            self.assertEqual(s.strand, (9, [4, 5]))
            center, r = strands.frame_box(v.P, s)
            self.assertEqual(center.toArray(), [3, 0, 0])
            self.assertAlmostEqual(r, 2.4)
            s.click_strand(8, 2)
            self.assertTrue(ops.boxed(v, s, rect, True, [1]))
            self.assertEqual(s.strand, (8, [2, 1]))
            self.assertFalse(ops.boxed(v, s, (0, 10, 10, 20), False, []))


if __name__ == '__main__':
    unittest.main(verbosity=2)
