# SPDX-License-Identifier: GPL-3.0-or-later
"""Wall preset semantics and atomic validation, without bpy."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hairmesh.core import edit, groups, hairmesh_io, surfaces, walls
from hairmesh.core import wall_presets as WP
from hairmesh.core.headobj import float32
from hairmesh.core.vec3 import V3


class WallPresets(unittest.TestCase):
    def setUp(self):
        P = self.P = edit.new_project()
        group = groups.createGroup(P, None, 'Hair')
        cs = [edit.makeCurve(P, group.id) for _ in range(4)]
        for x, c in enumerate(cs):
            c.anchors = [edit.newAnchor(P, V3(x, y)) for y in (0, 1)]
        self.src, self.a, self.b = [walls.makeSurface(P, a, b) for a, b in zip(cs, cs[1:])]
        self.src.p.update(segs=12, segOff=0.25, segSpread=-1, bulge=-0.3, flip=True,
                          tfade=0.15, bfade=0.4, b2on=True, b2segs=3, b2flip=True,
                          b2bulge=0.6, clean=True, other='source')
        self.preset = WP.capture(self.src)

    def test_defaults_and_effective_twin(self):
        self.a.p.update(segs=5, b2on=True)
        saved = WP.capture(self.a)
        self.assertEqual(saved['bfade'], 0.2)
        self.assertEqual(saved['tfade'], 0)
        self.assertNotIn('jfade', saved)
        twin = surfaces.twinWall(self.a)
        for key in ('segs', 'bulge', 'flip'):
            self.assertEqual(saved['b2' + key], twin.p[key])
        self.assertEqual(saved['b2segs'], 1)
        self.assertNotIn('other', self.preset)
        self.assertEqual(set(saved), set(walls.WALL_KEYS) - {'jfade'} | {'b2on', 'clean'})
        self.assertEqual(WP.apply(self.P, [self.a], saved), [])

    def test_multiple_order_identity_and_noop(self):
        self.a.p['other'] = 'target'
        identity = self.a.id, self.a.a, self.a.b, self.a.parent, self.a.name
        self.a.dirty = self.b.dirty = False
        start_gen = self.P.gen
        with patch.object(walls, 'setClean', wraps=walls.setClean) as clean:
            changed = WP.apply(self.P, [self.b, self.a, self.b, self.src], self.preset)
            self.assertEqual(changed, [self.b, self.a])
            clean.assert_called_once_with(self.P, [self.b, self.a], True)
        self.assertEqual(self.P.gen, start_gen + 1)
        self.assertEqual(identity, (self.a.id, self.a.a, self.a.b, self.a.parent, self.a.name))
        self.assertEqual(self.a.p['other'], 'target')
        self.assertNotIn('other', self.b.p)
        self.assertEqual(WP.capture(self.a), self.preset)
        self.assertEqual(WP.capture(self.b), self.preset)
        self.assertTrue(self.a.dirty and self.b.dirty)
        self.a.dirty = self.b.dirty = False
        old = self.P.gen, self.P.rev
        self.assertEqual(WP.apply(self.P, changed, self.preset), [])
        self.assertEqual(old, (self.P.gen, self.P.rev))
        self.assertFalse(self.a.dirty or self.b.dirty)
        self.a.p['segs'] = 2
        self.assertEqual(self.b.p['segs'], 12)
        self.assertEqual(self.preset['segs'], 12)

    def test_seam_membership_never_changes(self):
        self.a.p['jfade'] = 0.8
        WP.apply(self.P, [self.a, self.b], self.preset)
        self.assertEqual(self.a.p['jfade'], 0.8)
        self.assertNotIn('jfade', self.b.p)
        junction = dict(self.preset, jfade=0.3)
        self.assertEqual(WP.apply(self.P, [self.a, self.b], junction), [self.a])
        self.assertEqual(self.a.p['jfade'], 0.3)
        self.assertNotIn('jfade', self.b.p)
        self.assertEqual(WP.apply(self.P, [self.a, self.b], junction), [])

    def test_twin_toggle_then_override_and_disable(self):
        # Even fields that matched before the toggle have to survive its initialization.
        self.a.p.update(segs=4, bulge=0.6, flip=False)
        preset = dict(self.preset, b2segs=1)
        WP.apply(self.P, [self.a], preset)
        self.assertEqual(WP.capture(self.a), preset)
        off = dict(preset, b2on=False, b2bulge=0, b2flip=False)
        WP.apply(self.P, [self.a], off)
        self.assertFalse(surfaces.hasTwin(self.a))
        self.assertEqual(WP.capture(self.a), off)
        self.b.p.clear()
        WP.apply(self.P, [self.b], dict(preset, segs=1))
        self.assertEqual(self.b.p['segs'], 1)

    def test_json_and_project_round_trip(self):
        self.src.p.update(jfade=0.7, bfade=float32(0.02))
        saved = WP.capture(self.src)
        other = WP.validate(json.loads(json.dumps(saved)))
        self.assertEqual(saved, other)
        self.assertIsNot(saved, other)
        self.a.p['jfade'] = 0.3
        WP.apply(self.P, [self.a], other)
        restored = hairmesh_io.project_from_dict(hairmesh_io.project_to_dict(self.P), load=False)
        self.assertEqual(WP.capture(restored.items[self.a.id]), saved)

    def test_invalid_presets_never_touch_targets(self):
        invalid = [None, [], {}, dict(self.preset, a=7)]
        for key in self.preset.keys() - {'toff'}:
            invalid.append({k: v for k, v in self.preset.items() if k != key})
        for key, bad in {'segs': [True, 1.0, 13, 0], 'b2segs': [-1, 13], 'flip': [1],
                         'clean': ['yes'], 'b2on': [0], 'b2flip': [None], 'bulge': [float('nan'), 1.01],
                         'b2bulge': [-1.1], 'bfade': [0.01], 'jfade': [0, None], 'segOff': [float('inf')],
                         'segSpread': [-2], 'tfade': [-0.01, False, 1.1]}.items():
            invalid.extend(dict(self.preset, **{key: value}) for value in bad)
        before = hairmesh_io.snapshot(self.P), self.P.gen, self.P.rev
        for preset in invalid:
            with self.assertRaises(ValueError):
                WP.apply(self.P, [self.a, self.b], preset)
        self.assertEqual(before, (hairmesh_io.snapshot(self.P), self.P.gen, self.P.rev))

    def test_invalid_second_target_aborts_before_first(self):
        self.b.p['segSpread'] = float('nan')
        for target in (self.b, self.P.items[self.a.a], None, surfaces.twinWall(self.a)):
            before = dict(self.a.p), self.P.gen, self.P.rev
            with self.assertRaises(ValueError):
                WP.apply(self.P, [self.a, target], self.preset)
            self.assertEqual(before, (self.a.p, self.P.gen, self.P.rev))


if __name__ == '__main__':
    unittest.main()
