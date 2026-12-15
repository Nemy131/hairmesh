# SPDX-License-Identifier: GPL-3.0-or-later
"""Live Shader helpers with Blender's Python, without bpy."""
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
path = Path(__file__).resolve().parents[1] / 'hairmesh' / 'blender' / 'live_shader.py'
spec = importlib.util.spec_from_file_location('stub.live_shader', path)
shader = importlib.util.module_from_spec(spec)
bpy = NS(types=NS(Operator=object), app=NS(handlers=NS(persistent=lambda f: f)))
with patch.dict(sys.modules, {'bpy': bpy, 'stub': NS(owner=None, errorlog=None)}):
    spec.loader.exec_module(shader)


def socket(name, *nodes, kind='RGBA'):
    return NS(name=name, type=kind, is_linked=bool(nodes), links=[NS(from_node=n) for n in nodes])


def node(kind, *inputs):
    return NS(type=kind, inputs=list(inputs))


def output(*nodes, active=True):
    return NS(type='OUTPUT_MATERIAL', is_active_output=active, inputs={'Surface': socket('Surface', *nodes)})


class LiveShader(unittest.TestCase):
    def test_names(self):
        for name in ('baseCOLOR', ' Base Color ', 'Co Lor'):
            self.assertTrue(shader.color_name(name))
        for name in ('Base_Color', 'Tint Color', 'Color 2', 'Base'):
            self.assertFalse(shader.color_name(name))

    def test_nearest_active_surface(self):
        far = node('GROUP', socket('Color'))
        reroute = node('REROUTE', socket('', far))
        near = socket('BASE Color')
        bsdf = node('BSDF_PRINCIPLED', socket('Color', far), socket('Color', kind='VALUE'), near)
        mix = node('MIX_SHADER', socket('A', reroute), socket('B', bsdf))
        tree = NS(nodes=[output(far, active=False), output(mix)])
        self.assertIs(shader.color_input(tree), near)
        bsdf.inputs.pop()
        self.assertIs(shader.color_input(tree), far.inputs[0])

    def test_cycles_and_shared_groups(self):
        group = node('GROUP', socket('Tint'))
        group.node_tree = NS(nodes=[output(node('GROUP', socket('Color')))])
        group.inputs.append(socket('Color', group))
        self.assertIsNone(shader.color_input(NS(nodes=[output(node('RGB', socket('Color')), group)])))
        self.assertIsNone(shader.color_input(NS(nodes=[output(group, active=False)])))
        self.assertIsNone(shader.color_input(None))

    def test_M3_eevee_output_and_fallback(self):
        other, eevee = socket('Color'), socket('Color')
        tree = NS(nodes=[output(node('GROUP', other))],
                  get_output_node=lambda target: output(node('GROUP', eevee)) if target == 'EEVEE' else None)
        self.assertIs(shader.color_input(tree), eevee)
        tree.get_output_node = lambda target: None
        self.assertIs(shader.color_input(tree), other)

    def test_C4_skip_transparent(self):
        color = socket('Base Color')
        mix = node('MIX_SHADER', socket('A', node('BSDF_TRANSPARENT', socket('Color'))),
                   socket('B', node('BSDF_PRINCIPLED', color)))
        self.assertIs(shader.color_input(NS(nodes=[output(mix)])), color)

    def test_B4_A_M1_C1_stack_ownership(self):
        group = NS(name='Outline')
        mod = NS(type='NODES', persistent_uid=37, node_group=group)
        self.assertTrue(shader.matches(mod, [37, 'Outline']))
        self.assertFalse(shader.matches(mod, [38, 'Outline'], group))
        group.name = 'Renamed'
        self.assertFalse(shader.matches(mod, [37, 'Outline']))
        self.assertTrue(shader.matches(mod, [37, 'Outline'], group))
        self.assertFalse(shader.matches(mod, [37, 'Outline'], NS(name='Other')))
        group.name = 'Outline.001'
        other = NS(name='Outline')
        self.assertTrue(shader.matches(mod, [37, 'Outline.002']))
        self.assertTrue(shader.matches(mod, [37, 'Outline'], other, by_name=True))
        self.assertFalse(shader.matches(mod, [37, 'Outline'], other))
        self.assertFalse(shader.matches(mod, [37, 'Outline'], None, by_name=False))
        group.name = 'Outline'
        self.assertFalse(shader.matches(mod, [37, 'Outline'], NS(name='Renamed')))
        mod.node_group = None
        self.assertTrue(shader.matches(mod, [37, 'Outline']))
        self.assertFalse(shader.matches(mod, [38, 'Outline']))
        mod.type = 'SMOOTH'
        self.assertFalse(shader.matches(mod, [37, 'Outline']))

    def test_M5_bad_record(self):
        valid = dict(token='ok', colors=['Col'], mods=[[1, 'Shell']], wire=False)
        self.assertEqual(shader._record({shader.KEY: json.dumps(valid)}), valid)
        for value in ('{', 'null', '[]', 123, '{}', '""', 'true'):
            self.assertEqual(shader._record({shader.KEY: value}), {})
        for bad in (dict(mods=[[]]), dict(mods=[['x', 'Shell']]), dict(colors='Col'), dict(wire=1),
                    dict(mods=[[1, 'a'], [1, 'b']]), dict(token=[])):
            self.assertEqual(shader._record({shader.KEY: json.dumps(valid | bad)}), {})

    def test_B1_B7_writable(self):
        class Live(dict):
            type = 'MESH'
            library = override_library = None
            is_editable = True
            data = NS(library=None, override_library=None, users=1, use_fake_user=False, is_editable=True, is_editmode=False)

        ob = Live(hairmesh_type='live')
        self.assertTrue(shader.writable(ob))
        with patch.object(ob.data, 'users', 2), patch.object(ob.data, 'use_fake_user', True):
            self.assertTrue(shader.writable(ob))
        for target in (ob, ob.data):
            for key, value in [('library', True), ('override_library', True), ('is_editable', False)]:
                with patch.object(target, key, value):
                    self.assertFalse(shader.writable(ob))
        for key, value in [('users', 2), ('users', 0), ('is_editmode', True)]:
            with patch.object(ob.data, key, value):
                self.assertFalse(shader.writable(ob))
        ob['hairmesh_type'] = 'mesh'
        self.assertFalse(shader.writable(ob))

    def test_source(self):
        class Mesh(dict):
            type = 'MESH'
            name = 'Body'
            material_slots = [NS(material=None), NS(material=NS(node_tree=None)), NS(material=NS(node_tree=True))]

        ob = Mesh()
        h = NS(id_data=NS(objects={'Body': ob}), live_shader_source=ob)
        self.assertIs(shader.base_material(ob), ob.material_slots[2].material)
        for tag in ('live', 'mesh', 'live_shader', 'head'):
            ob['hairmesh_type'] = tag
            self.assertEqual(shader.source_poll(h, ob), tag == 'head')
        h.id_data.objects.clear()
        self.assertFalse(shader.source_poll(h, ob))
        self.assertTrue(shader.source_reason(h))

    def test_color_callback(self):
        h = NS(live_shader=False, live_shader_template=None, live_shader_color=(0.4, 0.5, 0.6), live_shader_color_source=None)
        shader.update_color(h, None)                                 # off, no template or material
        class Color:
            default_value = (0.4, 0.5, 0.6, 0.75)
        s = Color()
        h.live_shader = True
        with patch.object(shader, 'color_socket', return_value=s):
            shader.update_color(h, None)
            self.assertNotIn('default_value', vars(s))
            h.live_shader_color = (0.25, 0.8, 1.2)
            shader.update_color(h, None)
            self.assertEqual(s.default_value, (0.25, 0.8, 1.2, 0.75))


if __name__ == '__main__':
    unittest.main()
