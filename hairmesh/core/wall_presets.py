# SPDX-License-Identifier: GPL-3.0-or-later
"""Portable wall settings, independent of curves, hierarchy and seam ownership."""
from . import walls as WL
from .headobj import float32


_KEYS = (*WL.WALL_KEYS, 'b2on', 'clean')
_REQUIRED = set(_KEYS) - {'jfade', 'toff'}
_SECOND = ('b2segs', 'b2bulge', 'b2flip')
_DEFAULTS = dict(segs=1, segOff=0.0, segSpread=0.0, bulge=0.0, flip=False, bfade=0.2, tfade=0.0, toff=0.0,
                 b2segs=1, b2on=False, clean=False)
_FADE_MIN = float32(0.02)  # Blender's minimum slider value rounds slightly below 0.02.


def validate(preset):
    """Require a complete JSON object. Junction fade and tip fade offset are optional."""
    if not isinstance(preset, dict) or not _REQUIRED <= preset.keys() <= set(_KEYS):
        raise ValueError('Missing or unknown wall preset setting')
    result = {}
    for key in _KEYS:
        if key not in preset:
            continue
        value = preset[key]
        if key in ('segs', 'b2segs'):
            valid = type(value) is int and 1 <= value <= 12
        elif key in ('flip', 'b2flip', 'b2on', 'clean'):
            valid = type(value) is bool
        else:
            low = _FADE_MIN if key in ('bfade', 'jfade') else 0 if key in ('tfade', 'toff') else -1
            valid = type(value) in (int, float) and low <= value <= 1
        if not valid:
            raise ValueError(f'Invalid wall preset setting {key}')
        result[key] = value
    return result


def capture(sf):
    """Read effective defaults, including twinWall's implicit bulge and opposite winding."""
    if getattr(sf, 'type', None) != 'surface' or sf.twin or not isinstance(sf.p, dict):
        raise ValueError('Choose a wall to save its settings')
    p = sf.p
    result = {key: default if p.get(key) is None else p[key] for key, default in _DEFAULTS.items()}
    result['b2bulge'] = result['bulge'] if p.get('b2bulge') is None else p['b2bulge']
    result['b2flip'] = not result['flip'] if p.get('b2flip') is None else p['b2flip']
    if p.get('jfade') is not None:
        result['jfade'] = p['jfade']
    return validate(result)


def apply(P, walls, preset):
    """Validate every target before changing any. Keep the target's seam membership intact."""
    values = validate(preset)
    pending = {}
    for sf in walls:
        if sf is None or P.items.get(getattr(sf, 'id', None)) is not sf:
            raise ValueError('Wall is no longer in this project')
        if sf.id in pending:
            continue
        before = capture(sf)
        # A junction fade activates sewSeams. Transfer it only between two junction walls.
        changes = {key for key, value in values.items() if key in before and before[key] != value}
        pending[sf.id] = (sf, changes)

    changed = []
    clean = []
    for sf, changes in pending.values():
        if not changes:
            continue
        changed.append(sf)
        for key in WL.WALL_KEYS:
            if key not in _SECOND and key in changes:
                WL.setWallProp(P, sf, key, values[key])
        if 'b2on' in changes:
            if values['b2on']:
                for key in ('segs', 'bulge'):
                    if sf.p.get(key) is None:
                        WL.setWallProp(P, sf, key, values[key])
            WL.setSecondSurface(P, sf, values['b2on'])
        # The toggle can initialize all three fields. Compare again after that initialization.
        current = capture(sf)
        for key in _SECOND:
            if current[key] != values[key]:
                WL.setWallProp(P, sf, key, values[key])
        if 'clean' in changes:
            clean.append(sf)
    if clean:
        WL.setClean(P, clean, values['clean'])
    return changed
