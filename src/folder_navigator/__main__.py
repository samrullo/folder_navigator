import sys

# Claim the single-instance lock before importing tkinter, so a hotkey press
# can raise the open window without paying for a second GUI startup.
instance = None
if sys.platform == "win32":
    from folder_navigator.win_focus import SingleInstance

    instance = SingleInstance()
    if instance.already_running:
        instance.signal_running_instance()
        raise SystemExit(0)

from folder_navigator.app import main

if __name__ == "__main__":
    main(instance)
