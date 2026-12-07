"""Entry point for the packaged app (PyInstaller). Double-click opens the window; arguments
act like the `dodsm` command. `--dodsm-dialog` runs a folder/file picker in its own process."""

import sys

if len(sys.argv) > 1 and sys.argv[1] == "--dodsm-dialog":
    from dodsm.services.dialogs import run_dialog_script

    run_dialog_script(sys.argv[2:])
else:
    if len(sys.argv) == 1:
        sys.argv.append("app")
    from dodsm.cli import app

    app()
