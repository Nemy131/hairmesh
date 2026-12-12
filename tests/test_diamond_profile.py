# SPDX-License-Identifier: GPL-3.0-or-later
"""Diamond profile and its actual tube geometry, using Blender 5.3's bundled Python."""
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hairmesh.core import curves, edit, modifier, tube
from hairmesh.core.vec3 import V3


class DiamondProfile(unittest.TestCase):
    def test_order_winding_and_lookup(self):
        self.assertEqual([name for name, _ in tube.BUILTIN_PROFILES],
                         ['Quad', 'Trapezoid', 'Triangle', 'Circle', 'Half circle', 'Diamond'])
        user = [{'name': 'Diamond', 'pts': tube.builtinProfile('Triangle')}]
        points = modifier.profileByName('Diamond', user)
        self.assertEqual(points, [[-1, 0], [0, -0.35], [1, 0], [0, 0.35]])
        self.assertGreater(sum(x * v - y * u for (x, y), (u, v) in zip(points, points[1:] + points[:1])), 0)

    def test_apply_rebuild_and_independent_copies(self):
        P = edit.new_project()
        a, b = [edit.makeCurve(P, None) for _ in range(2)]
        for x, c in enumerate((a, b), 1):
            c.anchors = [edit.newAnchor(P, V3(x, y, 0)) for y in (0, 2)]
        curves.rebuild_dirty(P)
        old = tube.newTube(P, a, tube.builtinProfile('Triangle'))
        old.p.update(collapse=False, rot0=32)
        settings = dict(old.p)
        points = modifier.modProfile('Diamond')
        made, _ = tube.applyModifier(P, [a.id, b.id], points)
        self.assertIs(made[0], old)
        self.assertEqual(old.p, settings)
        mesh, _ = tube.rebuildTube(P, old)
        self.assertEqual(mesh.n, 4)
        self.assertEqual(len(mesh.faces), 4 * (len(mesh.rings) - 1))
        self.assertEqual(mesh.faces[:4], [[0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]])
        for ring in mesh.rings:
            self.assertEqual(len(ring), 4)
            self.assertAlmostEqual(ring[0].distanceTo(ring[2]), 2 * old.p['r0'])
            self.assertAlmostEqual(ring[1].distanceTo(ring[3]), 0.7 * old.p['r0'])
        old.profile[0][0] = -0.1
        points[1][1] = -0.2
        self.assertEqual(made[1].profile, [[-1, 0], [0, -0.35], [1, 0], [0, 0.35]])
        self.assertEqual(tube.builtinProfile('Diamond'), made[1].profile)


if __name__ == '__main__':
    unittest.main()
