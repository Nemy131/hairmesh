# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh): unit tests of 3ds Max's brush keys (core/brush.py maxDragKey, maxRadius, maxHardness,
# shellPress; core/lockdraw.py lock_key 'max_drag', max_dragged). Pure Python, no bpy:
#   "<Blender 5.3>/5.3/python/bin/python.exe" tests/test_brush_maxdrag.py
import itertools
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import anchorbrush as AB                         # noqa: E402
from hairmesh.core import brush as BR                               # noqa: E402
from hairmesh.core import lockdraw as LD                            # noqa: E402

RESULTS = []


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('PASS' if ok else 'FAIL', name, '|', detail, flush=True)


# ---- which left press starts a size drag ----
want = {(True, True, False): 'radius', (True, False, True): 'hardness'}
for shift, ctrl, alt, oskey in itertools.product((False, True), repeat=4):
    got = BR.maxDragKey(shift, ctrl, alt, oskey)
    exp = None if oskey else want.get((shift, ctrl, alt))
    check(f'maxDragKey shift={shift} ctrl={ctrl} alt={alt} oskey={oskey}', got == exp, f'{got!r} (기대 {exp!r})')

# ---- the values: vertical, up = bigger / harder, clamped ----
check('maxRadius 위로 40 px', BR.maxRadius(70, 40) == 110, BR.maxRadius(70, 40))
check('maxRadius 아래로 30 px', BR.maxRadius(70, -30) == 40, BR.maxRadius(70, -30))
check('maxRadius 정수', isinstance(BR.maxRadius(70, 12.6), int) and BR.maxRadius(70, 12.6) == 83, BR.maxRadius(70, 12.6))
check('maxRadius 최소 R_MIN', BR.maxRadius(70, -500) == BR.R_MIN, BR.maxRadius(70, -500))
check('maxRadius 최대 R_MAX', BR.maxRadius(70, 5000) == BR.R_MAX, BR.maxRadius(70, 5000))
check('maxRadius 0 px 그대로', BR.maxRadius(70, 0) == 70)
check('maxHardness 위로 50 px = +0.25', abs(BR.maxHardness(0.3, 50) - 0.55) < 1e-12, BR.maxHardness(0.3, 50))
check('maxHardness 아래로 40 px = -0.2', abs(BR.maxHardness(0.3, -40) - 0.1) < 1e-12, BR.maxHardness(0.3, -40))
check('maxHardness 0 아래로 안 내려감', BR.maxHardness(0.3, -1000) == 0, BR.maxHardness(0.3, -1000))
check('maxHardness 1 위로 안 올라감', BR.maxHardness(0.3, 1000) == 1, BR.maxHardness(0.3, 1000))
check('MAX_HARD_PX = Ctrl+RMB 드래그와 같은 200 px', BR.MAX_HARD_PX == 200)

# ---- the presses that still reach a stroke keep their operation ----
check('Shell: Shift+Ctrl+Alt 누름 허용', BR.shellPress(True, True, True))
check('Shell: Shift+Ctrl+Alt = 라소 지우기', BR.shellOp(True, True) == 'lasso_erase')
check('Shell: Alt 단독은 Blender 쪽', not BR.shellPress(False, False, True))
check('Shell: Ctrl+Alt는 Blender 쪽', not BR.shellPress(False, True, True))
check('Shell: Shift+Alt는 누름 대상 아님(경도 드래그가 먼저 가져감)', not BR.shellPress(True, False, True))
check('Shell: 일반·Ctrl·Shift 누름 허용', BR.shellPress(False, False, False) and BR.shellPress(False, True, False) and BR.shellPress(True, False, False))
check('Shell: Shift = 라소, Ctrl = 지우기, 없음 = 칠하기', (BR.shellOp(True, False), BR.shellOp(False, True), BR.shellOp(False, False)) == ('lasso', 'erase', 'paint'))
check('Anchor: Ctrl+Shift+Alt = 줄이기(기존)', AB.anchorOp(True, True, True) == 'shrink')
# fork.6: the anchor Brush's own keys (the owner's 3ds Max): Ctrl alone = radius drag, Shift alone = hardness drag
want_a = {(False, True, False): 'radius', (True, False, False): 'hardness'}
for shift, ctrl, alt, oskey in itertools.product((False, True), repeat=4):
    got = BR.anchorDragKey(shift, ctrl, alt, oskey)
    exp = None if oskey else want_a.get((shift, ctrl, alt))
    check(f'anchorDragKey shift={shift} ctrl={ctrl} alt={alt} oskey={oskey}', got == exp, f'{got!r} (기대 {exp!r})')
ops = {(s, c, a): AB.anchorOp(s, c, a) for s, c, a in itertools.product((False, True), repeat=3)}
check('Anchor fork.6: 없음 이동, Shift+Ctrl 부풀리기, Shift+Alt 스무드, Ctrl+Alt 줄이기',
      (ops[(False, False, False)], ops[(True, True, False)], ops[(True, False, True)], ops[(False, True, True)]) == ('move', 'inflate', 'smooth', 'shrink'), str(ops))
check('Anchor fork.6: Ctrl 단독·Shift 단독·Alt 단독은 획 아님', (ops[(False, True, False)], ops[(True, False, False)], ops[(False, False, True)]) == (None, None, None), str(ops))
check('Anchor fork.6: 드래그 키와 획 키가 겹치지 않음', all((BR.anchorDragKey(s, c, a) is None) or (ops[(s, c, a)] is None) for s, c, a in ops))
check('Anchor fork.6: 모든 조합이 드래그·획·Blender 중 하나', all((BR.anchorDragKey(s, c, a) is not None) or (ops[(s, c, a)] is not None) or (a and not c and not s) for s, c, a in ops))
check('Weight: Shift 스무드, Ctrl 반전, Ctrl+Alt 지우기 기존 그대로',
      (BR.weightOp('thick', True, False, False), BR.weightOp('thick', False, True, False), BR.weightOp('thick', False, True, True)) == ('smooth', 'invert', 'erase'))
check('Density: Shift 스무드, Ctrl 지우기 기존 그대로', (BR.tipOp(True, False), BR.tipOp(False, True)) == ('smooth', 'erase'))

# ---- the Lock width (Draw > Lock) ----
check('Lock: Ctrl+Shift+LMB = max_drag', LD.lock_key('LEFTMOUSE', 'PRESS', True, True, False) == 'max_drag')
check('Lock: Ctrl+Shift+Alt+LMB 아님', LD.lock_key('LEFTMOUSE', 'PRESS', True, True, True) is None)
check('Lock: LMB / Ctrl+LMB / Shift+LMB는 그리기 쪽', all(LD.lock_key('LEFTMOUSE', 'PRESS', s, c, False) is None for s, c in ((False, False), (False, True), (True, False))))
check('Lock: 빠른 두 번째 누름(DOUBLE_CLICK)도 max_drag', LD.lock_key('LEFTMOUSE', 'DOUBLE_CLICK', True, True, False) == 'max_drag')
check('Lock: 일반 더블클릭은 아님', LD.lock_key('LEFTMOUSE', 'DOUBLE_CLICK', False, False, False) is None and LD.lock_key('LEFTMOUSE', 'DOUBLE_CLICK', True, True, True) is None)
check('Lock: 그리는 중 DOUBLE_CLICK도 폭 세션으로', LD.leave_to_width('LEFTMOUSE', 'DOUBLE_CLICK', True, True, False, False))
check('Lock: LMB 뗌은 아님', LD.lock_key('LEFTMOUSE', 'RELEASE', True, True, False) is None)
check('Lock: Cmd(oskey)는 아님', LD.lock_key('LEFTMOUSE', 'PRESS', True, True, False, oskey=True) is None)
check('Lock: 그리는 중에도 폭 세션으로 넘김', LD.leave_to_width('LEFTMOUSE', 'PRESS', True, True, False, False))
check('Lock: 일반 LMB는 그리기에 남김', not LD.leave_to_width('LEFTMOUSE', 'PRESS', False, False, False, False))
check('Lock: 기존 키 그대로', (LD.lock_key('LEFT_BRACKET', 'PRESS', False, False, False), LD.lock_key('F', 'PRESS', False, False, False), LD.lock_key('RIGHTMOUSE', 'PRESS', False, True, False)) == ('smaller', 'radial', 'drag'))
check('Lock: max_dragged 위로 25 px = 폭 +50', LD.max_dragged(60, 25) == 110, LD.max_dragged(60, 25))
check('Lock: max_dragged 아래로 최소 폭', LD.max_dragged(60, -1000) == LD.W_MIN, LD.max_dragged(60, -1000))
check('Lock: max_dragged 최대 폭', LD.max_dragged(60, 5000) == LD.W_MAX, LD.max_dragged(60, 5000))

# ---- the message after Add Proxy Shell names the keys of now ----
_src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'hairmesh', 'core', 'topology.py'), encoding='utf-8').read()
check('Add Proxy Shell 안내: 라소 지우기 = Shift+Ctrl+Alt', 'Shift+Ctrl+Alt — lasso erase' in _src and 'Shift+Ctrl — lasso erase' not in _src)

failed = [n for ok, n in RESULTS if not ok]
print(f'SUMMARY 통과 {len(RESULTS) - len(failed)} / 실패 {len(failed)}')
sys.exit(1 if failed else 0)
