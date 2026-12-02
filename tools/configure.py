"""Configure local paths to an Ignis native renderer and its downloaded toolchain."""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--ignis-root", type=Path, required=True)
parser.add_argument("--build-dir", type=Path)
args = parser.parse_args()
engine = args.ignis_root.resolve()
if not (engine / "src/Core/include/Ignis/ShaderViewport.h").is_file():
    parser.error("Choose an Ignis source checkout containing ShaderViewport")
target = ROOT / ".tools/engine.json"
target.parent.mkdir(exist_ok=True)
target.write_text(json.dumps(dict(engine_root=str(engine), build_dir=str((args.build_dir or engine / "build/Release").resolve()), tools_root=str(engine / ".tools")), indent=2) + "\n")
print("Saved local configuration:", target)
