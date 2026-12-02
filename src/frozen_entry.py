"""Windowed entry point for the portable editor; ordinary source launch stays unchanged."""

import sys

from app_paths import user_directory

if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    # A windowed executable has no console. Keep native tool diagnostics and Python
    # tracebacks available without opening a terminal alongside the editor.
    log = (user_directory() / "editor.log").open("a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = log
    if sys.argv[1:2] == ["--package-smoke-test"]:
        from package_smoke import main

        raise SystemExit(main(sys.argv[2:]))
    from shader_graph import main

    raise SystemExit(main())
