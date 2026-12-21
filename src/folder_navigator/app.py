"""Project Launcher - search your project folders and open one in VS Code or Cursor.

Run (no console):  launch.vbs
                   .venv\\Scripts\\pythonw.exe -m folder_navigator
Run (console):     uv run python -m folder_navigator

Layout: group sidebar | project table | selected-project panel
Sources:
  1. Subfolders of each folder in GROUPS are listed automatically (description = folder name).
     MSCI_PROJECTS is "Client Projects". pyprojects and client_py_projects are
     "Programming Projects".
  2. Folders you add yourself (Add folder...) are saved in custom_projects.json
     in the project root, with a description you choose. They show in blue.

The "Open with" dropdown picks the editor; your choice is remembered.

Keys: type to filter | Up/Down to move | Enter = open with selected editor
      Ctrl+Alt+P = bring this window to the front
      Ctrl+E = Explorer for the selection | Ctrl+Shift+V = open a copied folder path
      Ctrl+N = add folder | Ctrl+G = move to group
      Delete = remove custom entry | Esc = quit
"""

import json
import os
import subprocess
import sys
import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox, simpledialog, ttk
from urllib.parse import unquote, urlparse

# ---- Settings -------------------------------------------------------------
# Group name -> folders whose immediate subfolders are listed under that group.
GROUPS = (
    (
        "Client Projects",
        (
            r"C:\Users\amrusub\OneDrive - MSCI Office 365\Documents_online\MSCI_PROJECTS",
        ),
    ),
    (
        "Programming Projects",
        (
            r"C:\Users\amrusub\programming\pyprojects",
            r"C:\Users\amrusub\programming\client_py_projects",
        ),
    ),
)
OTHER_GROUP = "Other"

# Editors offered in the "Open with" dropdown. {path} is replaced with the folder.
# If a command is not found, put the full path to the executable instead, e.g.
#   "Cursor": r'"C:\Users\amrusub\AppData\Local\Programs\cursor\Cursor.exe" "{path}"'
EDITORS = {
    "VS Code": 'code "{path}"',
    "Cursor": 'cursor "{path}"',
}
DEFAULT_EDITOR = "VS Code"

CLOSE_AFTER_OPEN = False  # leave the launcher open after starting an editor

# Windows shortcut that brings this window to the front (Start Menu: "Project Launcher").
SUMMON_HOTKEY = "ctrl+alt+p"
# ---------------------------------------------------------------------------


def project_dir():
    """Directory that holds pyproject.toml, else the folder containing this file."""
    current = os.path.dirname(os.path.abspath(__file__))
    for _ in range(4):
        if os.path.isfile(os.path.join(current, "pyproject.toml")):
            return current
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent
    return os.path.dirname(os.path.abspath(__file__))


CUSTOM_FILE = os.path.join(project_dir(), "custom_projects.json")


def norm(path):
    return os.path.normcase(os.path.normpath(path))


def clean_pasted_path(text):
    """Turn a copied path into a filesystem path.

    Accepts surrounding quotes, a leading file:// URL, and extra blank lines.
    """
    if not text:
        return ""
    line = next((part.strip() for part in str(text).splitlines() if part.strip()), "")
    if len(line) >= 2 and line[0] == line[-1] and line[0] in "\"'":
        line = line[1:-1].strip()
    if line.lower().startswith("file:"):
        line = unquote(urlparse(line).path)
        if os.name == "nt" and len(line) >= 3 and line[0] == "/" and line[2] == ":":
            line = line[1:]
    if not line:
        return ""
    return os.path.normpath(line)


def builtin_group_names():
    return [name for name, _roots in GROUPS]


def group_for_path(path):
    """Which group a folder belongs to, based on the roots in GROUPS."""
    folded = norm(path)
    for name, roots in GROUPS:
        for root in roots:
            root_folded = norm(root)
            if folded == root_folded or folded.startswith(root_folded + os.sep):
                return name
    return OTHER_GROUP


def scan_root(root, group):
    """Subfolders of one root -> list of {desc, path, group, custom=False}."""
    items = []
    try:
        for entry in os.scandir(root):
            if entry.is_dir() and not entry.name.startswith("."):
                items.append({
                    "desc": entry.name,
                    "path": entry.path,
                    "group": group,
                    "custom": False,
                })
    except OSError as exc:
        messagebox.showerror("Cannot read folder", f"{root}\n\n{exc}")
    return items


def scan_groups():
    """Every configured root, with duplicate paths dropped."""
    items = []
    seen = set()
    for group, roots in GROUPS:
        for root in roots:
            for item in scan_root(root, group):
                key = norm(item["path"])
                if key in seen:
                    continue
                seen.add(key)
                items.append(item)
    return items


def load_config(path=None):
    """Return (editor, custom entries, extra group names, group overrides).

    Accepts the old list-only file and entries that have no group yet.
    """
    path = CUSTOM_FILE if path is None else path
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return DEFAULT_EDITOR, [], [], []
    except (OSError, ValueError) as exc:
        messagebox.showerror("Could not read custom projects", f"{path}\n\n{exc}")
        return DEFAULT_EDITOR, [], [], []

    editor = DEFAULT_EDITOR
    extra_groups = []
    overrides = []
    if isinstance(data, dict):
        editor = data.get("editor", DEFAULT_EDITOR)
        extra_groups = _name_list(data.get("groups", []))
        overrides = _override_list(data.get("overrides", []))
        data = data.get("projects", [])
    if editor not in EDITORS:
        editor = DEFAULT_EDITOR
    entries = []
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict) or "desc" not in item or "path" not in item:
            continue
        group = item.get("group", "")
        group = str(group).strip() if group else ""
        entries.append({
            "desc": str(item["desc"]),
            "path": str(item["path"]),
            "group": group,
            "custom": True,
        })
    return editor, entries, extra_groups, overrides


def _name_list(value):
    names = []
    builtin = {name.lower() for name in builtin_group_names()}
    builtin.add(OTHER_GROUP.lower())
    if not isinstance(value, list):
        return names
    for name in value:
        if not isinstance(name, str):
            continue
        cleaned = " ".join(name.split())
        if not cleaned or cleaned.lower() in builtin or cleaned.lower() in {n.lower() for n in names}:
            continue
        names.append(cleaned)
    return names


def _override_list(value):
    overrides = []
    if not isinstance(value, list):
        return overrides
    seen = set()
    for item in value:
        if not isinstance(item, dict) or "path" not in item or "group" not in item:
            continue
        group = " ".join(str(item["group"]).split())
        path = str(item["path"])
        key = norm(path)
        if not group or key in seen:
            continue
        seen.add(key)
        overrides.append({"path": path, "group": group})
    return overrides


def save_config(entries, editor, extra_groups=None, overrides=None, path=None):
    path = CUSTOM_FILE if path is None else path
    projects = []
    for entry in entries:
        if not entry.get("custom"):
            continue
        group = " ".join(str(entry.get("group") or "").split()) or group_for_path(entry["path"])
        projects.append({"desc": entry["desc"], "path": entry["path"], "group": group})
    data = {
        "editor": editor,
        "groups": _name_list(extra_groups or []),
        "overrides": [
            {"path": item["path"], "group": item["group"]}
            for item in _override_list(overrides or [])
        ],
        "projects": projects,
    }
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
    except OSError as exc:
        messagebox.showerror("Could not save", f"{path}\n\n{exc}")


BLUE = "#1f4fd8"
BLUE_HOVER = "#1a43c2"
BLUE_SOFT = "#e8f0fe"
BG = "#f3f4f6"
WHITE = "#ffffff"
TEXT = "#111827"
MUTED = "#6b7280"
LINE = "#e5e7eb"
PLACEHOLDER = "#9ca3af"
SEARCH_PLACEHOLDER = "Search projects by name or path"
PATH_PLACEHOLDER = "Paste a folder path to open it directly"


def _widget_bg(widget):
    try:
        return widget.cget("bg")
    except tk.TclError:
        return BG


def _round_rect(canvas, x1, y1, x2, y2, radius, **kwargs):
    radius = min(radius, (x2 - x1) / 2, (y2 - y1) / 2)
    points = [
        x1 + radius, y1, x2 - radius, y1, x2, y1, x2, y1 + radius,
        x2, y2 - radius, x2, y2, x2 - radius, y2, x1 + radius, y2,
        x1, y2, x1, y2 - radius, x1, y1 + radius, x1, y1,
    ]
    return canvas.create_polygon(points, smooth=True, **kwargs)


class PillButton(tk.Canvas):
    def __init__(self, parent, text, command, *, filled=True, width=168, height=36, expand=False):
        self._parent_bg = _widget_bg(parent)
        super().__init__(
            parent, width=width, height=height, bg=self._parent_bg,
            highlightthickness=0, bd=0, cursor="hand2",
        )
        self._text = text
        self._command = command
        self._filled = filled
        self._width = width
        self._height = height
        self._expand = expand
        self._hover = False
        self.bind("<Button-1>", self._on_click)
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        if expand:
            self.bind("<Configure>", lambda _e: self._draw())
        self._draw()

    def set_text(self, text):
        self._text = text
        self._draw()

    def _set_hover(self, hover):
        self._hover = hover
        self._draw()

    def _on_click(self, _event):
        if self._command:
            self._command()

    def _draw(self):
        self.delete("all")
        width = self.winfo_width() if self._expand and self.winfo_width() > 20 else self._width
        height = self._height
        if self._filled:
            fill = BLUE_HOVER if self._hover else BLUE
            outline = fill
            color = WHITE
        else:
            fill = BLUE_SOFT if self._hover else self._parent_bg
            outline = BLUE
            color = BLUE
        _round_rect(self, 1, 1, max(width - 1, 2), height - 1, height / 2, fill=fill, outline=outline)
        self.create_text(width / 2, height / 2, text=self._text, fill=color, font=("Segoe UI", 10, "bold"))


class Keycap(tk.Canvas):
    def __init__(self, parent, text, *, on_blue=False):
        font = tkfont.Font(family="Segoe UI", size=8)
        width = font.measure(text) + 16
        height = 22
        parent_bg = _widget_bg(parent)
        super().__init__(parent, width=width, height=height, bg=parent_bg, highlightthickness=0, bd=0)
        if on_blue:
            fill, outline, color = BLUE, WHITE, WHITE
        else:
            fill, outline, color = "#f3f4f6", "#d1d5db", "#374151"
        _round_rect(self, 1, 1, width - 1, height - 1, 5, fill=fill, outline=outline)
        self.create_text(width / 2, height / 2, text=text, fill=color, font=font)


def short_folder(path):
    parent = os.path.basename(os.path.dirname(path))
    name = os.path.basename(path)
    if parent:
        return f"..\\{parent}\\{name}"
    return path


def canonical_group(name, choices):
    """Match an existing group ignoring case, otherwise keep the typed name."""
    cleaned = " ".join(str(name).split())
    if not cleaned:
        return ""
    for known in choices:
        if known.lower() == cleaned.lower():
            return known
    return cleaned


class GroupDialog(tk.Toplevel):
    """Pick an existing group or type a new name. Optionally ask for a description."""

    def __init__(self, parent, title, groups, initial_group, initial_desc=None):
        super().__init__(parent)
        self.title(title)
        self.resizable(False, False)
        self.transient(parent)
        self.result = None
        self.groups = list(groups)
        self.ask_description = initial_desc is not None

        frame = ttk.Frame(self, padding=12)
        frame.pack(fill="both", expand=True)
        row = 0
        if self.ask_description:
            ttk.Label(frame, text="Description").grid(row=row, column=0, sticky="w")
            self.desc_var = tk.StringVar(value=initial_desc)
            desc = ttk.Entry(frame, textvariable=self.desc_var, width=46)
            desc.grid(row=row, column=1, sticky="ew", padx=(8, 0), pady=(0, 8))
            self._first = desc
            row += 1
        else:
            self.desc_var = None
            self._first = None
        ttk.Label(frame, text="Group").grid(row=row, column=0, sticky="w")
        self.group_var = tk.StringVar(value=initial_group)
        self.group_box = ttk.Combobox(frame, textvariable=self.group_var, values=self.groups, width=44)
        self.group_box.grid(row=row, column=1, sticky="ew", padx=(8, 0))
        if self._first is None:
            self._first = self.group_box
        row += 1
        ttk.Label(
            frame, text="Pick a group, or type a new name.",
        ).grid(row=row, column=1, sticky="w", padx=(8, 0), pady=(4, 0))
        buttons = ttk.Frame(frame)
        buttons.grid(row=row + 1, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(buttons, text="OK", command=self.ok).pack(side="left")
        ttk.Button(buttons, text="Cancel", command=self.cancel).pack(side="left", padx=(6, 0))

        self.bind("<Return>", lambda _event: self.ok())
        self.bind("<Escape>", lambda _event: self.cancel())
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.grab_set()
        self.update_idletasks()
        self.geometry(f"+{parent.winfo_rootx() + 80}+{parent.winfo_rooty() + 80}")
        self._first.focus_set()
        if self.ask_description:
            self._first.select_range(0, "end")

    @classmethod
    def ask(cls, parent, title, groups, initial_group, initial_desc=None):
        dialog = cls(parent, title, groups, initial_group, initial_desc)
        dialog.wait_window()
        return dialog.result

    def ok(self):
        group = canonical_group(self.group_var.get(), self.groups)
        if not group:
            messagebox.showinfo("Group", "Enter a group name.", parent=self)
            return
        desc = None
        if self.ask_description:
            desc = self.desc_var.get().strip()
            if not desc:
                messagebox.showinfo("Description", "Enter a description.", parent=self)
                return
        self.result = {"group": group, "desc": desc}
        self.destroy()

    def cancel(self):
        self.result = None
        self.destroy()


class Launcher(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Project Launcher")
        self.geometry("1240x760")
        self.minsize(1040, 640)
        self.configure(bg=BG)
        self.summon_label = _summon_label()
        editor, self.custom, self.extra_groups, self.overrides = load_config()
        self.editor_var = tk.StringVar(value=editor)
        self.entries = []
        self.sort_col, self.sort_desc = "desc", False
        self.group_filter = None
        self._group_sig = None

        self.query = tk.StringVar()
        self.query.trace_add("write", lambda *_: self.refresh())

        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            "Projects.Treeview",
            background=WHITE, fieldbackground=WHITE, foreground=TEXT,
            rowheight=32, borderwidth=0, font=("Segoe UI", 10),
        )
        style.configure(
            "Projects.Treeview.Heading",
            background="#f8fafc", foreground=TEXT, relief="flat", borderwidth=0,
            font=("Segoe UI", 10, "bold"),
        )
        style.map(
            "Projects.Treeview",
            background=[("selected", BLUE_SOFT)],
            foreground=[("selected", TEXT)],
        )
        style.configure("Vertical.TScrollbar", background=BG, troughcolor=WHITE, borderwidth=0, arrowsize=12)

        self._build_header()
        self._build_body()
        self._build_footer()

        self.tree.bind("<Double-1>", lambda e: self.open_editor())
        self.tree.bind("<Delete>", lambda e: self.remove_entry())
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._show_details(self.selected_entry()))
        self.bind("<Return>", lambda e: self.open_editor())
        self.bind("<Control-e>", lambda e: self.open_explorer())
        self.bind("<Control-Shift-v>", lambda e: self.open_clipboard_path())
        self.bind("<Control-Shift-V>", lambda e: self.open_clipboard_path())
        self.bind("<Control-n>", lambda e: self.add_folder())
        self.bind("<Control-g>", lambda e: self.move_to_group())
        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<Down>", lambda e: self.move(1))
        self.bind("<Up>", lambda e: self.move(-1))

        self.rebuild()

    def _build_header(self):
        header = tk.Frame(self, bg=BLUE, height=64)
        header.pack(fill="x")
        header.pack_propagate(False)
        header.grid_columnconfigure(1, weight=1)

        tk.Label(
            header, text="Project Launcher", bg=BLUE, fg=WHITE,
            font=("Segoe UI", 16, "bold"),
        ).grid(row=0, column=0, padx=(18, 12), sticky="w")

        search_wrap = tk.Frame(header, bg=WHITE)
        search_wrap.grid(row=0, column=1, sticky="ew", padx=12, pady=14)
        self.entry = tk.Entry(
            search_wrap, relief="flat", bd=0, bg=WHITE, fg=TEXT,
            insertbackground=TEXT, font=("Segoe UI", 11),
        )
        self.entry.pack(fill="x", padx=12, pady=8)
        self.entry.bind("<KeyRelease>", self._on_search_key)
        self.entry.bind("<<Paste>>", self._on_search_key)
        self.entry.bind("<FocusIn>", lambda _e: self._clear_placeholder(self.entry))
        self.entry.bind("<FocusOut>", lambda _e: self._restore_placeholder(self.entry, SEARCH_PLACEHOLDER))
        self._show_placeholder(self.entry, SEARCH_PLACEHOLDER)

        hotkey = tk.Frame(header, bg=BLUE)
        hotkey.grid(row=0, column=2, padx=(12, 18), sticky="e")
        if self.summon_label:
            tk.Label(
                hotkey, text="Show window", bg=BLUE, fg=WHITE, font=("Segoe UI", 10),
            ).pack(side="left", padx=(0, 8))
            for part in self.summon_label.split("+"):
                Keycap(hotkey, part, on_blue=True).pack(side="left", padx=2)

    def _build_body(self):
        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True)
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)

        sidebar = tk.Frame(body, bg=WHITE, width=220, highlightbackground=LINE, highlightthickness=1)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.pack_propagate(False)
        sidebar.grid_propagate(False)
        tk.Label(
            sidebar, text="Groups", bg=WHITE, fg=MUTED, font=("Segoe UI", 9),
        ).pack(anchor="w", padx=16, pady=(16, 8))
        self.group_list = tk.Frame(sidebar, bg=WHITE)
        self.group_list.pack(fill="both", expand=True, padx=8)
        add_box = tk.Frame(sidebar, bg=WHITE)
        add_box.pack(side="bottom", fill="x", padx=16, pady=16)
        PillButton(add_box, "Add folder", self.add_folder, filled=False, width=140, height=34).pack(anchor="w")
        hint = tk.Frame(add_box, bg=WHITE)
        hint.pack(fill="x", pady=(8, 0))
        tk.Label(hint, text="Add a project folder", bg=WHITE, fg=MUTED, font=("Segoe UI", 9)).pack(side="left")
        keys = tk.Frame(hint, bg=WHITE)
        keys.pack(side="right")
        Keycap(keys, "Ctrl").pack(side="left", padx=1)
        Keycap(keys, "N").pack(side="left", padx=1)

        center = tk.Frame(body, bg=BG)
        center.grid(row=0, column=1, sticky="nsew", padx=16, pady=14)
        center.grid_columnconfigure(0, weight=1)
        center.grid_rowconfigure(2, weight=1)

        title_row = tk.Frame(center, bg=BG)
        title_row.grid(row=0, column=0, sticky="ew", pady=(2, 10))
        self.heading = tk.Label(title_row, text="All projects", bg=BG, fg=TEXT, font=("Segoe UI", 18, "bold"))
        self.heading.pack(side="left")
        self.heading_count = tk.Label(title_row, text="", bg=BG, fg=MUTED, font=("Segoe UI", 10))
        self.heading_count.pack(side="left", padx=(10, 0), pady=(6, 0))

        tools = tk.Frame(center, bg=BG)
        tools.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        tk.Label(tools, text="Open with", bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(side="left")
        self.editor_box = ttk.Combobox(
            tools, textvariable=self.editor_var, values=list(EDITORS), state="readonly", width=12,
        )
        self.editor_box.pack(side="left", padx=(8, 16))
        self.editor_box.bind("<<ComboboxSelected>>", self.on_editor_change)
        tk.Label(tools, text="Paste path", bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(side="left")
        path_wrap = tk.Frame(tools, bg=WHITE, highlightbackground=LINE, highlightthickness=1)
        path_wrap.pack(side="left", fill="x", expand=True, padx=8)
        self.path_entry = tk.Entry(
            path_wrap, relief="flat", bd=0, bg=WHITE, fg=TEXT,
            insertbackground=TEXT, font=("Segoe UI", 10),
        )
        self.path_entry.pack(fill="x", padx=8, pady=6)
        self.path_entry.bind("<Return>", self.open_pasted_path)
        self.path_entry.bind("<<Paste>>", self._open_after_paste)
        self.path_entry.bind("<FocusIn>", lambda _e: self._clear_placeholder(self.path_entry))
        self.path_entry.bind("<FocusOut>", lambda _e: self._restore_placeholder(self.path_entry, PATH_PLACEHOLDER))
        self._show_placeholder(self.path_entry, PATH_PLACEHOLDER)
        PillButton(
            tools, "Open in Explorer", self.open_pasted_path, filled=False, width=150, height=34,
        ).pack(side="left")

        table = tk.Frame(center, bg=WHITE, highlightbackground=LINE, highlightthickness=1)
        table.grid(row=2, column=0, sticky="nsew")
        self.tree = ttk.Treeview(
            table, columns=("desc", "path"), show="headings", selectmode="browse",
            style="Projects.Treeview",
        )
        self.tree.heading("desc", text="Project", command=lambda: self.sort_by("desc"))
        self.tree.heading("path", text="Folder", command=lambda: self.sort_by("path"))
        self.tree.column("desc", width=280, stretch=False, anchor="w")
        self.tree.column("path", width=420, stretch=True, anchor="w")
        self.tree.tag_configure("custom", foreground="#1a5fb4")
        scroll = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)

        detail_wrap = tk.Frame(body, bg=BG, width=320)
        detail_wrap.grid(row=0, column=2, sticky="nsew")
        detail_wrap.pack_propagate(False)
        detail_wrap.grid_propagate(False)
        card = tk.Frame(detail_wrap, bg=WHITE, highlightbackground=LINE, highlightthickness=1)
        card.pack(fill="both", expand=True, padx=(0, 14), pady=14)
        inner = tk.Frame(card, bg=WHITE)
        inner.pack(fill="both", expand=True, padx=16, pady=16)
        tk.Label(inner, text="Selected project", bg=WHITE, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w")
        self.detail_name = tk.Label(
            inner, text="No project selected", bg=WHITE, fg=TEXT,
            font=("Segoe UI", 16, "bold"), anchor="w", justify="left", wraplength=270,
        )
        self.detail_name.pack(anchor="w", pady=(2, 0))
        self.detail_group = tk.Label(inner, text="", bg=WHITE, fg=BLUE, font=("Segoe UI", 10), anchor="w")
        self.detail_group.pack(anchor="w", pady=(2, 12))
        tk.Label(inner, text="Folder path", bg=WHITE, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w")
        self.detail_path = tk.Label(
            inner, text="", bg="#f3f4f6", fg=MUTED, font=("Segoe UI", 9),
            anchor="w", justify="left", wraplength=270, padx=8, pady=8,
        )
        self.detail_path.pack(anchor="w", fill="x", pady=(4, 12))
        tk.Label(inner, text="Description", bg=WHITE, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w")
        self.detail_desc = tk.Label(
            inner, text="No description yet", bg=WHITE, fg=TEXT,
            font=("Segoe UI", 10), anchor="w", justify="left", wraplength=270,
        )
        self.detail_desc.pack(anchor="w", pady=(4, 14))
        self.open_btn = PillButton(inner, "Open", self.open_editor, filled=True, expand=True, height=36)
        self.open_btn.pack(fill="x")
        self._caption_row(inner, "Open selected", ["Enter"])
        PillButton(inner, "Open in Explorer", self.open_explorer, filled=False, expand=True, height=36).pack(fill="x", pady=(8, 0))
        self._caption_row(inner, "Show in Explorer", ["Ctrl", "E"])
        tk.Frame(inner, bg=LINE, height=1).pack(fill="x", pady=14)
        self._action_row(inner, "Edit description", self.edit_description)
        self._action_row(inner, "Move to group", self.move_to_group, ["Ctrl", "G"])
        self._action_row(inner, "Remove from list", self.remove_entry)

    def _build_footer(self):
        footer = tk.Frame(self, bg=BG)
        footer.pack(fill="x")
        self.status = tk.Label(footer, text="", bg=BG, fg=MUTED, font=("Segoe UI", 9))
        self.status.pack(side="left", padx=18, pady=8)
        rescan = tk.Label(footer, text="Rescan folders", bg=BG, fg=TEXT, font=("Segoe UI", 10), cursor="hand2")
        rescan.pack(side="right", padx=18, pady=8)
        rescan.bind("<Button-1>", lambda _e: self.rebuild())

    def _caption_row(self, parent, text, keys):
        row = tk.Frame(parent, bg=WHITE)
        row.pack(fill="x", pady=(4, 0))
        tk.Label(row, text=text, bg=WHITE, fg=MUTED, font=("Segoe UI", 9)).pack(side="left")
        box = tk.Frame(row, bg=WHITE)
        box.pack(side="right")
        for key in keys:
            Keycap(box, key).pack(side="left", padx=1)

    def _action_row(self, parent, text, command, keys=()):
        row = tk.Frame(parent, bg=WHITE)
        row.pack(fill="x", pady=3)
        label = tk.Label(row, text=text, bg=WHITE, fg=TEXT, font=("Segoe UI", 10), cursor="hand2")
        label.pack(side="left")
        label.bind("<Button-1>", lambda _e: command())
        if keys:
            box = tk.Frame(row, bg=WHITE)
            box.pack(side="right")
            for key in keys:
                Keycap(box, key).pack(side="left", padx=1)

    def _show_placeholder(self, entry, text):
        entry.delete(0, "end")
        entry.insert(0, text)
        entry.configure(foreground=PLACEHOLDER)
        entry.placeholder_on = True

    def _clear_placeholder(self, entry):
        if getattr(entry, "placeholder_on", False):
            entry.delete(0, "end")
            entry.configure(foreground=TEXT)
            entry.placeholder_on = False

    def _restore_placeholder(self, entry, text):
        if not entry.get():
            self._show_placeholder(entry, text)

    def _entry_text(self, entry):
        if getattr(entry, "placeholder_on", False):
            return ""
        return entry.get()

    def _set_entry_text(self, entry, text):
        entry.configure(foreground=TEXT)
        entry.placeholder_on = False
        entry.delete(0, "end")
        entry.insert(0, text)

    def _on_search_key(self, _event=None):
        self.after(1, self._sync_search)

    def _sync_search(self):
        text = self._entry_text(self.entry)
        if text != self.query.get():
            self.query.set(text)

    def save(self):
        save_config(self.custom, self.editor_var.get(), self.extra_groups, self.overrides)

    def group_choices(self):
        names = []

        def add(name):
            cleaned = " ".join(str(name).split()) if name else ""
            if cleaned and cleaned not in names:
                names.append(cleaned)

        for name in builtin_group_names():
            add(name)
        for name in self.extra_groups:
            add(name)
        for entry in self.entries:
            add(entry.get("group"))
        for item in self.overrides:
            add(item.get("group"))
        if OTHER_GROUP in names:
            names = [name for name in names if name != OTHER_GROUP]
        names.append(OTHER_GROUP)
        return names

    def _remember_group(self, name):
        if name in builtin_group_names() or name == OTHER_GROUP:
            return
        if name not in self.extra_groups:
            self.extra_groups.append(name)

    def _custom_record(self, path):
        key = norm(path)
        return next((entry for entry in self.custom if norm(entry["path"]) == key), None)

    def on_editor_change(self, _event=None):
        self.save()
        self._update_open_button()
        self.entry.focus_set()
        self._clear_placeholder(self.entry)

    def _update_open_button(self):
        name = self.editor_var.get() or "editor"
        self.open_btn.set_text(f"Open in {name}")

    def rebuild(self):
        """Rescan every group root, apply saved group moves, then add custom folders."""
        auto = scan_groups()
        override_by_path = {norm(item["path"]): item["group"] for item in self.overrides}
        for item in auto:
            override = override_by_path.get(norm(item["path"]))
            if override:
                item["group"] = override
        seen = {norm(item["path"]) for item in auto}
        extra = []
        for entry in self.custom:
            if norm(entry["path"]) in seen:
                continue
            group = " ".join(str(entry.get("group") or "").split()) or group_for_path(entry["path"])
            extra.append({
                "desc": entry["desc"],
                "path": entry["path"],
                "group": group,
                "custom": True,
            })
        self.entries = auto + extra
        self.refresh()

    def refresh(self):
        terms = self.query.get().lower().split()
        if self.group_filter and self.group_filter not in {e["group"] for e in self.entries}:
            self.group_filter = None
        rows = [e for e in self.entries if self._matches(e, terms)]
        if self.group_filter:
            rows = [e for e in rows if e["group"] == self.group_filter]
        rows.sort(key=lambda e: e[self.sort_col].lower(), reverse=self.sort_desc)
        selected = self.tree.selection()
        selected_path = selected[0] if selected else None
        kids = self.tree.get_children()
        if kids:
            self.tree.delete(*kids)
        for entry in rows:
            self.tree.insert(
                "", "end", iid=entry["path"],
                values=(entry["desc"], short_folder(entry["path"])),
                tags=("custom",) if entry["custom"] else (),
            )
        if selected_path and self.tree.exists(selected_path):
            self.tree.selection_set(selected_path)
            self.tree.focus(selected_path)
            self.tree.see(selected_path)
        else:
            first = self._project_iids()
            if first:
                self.tree.selection_set(first[0])
                self.tree.focus(first[0])
                self.tree.see(first[0])
        self._render_groups()
        shown = len(rows)
        title = self.group_filter or "All projects"
        self.heading.config(text=title)
        noun = "folder" if shown == 1 else "folders"
        self.heading_count.config(text=f"{shown} {noun}")
        self.status.config(text=f"{shown} / {len(self.entries)} projects")
        self._update_open_button()
        self._show_details(self.selected_entry())

    def _render_groups(self):
        counts = {}
        for entry in self.entries:
            counts[entry["group"]] = counts.get(entry["group"], 0) + 1
        items = [("All projects", None, len(self.entries))]
        for name in self.group_choices():
            if counts.get(name):
                items.append((name, name, counts[name]))
        signature = (self.group_filter, tuple(items))
        if signature == self._group_sig:
            return
        self._group_sig = signature
        for child in self.group_list.winfo_children():
            child.destroy()
        for label, key, count in items:
            self._group_row(label, key, count)

    def _group_row(self, label, key, count):
        selected = self.group_filter == key
        bg = BLUE_SOFT if selected else WHITE
        fg = BLUE if selected else TEXT
        font = ("Segoe UI", 10, "bold") if selected else ("Segoe UI", 10)
        row = tk.Frame(self.group_list, bg=bg, cursor="hand2")
        row.pack(fill="x", pady=1)
        name = tk.Label(row, text=label, bg=bg, fg=fg, font=font, anchor="w")
        name.pack(side="left", fill="x", expand=True, padx=(10, 4), pady=7)
        number = tk.Label(row, text=str(count), bg=bg, fg=MUTED, font=("Segoe UI", 10))
        number.pack(side="right", padx=(4, 10))

        def select(_event=None, group=key):
            self.group_filter = group
            self._group_sig = None
            self.refresh()

        for widget in (row, name, number):
            widget.bind("<Button-1>", select)
            widget.bind("<Enter>", lambda _e, r=row, n=name, c=number, s=selected: None if s else (
                r.configure(bg="#f3f4f6"), n.configure(bg="#f3f4f6"), c.configure(bg="#f3f4f6")
            ))
            widget.bind("<Leave>", lambda _e, r=row, n=name, c=number, s=selected, b=bg: None if s else (
                r.configure(bg=b), n.configure(bg=b), c.configure(bg=b)
            ))

    def _show_details(self, entry):
        if not entry:
            self.detail_name.config(text="No project selected")
            self.detail_group.config(text="")
            self.detail_path.config(text="")
            self.detail_desc.config(text="No description yet")
            return
        self.detail_name.config(text=entry["desc"])
        self.detail_group.config(text=entry["group"])
        self.detail_path.config(text=entry["path"])
        if entry["custom"]:
            self.detail_desc.config(text=entry["desc"], fg=TEXT)
        else:
            self.detail_desc.config(text="No description yet", fg=MUTED)

    def _matches(self, entry, terms):
        blob = f"{entry['group']}\n{entry['desc']}\n{entry['path']}".lower()
        return all(term in blob for term in terms)

    def _project_iids(self):
        return list(self.tree.get_children(""))

    def sort_by(self, col):
        self.sort_desc = (not self.sort_desc) if self.sort_col == col else False
        self.sort_col = col
        self.refresh()

    def move(self, step):
        kids = self._project_iids()
        if not kids:
            return "break"
        sel = self.tree.selection()
        idx = kids.index(sel[0]) if sel and sel[0] in kids else -1
        new = kids[max(0, min(len(kids) - 1, idx + step))]
        self.tree.selection_set(new)
        self.tree.see(new)
        return "break"

    def selected_entry(self):
        sel = self.tree.selection()
        if not sel:
            return None
        return next((e for e in self.entries if e["path"] == sel[0]), None)

    def open_editor(self):
        e = self.selected_entry()
        if not e:
            return "break"
        if not os.path.isdir(e["path"]):
            messagebox.showerror("Folder not found", e["path"])
            return
        name = self.editor_var.get()
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            # shell=True lets Windows resolve code.cmd / cursor.cmd from PATH.
            proc = subprocess.Popen(
                EDITORS[name].format(path=e["path"]),
                shell=True, creationflags=flags,
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            )
            # A missing command fails almost immediately; a started editor does not.
            # Pump the window so it stays responsive while we wait.
            deadline = time.monotonic() + 1.5
            while True:
                try:
                    proc.wait(timeout=0.05)
                except subprocess.TimeoutExpired:
                    if time.monotonic() >= deadline:
                        break
                    self.update()
                    continue
                if proc.returncode not in (0, None):
                    err = proc.stderr.read().decode(errors="replace").strip()
                    messagebox.showerror(
                        f"Could not launch {name}",
                        f"{err or 'Command failed'}\n\nCheck the '{name}' command in EDITORS at the top of src/folder_navigator/app.py.",
                    )
                    return "break"
                break
        except OSError as exc:
            messagebox.showerror(f"Could not launch {name}", str(exc))
            return "break"
        if CLOSE_AFTER_OPEN:
            self.destroy()
        return "break"

    def summon(self):
        """Bring the launcher forward and focus the search box. Safe from other threads."""
        self.after(0, self._summon)

    def _summon(self):
        if not self.winfo_exists():
            return
        self.deiconify()
        self.lift()
        self.attributes("-topmost", True)
        self.update_idletasks()
        self.attributes("-topmost", False)
        self.focus_force()
        self._clear_placeholder(self.entry)
        self.entry.focus_set()
        if self.entry.get():
            self.entry.select_range(0, "end")

    def open_explorer(self):
        e = self.selected_entry()
        if e and os.path.isdir(e["path"]):
            os.startfile(e["path"])

    def open_pasted_path(self, _event=None, report_missing=True):
        """Open the path in the paste box. A file path opens its folder with the file selected."""
        cleaned = clean_pasted_path(self._entry_text(self.path_entry))
        if cleaned:
            self._set_entry_text(self.path_entry, cleaned)
        if not cleaned:
            if report_missing:
                messagebox.showinfo("Paste path", "Paste a folder path first.", parent=self)
            return "break"
        if os.path.isdir(cleaned):
            os.startfile(cleaned)
            return "break"
        if os.path.isfile(cleaned):
            subprocess.Popen(["explorer", f"/select,{cleaned}"])
            return "break"
        if report_missing:
            messagebox.showerror("Folder not found", cleaned, parent=self)
        return "break"

    def _open_after_paste(self, _event=None):
        self.after(20, lambda: self.open_pasted_path(report_missing=False))

    def open_clipboard_path(self):
        try:
            text = self.clipboard_get()
        except tk.TclError:
            messagebox.showinfo("Clipboard", "The clipboard has no text.", parent=self)
            return "break"
        self._set_entry_text(self.path_entry, text)
        self.path_entry.focus_set()
        self.path_entry.icursor("end")
        return self.open_pasted_path()

    def add_folder(self):
        path = filedialog.askdirectory(title="Choose a project folder", mustexist=True)
        if not path:
            return
        path = os.path.normpath(path)
        if any(norm(e["path"]) == norm(path) for e in self.entries):
            messagebox.showinfo("Already in the list", path)
            return
        dialog = GroupDialog.ask(
            self,
            "Add folder",
            self.group_choices(),
            group_for_path(path),
            initial_desc=os.path.basename(path),
        )
        if not dialog:
            return
        group = dialog["group"]
        self._remember_group(group)
        self.custom.append({
            "desc": dialog["desc"],
            "path": path,
            "group": group,
            "custom": True,
        })
        self.group_filter = group
        self.save()
        self.rebuild()
        if self.tree.exists(path):
            self.tree.selection_set(path)
            self.tree.see(path)

    def move_to_group(self):
        entry = self.selected_entry()
        if not entry:
            messagebox.showinfo("Move to group", "Select a project folder first.")
            return "break"
        dialog = GroupDialog.ask(self, "Move to group", self.group_choices(), entry["group"])
        if not dialog:
            return "break"
        self.apply_group(entry, dialog["group"])
        return "break"

    def apply_group(self, entry, group):
        group = canonical_group(group, self.group_choices())
        if not group or group == entry["group"]:
            return False
        self._remember_group(group)
        if entry["custom"]:
            record = self._custom_record(entry["path"])
            if record is None:
                return False
            record["group"] = group
        else:
            default = group_for_path(entry["path"])
            key = norm(entry["path"])
            self.overrides = [item for item in self.overrides if norm(item["path"]) != key]
            if group != default:
                self.overrides.append({"path": entry["path"], "group": group})
        if self.group_filter not in (None, group):
            self.group_filter = group
        self.save()
        self.rebuild()
        if self.tree.exists(entry["path"]):
            self.tree.selection_set(entry["path"])
            self.tree.see(entry["path"])
        return True

    def edit_description(self):
        e = self.selected_entry()
        if not e:
            return
        if not e["custom"]:
            messagebox.showinfo(
                "Automatic entry",
                "This folder comes from an automatic scan, so its description is the folder name.\n\n"
                "Use 'Add folder...' to add it as your own entry with a custom description.",
            )
            return
        desc = simpledialog.askstring(
            "Edit description", "Description (used for searching):",
            initialvalue=e["desc"], parent=self,
        )
        if not desc or not desc.strip():
            return
        record = self._custom_record(e["path"])
        if record is None:
            return
        record["desc"] = desc.strip()
        self.save()
        self.rebuild()
        if self.tree.exists(e["path"]):
            self.tree.selection_set(e["path"])
            self.tree.see(e["path"])

    def remove_entry(self):
        e = self.selected_entry()
        if not e:
            return
        if not e["custom"]:
            messagebox.showinfo(
                "Automatic entry",
                "This entry comes from an automatic scan. Only entries you added yourself can be removed here.",
            )
            return
        if messagebox.askyesno("Remove entry", f"Remove '{e['desc']}' from the list?\n(The folder itself is not touched.)"):
            self.custom = [c for c in self.custom if norm(c["path"]) != norm(e["path"])]
            self.save()
            self.rebuild()


def _summon_label():
    if sys.platform != "win32" or not SUMMON_HOTKEY.strip():
        return ""
    from folder_navigator.win_focus import format_hotkey
    try:
        return format_hotkey(SUMMON_HOTKEY)
    except ValueError:
        return ""


def pythonw_executable():
    venv_pyw = os.path.join(project_dir(), ".venv", "Scripts", "pythonw.exe")
    if os.path.isfile(venv_pyw):
        return venv_pyw
    sibling = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if os.path.isfile(sibling):
        return sibling
    return sys.executable


def main(instance=None):
    if sys.platform == "win32":
        if instance is None:
            from folder_navigator.win_focus import SingleInstance
            instance = SingleInstance()
        if instance.already_running:
            instance.signal_running_instance()
            return
    for _name, roots in GROUPS:
        for root in roots:
            if not os.path.isdir(root):
                print(f"Folder not found: {root}", file=sys.stderr)
    app = Launcher()
    if instance is not None:
        try:
            instance.attach(app, SUMMON_HOTKEY, pythonw_executable(), project_dir())
        except ValueError as exc:
            messagebox.showerror("Hotkey", str(exc))
    app.mainloop()


if __name__ == "__main__":
    main()
