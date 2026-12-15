# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh): live test of 3ds Max's brush keys (Shift+Ctrl + LMB drag = radius, Shift+Alt + LMB drag =
# hardness, up = bigger / harder; the Shell's lasso erase on Shift+Ctrl+Alt; the Draw's Lock width on Shift+Ctrl + LMB
# drag) and of the brush keys of before ([ ], F, Shift+F, Ctrl + RMB drag, the strokes' modifiers), in a real Blender
# window with simulated events. Blender 5.3.0 only:
#   powershell -ExecutionPolicy Bypass -File tests/run_live.ps1 -Test tests/bl_live_brush_maxdrag_test.py -Log <log>
# Environment: HM_SRC = the hairmesh add-on folder (default: ../hairmesh), HM_EXAMPLE = the Wolfcut .hairmesh.
# The add-on is copied into a temporary extension repository and enabled from there; preferences are never saved.
# Output: "[LIVE] PASS|FAIL <check> | detail", then "[LIVE] SUMMARY 통과 n / 실패 m"; exit code 0 only when all passed.
import sys
sys.dont_write_bytecode = True
import importlib
import os
import shutil
import tempfile
import traceback

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('HM_SRC') or os.path.join(os.path.dirname(HERE), 'hairmesh')
EXAMPLE = os.environ.get('HM_EXAMPLE') or r'D:\work\아무거나\ZN\Stylized HairMesh Creator HTML V1.0.2\Examples\ExampleProject-Wolfcut.hairmesh'
REPO_MOD = 'maxdrag_test'
OUR = f'bl_ext.{REPO_MOD}.hairmesh'

bpy.context.preferences.use_preferences_save = False
bpy.context.preferences.view.smooth_view = 0
RESULTS = []
ERRORS = []
TMP = None


def log(*a):
    print('[LIVE]', ' '.join(str(x) for x in a), flush=True)


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('[LIVE]', 'PASS' if ok else 'FAIL', name, '|', detail, flush=True)
    return ok


_hook0 = sys.excepthook


def _hook(t, v, tb):
    ERRORS.append(''.join(traceback.format_exception(t, v, tb)))
    _hook0(t, v, tb)


sys.excepthook = _hook

wm = bpy.context.window_manager
win = wm.windows[0]


def wait(n=3):
    for _ in range(n):
        yield


def view3d():
    areas = [a for a in win.screen.areas if a.type == 'VIEW_3D']
    area = max(areas, key=lambda a: a.width * a.height)
    return area, next(r for r in area.regions if r.type == 'WINDOW')


def ov(**kw):
    area, region = view3d()
    return bpy.context.temp_override(window=win, area=area, region=region, **kw)


def m(name):
    return importlib.import_module(f'{OUR}.{name}')


def ev(t, v, x, y, **k):
    """x, y: region pixels"""
    _a, r = view3d()
    win.event_simulate(type=t, value=v, x=int(round(r.x + x)), y=int(round(r.y + y)), **k)


def setup():
    global TMP
    TMP = tempfile.mkdtemp(prefix='maxdrag_')
    shutil.copytree(SRC, os.path.join(TMP, 'hairmesh'), ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    repo = bpy.context.preferences.extensions.repos.new(name=REPO_MOD, module=REPO_MOD, custom_directory=TMP, source='USER')
    if hasattr(repo, 'use_custom_directory'):
        repo.use_custom_directory = True
    with ov():
        bpy.ops.preferences.addon_enable(module=OUR)
    return OUR in bpy.context.preferences.addons


def root_and_P():
    session = m('blender.session')
    with ov():
        root = session.find_root(bpy.context)
    if root is None:
        root = next(o for o in bpy.context.scene.objects if o.get('hairmesh_text'))
        bpy.context.view_layer.objects.active = root
    return root, session.get_project(root)


def text_sig():
    root, _P = root_and_P()
    return root.get('hairmesh_text')


def op():
    return m('blender.brush').STATE.get('op')


def bp():
    return wm.hairmesh_brush


KEYS = {'a_radius': (('LEFT_CTRL', 'ctrl'),), 'a_hardness': (('LEFT_SHIFT', 'shift'),),   # (fork.6: the anchor Brush)
        'radius': (('LEFT_SHIFT', 'shift'), ('LEFT_CTRL', 'ctrl')), 'hardness': (('LEFT_SHIFT', 'shift'), ('LEFT_ALT', 'alt')),
        'lasso_erase': (('LEFT_SHIFT', 'shift'), ('LEFT_CTRL', 'ctrl'), ('LEFT_ALT', 'alt'))}


def mods_down(x, y, which):
    held = {}
    for key, flag in KEYS[which]:
        held[flag] = True
        ev(key, 'PRESS', x, y, **held)
    return held


def mods_up(x, y, which):
    held = {flag: True for _k, flag in KEYS[which]}
    for key, flag in reversed(KEYS[which]):
        del held[flag]
        ev(key, 'RELEASE', x, y, **held)


def max_drag(x, y, which, dy, end='release', probe=None):
    """a Shift+Ctrl / Shift+Alt left drag of dy px upwards (4 moves); end: 'release' (keeps), 'esc' or 'rmb' (puts back,
    then the button goes up); probe(): called while the button is still down, after the last move"""
    ev('MOUSEMOVE', 'NOTHING', x, y); yield from wait(2)
    held = mods_down(x, y, which); yield from wait(2)
    ev('LEFTMOUSE', 'PRESS', x, y, **held); yield from wait(3)
    for k in range(1, 5):
        ev('MOUSEMOVE', 'NOTHING', x, y + dy * k / 4, **held); yield from wait(2)
    if probe is not None:
        probe()
    if end == 'esc':
        ev('ESC', 'PRESS', x, y + dy, **held); ev('ESC', 'RELEASE', x, y + dy, **held); yield from wait(2)
    elif end == 'rmb':
        ev('RIGHTMOUSE', 'PRESS', x, y + dy, **held); ev('RIGHTMOUSE', 'RELEASE', x, y + dy, **held); yield from wait(2)
    ev('LEFTMOUSE', 'RELEASE', x, y + dy, **held); yield from wait(3)
    mods_up(x, y + dy, which); yield from wait(3)


def max_checks(label, x, y, kind_keys, rk='radius', hk='hardness'):
    """the radius and hardness drags in the running session; kind_keys: the status bar's keys when idle"""
    BRU = m('blender.brush'); MK = m('blender.modal_keys'); BR = m('core.brush')
    o = op(); ui = o.ui
    b = bp(); b.brush_radius = 70; b.brush_hardness = 0.3
    yield from wait(2)
    sig = text_sig()
    seen = {}

    def probe_r():
        a = op().adjust
        seen['r'] = (None if a is None else a['what'], None if a is None else a.get('centre'), op().stroke, MK._keys[0], bp().brush_radius, bp().brush_hardness)
    yield from max_drag(x, y, rk, 40, probe=probe_r)
    what, centre, stroke, keys, r_mid, h_mid = seen['r']
    check(f'{label}: {rk} LMB 드래그 = 반경 조절 상태', what == 'max_radius' and stroke is None, f'adjust {what}, stroke {stroke}')
    check(f'{label}: 원은 누른 자리에 고정', centre == (x, y), f'{centre}')
    check(f'{label}: 드래그 중 상태 표시줄 = 반경 드래그 키', keys == BRU.ADJUST_KEYS['max_radius'], f'{keys}')
    exp = BR.maxRadius(70, 40 / ui)
    check(f'{label}: 위로 40 px → 반경 {exp}', r_mid == exp and abs(h_mid - 0.3) < 1e-6, f'반경 {r_mid}, 경도 {h_mid}')
    check(f'{label}: 놓으면 반경 유지·조절 끝', bp().brush_radius == exp and op().adjust is None, f'{bp().brush_radius}, adjust {op().adjust}')
    check(f'{label}: 조절 뒤 상태 표시줄 원래대로', MK._keys[0] == kind_keys, f'{MK._keys[0]}')
    check(f'{label}: 반경 조절은 칠하지 않음(프로젝트 그대로)', text_sig() == sig)

    r1 = bp().brush_radius
    yield from max_drag(x, y, rk, -30, end='esc')
    check(f'{label}: 반경 드래그 Esc → 되돌림', bp().brush_radius == r1 and op() is not None and op().adjust is None, f'{bp().brush_radius} (기대 {r1}), 세션 {op() is not None}')
    yield from max_drag(x, y, rk, -30, end='rmb')
    check(f'{label}: 반경 드래그 우클릭 → 되돌림', bp().brush_radius == r1 and op().adjust is None, f'{bp().brush_radius} (기대 {r1})')

    def probe_h():
        a = op().adjust
        seen['h'] = (None if a is None else a['what'], op().stroke, bp().brush_radius, bp().brush_hardness)
    yield from max_drag(x, y, hk, 50, probe=probe_h)
    what, stroke, r_mid, h_mid = seen['h']
    exp_h = BR.maxHardness(0.3, 50 / ui)
    check(f'{label}: {hk} LMB 드래그 = 경도 조절 상태', what == 'max_hardness' and stroke is None, f'adjust {what}, stroke {stroke}')
    check(f'{label}: 위로 50 px → 경도 {exp_h:.3f}, 반경 그대로', abs(h_mid - exp_h) < 1e-6 and r_mid == r1, f'경도 {h_mid:.3f}, 반경 {r_mid}')
    check(f'{label}: 놓으면 경도 유지', abs(bp().brush_hardness - exp_h) < 1e-6 and op().adjust is None)
    h1 = bp().brush_hardness
    yield from max_drag(x, y, hk, -40, end='esc')
    check(f'{label}: 경도 드래그 Esc → 되돌림', abs(bp().brush_hardness - h1) < 1e-6 and op().adjust is None, f'{bp().brush_hardness:.3f} (기대 {h1:.3f})')
    check(f'{label}: 두 드래그 모두 칠하지 않음', text_sig() == sig)


def old_keys(label, x, y):
    """[ ], F, Shift+F, Ctrl + RMB drag still work"""
    BR = m('core.brush'); BRU = m('blender.brush')
    o = op(); ui = o.ui
    b = bp(); b.brush_radius = 70; b.brush_hardness = 0.3
    ev('MOUSEMOVE', 'NOTHING', x, y); yield from wait(2)
    ev('LEFT_BRACKET', 'PRESS', x, y); ev('LEFT_BRACKET', 'RELEASE', x, y); yield from wait(2)
    check(f'{label}: [ 반경 줄임(기존)', b.brush_radius == int(round(BR.smaller(70))), f'{b.brush_radius}')
    ev('RIGHT_BRACKET', 'PRESS', x, y); ev('RIGHT_BRACKET', 'RELEASE', x, y); yield from wait(2)
    r0 = b.brush_radius
    ev('F', 'PRESS', x, y); ev('F', 'RELEASE', x, y); yield from wait(2)
    ev('MOUSEMOVE', 'NOTHING', x + 30, y); yield from wait(2)
    ev('LEFTMOUSE', 'PRESS', x + 30, y); ev('LEFTMOUSE', 'RELEASE', x + 30, y); yield from wait(3)
    check(f'{label}: F 가로 30 px 반경(기존)', b.brush_radius == BRU.radial_radius(r0, 30 / ui) and op().adjust is None and op().stroke is None, f'{b.brush_radius}')
    ev('MOUSEMOVE', 'NOTHING', x, y); yield from wait(2)
    ev('LEFT_SHIFT', 'PRESS', x, y, shift=True); ev('F', 'PRESS', x, y, shift=True); ev('F', 'RELEASE', x, y, shift=True); ev('LEFT_SHIFT', 'RELEASE', x, y); yield from wait(2)
    ev('MOUSEMOVE', 'NOTHING', x + 33, y); yield from wait(2)
    ev('RET', 'PRESS', x + 33, y); ev('RET', 'RELEASE', x + 33, y); yield from wait(3)
    check(f'{label}: Shift+F 경도(기존)', abs(b.brush_hardness - BRU.radial_hardness(0.3, 33 / ui)) < 1e-6 and op().adjust is None, f'{b.brush_hardness:.3f}')
    r0, h0 = b.brush_radius, b.brush_hardness
    ev('MOUSEMOVE', 'NOTHING', x, y); yield from wait(2)
    ev('LEFT_CTRL', 'PRESS', x, y, ctrl=True); ev('RIGHTMOUSE', 'PRESS', x, y, ctrl=True); yield from wait(2)
    ev('MOUSEMOVE', 'NOTHING', x + 20, y + 20, ctrl=True); yield from wait(2)
    ev('RIGHTMOUSE', 'RELEASE', x + 20, y + 20, ctrl=True); ev('LEFT_CTRL', 'RELEASE', x + 20, y + 20); yield from wait(3)
    er, eh = BR.adjust(r0, h0, 20 / ui, -20)
    check(f'{label}: Ctrl+우클릭 드래그 둘 다(기존)', b.brush_radius == int(round(er)) and abs(b.brush_hardness - eh) < 1e-6 and op().adjust is None,
          f'{b.brush_radius}/{b.brush_hardness:.3f} (기대 {int(round(er))}/{eh:.3f})')


def press_op(x, y, flags, keys):
    """the stroke's op a left press with these modifiers starts (None: no stroke), the stroke dropped with Esc"""
    ev('MOUSEMOVE', 'NOTHING', x, y); yield from wait(2)
    held = {}
    for key, flag in keys:
        held[flag] = True; ev(key, 'PRESS', x, y, **held)
    yield from wait(1)
    ev('LEFTMOUSE', 'PRESS', x, y, **held); yield from wait(3)
    s = op().stroke
    got = None if s is None else (s['op'], 'lasso' in s)
    a = op().adjust
    ev('LEFTMOUSE', 'RELEASE', x, y, **held); yield from wait(3)
    for key, flag in reversed(keys):
        del held[flag]; ev(key, 'RELEASE', x, y, **held)
    yield from wait(3)
    flags['op'] = got; flags['adjust'] = None if a is None else a['what']


def gen_main():
    ok = setup()
    if not check('애드온(포크 사본) 켜짐', ok):
        return
    yield from wait(5)
    _a, _r = view3d()
    for _ in range(2):                                              # (--factory-startup shows the splash: the first click would close it)
        ev('ESC', 'PRESS', _r.width // 2, _r.height // 2); ev('ESC', 'RELEASE', _r.width // 2, _r.height // 2)
        yield from wait(5)
    with ov():
        r = bpy.ops.hairmesh.import_project(filepath=EXAMPLE)
    check('Wolfcut 예제 불러오기', r == {'FINISHED'}, str(r))
    yield from wait(5)
    tool = m('blender.tool'); BRU = m('blender.brush'); sel_mod = m('blender.select'); Selection = m('core.selection').Selection
    with ov():
        bpy.ops.wm.tool_set_by_id(name=tool.TOOL_ID)
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_all()
    hm = bpy.context.scene.hairmesh
    area, region = view3d()
    x, y = region.width // 2, region.height // 2

    # ---- 1. the anchor Brush (M) ----
    hm.subtool = 'BRUSH'
    yield from wait(10)
    ev('MOUSEMOVE', 'NOTHING', x, y); yield from wait(10)
    if BRU.running('ANCHOR') is None:
        with ov():
            bpy.ops.hairmesh.brush('INVOKE_DEFAULT', kind='ANCHOR')
        yield from wait(5)
    if check('앵커 Brush 세션 실행', BRU.running('ANCHOR') is not None):
        yield from max_checks('앵커', x, y, BRU.PAINT_KEYS['ANCHOR'] + BRU.ANCHOR_BRUSH_KEYS, 'a_radius', 'a_hardness')   # (fork.6: Ctrl / Shift alone)
        yield from old_keys('앵커', x, y)
        for name, keys, want in (('LMB', (), 'move'), ('Shift+Alt', (('LEFT_SHIFT', 'shift'), ('LEFT_ALT', 'alt')), 'smooth'),
                                 ('Shift+Ctrl', (('LEFT_SHIFT', 'shift'), ('LEFT_CTRL', 'ctrl')), 'handles'),
                                 ('Ctrl+Alt', (('LEFT_CTRL', 'ctrl'), ('LEFT_ALT', 'alt')), 'shrink'),
                                 ('Ctrl+Shift+Alt', (('LEFT_SHIFT', 'shift'), ('LEFT_CTRL', 'ctrl'), ('LEFT_ALT', 'alt')), 'inflate')):
            f = {}
            yield from press_op(x, y, f, keys)
            check(f'앵커: {name}+LMB = {want}(fork.28)', f['op'] == (want, False) and f['adjust'] is None, f'{f}')
        for name, keys, want in (('Ctrl', (('LEFT_CTRL', 'ctrl'),), 'max_radius'), ('Shift', (('LEFT_SHIFT', 'shift'),), 'max_hardness')):
            f = {}
            yield from press_op(x, y, f, keys)
            check(f'앵커: {name}+LMB = 칠하지 않고 {want}(fork.6)', f['op'] is None and f['adjust'] == want, f'{f}')
    hm.subtool = 'SELECT'
    yield from wait(10)

    # ---- 2. the Density brush (a mask brush) ----
    root, P = root_and_P()
    cur = next((c for c in P.curves() if not getattr(c, 'rib', None)), None)
    sel_mod.store(hm, Selection([cur.id], [])); yield from wait(5)
    with ov():
        r = bpy.ops.hairmesh.add_tips()
    yield from wait(10)
    if BRU.running('TIP') is None:
        with ov():
            bpy.ops.hairmesh.brush('INVOKE_DEFAULT', kind='TIP')
        yield from wait(5)
    if check('Density Brush 세션 실행', BRU.running('TIP') is not None, f'add_tips {r}'):
        ev('MOUSEMOVE', 'NOTHING', x, y); yield from wait(5)
        yield from max_checks('Density', x, y, BRU.PAINT_KEYS['TIP'] + BRU.BRUSH_KEYS)
        for name, keys, want in (('LMB', (), 'paint'), ('Shift', (('LEFT_SHIFT', 'shift'),), 'smooth'), ('Ctrl', (('LEFT_CTRL', 'ctrl'),), 'erase')):
            f = {}
            yield from press_op(x, y, f, keys)
            check(f'Density: {name}+LMB = {want}(기존)', f['op'] == (want, False), f'{f}')
        with ov():
            BRU.stop(bpy.context)
        yield from wait(5)

    # ---- 3. the Shell brush: the lasso erase moved to Shift+Ctrl+Alt ----
    root, P = root_and_P()
    cur = next((c for c in P.curves() if not getattr(c, 'rib', None)), None)
    sel_mod.store(hm, Selection([cur.id], [])); yield from wait(5)
    with ov():
        r = bpy.ops.hairmesh.add_shells()
    yield from wait(10)
    if BRU.running('SHELL') is None:
        with ov():
            bpy.ops.hairmesh.brush('INVOKE_DEFAULT', kind='SHELL')
        yield from wait(5)
    if check('Shell Brush 세션 실행', BRU.running('SHELL') is not None, f'add_shells {r}'):
        ev('MOUSEMOVE', 'NOTHING', x, y); yield from wait(5)
        yield from max_checks('Shell', x, y, BRU.PAINT_KEYS['SHELL'] + BRU.BRUSH_KEYS)
        for name, keys, want in (('Shift', (('LEFT_SHIFT', 'shift'),), ('lasso', True)), ('Ctrl', (('LEFT_CTRL', 'ctrl'),), ('erase', False)),
                                 ('Ctrl+Shift+Alt', KEYS['lasso_erase'], ('lasso_erase', True))):
            f = {}
            yield from press_op(x, y, f, keys)
            check(f'Shell: {name}+LMB = {want[0]}', f['op'] == want and f['adjust'] is None, f'{f}')
        check('Shell: 상태 표시줄의 라소 지우기 = Shift+Ctrl+Alt', (('Shift', 'Ctrl', 'Alt', 'LMB Drag'), 'Lasso Erase') in BRU.PAINT_KEYS['SHELL'])
        with ov():
            BRU.stop(bpy.context)
        yield from wait(5)

    # ---- 4. the Draw's Lock width ----
    LD = m('core.lockdraw'); ops_draw = m('blender.ops_draw')
    sel_mod.store(hm, Selection([], [])); yield from wait(3)
    hm.subtool = 'DRAW'; hm.draw_mode = 'LOCK'
    yield from wait(10)
    ev('MOUSEMOVE', 'NOTHING', x, y); yield from wait(10)
    if BRU.running('LOCK') is None:
        with ov():
            bpy.ops.hairmesh.brush('INVOKE_DEFAULT', kind='LOCK')
        yield from wait(5)
    if check('Lock 폭 세션 실행', BRU.running('LOCK') is not None):
        ui = op().ui
        b = bp(); b.lock_width = 60; yield from wait(2)
        root, P = root_and_P(); n_items = len(P.items); sig = text_sig()
        seen = {}

        def probe_w():
            a = op().adjust
            seen['w'] = (None if a is None else a['what'], b.lock_width)
        yield from max_drag(x, y, 'radius', 25, probe=probe_w)
        exp = LD.max_dragged(60, 25 / ui)
        check('Lock: Ctrl+Shift+LMB 드래그 = 폭 조절', seen['w'] == ('lock_max', exp), f'{seen["w"]} (기대 lock_max, {exp})')
        root, P = root_and_P()
        check('Lock: 놓으면 폭 유지, 그리기는 시작 안 함', b.lock_width == exp and op().adjust is None and ops_draw._running[0] is None and len(P.items) == n_items and text_sig() == sig,
              f'폭 {b.lock_width}, 그리기 {ops_draw._running[0] is not None}, 항목 {len(P.items)}/{n_items}')
        yield from max_drag(x, y, 'radius', -20, end='esc')
        check('Lock: 폭 드래그 Esc → 되돌림', b.lock_width == exp and op() is not None and op().adjust is None, f'{b.lock_width}')
        # while a lock is drawn: the drag goes to the width, not a point
        ev('MOUSEMOVE', 'NOTHING', x, y); yield from wait(2)
        ev('LEFTMOUSE', 'PRESS', x, y); ev('LEFTMOUSE', 'RELEASE', x, y); yield from wait(5)
        d = ops_draw._running[0]
        if check('Lock: 일반 클릭으로 그리기 시작(기존)', d is not None and d.state.curve is not None, f'그리기 {d is not None}'):
            n0 = len(d.state.curve.anchors); w0 = b.lock_width
            yield from max_drag(x, y, 'radius', 15)
            d = ops_draw._running[0]
            check('Lock: 그리는 중 Ctrl+Shift+LMB 드래그 = 폭, 점 추가 없음', d is not None and len(d.state.curve.anchors) == n0 and b.lock_width == LD.max_dragged(w0, 15 / ui),
                  f'점 {len(d.state.curve.anchors) if d is not None else None}/{n0}, 폭 {b.lock_width}')
            ev('ESC', 'PRESS', x, y); ev('ESC', 'RELEASE', x, y); yield from wait(5)
    hm.subtool = 'SELECT'
    yield from wait(5)


def gen_all():
    try:
        yield from gen_main()
    except Exception:
        check('예외 없음', False, traceback.format_exc().replace('\n', ' / '))
    check('처리되지 않은 예외 0건', not ERRORS, ' || '.join(e[-400:] for e in ERRORS))
    yield


G = gen_all()


def finish():
    failed = [n for ok, n in RESULTS if not ok]
    if not RESULTS:
        failed = ['no checks ran']
    print(f'[LIVE] SUMMARY 통과 {len(RESULTS) - len(failed)} / 실패 {len(failed)}', flush=True)
    for n in failed:
        print(f'[LIVE]   failed: {n}', flush=True)
    if TMP and os.path.isdir(TMP):
        shutil.rmtree(TMP, ignore_errors=True)
    sys.stdout.flush(); sys.stderr.flush()
    os._exit(1 if failed else 0)


BUSY = [False]


def tick():
    if BUSY[0]:
        return 0.05                                                 # (an operator the test runs ran the timers again)
    BUSY[0] = True
    try:
        next(G)
        return 0.05
    except StopIteration:
        finish()
    except Exception:
        check('예외 없음(tick)', False, traceback.format_exc().replace('\n', ' / '))
        finish()
    finally:
        BUSY[0] = False
    return None


bpy.app.timers.register(tick, first_interval=1.0, persistent=True)
