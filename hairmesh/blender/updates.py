# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Riel
"""The Updates box of the preferences page.

Fork (Nemy131/hairmesh): the original's Enable Updates button added its own repository (riel-gab.github.io/hairmesh) to
Preferences > Get Extensions. This fork shares the package id (hairmesh), so that repository could overwrite a fork build
with the original and would present the fork as the official release. The button, the repository code (repos.new, sync,
the index reader and the new-version notice) are removed: nothing here touches Blender's extension repositories, and
the box only says where new builds come from — and, read only, whether the original's repository is still in Get
Extensions from an earlier Enable Updates (the user removes it there; this add-on never changes the list). register() and unregister() stay (the package calls them) and register
no class."""

FORK_URL = 'github.com/Nemy131/hairmesh'
ORIGINAL_HOST = 'riel-gab.github.io'                                # (only to recognise the original's repository added before:
ORIGINAL_PATH = '/hairmesh/extensions/index.json'                   #  the URL its Enable Updates added, compared host and path)


def is_original(url):
    """whether `url` is the original HairMesh's repository index (its scheme, the host's case, a trailing slash, a
    query aside), not merely a URL that starts the same (riel-gab.github.io/hairmesh-tools/...)"""
    from urllib.parse import urlsplit
    try:
        u = urlsplit((url or '').strip())
    except ValueError:
        return False
    return (u.hostname or '').lower() == ORIGINAL_HOST and u.path.rstrip('/') == ORIGINAL_PATH


def original_repos(context):
    """the names of the repositories in the preferences that point to the original HairMesh (added by its Enable
    Updates before this fork was installed): read only"""
    try:
        repos = context.preferences.extensions.repos
    except AttributeError:
        return []
    return [r.name for r in repos if is_original(getattr(r, 'remote_url', ''))]


def draw(layout, context, title_row):
    """the Updates box of the preferences page: a notice only (title_row(box, title, icon) puts the title and the icon
    on the left; there is no action on its right). Short lines, since Blender cuts a long label."""
    box = layout.box()
    title_row(box, 'Updates', 'INFO')
    box.label(text='This Is an Unofficial Fork of HairMesh')
    box.label(text='It Is Not Updated Through Blender (Get Extensions)')
    box.label(text=f'Get New Builds From {FORK_URL}')
    for name in original_repos(context):                            # (its versions would install over this fork: say where to remove it)
        box.label(text=f'The Original HairMesh Repository Is Still Added ("{name}")', icon='ERROR')
        box.label(text='Remove It in Get Extensions > Repositories (Top Right), "–"', icon='BLANK1')


def register():
    """Fork (Nemy131/hairmesh): nothing to register (the original's Enable Updates operator is removed)"""


def unregister():
    pass
