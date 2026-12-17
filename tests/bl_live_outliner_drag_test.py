# SPDX-License-Identifier: GPL-3.0-or-later
"""Dragging rows of the HairMesh Outliner onto a group, with real events, in the N panel (its default width and a
wide one) and in the O pop-up. Isolated Blender 5.3.0.

    powershell -ExecutionPolicy Bypass -File tests/run_live.ps1 -Test tests/bl_live_outliner_drag_test.py
    HM_UI_SCALE=1.5   the Resolution Scale of the run (1.0)
    HM_SHOTS=<folder> keeps screenshots taken in the middle of a drag
    HM_PARTS="dock popup" runs these parts only (PARTS below)
It takes about twelve minutes: give run_live.ps1 -TimeoutSec 1800.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy

from hm_live import _window, check, commit, m, ov, redraw, reopen, run, state, view3d, wait

SCALE = float(os.environ.get('HM_UI_SCALE', '1'))
SHOTS = os.environ.get('HM_SHOTS', '')
PARTS = os.environ.get('HM_PARTS', 'dock wide popup undo checkbox closed long ground').split()
popup = [None]                                                      # the pop-up's region, taken while it draws


def _step(op):
    with ov():
        check('Undo / redo', op() == {'FINISHED'})
    if popup[0] is not None:                                        # Blender 5.3.0 crashes when a pop-up left open draws again after an undo made from a timer
        try:
            with bpy.context.temp_override(window=_window(), region=popup[0]):
                bpy.context.region.tag_refresh_ui()
        except (ReferenceError, TypeError):
            popup[0] = None
    yield from redraw(10)


def undo():
    yield from _step(bpy.ops.ed.undo)


def redo():
    yield from _step(bpy.ops.ed.redo)


def D():
    return m('blender.outliner_drag')


def U():
    return 20.0 * bpy.context.preferences.system.ui_scale


def shot(name):
    if SHOTS:
        with ov():
            bpy.ops.screen.screenshot(filepath=os.path.join(SHOTS, f'{name}_{SCALE:g}.png'))


def ev(t, value, x, y, **mods):
    _window().event_simulate(type=t, value=value, x=int(x), y=int(y), **mods)


def move(x, y, n=3):
    ev('MOUSEMOVE', 'NOTHING', x, y)
    yield from wait(n)


def key(t, x, y):
    ev(t, 'PRESS', x, y)
    ev(t, 'RELEASE', x, y)
    yield from wait(8)


def parent(iid):
    return state()[1].items[iid].parent


def selected():
    return list(m('blender.select').load(bpy.context.scene.hairmesh).items)


def idle():
    """no drag left running, nothing left in the drag's look"""
    return D()._drag is None and not any(o.bl_idname == 'HAIRMESH_OT_outliner_drag' for o in _window().modal_operators)


class Surface:
    """the rows as they are on screen: found by moving the pointer over them and asking Blender what is under it"""

    def __init__(self, name, region):
        self.name = name
        self.region = region
        self.at = {}

    def prop(self):
        area = {} if self.name == 'Popup' else {'area': view3d()[0]}
        with bpy.context.temp_override(window=_window(), region=self.region(), **area):
            return bpy.context.property

    def box(self):
        r = self.region()
        return r.x, r.y, r.width, r.height

    def columns(self):
        x, _y, w, _h = self.box()
        return (x + 3.9 * U(), x + w / 2 + 2.2 * U())

    def top(self):
        """back to the first row: a long pop-up scrolls by itself while the pointer is over its arrows"""
        x, y, w, h = self.box()
        if self.name == 'Popup':
            yield from move(x + w / 2, min(y + h, _window().height) - 0.3 * U(), 60)
            return
        yield from move(x + w / 2, y + h / 2, 4)
        for _ in range(40):
            ev('WHEELUPMOUSE', 'PRESS', x + w / 2, y + h / 2)
        yield from wait(10)

    def scan(self, long=False):
        self.at = {}
        _x, y, _w, h = self.box()
        _window_h = _window().height
        if long:
            yield from self.top()
        for x in self.columns():
            if long and self.name == 'Popup':
                yield from self.top()
            yy = min(y + h, _window_h) - 0.5 * U()
            while yy > max(y, 0) + 2:
                yield from move(x, yy, 1)
                got = D().picked(self.prop())
                if got is not None:
                    self.at.setdefault(got, []).append((x, yy))
                yy -= U() / 4
        self.at = {i: ps[len(ps) // 2] for i, ps in self.at.items()}   # (the middle of each row)
        if long and self.name == 'Popup':
            yield from self.top()

    def click(self, iid, twice=False, jitter=0, **mods):
        x, y = self.at[iid]
        yield from move(x, y)
        for _ in range(2 if twice else 1):
            ev('LEFTMOUSE', 'PRESS', x, y, **mods)
            yield from wait(1)
            if jitter:
                yield from move(x + jitter, y - jitter / 2, 1)
            ev('LEFTMOUSE', 'RELEASE', x + jitter, y - jitter / 2, **mods)
            yield from wait(1)
        yield from wait(8)

    def drag(self, iid, *to, end='RELEASE', picture=None, look=None):
        """presses the row `iid`, goes over the points `to` and ends there"""
        x, y = self.at[iid]
        yield from move(x, y)
        ev('LEFTMOUSE', 'PRESS', x, y)
        yield from wait(2)
        yield from move(x + 2, y - 0.5 * U(), 4)
        for x, y in to:
            yield from move(x, y, 5)
            if look is not None:
                look(x, y)
        if picture:
            yield from wait(4)
            shot(picture)
            yield from wait(2)
        if end == 'RELEASE':
            ev('LEFTMOUSE', 'RELEASE', x, y)
            yield from wait(10)
        else:
            yield from key(end, x, y)
            ev('LEFTMOUSE', 'RELEASE', x, y)
            yield from wait(4)


def build():
    root, P = state()
    edit, G, V3, tube = m('core.edit'), m('core.groups'), m('core.vec3').V3, m('core.tube')
    n = {'bang': G.createGroup(P, None, 'Bang').id, 'twin': G.createGroup(P, None, 'Twintail').id}
    n['sub'] = G.createGroup(P, n['twin'], 'Twintail Inner').id
    n['curves'] = []
    for i in range(3):
        c = edit.makeCurve(P, n['bang'])
        c.anchors = [edit.newAnchor(P, V3(0.4 * i, y, 0.1)) for y in (0, 0.5, 1.2)]
        n['curves'].append(c.id)
    m('core.curves').rebuild_dirty(P)
    n['mod'] = tube.applyModifier(P, n['curves'][2:], tube.builtinProfile('Quad'))[0][0].id
    G.setSym(P, P.items[n['twin']], on=True)                        # (the other half shows only for what lies in the group: the request's case)
    commit(root, P, items=n['curves'][:2])
    yield from redraw()
    with ov():
        check('Fixture wall', bpy.ops.hairmesh.create_walls('EXEC_DEFAULT', True) == {'FINISHED'})
    yield from redraw()
    n['wall'] = state()[1].surfaces()[0].id
    return n


def picture():
    """everything a move changes: the project's text, the collections, the live meshes"""
    root, P = state()
    cols = sorted((c['hairmesh_id'], c.name, tuple(sorted(x.name for x in c.children)), tuple(sorted(o.name for o in c.objects)))
                  for c in bpy.data.collections if 'hairmesh_id' in c)
    live = sorted((ob.name, len(ob.data.vertices), tuple(round(v, 5) for p in ob.data.vertices for v in p.co))
                  for ob in m('blender.live').live_objects(root).values())
    return bpy.data.texts[root['hairmesh_text']].as_string(), cols, live


def cut_paste(ids, gid, sel):
    """the same move with Cut and Paste, then undone: what the drag has to give"""
    root, P = state()
    m('blender.select').store(bpy.context.scene.hairmesh, m('core.selection').Selection(list(ids), []))
    with ov():
        bpy.ops.hairmesh.outliner_cut('EXEC_DEFAULT')
    m('blender.select').store(bpy.context.scene.hairmesh, m('core.selection').Selection(list(sel), []))
    with ov():
        check('Cut / Paste of the comparison', bpy.ops.hairmesh.outliner_paste('EXEC_DEFAULT', True, group=gid) == {'FINISHED'})
    yield from redraw(10)
    P, moved = state()[1], [i for i in ids if i != gid and P.items[i].parent not in ids]
    check('Paste: parents, selection and clipboard', all(P.items[i].parent == gid for i in moved) and selected() == list(sel)
          and bpy.context.window_manager.hairmesh_clipboard == '[]', ([P.items[i].parent for i in moved], selected(), bpy.context.window_manager.hairmesh_clipboard))
    want = picture()
    yield from undo()
    return want


def choose(ids):
    """a selection that is an undo step of its own, as a click makes it"""
    m('blender.select').store(bpy.context.scene.hairmesh, m('core.selection').Selection(list(ids), []))
    with ov():
        bpy.ops.ed.undo_push(message='selection')
    yield from redraw(10)


def moves(S, n):
    T = S.name
    cs = n['curves']
    start = picture()
    group_y = {g: S.at[g] for g in (n['bang'], n['twin'], n['sub'])}

    # a modifier into another group: the request's own case
    yield from choose([n['bang']])
    want = yield from cut_paste([n['mod']], n['twin'], [n['bang']])
    seen = {}

    def look(x, y):
        d = D()._drag
        seen[(x, y)] = d.hover if d is not None and d.on else 'off'
    yield from S.drag(n['mod'], group_y[n['bang']], group_y[n['sub']], S.at[cs[0]], group_y[n['twin']], look=look, picture=f'{T}_modifier')
    check(f'{T}: rows stay in place while dragging', seen.get(group_y[n['sub']]) == n['sub'] and seen.get(group_y[n['twin']]) == n['twin'], seen)
    check(f'{T}: its own group and an item are no target', seen.get(group_y[n['bang']]) is D().NOWHERE and seen.get(S.at[cs[0]]) is D().NOWHERE, seen)
    check(f'{T}: modifier moved to Twintail', parent(n['mod']) == n['twin'], parent(n['mod']))
    check(f'{T}: same as Cut / Paste', picture() == want)
    check(f'{T}: the selection stays', selected() == [n['bang']], selected())
    yield from undo()
    check(f'{T}: one undo step', picture() == start and selected() == [n['bang']], (parent(n['mod']), selected()))
    yield from redo()
    check(f'{T}: redo', parent(n['mod']) == n['twin'])
    yield from undo()

    # a selected row takes the whole selection, and the wall between the curves
    yield from choose(cs[:2])
    yield from S.scan()
    want = yield from cut_paste(cs[:2], n['sub'], cs[:2])
    yield from S.drag(cs[1], S.at[n['sub']], picture=f'{T}_selection')
    check(f'{T}: both curves and their wall moved', [parent(i) for i in (*cs[:2], n['wall'])] == [n['sub']] * 3, [parent(i) for i in (*cs, n['wall'])])
    check(f'{T}: several: same as Cut / Paste', picture() == want)
    yield from undo()
    check(f'{T}: several: one undo step', picture() == start)

    # a row that is not selected goes alone
    yield from choose([cs[0]])
    yield from S.drag(cs[2], S.at[n['twin']])
    check(f'{T}: an unselected row goes alone', parent(cs[2]) == n['twin'] and parent(cs[0]) == n['bang'] and selected() == [cs[0]], (parent(cs[2]), parent(cs[0]), selected()))
    yield from undo()

    # a group to the root level, over the project row
    x, y = S.at[n['bang']]
    top = (x, y + U())
    yield from S.drag(n['sub'], top, picture=f'{T}_root')
    check(f'{T}: group to the root level', parent(n['sub']) is None and n['sub'] in state()[1].roots, parent(n['sub']))
    yield from undo()
    check(f'{T}: root: one undo step', parent(n['sub']) == n['twin'])

    # what cannot be: inside itself, onto itself, where it is already, outside the list
    yield from S.scan()
    for what, who, to in (('a group inside itself', n['twin'], S.at[n['sub']]), ('a group onto itself', n['twin'], S.at[n['twin']]),
                          ('where it already is', cs[0], S.at[n['bang']]), ('an item row', n['mod'], S.at[cs[0]])):
        yield from S.drag(who, S.at[n['bang']], to, picture=f'{T}_refused' if what == 'a group inside itself' else None)
        check(f'{T}: refused: {what}', picture() == start and idle())
    bx, by, bw, bh = S.box()
    yield from S.drag(n['mod'], S.at[n['twin']], (bx - 6 * U(), by + bh / 2))
    check(f'{T}: refused: outside', picture() == start and idle())
    yield from S.drag(n['mod'], (bx - 6 * U(), by + bh / 2), S.at[n['twin']])
    check(f'{T}: out and back in drops', parent(n['mod']) == n['twin'] and idle())
    yield from undo()

    # Esc and the right button
    for end in ('ESC', 'RIGHTMOUSE'):
        yield from S.drag(n['mod'], S.at[n['twin']], end=end)
        check(f'{T}: {end} cancels', picture() == start and idle())
    yield from S.click(cs[2])
    check(f'{T}: the next click works', selected() == [cs[2]] and idle(), selected())

    # one long move and a still pointer; let go before anything is drawn
    x, y = S.at[n['mod']]
    yield from move(x, y)
    ev('LEFTMOUSE', 'PRESS', x, y)
    yield from wait(2)
    ev('MOUSEMOVE', 'NOTHING', *S.at[n['twin']])
    yield from wait(12)
    ev('LEFTMOUSE', 'RELEASE', *S.at[n['twin']])
    yield from wait(10)
    check(f'{T}: one jump, then still', parent(n['mod']) == n['twin'] and idle(), parent(n['mod']))
    yield from undo()
    yield from move(x, y)
    ev('LEFTMOUSE', 'PRESS', x, y)
    ev('MOUSEMOVE', 'NOTHING', *S.at[n['twin']])
    ev('LEFTMOUSE', 'RELEASE', *S.at[n['twin']])
    yield from wait(40)
    # (the release can get lost behind the move, and then nobody knows where it was: never a move nobody has seen)
    check(f'{T}: pressed, moved and let go within one frame: a click', parent(n['mod']) == n['bang'] and selected() == [n['mod']] and idle(), (parent(n['mod']), selected()))
    yield from undo()
    check(f'{T}: one frame: one undo step', picture() == start)
    x, y = S.at[n['bang']]
    yield from move(x, y)
    ev('LEFTMOUSE', 'PRESS', x, y)
    ev('LEFTMOUSE', 'RELEASE', x, y)
    ev('MOUSEMOVE', 'NOTHING', *S.at[n['twin']])
    yield from wait(40)
    check(f'{T}: clicked and gone to another group within one frame: a click', parent(n['bang']) is None and selected() == [n['bang']] and idle(), (parent(n['bang']), selected()))
    yield from choose([n['bang']])
    x, y = S.at[n['mod']]
    yield from move(x, y)
    ev('LEFTMOUSE', 'PRESS', x, y)
    ev('MOUSEMOVE', 'NOTHING', *S.at[n['twin']])                    # (held: as a checkbox dragged over the rows, see checkbox())
    yield from wait(10)
    yield from move(*S.at[n['sub']], 4)
    ev('LEFTMOUSE', 'RELEASE', *S.at[n['sub']])
    yield from wait(10)
    check(f'{T}: pressed and gone within one frame, held: nothing', picture() == start and selected() == [n['bang']] and idle(), (parent(n['mod']), selected()))
    yield from move(x, y)
    ev('LEFTMOUSE', 'PRESS', x, y)
    yield from wait(2)
    yield from move(*S.at[n['bang']], 5)
    yield from move(*S.at[n['sub']], 5)
    ev('MOUSEMOVE', 'NOTHING', *S.at[n['twin']])
    ev('LEFTMOUSE', 'RELEASE', *S.at[n['twin']])
    yield from wait(20)
    check(f'{T}: let go right after the last move', parent(n['mod']) == n['twin'] and idle(), parent(n['mod']))
    yield from undo()
    # let go by a hand still moving: on the same row, and gone to the next
    ux = bpy.context.preferences.system.ui_scale
    tx, ty = S.at[n['twin']]
    for what, by, want in (('1 px', (1, 0), n['twin']), ('6 px along the row', (6 * ux, 0), n['twin']), ('two rows', (0, -2 * U()), n['bang'])):
        yield from move(x, y)
        ev('LEFTMOUSE', 'PRESS', x, y)
        yield from wait(2)
        yield from move(*S.at[n['bang']], 5)
        yield from move(tx, ty, 5)
        ev('MOUSEMOVE', 'NOTHING', tx + 2, ty)
        ev('LEFTMOUSE', 'RELEASE', tx + 2, ty)
        ev('MOUSEMOVE', 'NOTHING', tx + 2 + by[0], ty + by[1])
        yield from wait(20)
        check(f'{T}: let go and moved on by {what}', parent(n['mod']) == want and idle(), parent(n['mod']))
        if want == n['twin'] and parent(n['mod']) == want:
            yield from undo()
        check(f'{T}: and back', picture() == start)
    # the same odd selections as Paste takes them; what was cut stays cut
    wm = bpy.context.window_manager
    for what, ids, who, gid in (('a group and what it holds', [n['twin'], n['sub']], n['sub'], n['bang']),
                                ('the target in the selection', [n['twin'], cs[2]], cs[2], n['twin'])):
        yield from choose(ids)
        want = yield from cut_paste(ids, gid, ids)
        wm.hairmesh_clipboard = f'[{cs[0]}]'
        yield from redraw()
        yield from S.drag(who, S.at[gid])
        check(f'{T}: {what}: same as Cut / Paste', picture() == want and idle())
        check(f'{T}: {what}: the clipboard stays', wm.hairmesh_clipboard == f'[{cs[0]}]', wm.hairmesh_clipboard)
        wm.hairmesh_clipboard = '[]'
        yield from undo()
    # a refused drop leaves no undo step
    yield from choose([cs[1]])
    yield from choose([cs[2]])
    yield from S.drag(n['twin'], S.at[n['sub']])
    yield from undo()
    check(f'{T}: a refused drop is no undo step', selected() == [cs[1]], selected())
    yield from choose([n['bang']])
    for i in (cs[0], n['twin'], cs[2]):
        yield from S.click(i)
        check(f'{T}: clicks go on after it', selected() == [i], (i, selected()))


def clicks(S, n):
    T = S.name
    cs = n['curves']
    dialogs = m('blender.ops_outliner').LAST_INVOKE
    yield from choose([])
    yield from S.scan()                                             # (the name field of the narrow dock takes a line of its own once something is selected)
    yield from S.click(cs[0])
    check(f'{T}: click', selected() == [cs[0]], selected())
    yield from undo()
    check(f'{T}: a click is one undo step', selected() == [], selected())
    yield from S.click(cs[0])
    yield from S.scan()
    yield from S.click(cs[2], shift=True)
    check(f'{T}: Shift adds', selected() == [cs[0], cs[2]], selected())
    yield from S.click(cs[0], shift=True)
    check(f'{T}: Shift takes out', selected() == [cs[2]], selected())
    yield from S.click(n['bang'], ctrl=True)
    check(f'{T}: Ctrl on a group', set(selected()) == {*cs, n['wall'], n['mod']}, selected())
    before = picture()
    yield from S.click(n['twin'], jitter=5 * bpy.context.preferences.system.ui_scale)
    check(f'{T}: a shaky click is a click', selected() == [n['twin']] and picture()[1:] == before[1:] and idle(), selected())
    yield from S.click(cs[1])
    check(f'{T}: and the next one', selected() == [cs[1]], selected())
    count = len(dialogs)
    lost = []
    for gap, hold, rest in ((1, 1, 1), (1, 2, 1), (2, 1, 1), (4, 1, 1), (1, 1, 2), (1, 1, 0), (1, 0, 1), (4, 0, 1), (1, 0, 0), (4, 0, 0)):
        for i in (cs[0], cs[2], n['bang'], n['twin']):              # (50 ms each. Not the modifier: its long name moves the rows of the pop-up by one)
            x, y = S.at[i]
            ev('MOUSEMOVE', 'NOTHING', x, y)
            yield from wait(gap)
            ev('LEFTMOUSE', 'PRESS', x, y)
            yield from wait(hold)
            ev('LEFTMOUSE', 'RELEASE', x, y)
            yield from wait(rest)
            if rest and selected() != [i]:
                lost.append((gap, hold, rest, i, selected()))
        yield from wait(12)
        if selected() != [n['twin']]:
            lost.append((gap, hold, rest, 'last', selected()))
    check(f'{T}: quick clicks on one row after the other', not lost and len(dialogs) == count and idle(), lost)
    check(f'{T}: quick clicks move nothing', picture()[1:] == before[1:] and [parent(i) for i in (*cs, n['bang'], n['twin'])] == [n['bang']] * 3 + [None] * 2)
    # two rows pressed right at the border between them: the second press is for the second row
    wrong = []
    for gap in (0, 1, 2, 3):
        yield from choose([cs[0]])
        yield from S.scan()
        x, edge = S.at[n['twin']]
        while D().picked(S.prop()) != n['sub'] and edge > S.at[n['sub']][1]:
            edge -= 1
            yield from move(x, edge, 2)
        yield from wait(20)
        for y, pause in ((edge + 3, gap), (edge - 2, 12)):
            ev('MOUSEMOVE', 'NOTHING', x, y)
            if pause == 12 and gap:
                yield from wait(1)
            elif pause != 12:
                yield from wait(4)
            ev('LEFTMOUSE', 'PRESS', x, y)
            yield from wait(1)
            ev('LEFTMOUSE', 'RELEASE', x, y)
            yield from wait(pause)
        if len(dialogs) != count or selected() != ([n['sub']] if gap else selected()):
            wrong.append((gap, edge, selected(), dialogs[count:]))
            if len(dialogs) != count:
                break
    check(f'{T}: a press on the next row is no double click', not wrong and idle(), wrong)
    yield from choose([cs[0]])
    yield from S.scan()
    yield from wait(20)
    yield from S.click(cs[2], twice=True)
    check(f'{T}: double click renames', dialogs[count:] == [('dialog', cs[2])] and idle(), dialogs[count:])
    shot(f'{T}_rename')
    yield from wait(2)
    yield from key('ESC', *S.at[cs[2]])
    # presses and releases that arrive in one go (a slow frame)
    x, y = S.at[cs[0]]
    yield from move(x, y)
    ev('LEFTMOUSE', 'PRESS', x, y)
    ev('LEFTMOUSE', 'RELEASE', x, y)
    yield from wait(30)
    check(f'{T}: a click within one frame', selected() == [cs[0]] and idle(), selected())
    x, y = S.at[cs[1]]
    yield from move(x, y)
    count = len(dialogs)
    for _ in range(2):
        ev('LEFTMOUSE', 'PRESS', x, y)
        ev('LEFTMOUSE', 'RELEASE', x, y)
    yield from wait(30)
    check(f'{T}: a double click within one frame', dialogs[count:] == [('dialog', cs[1])] and idle(), dialogs[count:])
    yield from key('ESC', x, y)
    yield from S.click(cs[2])
    check(f'{T}: the click after it', selected() == [cs[2]] and idle(), selected())


def scrolled(S, n, last):
    """the wheel during a drag: the target under the still pointer is the one the list shows there"""
    x, y = S.at[n['mod']]
    yield from move(x, y)
    ev('LEFTMOUSE', 'PRESS', x, y)
    yield from wait(2)
    _bx, by, _bw, bh = S.box()
    yield from move(x, by + bh / 2, 4)
    yield from move(x, by + bh / 2 - 2, 4)
    first = D()._drag.hover
    for _ in range(6):
        ev('WHEELDOWNMOUSE', 'PRESS', x, by + bh / 2 - 2)
        yield from wait(5)
    got = D()._drag.hover
    shot(f'{S.name}_scrolled')
    yield from wait(2)
    ev('LEFTMOUSE', 'RELEASE', x, by + bh / 2 - 2)
    yield from wait(10)
    check(f'{S.name}: the wheel scrolls during a drag', first != got and got in last, (first, got))
    check(f'{S.name}: dropped on the group scrolled to', parent(n['mod']) == got and idle(), parent(n['mod']))
    yield from undo()


def undo_button(S):
    """the first button after the name field of the bar"""
    x, y, w, h = S.box()
    for row in (0.9, 1.4, 1.9):
        seen = False
        for k in range(int(w / (U() / 4))):
            spot = x + k * U() / 4, y + h - row * U()
            yield from move(*spot, 1)
            got = S.prop()
            if got is not None and got[1].endswith('item_name'):
                seen = True
            elif seen:
                return spot[0] + 0.4 * U(), spot[1]
    return None


def open_popup(at):
    yield from move(*at, 5)
    with ov():
        bpy.ops.wm.call_panel('INVOKE_DEFAULT', name='HAIRMESH_PT_outliner', keep_open=True)
    yield from wait(12)


def widen(S, by):
    """the sidebar's edge, dragged as a hand does"""
    x, y, w, h = S.box()
    y += h / 3
    yield from move(x + 2 * U(), y, 4)
    yield from move(x, y, 6)
    ev('LEFTMOUSE', 'PRESS', x, y)
    yield from wait(3)
    for k in range(1, 8):
        yield from move(x - by * k / 7, y, 2)
    ev('LEFTMOUSE', 'RELEASE', x - by, y)
    yield from wait(10)
    return S.box()[2] - w


def checkbox(S, n):
    """Blender sets every checkbox a press on one of them is dragged over: never our rows"""
    x, y = S.at[n['sub']]
    x, _y, _w, _h = S.box()
    spot = None
    for dx in (1, 2, 11):
        yy = y - 3 * U()
        while spot is None and yy > S.box()[1] + U():
            yield from move(x + dx * U(), yy, 1)
            got = S.prop()
            if got is not None and not got[1].startswith('hairmesh_outliner'):
                owner, _, key_ = got[1].rpartition('.')
                owner = got[0].path_resolve(owner) if owner else got[0]
                p = owner.bl_rna.properties.get(key_)
                if p is not None and p.type == 'BOOLEAN' and not p.is_array:
                    spot = x + dx * U(), yy, owner, key_
            yy -= U() / 4
    if not check(f'{S.name}: a checkbox under the list', spot):
        return
    bx, by, owner, key_ = spot
    print('[LIVE] checkbox', key_, (bx, by))
    was, sel = getattr(owner, key_), selected()
    setattr(owner, key_, False)                                     # (switched on by the press, it switches on what is off: the rows not selected)
    yield from redraw(10)
    places = {i: it.parent for i, it in state()[1].items.items()}
    yield from move(bx, by, 5)
    ev('LEFTMOUSE', 'PRESS', bx, by)
    yield from wait(2)
    check(f'{S.name}: the checkbox is pressed', getattr(owner, key_))
    tx, ty = S.at[n['curves'][0]]
    started = []
    yy = by
    while yy < ty:                                                  # up over the rows, in steps shorter than one of them
        yy = min(yy + U() / 2, ty)
        yield from move(tx, yy, 1)
        started.append(D()._drag is not None)
    yield from move(*S.at[n['twin']], 4)
    started.append(D()._drag is not None)
    ev('LEFTMOUSE', 'RELEASE', *S.at[n['twin']])
    yield from wait(10)
    check(f'{S.name}: a checkbox dragged over the rows starts nothing', not any(started) and idle(), started)
    check(f'{S.name}: and moves or selects nothing', {i: it.parent for i, it in state()[1].items.items()} == places and selected() == sel, selected())
    now = getattr(owner, key_)
    yield from move(bx, by + 2 * U(), 3)
    yield from move(bx, by, 3)
    yield from move(bx, by - 2 * U(), 3)
    check(f'{S.name}: the checkbox let go', getattr(owner, key_) == now)
    setattr(owner, key_, was)
    yield from redraw(10)


def broken(S, n, at):
    """the ground goes in the middle of a drag: another workspace (the pop-up closes)"""
    if S.name == 'Popup':
        yield from open_popup(at)
    yield from S.scan(long=True)
    start = picture()
    x, y = S.at[n['mod']]
    yield from move(x, y)
    ev('LEFTMOUSE', 'PRESS', x, y)
    yield from wait(2)
    yield from move(x, y - 3 * U(), 5)
    yield from move(x, y - 4 * U(), 5)
    check(f'{S.name}: dragging', D()._drag is not None and D()._drag.on)
    here = _window().workspace
    _window().workspace = next(w for w in bpy.data.workspaces if w != here)
    yield from wait(20)
    ev('LEFTMOUSE', 'RELEASE', x, y - 4 * U())
    yield from wait(10)
    _window().workspace = here
    yield from wait(20)
    check(f'{S.name}: another workspace ends the drag', idle() and picture() == start)


def test():
    OO = m('blender.ops_outliner')
    draw = OO.draw_outliner

    def spy(layout, context, units_x=None, width=None):
        if units_x:
            popup[0] = context.region_popup or context.region
        return draw(layout, context, units_x, width)
    OO.draw_outliner = spy

    bpy.context.preferences.view.ui_scale = SCALE
    yield from wait(10)
    n = yield from build()
    rows = {n['bang'], n['twin'], n['sub'], n['mod'], n['wall'], *n['curves']}
    area, _ = view3d()
    area.spaces[0].show_region_ui = True
    yield from redraw(10)
    dock = Surface('Dock', lambda: next(r for r in view3d()[0].regions if r.type == 'UI'))
    pop = Surface('Popup', lambda: popup[0])
    dock.region().active_panel_category = 'HairMesh'
    yield from redraw(10)
    print('[LIVE] scale', bpy.context.preferences.system.ui_scale, 'sidebar', dock.box())
    threshold = D().threshold(bpy.context)
    check('Threshold between a shake and a row', 6 * SCALE < threshold < U(), threshold)
    yield from dock.scan()
    check('Dock: every row found', rows <= set(dock.at), dock.at)
    at = (area.x + 22 * U(), area.y + area.height / 2)

    if 'dock' in PARTS:
        yield from clicks(dock, n)
        yield from moves(dock, n)
    if 'checkbox' in PARTS:
        yield from choose([n['bang']])
        yield from dock.scan()
        yield from checkbox(dock, n)
    if 'wide' in PARTS:                                             # more columns, the names and the switches in one line
        grown = yield from widen(dock, 13 * U())
        check('Wide dock: widened', grown > 8 * U(), grown)
        dock.name = 'Wide dock'
        yield from dock.scan()
        check('Wide dock: every row found', rows <= set(dock.at), dock.at)
        yield from clicks(dock, n)
        yield from moves(dock, n)
        yield from widen(dock, -13 * U())
        dock.name = 'Dock'
    if 'popup' in PARTS or 'undo' in PARTS:
        yield from open_popup(at)
        yield from pop.scan()
        check('Popup: every row found', rows <= set(pop.at), pop.at)
    if 'popup' in PARTS:
        yield from clicks(pop, n)
        yield from moves(pop, n)
        yield from pop.click(n['curves'][0])                        # the pop-up is still open after all of it
        check('Popup: still open', selected() == [n['curves'][0]], selected())
    if 'undo' in PARTS:                                             # its own Undo button after a drag
        yield from choose([n['curves'][0]])
        start = picture()
        yield from pop.drag(n['mod'], pop.at[n['twin']])
        check('Popup: moved before its Undo button', parent(n['mod']) == n['twin'])
        spot = yield from undo_button(pop)
        if check('Popup: Undo button found', spot):
            yield from move(*spot, 5)
            ev('LEFTMOUSE', 'PRESS', *spot)
            yield from wait(1)
            ev('LEFTMOUSE', 'RELEASE', *spot)
            yield from wait(20)
            check('Popup: its Undo button takes the drag back', picture() == start and idle(), parent(n['mod']))
            yield from pop.drag(n['mod'], pop.at[n['twin']])
            check('Popup: and the next drag works', parent(n['mod']) == n['twin'] and idle())
            yield from undo()
    if 'popup' in PARTS or 'undo' in PARTS:
        yield from key('ESC', *at)
        yield from wait(10)

    if 'closed' in PARTS:                                           # a closed group opens on a drop, as with Paste
        with ov():
            bpy.ops.hairmesh.outliner_expand('EXEC_DEFAULT', group=n['twin'])
        yield from redraw(10)
        yield from dock.scan()
        check('Dock: closed group', n['sub'] not in dock.at)
        yield from dock.drag(n['mod'], dock.at[n['twin']])
        yield from dock.scan()
        check('Dock: a drop opens the group', parent(n['mod']) == n['twin'] and n['sub'] in dock.at)
        _root, P = yield from reopen()
        check('Saved and reopened', P.items[n['mod']].parent == n['twin'] and idle())

    if 'long' in PARTS or 'ground' in PARTS:                        # a long list
        root, P = state()
        G = m('core.groups')
        last = [G.createGroup(P, None, f'Group {i:02}').id for i in range(45)]
        G.moveItems(P, [n['mod']], n['bang'], 'into')
        commit(root, P, items=[n['bang']])
        view3d()[0].spaces[0].show_region_ui = True
        yield from redraw(10)
        dock.region().active_panel_category = 'HairMesh'
        yield from redraw(10)
    if 'long' in PARTS:
        yield from dock.scan(long=True)
        if check('Dock: long list: row found', n['mod'] in dock.at, dock.at):
            yield from scrolled(dock, n, last)
        yield from open_popup(at)
        yield from pop.scan(long=True)
        if check('Popup: long list: row found', n['mod'] in pop.at, pop.at):
            yield from scrolled(pop, n, last)
        yield from key('ESC', *at)
        yield from wait(10)
    if 'ground' in PARTS:
        yield from broken(pop, n, at)
        yield from broken(dock, n, at)
        yield from dock.scan(long=True)
        x, y = dock.at[n['mod']]
        yield from move(x, y)
        ev('LEFTMOUSE', 'PRESS', x, y)
        yield from wait(2)
        yield from move(x, y - 3 * U(), 5)
        yield from reopen()
        ev('LEFTMOUSE', 'RELEASE', x, y - 3 * U())
        yield from wait(10)
        check('Another file ends the drag', idle())


run(test)
