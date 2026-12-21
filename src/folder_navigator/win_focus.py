"""Keep a single launcher window and raise it from a Windows hotkey."""

import ctypes
import os
import subprocess
import sys
import threading
import time
from ctypes import wintypes

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

ERROR_ALREADY_EXISTS = 183
ERROR_HOTKEY_ALREADY_REGISTERED = 1409
EVENT_MODIFY_STATE = 0x0002
SYNCHRONIZE = 0x00100000
WAIT_OBJECT_0 = 0
INFINITE = 0xFFFFFFFF
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
SW_RESTORE = 9
ASFW_ANY = 0xFFFFFFFF

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

MUTEX_NAME = "Local\\FolderNavigator.SingleInstance"
EVENT_NAME = "Local\\FolderNavigator.Raise"
WINDOW_TITLE = "Project Launcher"
SHORTCUT_NAME = "Project Launcher.lnk"

kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateMutexW.restype = wintypes.HANDLE
kernel32.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateEventW.restype = wintypes.HANDLE
kernel32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.OpenEventW.restype = wintypes.HANDLE
kernel32.SetEvent.argtypes = [wintypes.HANDLE]
kernel32.SetEvent.restype = wintypes.BOOL
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.WaitForSingleObject.restype = wintypes.DWORD
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.GetCurrentThreadId.restype = wintypes.DWORD
kernel32.GetLastError.restype = wintypes.DWORD

user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowW.restype = wintypes.HWND
user32.GetParent.argtypes = [wintypes.HWND]
user32.GetParent.restype = wintypes.HWND
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.BringWindowToTop.argtypes = [wintypes.HWND]
user32.BringWindowToTop.restype = wintypes.BOOL
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
user32.AttachThreadInput.restype = wintypes.BOOL
user32.AllowSetForegroundWindow.argtypes = [wintypes.DWORD]
user32.AllowSetForegroundWindow.restype = wintypes.BOOL
user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.RegisterHotKey.restype = wintypes.BOOL
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
user32.UnregisterHotKey.restype = wintypes.BOOL
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.GetMessageW.restype = ctypes.c_int
user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.TranslateMessage.restype = wintypes.BOOL
user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.DispatchMessageW.restype = ctypes.c_ssize_t
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostThreadMessageW.restype = wintypes.BOOL
user32.MessageBoxW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]
user32.MessageBoxW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int


def parse_hotkey(spec):
    """'ctrl+alt+p' -> (win32 modifiers, virtual key)."""
    parts = [part.strip().lower() for part in spec.split("+") if part.strip()]
    mods = MOD_NOREPEAT
    vk = None
    for part in parts:
        if part in ("ctrl", "control"):
            mods |= MOD_CONTROL
        elif part == "alt":
            mods |= MOD_ALT
        elif part == "shift":
            mods |= MOD_SHIFT
        elif part in ("win", "super"):
            mods |= MOD_WIN
        elif len(part) == 1 and part.isalnum():
            vk = ord(part.upper())
        else:
            raise ValueError(f"Unknown hotkey part: {part}")
    if not (mods & (MOD_CONTROL | MOD_ALT | MOD_SHIFT | MOD_WIN)) or vk is None:
        raise ValueError(f"Hotkey needs a modifier and a letter or digit: {spec}")
    return mods, vk


def format_hotkey(spec):
    mods, vk = parse_hotkey(spec)
    names = []
    for bit, label in (
        (MOD_CONTROL, "Ctrl"),
        (MOD_ALT, "Alt"),
        (MOD_SHIFT, "Shift"),
        (MOD_WIN, "Win"),
    ):
        if mods & bit:
            names.append(label)
    names.append(chr(vk))
    return "+".join(names)


def window_text(hwnd):
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, len(buf))
    return buf.value


def tk_hwnd(widget):
    child = wintypes.HWND(widget.winfo_id())
    parent = user32.GetParent(child)
    return parent or child


def force_foreground(hwnd):
    """Put hwnd in front. Returns True when it becomes the foreground window."""
    if not hwnd:
        return False
    hwnd = wintypes.HWND(hwnd)
    current = kernel32.GetCurrentThreadId()
    target = user32.GetWindowThreadProcessId(hwnd, None)
    fg = user32.GetForegroundWindow()
    fg_thread = user32.GetWindowThreadProcessId(fg, None) if fg else 0
    attached = []
    for thread in (fg_thread, target):
        if thread and thread != current:
            if user32.AttachThreadInput(thread, current, True):
                attached.append(thread)
    user32.ShowWindow(hwnd, SW_RESTORE)
    user32.BringWindowToTop(hwnd)
    user32.SetForegroundWindow(hwnd)
    for thread in attached:
        user32.AttachThreadInput(thread, current, False)
    return user32.GetForegroundWindow() == hwnd


class _HotkeyThread(threading.Thread):
    def __init__(self, modifiers, vk, on_hotkey):
        super().__init__(daemon=True, name="folder-navigator-hotkey")
        self.modifiers = modifiers
        self.vk = vk
        self.on_hotkey = on_hotkey
        self.ready = threading.Event()
        self.registered = False
        self.error = 0
        self._thread_id = None

    def run(self):
        self._thread_id = kernel32.GetCurrentThreadId()
        self.registered = bool(user32.RegisterHotKey(None, 1, self.modifiers, self.vk))
        if not self.registered:
            self.error = kernel32.GetLastError()
        self.ready.set()
        if not self.registered:
            return
        msg = wintypes.MSG()
        while True:
            code = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if code == 0 or code == -1:
                break
            if msg.message == WM_HOTKEY:
                self.on_hotkey()
            else:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        user32.UnregisterHotKey(None, 1)

    def stop(self):
        if self._thread_id and self.is_alive():
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        self.join(timeout=2)


class _RaiseListener(threading.Thread):
    """Wakes when a second launch asks this window to come forward."""

    def __init__(self, event, on_raise):
        super().__init__(daemon=True, name="folder-navigator-raise")
        self.event = event
        self.on_raise = on_raise
        self._stop = False

    def run(self):
        while not self._stop:
            result = kernel32.WaitForSingleObject(self.event, INFINITE)
            if self._stop or result != WAIT_OBJECT_0:
                if result != WAIT_OBJECT_0 and not self._stop:
                    time.sleep(0.1)
                continue
            self.on_raise()

    def stop(self):
        self._stop = True
        kernel32.SetEvent(self.event)
        self.join(timeout=2)


class SingleInstance:
    def __init__(self):
        self.mutex = kernel32.CreateMutexW(None, False, MUTEX_NAME)
        self.already_running = kernel32.GetLastError() == ERROR_ALREADY_EXISTS
        self.event = None
        self.hotkey_registered = False
        self._hotkey = None
        self._listener = None
        self._app = None
        if not self.already_running:
            self.event = kernel32.CreateEventW(None, False, False, EVENT_NAME)

    def signal_running_instance(self):
        """Second launch: tell the open window to come to the front, then exit."""
        found = False
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            hwnd = user32.FindWindowW(None, WINDOW_TITLE)
            event = kernel32.OpenEventW(EVENT_MODIFY_STATE | SYNCHRONIZE, False, EVENT_NAME)
            if hwnd:
                user32.AllowSetForegroundWindow(ASFW_ANY)
                force_foreground(hwnd)
                found = True
            if event:
                kernel32.SetEvent(event)
                kernel32.CloseHandle(event)
            if found:
                time.sleep(0.2)
                break
            time.sleep(0.05)
        if self.mutex:
            kernel32.CloseHandle(self.mutex)
            self.mutex = None
        if not found:
            user32.MessageBoxW(
                None,
                "Project Launcher is already running, but its window could not be found.",
                WINDOW_TITLE,
                0x00000030,
            )
        return found

    def attach(self, app, hotkey, shortcut_target, shortcut_workdir):
        self._app = app
        hwnd = tk_hwnd(app)

        def on_hotkey():
            force_foreground(hwnd)
            app.summon()

        self._listener = _RaiseListener(self.event, app.summon)
        self._listener.start()
        ensure_startup_shortcut(shortcut_target, shortcut_workdir)
        if hotkey.strip():
            # Let the Start Menu shortcut claim the hotkey first so the same keys
            # still start the launcher after this window is closed.
            ensure_shortcut(format_hotkey(hotkey), shortcut_target, shortcut_workdir)
            modifiers, vk = parse_hotkey(hotkey)
            self._hotkey = _HotkeyThread(modifiers, vk, on_hotkey)
            self._hotkey.start()
            self._hotkey.ready.wait(2)
            self.hotkey_registered = self._hotkey.registered
            if not self.hotkey_registered and self._hotkey.error != ERROR_HOTKEY_ALREADY_REGISTERED:
                print(
                    f"Could not register the global hotkey (error {self._hotkey.error}).",
                    file=sys.stderr,
                )
        app.bind("<Destroy>", self._on_destroy, add="+")

    def _on_destroy(self, event):
        if self._app is None or event.widget is not self._app:
            return
        self.close()

    def close(self):
        if self._hotkey is not None:
            self._hotkey.stop()
            self._hotkey = None
        if self._listener is not None:
            self._listener.stop()
            self._listener = None


def _hotkey_tokens(label):
    return {part.strip().lower() for part in label.replace(" ", "").split("+") if part.strip()}


def shortcut_path():
    start_menu = os.path.join(os.environ["APPDATA"], "Microsoft", "Windows", "Start Menu", "Programs")
    return os.path.join(start_menu, SHORTCUT_NAME)


def startup_shortcut_path():
    startup = os.path.join(
        os.environ["APPDATA"], "Microsoft", "Windows", "Start Menu", "Programs", "Startup"
    )
    return os.path.join(startup, SHORTCUT_NAME)


def ensure_shortcut(hotkey_label, target, workdir):
    """Create or update the Start Menu shortcut that owns the summon hotkey."""
    lnk = shortcut_path()
    stamp_path = os.path.join(workdir, ".launcher-shortcut.stamp")
    stamp = "\n".join((target, "-m folder_navigator", workdir, hotkey_label))
    if os.path.isfile(lnk) and os.path.isfile(stamp_path):
        try:
            with open(stamp_path, encoding="utf-8") as fh:
                if fh.read() == stamp:
                    return lnk
        except OSError:
            pass

    env = os.environ.copy()
    env.update({
        "FN_LNK": lnk,
        "FN_TARGET": target,
        "FN_ARGS": "-m folder_navigator",
        "FN_WORKDIR": workdir,
        "FN_HOTKEY": hotkey_label,
    })
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    completed = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            "$s = New-Object -ComObject WScript.Shell; "
            "$c = $s.CreateShortcut($env:FN_LNK); "
            "$c.TargetPath = $env:FN_TARGET; "
            "$c.Arguments = $env:FN_ARGS; "
            "$c.WorkingDirectory = $env:FN_WORKDIR; "
            "$c.WindowStyle = 1; "
            "$c.Description = 'Show the Project Launcher window'; "
            "$c.Hotkey = $env:FN_HOTKEY; "
            "$c.Save(); "
            "Write-Output $c.Hotkey",
        ],
        env=env,
        capture_output=True,
        text=True,
        creationflags=flags,
        check=False,
    )
    saved = (completed.stdout or "").strip()
    # WScript may return the modifiers in a different order ("Alt+Ctrl+P").
    if completed.returncode != 0 or _hotkey_tokens(saved) != _hotkey_tokens(hotkey_label):
        detail = (completed.stderr or completed.stdout or "Could not set the shortcut key.").strip()
        user32.MessageBoxW(
            None,
            "The Start Menu shortcut was not created.\n\n" + detail,
            WINDOW_TITLE,
            0x00000030,
        )
        return None
    try:
        with open(stamp_path, "w", encoding="utf-8") as fh:
            fh.write(stamp)
    except OSError:
        pass
    return lnk


def ensure_startup_shortcut(target, workdir):
    """Shortcut in the per-user Startup folder so the launcher opens at sign-in."""
    lnk = startup_shortcut_path()
    os.makedirs(os.path.dirname(lnk), exist_ok=True)
    stamp_path = os.path.join(workdir, ".launcher-startup.stamp")
    stamp = "\n".join((target, "-m folder_navigator", workdir))
    if os.path.isfile(lnk) and os.path.isfile(stamp_path):
        try:
            with open(stamp_path, encoding="utf-8") as fh:
                if fh.read() == stamp:
                    return lnk
        except OSError:
            pass

    env = os.environ.copy()
    env.update({
        "FN_LNK": lnk,
        "FN_TARGET": target,
        "FN_ARGS": "-m folder_navigator",
        "FN_WORKDIR": workdir,
    })
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    completed = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            "$s = New-Object -ComObject WScript.Shell; "
            "$c = $s.CreateShortcut($env:FN_LNK); "
            "$c.TargetPath = $env:FN_TARGET; "
            "$c.Arguments = $env:FN_ARGS; "
            "$c.WorkingDirectory = $env:FN_WORKDIR; "
            "$c.WindowStyle = 1; "
            "$c.Description = 'Start Project Launcher at sign-in'; "
            "$c.Save(); "
            "Write-Output $c.TargetPath",
        ],
        env=env,
        capture_output=True,
        text=True,
        creationflags=flags,
        check=False,
    )
    saved = (completed.stdout or "").strip()
    if completed.returncode != 0 or os.path.normcase(saved) != os.path.normcase(target):
        detail = (completed.stderr or completed.stdout or "Could not create the Startup shortcut.").strip()
        user32.MessageBoxW(
            None,
            "The Startup shortcut was not created.\n\n" + detail,
            WINDOW_TITLE,
            0x00000030,
        )
        return None
    try:
        with open(stamp_path, "w", encoding="utf-8") as fh:
            fh.write(stamp)
    except OSError:
        pass
    return lnk
