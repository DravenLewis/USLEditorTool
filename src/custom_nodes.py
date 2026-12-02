"""Persistent, recursive USL node catalog, independent of the current material."""

import hashlib
from pathlib import Path
import re
import material_document as M


class CustomNodeLibrary:
    key_prefix = "Custom"

    def __init__(self, directory):
        self.directory = Path(directory).resolve()
        self.directory.mkdir(parents=True, exist_ok=True)
        self.entries, self.errors, self.fingerprints = {}, {}, {}
        self.dependencies = set()
        self.changed_files = set()
        self.scan()

    def contains(self, path):
        return Path(path).resolve().is_relative_to(self.directory)

    def scan(self):
        entries, errors, fingerprints, dependencies = {}, {}, {}, set()
        files = sorted(
            p
            for p in self.directory.rglob("*.usl")
            if not any(
                part.startswith(".") for part in p.relative_to(self.directory).parts
            )
        )
        for path in files:
            path = path.resolve()
            if not self.contains(path):
                continue
            try:
                fingerprints[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
                signatures = M.read_library(path, dependencies=dependencies)
                for name, signature in signatures.items():
                    if Path(signature["path"]).resolve() != path or not signature.get(
                        "node", False
                    ):
                        continue
                    relative = path.relative_to(self.directory)
                    key = self.key_prefix + ":" + relative.as_posix() + ":" + name
                    category = signature["meta"].get(
                        "category", relative.parent.as_posix()
                    )
                    if category in (".", "Custom"):
                        category = ""
                    category = category.removeprefix("Custom/")
                    entries[key] = {
                        "path": path,
                        "function": name,
                        "signature": signature,
                        "category": category,
                    }
            except (ValueError, OSError, TypeError) as error:
                errors[str(path)] = str(error)
        for path in dependencies:
            try:
                fingerprints[path] = hashlib.sha256(Path(path).read_bytes()).hexdigest()
            except OSError:
                fingerprints[path] = "missing"
        self.changed_files = {
            p
            for p in self.fingerprints.keys() | fingerprints.keys()
            if self.fingerprints.get(p) != fingerprints.get(p)
        }
        self.entries, self.errors, self.fingerprints, self.dependencies = (
            entries,
            errors,
            fingerprints,
            dependencies,
        )
        return bool(self.changed_files)

    def new_path(self, name):
        # A new node name is a file stem, never a path supplied to a write operation.
        stem = re.sub(r"[^A-Za-z0-9_]", "_", name.strip()).strip("_")
        if not stem:
            raise ValueError("Choose a name with letters or numbers")
        if stem[0].isdigit():
            stem = "node_" + stem
        path = self.directory / (stem + ".usl")
        index = 2
        while path.exists():
            path = self.directory / f"{stem}_{index}.usl"
            index += 1
        return path

    def template(self, path, title=None):
        from node_definition import new_definition, generate
        model = new_definition(title or Path(path).stem.replace("_", " ").title())
        model["function"] = Path(path).stem
        return generate(model, "", path)
