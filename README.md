# Project Launcher

Search your project folders and open one in VS Code or Cursor.

## Run

Double-click `launch.vbs` (no console window). The first launch runs `install.bat` if `.venv` is missing.

The launcher also starts when you sign in to Windows. That shortcut is in the Startup folder. Remove `Project Launcher` there if you no longer want it to open at sign-in.

With a console, for debugging:

```bat
install.bat
uv run python -m folder_navigator
```

After install, `.venv\Scripts\folder-navigator.exe` starts the same window without a console.

## What is listed

Projects are grouped:

1. **Client Projects** — every subfolder of `MSCI_PROJECTS`.
2. **Programming Projects** — every subfolder of `pyprojects` and `client_py_projects`.
3. Folders you add with **Add folder...**, saved in `custom_projects.json` next to this project. Those rows are blue. When you add one, pick an existing group or type a new group name.

**Move to group...** (Ctrl+G) moves the selected folder into another group, or into a new group you name. Scanned folders stay in the list; only their group changes. The choice is saved in `custom_projects.json`.

**Paste path** opens any folder in Explorer, including one that is not in the list. Paste the path into that box, or press Ctrl+Shift+V to use whatever path you just copied. A copied file path opens its folder with that file selected.

The **Open with** choice is remembered in that same file.

## Settings

Edit `GROUPS`, `EDITORS`, `DEFAULT_EDITOR`, `CLOSE_AFTER_OPEN`, and `SUMMON_HOTKEY` at the top of `src/folder_navigator/app.py`.

The launcher stays open after you start an editor. **Ctrl+Alt+P** brings that window back to the front and focuses the search box. The same shortcut is installed in the Start Menu as **Project Launcher**, so those keys also start the launcher if you had closed it. Change the keys with `SUMMON_HOTKEY`.

If `code` or `cursor` is not on `PATH`, set the full path to the executable, for example:

```python
"Cursor": r'"C:\Users\amrusub\AppData\Local\Programs\cursor\Cursor.exe" "{path}"'
```

## Keys

| Key | Action |
|-----|--------|
| Type | Filter the list |
| Up / Down | Move the selection |
| Enter | Open with the selected editor. The launcher stays open |
| Ctrl+Alt+P | Bring the launcher window to the front |
| Ctrl+E | Open the selected project in Explorer |
| Paste path / Ctrl+Shift+V | Open a copied folder path in Explorer |
| Ctrl+N | Add a folder. Choose an existing group or type a new one |
| Ctrl+G | Move the selected folder to a group |
| Delete | Remove a custom entry |
| Esc | Quit |
