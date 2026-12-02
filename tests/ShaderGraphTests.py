"""Graph topology, compiler diagnostics and actual GPU preview checks."""
import argparse
import copy
import json
from pathlib import Path
import sys
import subprocess

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from shader_graph import DEFAULT, generate, preview


def rejects(graph, message):
    try:
        generate(graph)
    except ValueError as error:
        assert message in str(error), str(error)
        return
    raise AssertionError('Invalid graph was accepted')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--backend')
    parser.add_argument('--editor', type=Path)
    args = parser.parse_args()
    graph = copy.deepcopy(DEFAULT)
    source = generate(graph)
    graph['nodes'].reverse()
    assert generate(graph) == source, 'Node ordering changed generated code'
    assert generate(json.loads(json.dumps(graph))) == source, 'Graph serialization changed code'
    graph['nodes'][0]['inputs'][0] = 'result'
    rejects(graph, 'cycle')
    graph = copy.deepcopy(DEFAULT)
    graph['nodes'][2]['inputs'][0] = 'absent'
    rejects(graph, 'Missing input')
    graph = copy.deepcopy(DEFAULT)
    graph['nodes'][1]['value'][0] = float('nan')
    rejects(graph, 'finite')
    graph = copy.deepcopy(DEFAULT)
    graph['nodes'].append(copy.deepcopy(graph['nodes'][0]))
    rejects(graph, 'unique')
    graph = copy.deepcopy(DEFAULT)
    graph['nodes'][0]['op'] = 'execute'
    rejects(graph, 'Unknown operation')
    # Exercise every operation in one source; unused/cyclic nodes are also validated.
    graph = copy.deepcopy(DEFAULT)
    graph['nodes'] += [
        {'id': 'uv', 'op': 'uv', 'inputs': []},
        {'id': 'sum', 'op': 'add', 'inputs': ['uv', 'tint']},
        {'id': 'mixed', 'op': 'mix', 'inputs': ['result', 'sum'], 'amount': .25}]
    graph['output'] = 'mixed'
    generate(graph)
    if args.editor:
        directory = args.build_dir.resolve() / 'artifacts/graph fixtures'
        directory.mkdir(parents=True, exist_ok=True)
        source = directory / 'material graph.json'
        exported = directory / 'exported material.usl'
        source.write_text(json.dumps(graph))
        subprocess.run([str(args.editor.resolve()), '--shader-graph', str(source), '--export', str(exported)], check=True)
        assert exported.read_text() == generate(graph), 'Editor launch/export changed the graph'
    if args.backend:
        directory = args.build_dir.resolve() / 'artifacts/graph-tests'
        print(preview(graph, args.build_dir.resolve(), args.backend, directory / f'{args.backend}.png'))
        # A changed graph must produce a different compiled shader and image.
        graph['nodes'][1]['value'] = [0, 1, 0, 1]
        print(preview(graph, args.build_dir.resolve(), args.backend, directory / f'{args.backend}-edited.png'))
        assert (directory / f'{args.backend}.png').read_bytes() != (directory / f'{args.backend}-edited.png').read_bytes()
    print('USL material graph contracts passed')


if __name__ == '__main__':
    main()
