# SPDX-License-Identifier: GPL-3.0-or-later
"""Profile-only clipboard. Run with Blender 5.3's bundled Python."""
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hairmesh.core import curves, edit, hairmesh_io, modifier as MOD, tube
from hairmesh.core.vec3 import V3


class ProfileClip(unittest.TestCase):
    def setUp(self):
        P = self.P = edit.new_project()
        self.a, self.b, self.c = [edit.makeCurve(P, None) for _ in range(3)]
        for i, c in enumerate((self.a, self.b, self.c), 1):
            c.anchors = [edit.newAnchor(P, V3(i, y)) for y in (0, i)]
        curves.rebuild_dirty(P)
        self.src = tube.newTube(P, self.a, MOD.profileByName('Quad'))
        self.dst = tube.newTube(P, self.b, MOD.profileByName('Triangle'))
        self.src.p.update(rot0=90, r0=0.8, tipLen=0.4)
        self.dst.p.update(rot0=-20, rot1=50, rot2=-5, r0=0.11, r1=0.22, r2=0.05, tipLen=0.2, collapse=False)
        self.extra = tube.newExtra(P, self.dst, 'mask')
        self.extra.mask = [0.3] * 96
        self.dst.dirty = False

    def three(self):
        sections = tube.ownProfs(self.src)
        sections[1][1][0] = 0.7
        sections[2][2][1] = 0.6
        return MOD.copyProfile(self.src)[0]

    def test_single_replaces_three_preserving_settings_and_extra(self):
        tube.ownProfs(self.dst)
        clip, _ = MOD.copyProfile(self.src)
        self.assertEqual(set(clip), {'profile', 'profs'})
        self.assertIsNone(clip['profs'])
        settings = dict(self.dst.p)
        mask = self.extra.mask
        self.src.profile[0][0] = -0.8
        made, _ = MOD.pasteProfile(self.P, [self.dst.id], clip)
        self.assertEqual(made, [self.dst])
        self.assertTrue(self.dst.dirty)
        self.assertEqual(self.dst.profile, MOD.profileByName('Quad'))
        self.assertIsNone(self.dst.profs)
        self.assertEqual(self.dst.p, settings)
        self.assertEqual(tube.extrasOf(self.P, self.dst), [self.extra])
        self.assertIs(self.extra.mask, mask)
        self.assertEqual(mask, [0.3] * 96)
        self.dst.profile[0][0] = -0.2
        self.assertEqual(clip['profile'][0][0], -1)

    def test_three_sections_independent_and_new_target_defaults(self):
        clip = self.three()
        settings = dict(self.dst.p)
        self.src.profs[2][2][1] = 0.1
        made, _ = MOD.pasteProfile(self.P, [self.b.id, self.dst.id, self.c.id], clip)
        self.assertEqual(len(made), 2)
        target, new = made
        self.assertIs(target, self.dst)
        self.assertEqual(target.p, settings)
        self.assertEqual(new.src, self.c.id)
        self.assertEqual(new.p['r0'], tube.autoTubeRadius(self.P, self.c))
        self.assertEqual((new.p['rot0'], new.p['tipLen'], new.p['collapse']), (0, 0.25, True))
        self.assertIs(clip['profile'], clip['profs'][0])
        for t in made:
            self.assertIs(t.profile, t.profs[0])
            self.assertEqual(t.profs, clip['profs'])
        target.profs[2][2][1] = 0.9
        self.assertEqual(new.profs[2][2][1], 0.6)
        self.assertEqual(self.src.profs[2][2][1], 0.1)
        self.assertEqual(clip['profs'][2][2][1], 0.6)
        clip['profile'][0][0] = 0
        self.assertEqual(new.profile[0][0], -1)
        self.assertEqual(target.profile[0][0], -1)

    def test_save_restore(self):
        clip = self.three()
        MOD.pasteProfile(self.P, [self.b.id], clip)
        P = hairmesh_io.project_from_dict(hairmesh_io.project_to_dict(self.P), load=False)
        t = P.items[self.dst.id]
        self.assertEqual(t.profs, clip['profs'])
        self.assertIs(t.profile, t.profs[0])
        self.assertEqual(t.p, self.dst.p)
        self.assertEqual(P.items[self.extra.id].mask, self.extra.mask)

    def test_invalid_clip_does_not_partially_modify_targets(self):
        quad = MOD.profileByName('Quad')
        tri = MOD.profileByName('Triangle')
        invalid = [None, {}, 1, {'profile': []}, {'profile': tri[:2]}, {'profile': [None] * 4},
                   {'profile': [[0, 0], [1, 0], [0, float('nan')]]},
                   {'profile': quad, 'profs': []}, {'profile': quad, 'profs': [quad, quad, tri]},
                   {'profile': quad, 'profs': [quad, None, quad]},
                   {'profile': quad, 'profs': [MOD.profileByName('Trapezoid'), quad, quad]}]
        before = hairmesh_io.snapshot(self.P)
        for clip in invalid:
            self.assertIsNone(MOD.pasteProfile(self.P, [self.b.id, self.c.id], clip)[0])
        self.assertEqual(hairmesh_io.snapshot(self.P), before)
        self.assertFalse(self.dst.dirty)
        self.assertIsNone(MOD.copyProfile(None)[0])
        self.src.profs = [quad]
        self.assertIsNone(MOD.copyProfile(self.src)[0])

    def test_empty_and_ring_targets(self):
        clip, _ = MOD.copyProfile(self.src)
        self.assertIsNone(MOD.pasteProfile(self.P, [], clip)[0])
        self.c.ring = 999
        self.assertIsNone(MOD.pasteProfile(self.P, [self.c.id], clip)[0])
        self.assertEqual(len(self.P.tubes()), 2)

    def test_whole_modifier_clip_remains_separate(self):
        self.three()
        full, _ = MOD.copyModifier(self.src)
        MOD.pasteModifier(self.P, [self.dst.id], full)
        self.assertEqual(self.dst.p, self.src.p)
        self.assertIsNot(self.dst.p, self.src.p)
        self.assertIs(self.dst.profile, self.dst.profs[0])


if __name__ == '__main__':
    unittest.main()
