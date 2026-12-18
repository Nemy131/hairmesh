# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Riel
# Ported from Stylized HairMesh Creator 1.0.3 by catarackta (https://catarackta.netlify.app/), used with the author's permission.
"""Lot 4.4 ∥ step 4.6a: the Profile tab's data — the presets (BUILTIN_PROFILES, 9580; the user's own, which the
original keeps in localStorage and the port in the add-on's preferences: passed in), the panel's profile (modProfile,
6371), and Copy / Paste modifier (copyModifier 10078, pasteModifier 10079). Apply is tube.applyModifier (4.5)."""
from . import tubeanchor as TA
from . import tubesub as SUB                                        # fork.36:
from .js import index_of, truthy
from .tube import applyModifier, builtinProfile, modTargets

COPIED = 'Modifier copied — select a curve and press Paste modifier'          # (6736)
NOTHING_COPIED = 'Copy a modifier first'                                       # (6738)
NO_CURVES = 'Select the curve(s) to paste the modifier onto'                   # (6740)


def profileByName(name, user=()):
    """port of profileByName (9589): a built-in preset, else one of the user's ({'name', 'pts'}), as a fresh list of
    points; None when there is none of that name"""
    b = builtinProfile(name)
    if b is not None:
        return [list(q) for q in b]
    u = next((p for p in user if p.get('name') == name), None)
    return [list(q) for q in u['pts']] if u is not None else None


def modProfile(preset, edited=None, user=()):
    """port of modProfile (9593): the panel's profile — the one edited in the panel, else the preset's, else Quad"""
    if edited:
        return edited
    return profileByName(preset, user) or profileByName('Quad', user)


def copyModifier(t, c=None):
    """port of copyModifier (10078): the clipboard (the profile, the three profiles if any, every setting). Returns
    (the clipboard, the toast)"""
    # fork.32: keep the source's knots and seam, independent of the target's anchor ids.
    clip = {'profile': [list(q) for q in t.profile], 'profs': [[list(q) for q in Pp] for Pp in t.profs] if truthy(t.profs) else None,
            'p': SUB.copied({k: v for k, v in t.p.items() if k != TA.KEY}), TA.KEY: TA.pack(c, t.p)}   # fork.36:
    return clip, COPIED


def pasteModifier(P, sel_ids, clip):
    """port of pasteModifier (10079): the clipboard's profile(s) and settings onto the selected curves (and the curves of
    selected modifiers) — a curve without a modifier gets one, named and placed as Apply places it. Returns (the
    modifiers, the toast); made None when nothing was pasted"""
    from .edit import addItem
    if not clip:
        return None, NOTHING_COPIED
    cs = [c for c in modTargets(P, sel_ids) if len(c.samples) >= 2]
    if not cs:
        return None, NO_CURVES
    made = []
    for c in cs:
        t = next((x for x in P.tubes() if x.src == c.id), None)
        if t is None:
            t = addItem(P, 'tube', c.parent, {'src': c.id, 'profile': [], 'p': {}, 'dirty': True})
            t.name = f'Modifier {P.counters["tube"]} ({c.name})'
            arr = P.childrenOf(t.parent)
            arr.remove(t.id); arr.insert(index_of(arr, c.id) + 1, t.id)
        t.profile = [list(q) for q in clip['profile']]
        t.p = SUB.copied(TA.unpack(c, clip['p'], clip.get(TA.KEY)))   # fork.32 / fork.36: fresh p and sub copy
        t.dirty = True; made.append(t)
        t.profs = [[list(q) for q in Pp] for Pp in clip['profs']] if truthy(clip['profs']) else None
        if truthy(t.profs):
            t.profile = t.profs[0] if t.profs else None   # ([] is true in JS: profs[0] undefined)
    P.gen += 1
    return made, f'Modifier pasted onto {len(made)} curve{"s" if len(made) > 1 else ""}'


def _validProfile(points):
    return (isinstance(points, (list, tuple)) and len(points) >= 3
            and all(isinstance(q, (list, tuple)) and len(q) == 2
                    and all(type(x) in (int, float) and -3.4e38 < x < 3.4e38 for x in q)
                    for q in points))


def _validSections(profile, profs):
    return _validProfile(profile) and (
        profs is None or (isinstance(profs, (list, tuple)) and len(profs) == 3
                          and all(_validProfile(p) and len(p) == len(profile) for p in profs)
                          and profs[0] == profile))


def _copySections(profs):
    return [[list(q) for q in section] for section in profs]


def copyProfile(t):
    """Snapshot only the cross sections. Keep the start profile aliased within this copy."""
    profile, profs = getattr(t, 'profile', None), getattr(t, 'profs', None)
    if not _validSections(profile, profs):
        return None, 'Select a modifier with a valid profile'
    sections = _copySections(profs) if profs is not None else None
    start = sections[0] if sections else [list(q) for q in profile]
    return {'profile': start, 'profs': sections}, 'Profile copied'


def pasteProfile(P, sel_ids, clip):
    """Use Apply for target resolution, existing settings and defaults on new modifiers."""
    if not clip:
        return None, 'Copy a profile first'
    if not isinstance(clip, dict) or not _validSections(clip.get('profile'), clip.get('profs')):
        return None, 'Invalid profile clipboard'
    made, _ = applyModifier(P, sel_ids, clip['profile'])
    if not made:
        return None, 'Select curves or modifiers to paste the profile onto'
    if clip.get('profs') is not None:
        for t in made:
            t.profs = _copySections(clip['profs'])
            t.profile = t.profs[0]
    return made, f'Profile pasted onto {len(made)} curve{"s" if len(made) > 1 else ""}'
