# Troubleshooting

Common problems and how to fix them. If yours is not here, [report a bug](#reporting-a-bug).

## The tool does nothing in this workspace

The HairMesh icon is always in the toolbar, but a workspace with **Filter Add-ons** turned on can hide the add-on. Then
its clicks, keys, panels and menus are off there, and the tool header says:

> HairMesh is hidden in this workspace (Filter Add-ons): clicks and keys are off

Click **Show HairMesh Here** in the tool header. It adds HairMesh to that workspace's add-on list.

## A key does not do what this page says

- **Is the tool active?** Every key except **Shift+Alt+H** works only while the HairMesh tool is the active tool, in
  Object Mode. Press **Shift+Alt+H** to turn it on.
- **Is something of HairMesh selected?** G, R, S, X, Delete, H, Shift+H, Alt+A and F act on HairMesh only when something
  of it is selected. Otherwise they are Blender's own keys. Alt+H needs something hidden by HairMesh.
- **Is it the right sub-tool?** Some keys belong to one sub-tool. For example, a left click draws in Draw and cuts in
  Scissors. [Shortcuts](shortcuts.md) says when each key works.
- **Is a pop-up open?** The HairMesh Menu (D) and the Outliner (O) take the keyboard while open, so Ctrl+Z does not
  work there. Use their **Undo** and **Redo** buttons, or close the pop-up first.
- **Did you change the key?** Every shortcut is editable in Edit > Preferences > Add-ons > HairMesh. Each one can be
  restored to its default there. The same page can turn off the global shortcut or all tool shortcuts.
- **Another add-on on the same key?** The tool's keys only apply while the tool is active. If another add-on still wins
  a key, change one of them in the preferences.

## A button is grayed out

HairMesh dims a control when it would have no effect right now. Hover over it: the tooltip says why and where to go.
For sliders, the reason is also in the **i** at the right of the block's title. Two common ones:

- **Bulge** does nothing on a wall with Width Segments 0.
- **Project On** (Freehand, Strand) needs a visible head.

## Convert makes nothing

- **"Tick the groups to convert"**: open the Conversion tab (D) and tick at least one group.
- **"The ticked groups contain no walls or strands"**: the curves have no walls yet. Select two curves, then Shift+RMB >
  **Walls / Lock** > **Create Wall**, or give a curve a Profile modifier. Walls and strands at the root level are not
  converted: put them in a group.

## Some strands are not in the converted mesh

- **"... outside any group"** in the message after Convert: drag the strand's curve into a ticked group in the Outliner.
- **A mesh made in an earlier version** has no strands. **Convert** again.

## A thin strand is flat in the converted mesh

It lies on the mirror plane of a group with **Symmetry** and **Weld Seam**, and is thinner than the **Weld Distance**. Lower
the distance, or turn Weld Seam off. The same settings help when such a strand has small holes.

## A strand stands at an angle to the head

*(Fork, 1.2.0+fork.45.)* Draw > **Strand** and **Apply Strand Preset** turn a strand to lie on the head as it is at that
moment. When you move its root far afterwards, it no longer fits. Apply the preset again. A strand pasted with **Paste
Modifier** keeps the rotation it had on the other curve: use a strand preset instead
([Strand presets](tools.md#strand-presets)).

## A stroke goes through the head

Strokes land only on faces that look towards you. When the faces of the head look inwards, or some in and some out, the
stroke lands on the far side of the head there. Turn them outwards and set the head again:

1. Select the head mesh and go to Edit Mode (**Tab**). Select everything (**A**) and use **Mesh > Normals > Recalculate
   Outside** (**Shift+N**).
2. Go back to Object Mode. With the head still the active object, open the Project tab of the HairMesh Menu and click the
   button **Head:** with the head's name. It is **Set Head**, and takes the head again as it is now.

A head with every face twice, the second time turned, or with an inverted shell for an outline, does not need this.

## A strand is hidden under the outline of the head

*(Fork, 1.2.0+fork.45.)* The head has a second, slightly larger layer for an outline, with its faces turned inside out. You
draw on the skin under it, and **Distance from Head** counts from the skin. Raise it until the strand is over the shell, or
use a head without that layer.

## The end of a strand does not stick to the curve under it

*(Fork, 1.2.0+fork.45.)* That is by design: in Draw > **Strand** the ends are never joined, so that strands can lie on each
other. To join an end, drag its anchor onto the other curve in Select.

## A strand preset is not in the menu

*(Fork, 1.2.0+fork.45.)* Your strand presets are kept in the add-on preferences of the Blender they were saved in, not in the
.blend. On another computer only the built-in ones are there. A preset that cannot be read, or has values out of range, is
left out of the menu. It is not deleted from the preferences. If the whole list cannot be read, the next **Save Strand
Preset** starts a new one, says so, and keeps the old text in the preferences too (`strand_presets_unread`). When the preset picked on the Draw page is missing, **Diamond
Lock** is used.

Presets saved in the last session are gone when Blender's preferences were not saved: with **Auto-Save Preferences** off,
use **Save Preferences** in Blender's Preferences window before you quit.

## No Mode is chosen on the Draw page

The file was saved with **Mode** on **Strand** (fork.45) and opened in an earlier version, which does not know it. Draw works
as in **Anchors** there, and the console shows a warning. Pick a mode.

## Curves or walls disappeared

- **Baked view.** Baked hides the walls, curves and strands that a converted mesh came from. Click **Live**. This also
  brings back strands an earlier version left hidden.
- **Auto mode.** A group whose curves mode is **Auto** shows its curves and anchors only while you work inside it. Set
  it to **Show** in the Outliner (O) or in the group's **Display** block.
- **Hidden.** Something was hidden with the eye, H or Shift+H. Press **Alt+H**, or open the Outliner and turn the eye
  back on.
- **Overlays off.** HairMesh draws its curves, anchors and guides as viewport overlays. Turn **Show Overlays** back on
  in the 3D View header.

## The mesh did not change after I edited the curves

That is by design: a confirmed mesh stays as it is. The Conversion tab tells you how many meshes changed since. Click
**Convert** again, then **Confirm**. UV maps, vertex groups and the other work on the mesh stay while its vertices and
faces are the same ones ([Editing after a conversion](workflow.md#editing-after-a-conversion)).

## Conversion or editing is slow on a big project

- **Convert** shows its progress in the status bar, one mesh at a time. Press **Esc** to stop it without changing
  anything.
- The first conversion after opening a `.blend` builds internal tables first, so it takes longer than the next ones. The
  status bar counts the locks and strands of a long step about once a second.
- After an edit, **Convert** rebuilds only the meshes that changed.
- Heavy work waits until you finish: sliders rebuild when you release them, and the Density brush rebuilds the loops
  when you release the button. Before a long rebuild, the status bar says how many locks it will rebuild, how many
  modifiers with a **Bend Angle** get a new surface, and roughly how long it will take.
- Slow actions print a line starting with **HairMesh slow** in the system console (see below). Include these lines in a
  bug report about speed.

## The mesh of an older project changed when I converted it again

Since 1.1, **Detail Proxy** is on by default. Where a lock has detail on it (a dent, a groove, curves forking inside
it), the loops are placed as on the simple tube around the detail, so they no longer run in chevrons. A project made
before 1.1 gets these loops the next time it is converted. To keep the previous loops, untick **Detail Proxy** in the
Conversion tab (D), or in the **Conversion — This Group Only** block of a group's sheet for that group alone, then
Convert again.

## The mirrored half does not meet the other half

- **The anchors at the center are off the plane.** Select them and use Shift+RMB > **Weld / Split / Curves** >
  **Snap to Mirror Plane**. See [Symmetric hair](workflow.md#symmetric-hair).
- **The mesh has a seam on the plane.** Convert does not weld the two halves, as in the original app. After Confirm,
  weld them in Edit Mode with Blender's **Mesh > Clean Up > Merge by Distance**.

## Walls stay on screen after I deleted the project

Deleting a project's root with Blender's own delete (for example A, then X in Object Mode) leaves the project's live
walls on screen, larger than the head and with no parent. They are removed at the next HairMesh action that updates a
preview, for example **New Project** or **Import .hairmesh...**. This is expected. HairMesh has no Delete Project
command yet.

## Blender does not offer the new version

- **Did you turn updates on?** In Edit > Preferences > System, turn on **Allow Online Access**. Then in Edit >
  Preferences > Add-ons > HairMesh, click **Enable Updates** in the Updates box.
- **Check now.** Open Edit > Preferences > Get Extensions, open the drop-down menu at the top right and choose
  **Refresh Remote**. When a newer version is listed, the Updates box says "HairMesh <version> Is Available", with a
  button to Get Extensions.
- **Installed from the zip?** Blender updates an extension only from the repository it was installed from. Uninstall
  HairMesh once in Get Extensions and install it again from the HairMesh repository listed there. See
  [Install](getting-started.md#1-install).
- **Uninstalled HairMesh and the repository is still there?** Blender keeps a repository until it is removed: open
  Edit > Preferences > Get Extensions > Repositories (top right), select HairMesh, click **–** and choose
  **Remove Repository**.

## I cannot find the example file

The example does not ship with the add-on. See
[Try the example project](getting-started.md#try-the-example-project) for where to download it and how to import it.

## Reporting a bug

Open an issue at <https://github.com/riel-gab/hairmesh/issues>. Please include:

1. **Blender version** (as shown on the splash screen).
2. **Operating system.**
3. **HairMesh version** (Edit > Preferences > Add-ons > HairMesh).
4. **Steps to reproduce**, starting from a new file if you can.
5. **What happened**, and **what you expected**.
6. **The console output.**

### Getting the console output

On Windows, open **Window > Toggle System Console**. On macOS and Linux, start Blender from a terminal and read the
output there.

Then do the steps again and copy what HairMesh printed:

- lines starting with **HairMesh slow**, for slow actions;
- any error with a **traceback** (lines starting with `Traceback (most recent call last):`).

Paste them into the issue as text, inside a code block. A small `.blend` or `.hairmesh` that shows the problem helps a
lot too.
