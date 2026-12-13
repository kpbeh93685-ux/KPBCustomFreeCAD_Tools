# Installation and removal

1. Back up your FreeCAD documents and any existing KPB add-on folders. Close FreeCAD before copying files.
2. In FreeCAD's Python console, evaluate `App.getUserAppDataDir()` to identify the active user data directory; use its `Mod` subfolder. Confirm the location for your actual installation before closing FreeCAD.
3. Copy **both** `Mod/KPBAdaptiveMesh` and `Mod/KPBInterlock` from this repository into that directory. Keep the folder names and Python module names unchanged. Do not copy an extra parent directory over the existing Mod directory.
4. Restart FreeCAD. Activate Part Design and look for the KPB Interlock toolbar. Alternatively activate KPB Adaptive Mesh for its dedicated mesh tools.
5. Open a new document and try the example macro before using production models.

The two folders share modules and must be installed together. No pip installation is intended; the tools use FreeCAD's bundled Python, Part, GUI, PySide and Pivy.

Typical locations vary by version and packaging. The development installation uses the version-specific macOS FreeCAD user directory. Windows installations often use the FreeCAD directory under AppData/Roaming, and Linux installations often use a FreeCAD directory under XDG data home. Use the console method rather than guessing.

## Upgrading

Close FreeCAD, move old KPB folders to a backup location **outside Mod**, then copy both new folders together. Keep original FCStd backups. Do not mix versions.

## Removing

Close FreeCAD and move the two KPB folders out of Mod. Restart. Parametric objects saved with these Python proxies may no longer rebuild. Before removal, export independently validated geometry or create independent Part copies where appropriate, and retain the original FCStd plus the add-on version used to create it.

## Troubleshooting

If commands are missing, check View > Toolbars, the active workbench, and Report View. Confirm both folders are present and the Python module names were not changed. Report the FreeCAD version, OS, command, full error and a minimal non-confidential reproducible model. Do not upload private designs or credentials.
