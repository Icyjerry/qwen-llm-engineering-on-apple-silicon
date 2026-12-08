"""Locate macOS app resources without tying the study to one installation."""
import os
import shutil
from pathlib import Path


def app_resource(app, resource, variable):
    override = os.environ.get(variable)
    if override:
        return Path(override).expanduser().resolve()
    for directory in (Path.home() / "Applications", Path(Path.home().anchor) / "Applications"):
        candidate = directory / f"{app}.app" / "Contents" / resource
        if candidate.exists():
            return candidate
    raise FileNotFoundError(f"Set {variable} to the installed {app} resource")


def splash_release():
    return app_resource("Splash", "Resources/splash", "SPLASH_RELEASE_DIR")


def omlx_cli():
    cli = os.environ.get("OMLX_CLI") or shutil.which("omlx-cli")
    return Path(cli).expanduser().resolve() if cli else app_resource("oMLX", "MacOS/omlx-cli", "OMLX_CLI")
