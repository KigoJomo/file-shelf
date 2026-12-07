# Development and validation

Link a checkout for local development only when the destination does not already
exist. Do not overwrite an installed plugin.

```bash
ln -s "$PWD" ~/.config/omarchy/plugins/kigojomo.file-shelf
omarchy-shell shell rescanPlugins
# Discovery is asynchronous. Wait until listPlugins includes the ID.
omarchy-shell shell listPlugins
omarchy plugin enable kigojomo.file-shelf
```

Saving plugin code reloads it in the shell. A linked development checkout does
not use the normal `omarchy plugin update` workflow. Switch it back to a normal
installation when development is finished.

## Automated checks

```bash
omarchy plugin validate .
bash -n bin/file-shelf-folio
python -m unittest discover -s tests -v
node --test tests/service.test.mjs
git diff --check
/usr/lib/qt6/bin/qmllint -I "$OMARCHY_PATH/shell" Service.qml Widget.qml
```

The Python tests execute the real helper with a stateful fake compositor and
D-Bus service. They cover ownership, concurrent launches, interrupted setup,
lost replies, path encoding, scratchpad placement, and scaled/rotated geometry.
The Node tests execute the QML controller's JavaScript completion callback with
controlled process results to cover startup, queued intent, and failure recovery.

Standalone Qt 6 `qmllint` cannot resolve the shell's `qs.*` runtime imports and
some Quickshell types. Its warnings are not a clean runtime pass. Check actual
loading in Omarchy and inspect the user journal for QML errors. Do not use the
unrelated Qt 5 `qmllint` binary.

## Runtime checklist

Use sample files and preserve unrelated application windows.

- [ ] Enable the service and confirm the folder icon and edge handle appear.
- [ ] Show, hide, and reopen. Confirm the same address and folder are reused.
- [ ] Focus another app. Confirm the window is parked and the bar is inactive.
- [ ] Press Space on a file in the shelf. Confirm the preview keeps the shelf open.
- [ ] Focus an ordinary Files window. Confirm the shelf retracts.
- [ ] Rescan/reload while the shelf is open. Confirm state and focus handling recover.
- [ ] Rapidly alternate show/hide and confirm the latest intent wins.
- [ ] Exercise left, bottom, and right. Check the reserved bar area remains clear.
- [ ] Open with a visible scratchpad and confirm both windows remain available.
- [ ] Test invalid monitor/edge values and recovery after manually closing the shelf's Folio window.
- [ ] Check the bar position menu with pointer and keyboard.
- [ ] On suitable hardware, test display reconnect and scale/resolution changes.

## Automatic launch ownership

Folio runs all of a process's windows in one place and offers no D-Bus or
command interface for addressing a particular window. File Shelf therefore
starts its own Folio process at Home as a transient user unit:

```bash
systemd-run --user --collect --slice=app-graphical.slice \
  --unit=kigojomo-file-shelf-<random>.service -- folio "$HOME"
```

The unit's `MainPID` identifies the shelf window exactly: the helper accepts
only a `folio` window owned by that PID, and only if it is the process's sole
window. It checks and tags the window in one Lua compositor operation, so an
address recycled after the snapshot cannot inherit ownership. Running in the
user manager rather than the shell's cgroup means restarting the bar does not
close the shelf.

For the first map, a temporary named Hyprland rule parks new `folio` windows
before the helper can tag its own. The helper disables the rule after tagging
or on failure, and restores ordinary Folio windows that appeared during the
same brief interval. Windows of the shelf's own process stay parked if a launch
fails. It floats and sizes the shelf while hidden, then moves it to the visible
workspace as the final step.

The in-progress unit is saved in `file-shelf.window`. A retry after an
interrupted launch resumes that unit instead of starting a second process. If
the window never appears, the helper stops only the unit it started.

Folio's dialogs are drawn inside its window. Space opens a `folio-preview`
window as a child process; the focus check treats a preview whose parent is the
shelf process as part of the shelf. Any other window, including an ordinary
Files window, retracts the shelf.

This needs Hyprland's Lua `hl.get_window`/`hl.dsp.window.tag`/`hl.window_rule`
support and systemd's user manager. Runtime validation used Folio 0.8.4 with
Omarchy 4.6.0 and Hyprland 0.57.2. No extension, additional package
installation, or user configuration is needed by the plugin.

Relevant upstream implementation:

- [Folio startup and window title](https://github.com/omacom/folio/blob/main/src/main.cpp)
- [Folio's FileManager1 service](https://github.com/omacom/folio/blob/main/src/filemanager1.cpp)

For the opt-in desktop concurrency check, run `python tests/live_launch.py`.
It opens temporary test windows, checks that existing windows retain their
workspace and tags, and closes only the windows it created and verified.
Do not run it while interacting with the test windows.

## Marketplace publication

The marketplace currently renders the manifest description and one preview. It
does not render this repository's README or a screenshot gallery. Keep the
manifest description within its 500-character limit. Root `preview.png` is
automatically discovered; the additional images are for the README.

Listing content comes from an exact approved snapshot. Merging this repository
alone does not replace the published description or preview.

After the ready-for-review PR is merged:

1. Copy the full 40-character commit SHA of the repository's current `main`.
2. Open the [plugin verification form](https://github.com/omacom/omarchy-plugin-marketplace/issues/new?template=verify-plugin.yml).
3. Select **Verify and publish a newer upstream commit**.
4. Supply `kigojomo.file-shelf`, `https://github.com/KigoJomo/file-shelf`, and that SHA.
5. Wait for the compatibility/baseline reports and marketplace maintainer approval.
6. Confirm the live listing shows version 0.4.0, the expanded summary, and preview.

See the marketplace's [publication rules](https://github.com/omacom/omarchy-plugin-marketplace/blob/main/VERIFICATION.md#promoting-a-plugin-update).
Do not claim the older verification badge covers a new commit.
