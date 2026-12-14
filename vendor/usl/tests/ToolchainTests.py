"""Exercise the independent CLI/DLL with the actual native shader compilers."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def run(*command, succeeds=True):
    result = subprocess.run([str(v) for v in command], capture_output=True, text=True)
    if (result.returncode == 0) != succeeds:
        raise RuntimeError(f"Unexpected compiler result: {command}\n{result.stdout}\n{result.stderr}")
    return result


def main():
    parser = argparse.ArgumentParser()
    for name in ("uslc", "plugin", "dxc", "cross", "examples", "output", "cooker"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output) as temporary:
        output = Path(temporary)
        for name, stages in (("textured", ("vert", "frag")),
                             ("compute", ("compute",)),
                             ("language", ("vert", "frag", "compute"))):
            for stage in stages:
                source = args.examples / f"{name}.usl"
                hlsl = output / f"{name}.{stage}.hlsl"
                plugin_hlsl = hlsl.with_suffix(".plugin.hlsl")
                reflection = hlsl.with_suffix(".json")
                run(args.uslc, source, "--stage", stage, "-o", hlsl, "--reflection", reflection)
                run(args.uslc, source, "--stage", stage, "-o", plugin_hlsl, "--backend", args.plugin)
                assert hlsl.read_bytes() == plugin_hlsl.read_bytes(), "DLL and built-in emitters disagree"
                module = json.loads(reflection.read_text())
                assert any(e["stage"] == stage for e in module["entries"])
                assert len({r["binding"] for r in module["resources"]}) == len(module["resources"])
                profile = {"vert": "vs_6_0", "frag": "ps_6_0", "compute": "cs_6_0"}[stage]
                common = (args.dxc, hlsl, "-E", "main", "-T", profile, "-Ges", "-O3", "-Zpc")
                run(*common, "-Fo", hlsl.with_suffix(".dxil"))
                spv = hlsl.with_suffix(".spv")
                run(*common, "-spirv", "-fspv-target-env=vulkan1.1", "-Fo", spv)
                run(args.cross, spv, "--version", "450", "--no-es", "--output", hlsl.with_suffix(".glsl"))
                native = json.loads(run(args.cross, spv, "--reflect").stdout)
                if stage == "compute":
                    expected = [8, 4, 1] if name == "language" else [64, 1, 1]
                    assert native["entryPoints"][0]["workgroup_size"] == expected
                    assert native.get("ssbos"), "Storage output was lost"
                if name == "language" and stage == "frag":
                    assert {v["location"] for v in native["outputs"]} == {0, 1}
        bad = output / "broken.usl"
        bad.write_text("struct Pixel {vec4 p @position;};\nvec4 frag(Pixel input) {return missing(1.0);}")
        result = run(args.uslc, bad, "--stage", "frag", "-o", output / "broken.hlsl", succeeds=False)
        assert "broken.usl:2:" in result.stderr and "Unknown function" in result.stderr
        assert not (output / "broken.hlsl").exists()
        run(args.uslc, args.examples / "compute.usl", "--stage", "compute", "-o", output / "unused.hlsl",
            "--backend", output / "missing.dll", succeeds=False)
        # Search directories work through both compiler entry points.
        search_source = output / "search.usl"
        search_source.write_text((args.examples / "textured.usl").read_text().replace("common/color.usl", "color.usl"))
        for plugin_args in ((), ("--backend", args.plugin)):
            run(args.uslc, search_source, "--stage", "frag", "--include", args.examples / "common",
                "-o", output / "search.hlsl", *plugin_args)
        # Editing a transitive import invalidates a previously cooked native bundle.
        (output / "common").mkdir()
        helper = output / "common/color.usl"
        helper.write_text((args.examples / "common/color.usl").read_text())
        source = output / "textured.usl"
        source.write_text((args.examples / "textured.usl").read_text())
        prefix = output / "cooked"
        cook = (sys.executable, args.cooker, "--source", source, "--output", prefix, "--uslc", args.uslc)
        run(*cook)
        key = json.loads(prefix.with_suffix(".json").read_text())["cacheKey"]
        assert "cache is current" in run(*cook).stdout
        helper.write_text(helper.read_text() + "\n# Changed imported helper\n")
        run(*cook)
        assert key != json.loads(prefix.with_suffix(".json").read_text())["cacheKey"], "Imported edit used stale native shaders"
    print("USL CLI/DLL parity, DXIL/SPIR-V/GLSL compilation, reflection and error paths passed")


if __name__ == "__main__":
    main()
