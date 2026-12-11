# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.16: unit tests of the modal Patch tool rules (core/patchtool.py).
#   "<Blender 5.3>/5.3/python/bin/python.exe" -X utf8 tests/test_patch_tool.py
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import edit, patches as PT, patchtool as T       # noqa: E402
from hairmesh.core.vec3 import V3                                   # noqa: E402

RESULTS = []


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('PASS' if ok else 'FAIL', name, '|', detail, flush=True)


def curve(P, anchors):
    c = edit.makeCurve(P, None); c.anchors = list(anchors); c.dirty = True
    return c


def mid(P, a, b, lift):
    return edit.newAnchor(P, a.pos.clone().add(b.pos).multiplyScalar(0.5).add(V3(0, lift, 0)))


def same(p, q):
    return p.x == q.x and p.y == q.y and p.z == q.z


# ======================= action =======================
wheel_cases = (
    ('WHEELUPMOUSE',   False, False, False, 'cols+'),
    ('WHEELDOWNMOUSE', False, False, False, 'cols-'),
    ('WHEELUPMOUSE',   True,  False, False, 'rows+'),
    ('WHEELDOWNMOUSE', True,  False, False, 'rows-'),
    ('WHEELUPMOUSE',   False, True,  False, 'bulge+'),
    ('WHEELDOWNMOUSE', False, True,  False, 'bulge-'),
    ('WHEELUPMOUSE',   False, False, True,  'other'),          # (fork.16 review C1: Alt + wheel swallowed)
    ('WHEELDOWNMOUSE', False, False, True,  'other'),
)
for ev, sh, ct, al, want in wheel_cases:
    got = T.action(ev, 'PRESS', shift=sh, ctrl=ct, alt=al)
    check(f'action {ev} sh={sh} ct={ct} al={al} -> {want}', got == want, got)

check('action F PRESS -> flip', T.action('F', 'PRESS') == 'flip', T.action('F', 'PRESS'))
check('action Shift+F PRESS -> other', T.action('F', 'PRESS', shift=True) == 'other')
check('action Ctrl+F PRESS -> other', T.action('F', 'PRESS', ctrl=True) == 'other')
check('action Alt+F PRESS -> other', T.action('F', 'PRESS', alt=True) == 'other')

check('action LEFTMOUSE PRESS -> corner', T.action('LEFTMOUSE', 'PRESS') == 'corner')
check('action Alt+LEFTMOUSE PRESS -> pass', T.action('LEFTMOUSE', 'PRESS', alt=True) == 'pass')
check('action LEFTMOUSE DOUBLE_CLICK -> corner (review C4)', T.action('LEFTMOUSE', 'DOUBLE_CLICK') == 'corner')
check('action Alt+RIGHTMOUSE PRESS -> pass', T.action('RIGHTMOUSE', 'PRESS', alt=True) == 'pass')
check('KEYS: Space confirms too (review C6)', any(n == ('Enter', 'Space', 'RMB') and w == 'Confirm' for n, w in T.KEYS), T.KEYS)

for ev in ('RET', 'NUMPAD_ENTER', 'SPACE', 'RIGHTMOUSE'):
    got = T.action(ev, 'PRESS')
    check(f'action {ev} PRESS -> confirm', got == 'confirm', got)

check('action ESC PRESS -> cancel', T.action('ESC', 'PRESS') == 'cancel')

for ev in ('MIDDLEMOUSE', 'NUMPAD_5', 'NUMPAD_PLUS', 'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE', 'TRACKPADPAN', 'TIMER', 'TIMER_REPORT', 'NDOF_MOTION', 'LEFT_CTRL'):
    got = T.action(ev, 'PRESS')
    check(f'action {ev} -> pass', got == 'pass', got)
# review C1: every other key or click over the viewport is the tool's (swallowed), so X / Delete / G / R / S / Shift+D /
# Ctrl+Z / D / N do not run while it is open
for ev, kw in (('X', {}), ('DEL', {}), ('G', {}), ('R', {}), ('S', {}), ('D', {'shift': True}), ('Z', {'ctrl': True}), ('D', {}), ('N', {}), ('A', {}), ('TAB', {})):
    got = T.action(ev, 'PRESS', **kw)
    check(f'action {ev} {kw} -> other', got == 'other', got)

for ev in ('WHEELUPMOUSE', 'WHEELDOWNMOUSE', 'F', 'RET', 'NUMPAD_ENTER', 'SPACE', 'LEFTMOUSE', 'RIGHTMOUSE', 'ESC'):
    got = T.action(ev, 'RELEASE')
    check(f'action {ev} RELEASE -> None', got is None, got)


# ======================= apply: 4-sided patch =======================
P = edit.new_project()
C0 = edit.newAnchor(P, V3(-1, 1.5, -1)); C1 = edit.newAnchor(P, V3(1, 1.5, -1))
C2 = edit.newAnchor(P, V3(1, 1.5, 1)); C3 = edit.newAnchor(P, V3(-1, 1.5, 1))
q0 = curve(P, [C0, mid(P, C0, C1, 0.3), C1])
q1 = curve(P, [C2, mid(P, C1, C2, 0.3), C1])
q2 = curve(P, [C2, mid(P, C2, C3, 0.3), C3])
q3 = curve(P, [C3, mid(P, C3, C0, 0.3), C0])

pt, msg = PT.makePatch(P, [q0, q1, q2, q3], rows=3, cols=5)
check('4변 patch 생성', pt is not None and msg is None, msg)

cols0 = pt.cols
T.apply(P, pt, 'cols+')
T.apply(P, pt, 'cols+')
check('4변 apply cols+ 2회 -> cols + 2', pt.cols == cols0 + 2, (cols0, pt.cols))

rows0 = pt.rows
T.apply(P, pt, 'rows+')
check('4변 apply rows+ -> rows + 1', pt.rows == rows0 + 1, (rows0, pt.rows))

check('4변 시작 bulge == 0', pt.bulge == 0.0, pt.bulge)
for _ in range(3):
    T.apply(P, pt, 'bulge+')
check('4변 apply bulge+ 3회 -> 정확히 0.15', pt.bulge == 0.15, repr(pt.bulge))

for _ in range(30):
    T.apply(P, pt, 'bulge+')
rev_hi = P.rev
res_hi = T.apply(P, pt, 'bulge+')
check('4변 bulge 상한 1.0 고정', pt.bulge == 1.0 and res_hi is None and P.rev == rev_hi, (pt.bulge, res_hi))

for _ in range(50):
    T.apply(P, pt, 'bulge-')
rev_lo = P.rev
res_lo = T.apply(P, pt, 'bulge-')
check('4변 bulge 하한 -1.0 고정', pt.bulge == -1.0 and res_lo is None and P.rev == rev_lo, (pt.bulge, res_lo))

PT.setPatchProp(P, pt, 'bulge', 0.0)
f0 = pt.flip
T.apply(P, pt, 'flip')
f1 = pt.flip
T.apply(P, pt, 'flip')
f2 = pt.flip
check('4변 apply flip 토글', f0 is False and f1 is True and f2 is False, (f0, f1, f2))

PT.setPatchProp(P, pt, 'cols', 1)
rev_c1 = P.rev
res_c1 = T.apply(P, pt, 'cols-')
check('4변 cols 1에서 cols- -> 1 유지', pt.cols == 1 and res_c1 is None and P.rev == rev_c1, (pt.cols, res_c1))

PT.setPatchProp(P, pt, 'rows', 1)
rev_r1 = P.rev
res_r1 = T.apply(P, pt, 'rows-')
check('4변 rows 1에서 rows- -> 1 유지', pt.rows == 1 and res_r1 is None and P.rev == rev_r1, (pt.rows, res_r1))


# ======================= apply: 3-sided patch =======================
P3 = edit.new_project()
A = edit.newAnchor(P3, V3(-1, 1.5, -1))
B = edit.newAnchor(P3, V3(1, 1.5, -1))
Cc = edit.newAnchor(P3, V3(0, 1.5, 1.2))
m0 = mid(P3, A, B, 0.25)
t0 = curve(P3, [A, m0, B])
t1 = curve(P3, [B, mid(P3, B, Cc, 0.25), Cc])
t2 = curve(P3, [A, mid(P3, A, Cc, 0.25), Cc])

tp, msg = PT.makePatch(P3, [t0, t1, t2], rows=4, cols=2)
check('3변 patch 생성 (rows=4, cols=2)', tp is not None and msg is None and len(tp.sides) == 3, msg)

tri_valid = True
seen_cols = [tp.cols]
for _ in range(5):
    T.apply(P3, tp, 'cols+')
    seen_cols.append(tp.cols)
    if PT.countsError(3, tp.rows, tp.cols) is not None:
        tri_valid = False
check('3변 cols+: +2씩 증가, 2*rows-2(6)에서 정지', seen_cols == [2, 4, 6, 6, 6, 6], seen_cols)

rev_rmax = P3.rev
T.apply(P3, tp, 'rows-')
check('3변 rows-: cols//2 + 1(4)에서 정지', tp.rows == 4 and P3.rev == rev_rmax, (tp.rows, tp.cols))
if PT.countsError(3, tp.rows, tp.cols) is not None:
    tri_valid = False

down_cols = [tp.cols]
for _ in range(5):
    T.apply(P3, tp, 'cols-')
    down_cols.append(tp.cols)
    if PT.countsError(3, tp.rows, tp.cols) is not None:
        tri_valid = False
check('3변 cols-: -2씩 감소, 2에서 정지', down_cols == [6, 4, 2, 2, 2, 2], down_cols)

# rows=5, cols=4 -> rows- stops at cols//2 + 1 = 3
PT.setPatchProp(P3, tp, 'rows', 5)
PT.setPatchProp(P3, tp, 'cols', 4)
down_rows = [tp.rows]
for _ in range(5):
    T.apply(P3, tp, 'rows-')
    down_rows.append(tp.rows)
    if PT.countsError(3, tp.rows, tp.cols) is not None:
        tri_valid = False
check('3변 rows-(cols=4): 5 -> 4 -> 3에서 정지', down_rows == [5, 4, 3, 3, 3, 3], down_rows)
check('3변 모든 apply 결과가 countsError 통과', tri_valid)


# ======================= snapshot / restore =======================
PT.setPatchProp(P3, tp, 'rows', 6)
PT.setPatchProp(P3, tp, 'cols', 4)
PT.setPatchProp(P3, tp, 'bulge', 0.2)
PT.setPatchProp(P3, tp, 'flip', True)
d_orig = PT.patchData(P3, tp)
snap = T.snapshot(tp)

ok_tc, msg_tc = PT.toggleCorner(P3, tp, m0.id)
check('snapshot 테스트 준비: toggleCorner로 3변 -> 4변 변경', ok_tc and len(tp.sides) == 4, (ok_tc, msg_tc, len(tp.sides)))
PT.setPatchProp(P3, tp, 'rows', 9)
PT.setPatchProp(P3, tp, 'cols', 7)
PT.setPatchProp(P3, tp, 'bulge', -0.35)
PT.setPatchProp(P3, tp, 'flip', False)
check('snapshot은 원본 변/값 보존(깊은 복사)', snap['rows'] == 6 and snap['cols'] == 4 and snap['bulge'] == 0.2 and snap['flip'] is True and len(snap['sides']) == 3)

T.restore(P3, tp, snap)
check('restore 후 rows/cols/bulge/flip/sides 일치',
      tp.rows == snap['rows'] and tp.cols == snap['cols'] and tp.bulge == snap['bulge']
      and tp.flip == snap['flip'] and tp.sides == snap['sides'] and tp.dirty,
      (tp.rows, tp.cols, tp.bulge, tp.flip, len(tp.sides)))
d_restored = PT.patchData(P3, tp)
check('restore 후 patchData가 원본과 정확히 일치',
      d_restored is not None and d_restored.faces == d_orig.faces
      and len(d_restored.pos) == len(d_orig.pos)
      and all(same(a, b) for a, b in zip(d_restored.pos, d_orig.pos)))


# ======================= headerText =======================
pt_hdr, msg_hdr = PT.makePatch(P, [q0, q1, q2, q3], rows=9, cols=7)
PT.setPatchProp(P, pt_hdr, 'bulge', 0.15)
want_hdr = (
    'Patch 4 sides · 9 × 7 · Bulge 0.15 — '
    'Wheel: columns · Shift+Wheel: rows · Ctrl+Wheel: bulge · F: flip · '
    'Click anchor: corner · Enter: confirm · Esc: cancel'
)
got_hdr = T.headerText(pt_hdr)
check('headerText 4변 9x7 Bulge 0.15 정확 일치', got_hdr == want_hdr, got_hdr)

pend_int = T.headerText(None, 2)
pend_seq = T.headerText(None, ('a1', 'a2'))
check('headerText pending(int)에 2 corners 포함', '2 corners' in pend_int, pend_int)
check('headerText pending(seq)에 2 corners 포함', '2 corners' in pend_seq and pend_seq == pend_int, pend_seq)

bad = [n for ok, n in RESULTS if not ok]
print(f'SUMMARY 통과 {len(RESULTS) - len(bad)} / 실패 {len(bad)}')
sys.exit(1 if bad else 0)
