"""Cook one USL module into the currently supported portable Core draw layout."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
TOOLS = Path(os.environ.get("USL_TOOLS_DIR", ROOT / ".tools"))

def run(*args):
    return subprocess.run([str(a) for a in args], check=True, capture_output=True, text=True,
                          creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).stdout

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def cook(source, output, uslc):
    dxc = TOOLS / 'dxc/bin/x64/dxc.exe'
    cross = TOOLS / 'spirv-cross-local-build/spirv-cross.exe'
    if not dxc.exists() or not cross.exists():
        raise RuntimeError('Shader tools are missing. Run python tools/bootstrap.py first.')
    if not uslc.is_file():
        raise RuntimeError('Build the uslc target first and pass --uslc.')
    output.parent.mkdir(parents=True, exist_ok=True)
    # Resolve with the actual parser before accepting a cache hit, including transitive imports.
    declaration_path = Path(f'{output}.usl.json')
    run(uslc, source, '--allow-deprecated', '--check', '--reflection', declaration_path)
    declarations = json.loads(declaration_path.read_text())
    dependencies = [(path, digest(Path(path))) for path in declarations['dependencies']]
    key = hashlib.sha256(('v3' + json.dumps(dependencies) + digest(uslc) + digest(dxc) + digest(cross) + digest(Path(__file__))).encode()).hexdigest()
    manifest = Path(str(output) + '.json')
    stages = ['compute'] if any(e['stage'] == 'compute' for e in declarations['entries']) and not any(e['stage'] == 'vert' for e in declarations['entries']) else ['vert', 'frag']
    expected = [Path(f'{output}.{stage}.{suffix}') for stage in stages for suffix in ('glsl','spv','dxil')]
    if manifest.exists() and all(p.exists() for p in expected) and json.loads(manifest.read_text()).get('cacheKey') == key:
        print('Shader cache is current')
        return
    reflections = {}
    for stage in stages:
        profile = {'vert':'vs_6_0', 'frag':'ps_6_0', 'compute':'cs_6_0'}[stage]
        hlsl = Path(f'{output}.{stage}.hlsl')
        run(uslc, source, '--allow-deprecated', '--stage', stage, '-o', hlsl, '--reflection', f'{output}.usl.json')
        common = [dxc, hlsl, '-E','main','-T',profile,'-Ges','-O3','-Zpc']
        run(*common,'-Fo',f'{output}.{stage}.dxil')
        vulkan = ['-spirv','-fspv-target-env=vulkan1.1']
        if stage == 'vert':
            vulkan += ['-fvk-invert-y']
        run(*common,*vulkan,'-Fo',f'{output}.{stage}.spv')
        glspv = f'{output}.{stage}.gl.spv'
        run(*common,'-spirv','-fspv-target-env=vulkan1.1','-Fo',glspv)
        run(cross,glspv,'--version','450','--no-es','--combined-samplers-inherit-bindings','--output',f'{output}.{stage}.glsl')
        reflection = json.loads(run(cross,glspv,'--reflect'))
        vkreflection = json.loads(run(cross,f'{output}.{stage}.spv','--reflect'))
        reflections[stage] = {'gl':reflection,'vulkan':vkreflection}
    kinds = {'ubos': 'uniform', 'ssbos': 'storage', 'separate_images': 'texture', 'separate_samplers': 'sampler'}
    resources = {}
    for stage, targets in reflections.items():
        for target, reflected in targets.items():
            for category, kind in kinds.items():
                for resource in reflected.get(category, []):
                    binding = resource['binding']
                    if resource.get('set', 0) != 0 or binding >= 16:
                        raise RuntimeError('Core supports set 0 and bindings 0..15')
                    if kind == 'storage' and stage != 'compute' and not resource.get('readonly', False):
                        raise RuntimeError('Graphics storage bindings currently require read-only storage')
                    entry = {'binding': binding, 'kind': kind, 'name': next((r['name'] for r in declarations['resources'] if r['binding']==binding), resource['name']), 'byteSize': resource.get('block_size', 0), 'stride': 0, 'stages': 0, 'writable': kind == 'storage' and not resource.get('readonly', False)}
                    if kind == 'storage':
                        entry['stride'] = reflected['types'][resource['type']]['members'][0]['array_stride']
                    previous = resources.get(binding)
                    if previous and any(previous[k] != entry[k] for k in ('kind','byteSize','stride','writable')):
                        raise RuntimeError(f'Inconsistent native layout for binding {binding}')
                    if not previous: resources[binding] = entry
                    resources[binding]['stages'] |= {'vert':1, 'frag':2, 'compute':4}[stage]
    inputs = reflections.get('vert', {}).get('gl', {}).get('inputs', [])
    if any(v['type'] not in ('float', 'vec2', 'vec3', 'vec4') for v in inputs):
        raise RuntimeError('Core currently supports floating-point vertex attributes')
    import re
    combined = []
    declarations = json.loads(declaration_path.read_text())
    images = [r for r in declarations['resources'] if r['kind'] == 'texture2D']
    samplers = [r for r in declarations['resources'] if r['kind'] == 'sampler']
    for stage in stages:
        glsl = Path(f'{output}.{stage}.glsl').read_text()
        for name in re.findall(r'uniform sampler2D (\w+)', glsl):
            matches = [(a['binding'], b['binding']) for a in images for b in samplers if name == 'SPIRV_Cross_Combined' + a['name'] + b['name']]
            if len(matches) != 1: raise RuntimeError(f'Cannot reflect combined sampler {name}')
            pair = {'texture': matches[0][0], 'sampler': matches[0][1], 'name': name}
            if pair not in combined: combined.append(pair)
    automatic = False
    if 0 in resources and resources[0]['kind']=='uniform' and resources[0]['byteSize']==80:
        for reflected in [reflections[x]['gl'] for x in stages]:
            for ubo in reflected.get('ubos', []):
                members = reflected['types'][ubo['type']]['members']
                if ubo['binding']==0 and [(m['name'],m['offset']) for m in members]==[('transform',0),('tint',64)]: automatic=True
    outputs = reflections.get('frag', {}).get('gl', {}).get('outputs', [])
    locations = sorted(o['location'] for o in outputs)
    if locations and locations != list(range(len(locations))):
        raise RuntimeError('Color outputs must have contiguous locations starting at zero')
    workgroup = next((e['workgroup'] for e in declarations['entries'] if e['stage']=='compute'), [1,1,1])
    manifest.write_text(json.dumps({'compute':stages == ['compute'], 'workgroup':workgroup, 'colorOutputs':len(outputs), 'version':3,'layout':'ignis.generic.v3','automaticDrawConstants':automatic,'bindings': sorted(resources.values(), key=lambda r:r['binding']), 'inputs': inputs, 'combinedSamplers':combined, 'cacheKey':key,'sourceLanguage':'USL','declarations':declarations,'reflection':reflections},indent=2) + '\n')
    print('Cooked USL -> HLSL -> DXIL, SPIR-V and GLSL 450; validated resource and vertex layouts')

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--uslc',type=Path,required=True)
    args = parser.parse_args()
    try:
        cook(args.source.resolve(),args.output.resolve(),args.uslc.resolve())
    except subprocess.CalledProcessError as error:
        print(error.stdout, error.stderr)
        raise SystemExit(error.returncode)
