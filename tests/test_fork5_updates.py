# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh): unit test of the preferences' Updates box (hairmesh/blender/updates.py) in 1.2.0+fork.5:
# no button, no repository code, the notice lines, and the read-only warning when the original HairMesh repository is
# still in Get Extensions. Pure Python with stand-in layout and context objects (updates.py needs no bpy):
#   "<Blender 5.3>/5.3/python/bin/python.exe" -X utf8 tests/test_fork5_updates.py
import importlib.util
import os
import sys
from types import SimpleNamespace

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(os.path.dirname(HERE), 'hairmesh', 'blender', 'updates.py')
RESULTS = []


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('PASS' if ok else 'FAIL', name, '|', detail, flush=True)
    return ok


spec = importlib.util.spec_from_file_location('fork5_updates', PATH)
U = importlib.util.module_from_spec(spec)
spec.loader.exec_module(U)                                          # (loaded alone: the package's __init__ imports bpy)
src = open(PATH, encoding='utf-8').read()


class Layout:
    """records what the box draws: labels (text, icon) and any operator or property (there must be none)"""
    def __init__(self, log):
        self.log = log

    def box(self):
        return self

    def label(self, text='', icon='NONE'):
        self.log.append(('label', text, icon))

    def operator(self, *a, **k):
        self.log.append(('operator', a, k))
        return SimpleNamespace()

    def prop(self, *a, **k):
        self.log.append(('prop', a, k))


def title_row(box, title, icon):
    box.log.append(('title', title, icon))
    return box


def context(*urls):
    repos = [SimpleNamespace(name=f'Repo {i}', remote_url=u) for i, u in enumerate(urls)]
    return SimpleNamespace(preferences=SimpleNamespace(extensions=SimpleNamespace(repos=repos)))


def draw(ctx):
    log = []
    U.draw(Layout(log), ctx, title_row)
    return log


import ast  # noqa: E402
tree = ast.parse(src)
calls = [n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, 'id', '') for n in ast.walk(tree) if isinstance(n, ast.Call)]
strs = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)][1:]   # (the module docstring aside)
check('원본 저장소를 등록·동기화하는 호출이 없음(.new, sync, operator 클래스)', not [c for c in calls if c in ('new', 'repo_sync', 'sync', 'package_upgrade_all', 'register_class')]
      and not hasattr(U, 'INDEX_URL') and not [x for x in strs if '://' in x], str(calls))   # (no repository URL to add: only the host and path that recognise one)
log = draw(context('https://extensions.blender.org/api/v1/extensions/', ''))
texts = [x[1] for x in log if x[0] == 'label']
check('Updates 상자: 제목 + 안내 3줄, 버튼·속성 없음', log[0] == ('title', 'Updates', 'INFO') and len(texts) == 3 and not [x for x in log if x[0] in ('operator', 'prop')], str(log))
check('안내문: 비공식 포크, Blender로 업데이트 안 됨, 새 빌드는 포크 저장소', 'Unofficial Fork' in texts[0] and 'Not Updated Through Blender' in texts[1] and 'github.com/Nemy131/hairmesh' in texts[2], str(texts))
log = draw(context('https://extensions.blender.org/api/v1/extensions/', 'https://Riel-Gab.github.io/hairmesh/extensions/index.json'))
warn = [x for x in log if x[0] == 'label' and x[2] == 'ERROR']
check('예전에 등록한 원본 저장소가 있으면 경고 1건(이름 포함)과 제거 안내', len(warn) == 1 and '"Repo 1"' in warn[0][1] and any('Remove It' in x[1] for x in log if x[0] == 'label'), str(log))
for url, want in (('https://riel-gab.github.io/hairmesh/extensions/index.json', True), ('HTTPS://RIEL-GAB.GITHUB.IO/hairmesh/extensions/index.json/', True),
                  ('https://riel-gab.github.io/hairmesh/extensions/index.json?x=1', True), ('https://riel-gab.github.io/hairmesh-tools/extensions/index.json', False),
                  ('https://riel-gab.github.io/hairmesh/', False), ('https://example.com/riel-gab.github.io/hairmesh/extensions/index.json', False), ('', False), (None, False)):
    check(f'원본 저장소 판정: {url!r} -> {want}', U.is_original(url) == want)
check('접두어만 같은 저장소(hairmesh-tools)는 경고하지 않음', not [x for x in draw(context('https://riel-gab.github.io/hairmesh-tools/extensions/index.json')) if x[0] == 'label' and x[2] == 'ERROR'])
check('경고만, 저장소를 바꾸는 호출 없음', not [x for x in log if x[0] in ('operator', 'prop')])
check('저장소 목록을 읽을 수 없는 context에서도 예외 없음', draw(SimpleNamespace()) and True)
check('register/unregister가 아무것도 하지 않음', U.register() is None and U.unregister() is None)

failed = [n for ok, n in RESULTS if not ok]
print(f'SUMMARY 통과 {len(RESULTS) - len(failed)} / 실패 {len(failed)}')
sys.exit(1 if failed else 0)
