# SPDX-License-Identifier: GPL-3.0-or-later
"""fork.38: the 3D View overlay's Wireframe (View3DOverlay.show_wireframes; the header's Overlays, or the ` key of Max
PolyTools) followed by HairMesh. Off hides the anchors, the curves (Display) and the wire of the live and pending
preview meshes of every project of the scene; on shows them again. Whether the previews keep their wire is an ID
property of the project's root (ROOT_KEY, missing = on: kept by undo and in the .blend, never in the .hairmesh), so the
previews made later follow it. An undo / redo that brings back a state the overlay no longer shows is followed again.
Preferences > Sync with Viewport Wireframe turns it all off."""
import bpy

from . import errorlog

ROOT_KEY = 'hairmesh_live_wire'
_OWNER = object()                                                   # the msgbus owner (one subscription)
_seen = {}                                                          # space.as_pointer() -> the last show_wireframes seen
_applied = {}                                                       # scene name -> the value last applied to it (this file only)


def enabled(context=None):
    from . import prefs
    try:
        p = prefs.get(context)
    except Exception:
        return True
    return p is None or bool(getattr(p, 'sync_viewport_wireframe', True))


def wire_allowed(root):
    """False when the project's previews keep their wire off (the overlay's Wireframe was turned off)"""
    try:
        return root is None or root.get(ROOT_KEY, True) is not False
    except Exception:
        return True


def wire_allowed_for(ob):
    root = bpy.data.objects.get(ob.get('hairmesh_root') or '')
    if root is None:
        root = ob.parent
    return wire_allowed(root)


def _editable(ob):
    return ob.is_editable and not ob.library and not ob.override_library


def _wires(scene, root, on):
    from . import live_shader
    h = scene.hairmesh
    live_on = bool(h.live_shader_wire) if h.live_shader else True
    for ob in scene.objects:
        if ob.type != 'MESH' or ob.get('hairmesh_root') != root.name:
            continue
        kind = ob.get('hairmesh_type')
        if kind == 'live':
            want = live_on if on else False
            if live_shader.writable(ob) and ob.show_wire != want:
                ob.show_wire = want
        elif kind == 'mesh' and ob.get('hairmesh_pending') and _editable(ob):   # (a confirmed mesh is the user's)
            if ob.show_wire != on:
                ob.show_wire = on


def _window_of(scene):
    wm = bpy.context.window_manager
    return next((w for w in (wm.windows if wm is not None else ()) if w.scene == scene), None)


def _apply(scene, on):
    from . import session
    for root in session.roots_in(scene):
        try:
            if wire_allowed(root) != on:
                root[ROOT_KEY] = on
            P = session.get_project(root)
            view = P.settings.view
            if any((view.get(k) is not False) != on for k in ('showAnchors', 'showCurves')):
                view['showAnchors'] = view['showCurves'] = on
                P.rev += 1
                session.save_project(root, P)
            _wires(scene, root, on)
        except Exception:
            errorlog.record('wire sync: a project')


def apply(scene, on):
    """the new value of the overlay's Wireframe onto every project of `scene`: Anchors, Curves, the previews' wire.
    Run with a window showing `scene` (the save rewrites the outliner rows of the context's scene)"""
    on = bool(on)
    _applied[scene.name] = on
    w = _window_of(scene)
    if w is not None:
        with bpy.context.temp_override(window=w):
            _apply(scene, on)
    else:
        _apply(scene, on)
    wm = bpy.context.window_manager
    for w in (wm.windows if wm is not None else ()):
        for a in w.screen.areas:
            if a.type == 'VIEW_3D':
                a.tag_redraw()


def _state(scene):
    """what HairMesh of `scene` shows now: the value last applied, else the roots' own (None: no root, or they differ)"""
    if scene.name in _applied:
        return _applied[scene.name]
    from . import session
    vals = {wire_allowed(r) for r in session.roots_in(scene)}
    return vals.pop() if len(vals) == 1 else None


def _views():
    wm = bpy.context.window_manager
    for w in (wm.windows if wm is not None else ()):
        for a in w.screen.areas:
            if a.type == 'VIEW_3D':
                for sp in a.spaces:
                    if sp.type == 'VIEW_3D':
                        yield w, sp


def _notify():
    try:
        changed, unknown = {}, {}
        for w, sp in _views():
            key, v = sp.as_pointer(), bool(sp.overlay.show_wireframes)
            if key not in _seen:
                unknown.setdefault(w.scene.name, (w.scene, []))[1].append(v)   # (a view made after the last read: a split, a new window)
            elif _seen[key] != v:
                changed[w.scene.name] = (w.scene, v)
            _seen[key] = v
        if not changed:                                             # no known view changed: a new one did. Only those that
            for scene, vals in unknown.values():                    # differ from what HairMesh shows are candidates, and
                now = _state(scene)                                 # they must agree on one value
                cands = {v for v in vals if v != now}
                if len(cands) == 1:
                    changed[scene.name] = (scene, cands.pop())
        if changed and enabled():
            for scene, v in changed.values():
                apply(scene, v)
    except Exception:
        errorlog.record('wire sync: the overlay changed')


def _subscribe():
    bpy.msgbus.clear_by_owner(_OWNER)
    _seen.clear()
    try:
        for _w, sp in _views():
            _seen[sp.as_pointer()] = bool(sp.overlay.show_wireframes)
    except Exception:
        errorlog.record('wire sync: reading the views')
    bpy.msgbus.subscribe_rna(key=(bpy.types.View3DOverlay, 'show_wireframes'), owner=_OWNER, args=(), notify=_notify)


@bpy.app.handlers.persistent
def _on_load(_):
    _applied.clear()                                                # (a file opened shows what it was saved with)
    _subscribe()                                                    # (a file load clears every msgbus subscription)


@bpy.app.handlers.persistent
def _on_undo(_):
    """the overlay is no undo step: an undo / redo that brings back the other state is followed again. The root's key
    is the marker (Anchors / Curves the user switched by hand while the overlay stayed are theirs)"""
    if not _applied or not enabled():
        return
    from . import session
    try:
        for scene in bpy.data.scenes:
            on = _applied.get(scene.name)
            if on is not None and any(wire_allowed(r) != on for r in session.roots_in(scene)):
                apply(scene, on)
    except Exception:
        errorlog.record('wire sync: after an undo')


_HANDLERS = (('load_post', _on_load), ('undo_post', _on_undo), ('redo_post', _on_undo))


def register():
    _subscribe()
    for name, fn in _HANDLERS:
        getattr(bpy.app.handlers, name).append(fn)


def unregister():
    bpy.msgbus.clear_by_owner(_OWNER)
    for name, fn in _HANDLERS:
        lst = getattr(bpy.app.handlers, name)
        if fn in lst:
            lst.remove(fn)
    _seen.clear()
    _applied.clear()
