# HairMesh

> **Unofficial fork** (github.com/Nemy131/hairmesh) of HairMesh 1.2.0 by Riel, with these additions: the brushes take
> 3ds Max's keys for their radius and hardness (Ctrl+Shift / Shift+Alt + drag), Ctrl slides an anchor along its own
> curve, deleting on a symmetric crown deletes the pair on the other side too, a wall's Shape sliders change every
> selected wall, and the Crown sub-tool's Dome makes a dome of anchors and curves where the head is clicked (see
> [CHANGELOG.md](CHANGELOG.md)). Not an official release; please report its problems
> here, not upstream.

![HairMesh: stylized hair in Blender](docs/img/cover.png)

HairMesh is a port of [Stylized HairMesh Creator](https://catarackta.netlify.app/) by **catarackta** to Blender, made
with the author's permission. The method and the original application are theirs.

Stylized and anime hair for Blender. Draw curves over a head, stretch walls between them to form locks, and convert
everything to a clean quad mesh with evenly spread loops.

![Curves to mesh and Live/Baked](docs/img/overview.gif)

## What it does

- Draw curves on a head, point by point or freehand. Walls stretch between neighboring curves and form locks.
- Convert the locks to quad meshes. Keep editing the curves after the conversion and convert again: only the changed
  meshes are rebuilt. Switch the whole project between the curves (Live) and the meshes (Baked).
- Shape the hair with guides, crowns, junctions, symmetry and modifiers (tube, mask, thickness, twist, noise, curls,
  fill, density).
- Work inside Blender: the project lives in the `.blend` file, and `.hairmesh` files import directly.

Requires Blender 5.1 or later. Current version: 1.2.0.

What's new in 1.2: attach a curve's end anywhere along another curve, Draw curves whose ends weld or attach as you
click, F to make walls and E to give a flat lock its thickness, Box and Circle Select only take what you can see, A goes
round anchors, curves and walls, R and S turn about the median point, and Apply Symmetry keeps attached ends attached.
Some keys changed: see the [changelog](CHANGELOG.md).

## Install

1. Download `hairmesh-<version>.zip` from the [Releases](https://github.com/riel-gab/hairmesh/releases) page.
2. In Blender, open Edit > Preferences > Get Extensions, open the drop-down menu at the top right, choose
   **Install from Disk** and pick the zip. Dragging the zip into the Blender window and confirming does the same.

Blender does not update it by itself: to update, download the new zip and install it the same way, or turn on
updates once (see [Install](docs/getting-started.md#1-install)).

Updates add the HairMesh repository to Blender, and uninstalling HairMesh leaves it there. To remove it, open
Edit > Preferences > Get Extensions > Repositories (top right), select HairMesh, click **–** and choose
**Remove Repository**.

## First steps

1. Select the head mesh. In Object Mode, press **Shift+Alt+H** to turn the tool on, then create a New Project: the
   active mesh becomes the head.
2. Press **D** for the HairMesh Menu, **Q** for the sub-tools, **O** for the project's Outliner.
3. Create a group, pick Draw and click over the head to place a curve. Draw a second one beside it.
4. Select both curves, press **Shift+right-click** and choose Walls / Lock > Create Wall: the wall between them is a
   lock.
5. Press Convert, then Confirm, to turn the locks into a mesh.

The [Getting started](docs/getting-started.md) page walks through it step by step.

The head is a child of the project's root: deleting the root after moving it makes the head jump back, as Blender does
with any child of a deleted object.

To learn from a finished model, see [Try the example project](docs/getting-started.md#try-the-example-project). The
example does not ship with the add-on.

## Documentation

- [Getting started](docs/getting-started.md): from an empty scene to the first converted lock.
- [Workflow](docs/workflow.md): curves, walls, conversion, groups, guides, crowns, symmetry and modifiers.
- [Tools](docs/tools.md): every sub-tool, the menus and the pies.
- [Shortcuts](docs/shortcuts.md): every key, generated from the code.
- [Troubleshooting](docs/troubleshooting.md): common problems and how to report a bug.

Found a bug or have an idea? [Open an issue](https://github.com/riel-gab/hairmesh/issues).

## Credits

- Original application and method: catarackta, <https://catarackta.netlify.app/>.
- Port to Blender: Riel.

See [CREDITS.md](CREDITS.md).

## License

GPL-3.0-or-later ([LICENSE](LICENSE)), with the written permission of the original author. Icons: CC0-1.0.

HairMesh is free. If it helps you, you can leave a tip on [Ko-fi](https://ko-fi.com/rielart).

## Name, logo and documentation

The GPL covers the code, not the HairMesh logo: a fork or a modified version uses another logo, and does not present
itself as the official version of HairMesh, nor as made or endorsed by Riel. The name comes from the original
application and will change in version 2.0. See [TRADEMARKS.md](TRADEMARKS.md).

The images, GIFs, videos and texts of the documentation are © Riel, all rights reserved, and separate from the code's
license; the exceptions are listed in [ASSETS-LICENSE.md](ASSETS-LICENSE.md).
