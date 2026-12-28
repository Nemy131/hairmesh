# SPDX-License-Identifier: GPL-3.0-or-later
# Every property that can be shown has a tooltip, and every choice written out in an enum too (fork.47). Reads the
# source alone: any Python, no Blender:
#   python tests/test_tooltips.py
import ast
import glob
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('HM_SRC') or os.path.join(os.path.dirname(HERE), 'hairmesh')
SKIP = {('ops_extra.py', '_deg')}                                   # (nothing calls it)


def called(x):
    return x.func.attr if isinstance(x.func, ast.Attribute) else getattr(x.func, 'id', '')


def props(tree):
    """(the name of the function around it, the call) of every bpy.props property"""
    def walk(node, fn):
        for x in ast.iter_child_nodes(node):
            if isinstance(x, ast.Call) and called(x).endswith('Property') and called(x)[0].isupper():
                yield fn, x
            yield from walk(x, x.name if isinstance(x, ast.FunctionDef) else fn)
    return walk(tree, None)


def rows(items, names):
    """the choices of an enum written in the call or in a constant of the add-on (`names`; the name alone, also through
    another module): tuples in a tuple or a list, or the one of a comprehension"""
    if isinstance(items, ast.Subscript):                            # (MODES[1:])
        items = items.value
    if isinstance(items, (ast.Name, ast.Attribute)):
        return [r for v in names.get(getattr(items, 'attr', getattr(items, 'id', '')), ()) for r in rows(v, {})]
    if isinstance(items, ast.ListComp):
        return [items.elt]
    return items.elts if isinstance(items, (ast.Tuple, ast.List)) else []


def main():
    seen = 0; bad = []; trees = []; names = {}
    for path in sorted(glob.glob(os.path.join(SRC, '**', '*.py'), recursive=True)):
        with open(path, encoding='utf-8') as fh:
            tree = ast.parse(fh.read())
        trees.append((os.path.basename(path), tree))
        for x in tree.body:
            if isinstance(x, ast.Assign) and isinstance(x.targets[0], ast.Name):
                names.setdefault(x.targets[0].id, []).append(x.value)
    for name, tree in trees:
        here = {x.targets[0].id: [x.value] for x in tree.body if isinstance(x, ast.Assign) and isinstance(x.targets[0], ast.Name)}
        for fn, x in props(tree):
            kw = {k.arg: k.value for k in x.keywords}
            hidden = 'options' in kw and any(isinstance(o, ast.Constant) and o.value == 'HIDDEN' for o in ast.walk(kw['options']))
            if None in kw or hidden or called(x) in ('PointerProperty', 'CollectionProperty') or (name, fn) in SKIP:
                continue
            seen += 1; at = f'{name}:{x.lineno}'
            d = kw.get('description')
            if d is None or isinstance(d, ast.Constant) and not (d.value or '').strip():
                bad.append(f'{at}: no description')
            for r in rows(kw.get('items'), {**names, **here}):
                if isinstance(r, ast.Tuple) and len(r.elts) >= 3 and isinstance(r.elts[2], ast.Constant) and not r.elts[2].value:
                    bad.append(f'{at}: a choice without a description')
    print('\n'.join(bad))
    print(f'SUMMARY {seen} properties, {len(bad)} without a tooltip', flush=True)
    sys.exit(1 if bad or seen < 200 else 0)


if __name__ == '__main__':
    main()
