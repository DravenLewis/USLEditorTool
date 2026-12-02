"""Discover editable built-ins using exactly the same USL schema as custom nodes."""

from pathlib import Path
import shutil
from app_paths import FROZEN, ROOT, user_directory
from custom_nodes import CustomNodeLibrary


def builtin_directory():
    bundled = ROOT / "res/usl/nodes"
    if not FROZEN:
        return bundled
    # Keep edits across portable app upgrades. Newly shipped modules are seeded
    # once; an existing user module is never overwritten by the application.
    writable = user_directory() / "builtins"
    for source in bundled.rglob("*"):
        if source.is_file():
            target = writable / source.relative_to(bundled)
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
    return writable


class BuiltinNodeLibrary(CustomNodeLibrary):
    key_prefix = "Builtin"

    def __init__(self, directory=None):
        super().__init__(directory or builtin_directory())

    def source_for(self, function):
        return next((e for e in self.entries.values() if e["function"] == function), None)
