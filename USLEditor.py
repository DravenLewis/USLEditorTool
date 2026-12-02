"""Source entry point for the standalone USL editor."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from shader_graph import main

if __name__ == "__main__":
    raise SystemExit(main())
