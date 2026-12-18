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
        self.view = NS(P=NS(S=NS(scale=5), settings=NS(view={})), project=lambda p: p.toArray() if p else None, px=lambda n: 1.5 * n)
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

    def test_batch_key_distinguishes_project_instance(self):
        # fork.36: two distinct Project objects with identical gen/rev must not share a batch cache key.
        P1 = edit.new_project()
        P2 = edit.new_project()
        P1.gen = P2.gen = 3
        P1.rev = P2.rev = 7
        root = NS(name='Root', matrix_world=((1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 1, 0), (0, 0, 0, 1)))
        sel = Selection([8], [], (8, [1]))
        k1 = strands._batch_key(root, P1, sel, True, True)
        k2 = strands._batch_key(root, P2, sel, True, True)
        self.assertNotEqual(k1, k2)
        self.assertEqual(k1, strands._batch_key(root, P1, sel.copy(), True, True))
        self.assertEqual(hash(k1), hash(strands._batch_key(root, P1, sel.copy(), True, True)))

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

    def test_hidden_and_inactive_not_picked(self):
        # fork.36: pick/boxed respect showAnchors, pick_line respects showCurves, boxed respects strands.active.
        v = self.view
        rect = (-1, -1, 26, 1)
        with patch.object(strands, 'shown', return_value=[(self.t, None, self.S)]):
            v.P.settings.view['showAnchors'] = False
            self.assertIsNone(strands.pick(v, None, 20, 15))
            s = Selection([8])
            self.assertFalse(ops.boxed(v, s, rect, False, []))
            self.assertIsNone(s.strand)
            self.assertIsNotNone(strands.pick_line(v, None, 5, 10))

            v.P.settings.view['showAnchors'] = True
            v.P.settings.view['showCurves'] = False
            self.assertIsNone(strands.pick_line(v, None, 5, 10))
            self.assertIsNotNone(strands.pick(v, None, 20, 15))

            v.P.settings.view['showCurves'] = True
            v_ctx = NS(P=v.P, project=v.project, px=v.px, context=NS())
            with patch.object(strands, 'active', return_value=False):
                s = Selection([8])
                self.assertFalse(ops.boxed(v_ctx, s, rect, False, []))
                self.assertIsNone(s.strand)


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
              patch.object(ops.deferred, 'on_restore', lambda _fn, key=None: None, create=True),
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

    def test_set_count_cancel_restores_selection(self):
        # fork.36: Esc on the Anchors slider restores the drag-start strand selection; failure keeps it too.
        P = edit.new_project()
        c = edit.makeCurve(P, None)
        c.anchors = [edit.newAnchor(P, V3(0, y, 0)) for y in (0, 1, 2)]
        P.gen += 1
        curves.rebuild_dirty(P)
        t = TB.newTube(P, c, TB.builtinProfile('Diamond'))
        base = t.p = SUB.made(P, t, 4)
        root = NS(name='Root')
        hm = NS(sel_curves='', sel_anchors='', sel_strand='')
        select.store(hm, Selection([t.id], [], (t.id, [2])))
        ctx = NS(scene=NS(hairmesh=hm), screen=None)
        cbs = []
        self.addCleanup(ops._SLIDE.clear)
        ops._SLIDE.clear()

        with (patch.object(ops.bpy, 'context', ctx, create=True),
              patch.object(ops.deferred, 'ended', return_value=0, create=True),
              patch.object(ops.deferred, 'changed', lambda _ctx, _root: None, create=True),
              patch.object(ops.deferred, 'on_restore', side_effect=lambda fn, key=None: cbs.append(fn), create=True),
              patch.object(ops, '_selected', return_value=(root, P, t))):
            # Failure inside resampled must not clear the strand selection.
            with patch.object(SUB, 'resampled', side_effect=RuntimeError('boom')):
                with self.assertRaises(RuntimeError):
                    ops._set_count(None, 6)
            self.assertEqual(select.load(hm).strand, (t.id, [2]))
            self.assertEqual(cbs, [])

            ops._set_count(None, 6)
            self.assertIsNone(select.load(hm).strand)
            self.assertEqual(len(cbs), 1)
            ops._set_count(None, 7)
            self.assertEqual(len(cbs), 1)

            # Deferred Esc restores the model and runs registered restore callbacks.
            t.p = base
            for fn in list(cbs):
                cbs.clear()
                fn()
            restored = select.load(hm).prune(P)
            self.assertEqual(restored.strand, (t.id, [2]))
            # Same branch condition as ops_select.delete_selection (sel.strand and not item).
            self.assertTrue(bool(restored.strand))

    def test_set_count_after_set_on_keeps_first_restore_and_original_scene(self):
        # fork.36: _set_count -> _set_on -> _set_count keeps the first restore callback and restores to original scene.
        P = edit.new_project()
        c = edit.makeCurve(P, None)
        c.anchors = [edit.newAnchor(P, V3(0, y, 0)) for y in (0, 1, 2)]
        P.gen += 1
        curves.rebuild_dirty(P)
        t = TB.newTube(P, c, TB.builtinProfile('Diamond'))
        base = t.p = SUB.made(P, t, 4)
        root = NS(name='Root')
        hm1 = NS(sel_curves='', sel_anchors='', sel_strand='')
        hm2 = NS(sel_curves='[]', sel_anchors='[]', sel_strand='')
        select.store(hm1, Selection([t.id], [], (t.id, [2])))
        scene1 = NS(name='Scene1', hairmesh=hm1)
        scene2 = NS(name='Scene2', hairmesh=hm2)
        ctx = NS(scene=scene1, screen=None, window=None, workspace=None)
        mod, _bpy_stub, _rec = DeferredRestore._load_deferred(None)
        self.addCleanup(ops._SLIDE.clear)
        ops._SLIDE.clear()

        with (patch.object(ops.bpy, 'context', ctx, create=True),
              patch.object(ops.deferred, 'ended', return_value=0, create=True),
              patch.object(ops.deferred, 'changed', lambda _ctx, _root: None, create=True),
              patch.object(ops.deferred, 'on_restore', side_effect=mod.on_restore, create=True),
              patch.object(ops, '_selected', return_value=(root, P, t))):
            ops._set_count(None, 6)
            self.assertIsNone(select.load(hm1).strand)
            ops._set_on(None, False)
            ops._set_count(None, 8)
            self.assertEqual(len(mod._S['on_restore']), 1)

            # Switch active scene before restore runs: must still restore to scene1.
            ctx.scene = scene2
            t.p = base
            mod._restore(ctx)
            self.assertEqual(select.load(hm1).prune(P).strand, (t.id, [2]))
            self.assertIsNone(select.load(hm2).strand)

    def test_set_count_preserves_inplace_keys(self):
        # fork.36: in-place keys (e.g. rRef from ensureTubeRef) added during a slider drag survive the next step.
        P = edit.new_project()
        c = edit.makeCurve(P, None)
        c.anchors = [edit.newAnchor(P, V3(0, y, 0)) for y in (0, 1, 2)]
        P.gen += 1
        curves.rebuild_dirty(P)
        t = TB.newTube(P, c, TB.builtinProfile('Diamond'))
        offs = {1: (0.04, -0.02, 0.01), 2: (0.09, -0.06, 0.03), 4: (-0.05, 0.08, -0.02)}
        base = SUB.placed(SUB.made(P, t, 4), offs)
        base.pop('rRef', None)
        t.p = base
        root = NS(name='Root')
        ctx = NS(scene=NS(hairmesh=NS(sel_curves=f'[{t.id}]', sel_anchors='', sel_strand='')), screen=None)
        self.addCleanup(ops._SLIDE.clear)
        ops._SLIDE.clear()

        with (patch.object(ops.bpy, 'context', ctx, create=True),
              patch.object(ops.deferred, 'ended', return_value=0, create=True),
              patch.object(ops.deferred, 'changed', lambda _ctx, _root: None, create=True),
              patch.object(ops.deferred, 'on_restore', lambda _fn, key=None: None, create=True),
              patch.object(ops, '_selected', return_value=(root, P, t))):
            ops._set_count(None, 6)
            t.p.update({'rRef': [1.0, 0.0, 0.0]})
            ops._set_count(None, 7)
            self.assertEqual(t.p.get('rRef'), [1.0, 0.0, 0.0])
            self.assertEqual(t.p['sub'], SUB.resampled(base, 7, False)['sub'])

    def test_strand_add_refuses_newer_version(self):
        # fork.36: strand_add refuses unknown/newer sub schema without overwriting t.p.
        P = edit.new_project()
        c = edit.makeCurve(P, None)
        c.anchors = [edit.newAnchor(P, V3(0, y, 0)) for y in (0, 1, 2)]
        P.gen += 1
        curves.rebuild_dirty(P)
        t = TB.newTube(P, c, TB.builtinProfile('Diamond'))
        future = {'sub': {'v': 2, 'a': [[1, 1.0, 0, 0, 0]]}}
        t.p = future
        root = NS(name='Root')
        ctx = NS(scene=NS(hairmesh=NS(sel_curves=f'[{t.id}]', sel_anchors='', sel_strand='')))
        reports = []
        op = ops.HAIRMESH_OT_strand_add()
        op.report = lambda lvl, msg: reports.append((lvl, msg))
        with (patch.object(ops, '_selected', return_value=(root, P, t)),
              patch.object(select, 'commit') as commit_mock):
            res = op.execute(ctx)
        self.assertEqual(res, {'CANCELLED'})
        self.assertIs(t.p, future)
        commit_mock.assert_not_called()
        self.assertTrue(any('newer version' in msg for _, msg in reports))

    def test_strand_reset_all_when_off(self):
        # fork.36: Reset All clears non-zero offsets even when Use the Adjustments is off.
        P = edit.new_project()
        c = edit.makeCurve(P, None)
        c.anchors = [edit.newAnchor(P, V3(0, y, 0)) for y in (0, 1, 2)]
        P.gen += 1
        curves.rebuild_dirty(P)
        t = TB.newTube(P, c, TB.builtinProfile('Diamond'))
        t.p = SUB.switched(SUB.placed(SUB.made(P, t, 4), {2: (0.1, 0.0, 0.0)}), False)
        root = NS(name='Root')
        ctx = NS(scene=NS(hairmesh=NS(sel_curves=f'[{t.id}]', sel_anchors='', sel_strand='')))
        reports = []
        op = ops.HAIRMESH_OT_strand_reset()
        op.scope = 'ALL'
        op.report = lambda lvl, msg: reports.append((lvl, msg))
        with (patch.object(ops, '_selected', return_value=(root, P, t)),
              patch.object(select, 'commit', return_value={'FINISHED'}) as commit_mock):
            self.assertEqual(op.execute(ctx), {'FINISHED'})
            commit_mock.assert_called_once()
            self.assertFalse(any(any(r[2:]) for r in SUB.rows(t.p)))
            # With all offsets now zero, a second Reset All refuses.
            self.assertEqual(op.execute(ctx), {'CANCELLED'})
            self.assertTrue(any('Nothing to reset' in msg for _, msg in reports))


class DeferredRestore(unittest.TestCase):
    def _load_deferred(self):
        package = ModuleType('hairmesh.blender')
        package.__path__ = [os.path.join(sys.path[0], 'hairmesh', 'blender')]
        recorded = []
        bpy_stub = NS(
            types=NS(Operator=object),
            app=NS(background=False, timers=NS(register=lambda *a, **kw: None, is_registered=lambda *a: False, unregister=lambda *a: None)),
            data=NS(objects={}),
            context=NS(screen=None),
        )
        stubs = {
            'hairmesh.blender': package,
            'bpy': bpy_stub,
            'hairmesh.blender.errorlog': NS(record=recorded.append),
            'hairmesh.blender.live': NS(hold=lambda *a: None, held=lambda *a: False, update=lambda *a, **kw: None,
                                        last_rebuild={}, _said_n=[0]),
            'hairmesh.blender.modal_keys': NS(current=lambda: None),
            'hairmesh.blender.owner': NS(visible=lambda _ctx: True),
            'hairmesh.blender.select': NS(redraw=lambda _ctx: None),
            'hairmesh.blender.session': NS(forget_model=lambda _n: None, get_project=lambda _r: None,
                                           save_project=lambda _r, _p: None, is_root=lambda _r: False,
                                           _text=lambda _r, _k: None),
            'hairmesh.blender.slow': NS(timed=lambda *a, **kw: (lambda fn: fn)),
        }
        sys.modules.pop('hairmesh.blender.deferred', None)
        with patch.dict(sys.modules, stubs):
            from hairmesh.blender import deferred as mod
        return mod, bpy_stub, recorded

    def test_on_restore_lifecycle(self):
        # fork.36: on_restore fires on _restore (catching errors), clears on _finish/_discard, skipped in background.
        mod, bpy_stub, recorded = self._load_deferred()
        ctx = NS(window=None, workspace=None, screen=None)
        calls = []

        def bad():
            calls.append('bad')
            raise RuntimeError('cb boom')

        mod.on_restore(bad)
        mod.on_restore(lambda: calls.append('ok'))
        mod._restore(ctx)
        self.assertEqual(calls, ['bad', 'ok'])
        self.assertEqual(len(recorded), 1)

        # Already cleared after _restore.
        calls.clear()
        mod._restore(ctx)
        self.assertEqual(calls, [])

        # _finish clears without calling.
        mod.on_restore(lambda: calls.append('finish'))
        mod._finish(ctx, None)
        mod._restore(ctx)
        self.assertEqual(calls, [])

        # _discard clears without calling.
        mod.on_restore(lambda: calls.append('discard'))
        mod._discard()
        mod._restore(ctx)
        self.assertEqual(calls, [])

        # Background mode does not register callbacks.
        bpy_stub.app.background = True
        mod.on_restore(lambda: calls.append('bg'))
        mod._restore(ctx)
        self.assertEqual(calls, [])

    def test_on_restore_cancel_clears_and_key_dedups(self):
        # fork.36: commit_setting.cancel clears on_restore without dropping pending state; duplicate keys keep the first.
        mod, _bpy_stub, _recorded = self._load_deferred()
        ctx = NS(window=None, workspace=None, screen=None,
                 window_manager=NS(event_timer_remove=lambda _t: None))
        calls = []

        # (a) cancel clears on_restore while keeping pending roots/dirty.
        mod._S['running'] = True
        mod._S['roots'].add('Root')
        mod._S['dirty'] = True
        mod.on_restore(lambda: calls.append('leaked'))
        op = mod.HAIRMESH_OT_commit_setting()
        op._timer = object()
        op.cancel(ctx)
        self.assertFalse(mod._S['running'])
        self.assertEqual(mod._S['on_restore'], [])
        self.assertEqual(mod._S['roots'], {'Root'})
        self.assertTrue(mod._S['dirty'])
        mod._restore(ctx)
        self.assertEqual(calls, [])

        # (b) duplicate key keeps only the first callback; None keys are not deduplicated; order preserved.
        mod.on_restore(lambda: calls.append('first'), key='k1')
        mod.on_restore(lambda: calls.append('dup'), key='k1')
        mod.on_restore(lambda: calls.append('other'), key='k2')
        mod.on_restore(lambda: calls.append('none1'))
        mod.on_restore(lambda: calls.append('none2'))
        self.assertEqual(len(mod._S['on_restore']), 4)
        mod._restore(ctx)
        self.assertEqual(calls, ['first', 'other', 'none1', 'none2'])


class InvokeRestore(unittest.TestCase):
    def test_click_and_rmb_restore_on_start_error(self):
        # fork.36: exception inside _strand_start rolls back selection (and inserted anchor for rmb) and re-raises.
        hm = NS(sel_curves='', sel_anchors='', sel_strand='')
        before = Selection([8], [], (8, [1]))
        select.store(hm, before)
        area = NS()
        ctx = NS(scene=NS(hairmesh=hm), area=area)
        ev = NS(mouse_region_x=10, mouse_region_y=20, shift=False, ctrl=False)
        p0 = {'sub': {'v': 1, 'a': [[1, 0.5, 0, 0, 0], [2, 1.0, 0, 0, 0]]}}
        p1 = {'sub': {'v': 1, 'a': [[1, 0.5, 0, 0, 0], [3, 0.75, 0, 0, 0], [2, 1.0, 0, 0, 0]]}}
        c = NS(closed=False, anchors=[])
        t = NS(id=8, src=1, p=p0, dirty=False)
        P = NS(items={1: c, 8: t}, rev=0)
        view = NS(P=P)
        headers = []

        class BoomOp:
            def _strand_start(self, *_a, **_kw):
                raise RuntimeError('start failed')

        with (patch.object(strands, 'active', return_value=True),
              patch.object(strands, 'pick', return_value=(1.0, t, 2)),
              patch.object(strands, 'pick_line', return_value=(1.0, t, 0.75, V3(0, 0, 0))),
              patch.object(strands, 'strand_wins', return_value=True),
              patch.object(ops.live, 'header', side_effect=lambda a, text: headers.append((a, text)), create=True),
              patch.object(SUB, 'inserted', return_value=(p1, 3))):
            with self.assertRaises(RuntimeError):
                ops.click(BoomOp(), ctx, ev, view, select.load(hm), None, None)
            self.assertEqual(select.load(hm).strand, (8, [1]))
            self.assertIs(t.p, p0)
            self.assertEqual(headers[-1], (area, None))

            headers.clear()
            with self.assertRaises(RuntimeError):
                ops.rmb(BoomOp(), ctx, ev, view, None)
            self.assertIs(t.p, p0)
            self.assertEqual(select.load(hm).strand, (8, [1]))
            self.assertEqual(headers[-1], (area, None))


if __name__ == '__main__':
    unittest.main(verbosity=2)
