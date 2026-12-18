"""Metadata-only bindings for bundled matrix capabilities.

Two kinds share one admission, worker boundary and workflow path (ADR 0031):
- the engine operations in ``IDS``, implemented in ``engine.py`` and its sibling modules;
- folder capabilities: a reviewed ``catalog/models/<id>`` folder with ``runner = "builtin-cpu"``
  and ``adapter = "module:function"`` beside its manifest. Its generation covers only its own
  folder, the folder worker and its prepared runtime, so adding one changes no other generation.
"""
from __future__ import annotations

import hashlib
from dataclasses import asdict
from pathlib import Path
import os
import json

IDS = ('matrix-package-vcc', 'cell-evaluation-rank', 'response-development-check', 'cell-evaluation-select', 'matrix-project-counts', 'matrix-inspect', 'matrix-prepare', 'response-fit', 'response-predict', 'matrix-evaluate', 'response-combine', 'matrix-export', 'matrix-evaluate-cell', 'aggregate-profile-prepare', 'response-effects-merge', 'response-effect-evaluate', 'matrix-concatenate', 'matrix-count-diagnostics')
BASE = Path(__file__).resolve().parents[2]


RUNTIME_ID = 'matrix-cpu-runtime'
RUNTIME_OWNERS = {'matrix-evaluate-cell': 'cell-evaluation-runtime',
                  'matrix-package-vcc': 'vcc-packaging-runtime'}


FOLDER_WORKER = Path(__file__).with_name('folder_worker.py')


def _folder_manifest(capability):
    """The reviewed folder capability of this id, or None (never a user's or channel's entry)."""
    from gpu_worker import manifests
    m = manifests.manifests().get(capability)
    if (m is None or m.runner != 'builtin-cpu' or m.namespace or m.channel or not m.adapter
            or ':' not in m.adapter or not m.folder or capability in IDS):
        return None
    folder = Path(m.folder)
    if folder.parent != BASE / 'catalog' / 'models' or folder.is_symlink():
        return None
    return m


def contains(capability: str) -> bool:
    """Same admission as ids(), without touching every other folder for one lookup."""
    return capability in IDS or _folder_manifest(capability) is not None


def ids():
    """Every matrix capability: the engine operations, then reviewed folder capabilities by id."""
    from gpu_worker import manifests
    folders = sorted(key for key in manifests.manifests() if _folder_manifest(key) is not None)
    return IDS + tuple(folders)


def _runtime_owner(capability):
    m = _folder_manifest(capability)
    if m is None:
        return RUNTIME_OWNERS.get(capability, RUNTIME_ID)
    owners = [n.removeprefix('install:') for n in m.needs_to_run if n.startswith('install:')]
    if len(owners) != 1 or '/' in owners[0]:
        raise ValueError('A folder matrix capability names exactly one prepared runtime: needs_to_run = ["install:<runtime>"]')
    return owners[0]


def folder_files(m):
    """Every regular file the folder holds, in name order: what its generation covers and its worker may read."""
    folder = Path(m.folder)
    files = sorted(p for p in folder.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc')
    if any(p.is_symlink() for p in folder.rglob('*')):
        raise ValueError('A folder matrix capability holds no symbolic links')
    return files


def runtime(capability, environ=None):
    from gpu_worker import manifests
    from orchestrator import envs
    environ = os.environ if environ is None else environ
    owner_id = _runtime_owner(capability)
    owner = manifests.manifests()[owner_id]
    lock_hash = hashlib.sha256(envs.lock_file(owner, environ).read_bytes()).hexdigest()
    generation = envs._generation_from_files(owner, environ)
    folder = envs.root(owner, environ) / generation
    result = {'owner': owner_id, 'generation': generation, 'lockSha256': lock_hash,
              'python': owner.env['python'], 'backend': 'cpu', 'memoryLimitBytes': 24 << 30,
              'memoryBoundary': 'observed-process-tree-rss', 'denseWorkingLimitBytes': 512 << 20,
              'prepared': False, 'reason': f'Install {owner.name} from Tools'}
    try:
        receipt_path = folder / envs.RECEIPT
        if folder.is_symlink() or folder.parent.is_symlink() or receipt_path.stat().st_size > 1 << 20:
            return result
        receipt = json.loads(receipt_path.read_text())
        if (receipt.get('model') != owner_id or receipt.get('generation') != generation
                or receipt.get('lockSha256') != lock_hash or receipt.get('python') != owner.env['python']
                or receipt.get('imports') != owner.env['imports'] or not (folder / 'bin/python').is_file()):
            return result
        return {**result, 'prepared': True, 'reason': '',
                'receiptSha256': hashlib.sha256(receipt_path.read_bytes()).hexdigest()}
    except (OSError, ValueError, TypeError):
        return result


def execution_runtime(expected, environ=None):
    from gpu_worker import manifests
    from orchestrator import envs, interpreter_identity
    environ = os.environ if environ is None else environ
    capability = next((key for key, owner in RUNTIME_OWNERS.items() if owner == expected.get('owner')), '')
    if not capability and expected.get('owner') != RUNTIME_ID:
        capability = next((key for key in ids() if key not in IDS and _runtime_owner(key) == expected.get('owner')), '')
    actual = runtime(capability, environ)
    if not actual['prepared'] or actual != expected:
        raise ValueError('The prepared scientific runtime changed; admit a new attempt')
    owner = manifests.manifests()[actual['owner']]
    folder = envs.root(owner, environ) / actual['generation']
    receipt = json.loads((folder / envs.RECEIPT).read_text())
    executable = folder / 'bin/python'
    interpreter_identity.verify(executable, receipt['interpreter'])
    return executable, folder


def _folder_descriptor(m, environ):
    current = runtime(m.id, environ)
    digest = hashlib.sha256(b'matrix-folder-v1\0')
    folder = Path(m.folder)
    for path in folder_files(m):
        digest.update(str(path.relative_to(folder)).encode() + b'\0' + path.read_bytes() + b'\0')
    for path in (FOLDER_WORKER, Path(__file__).with_name('resource_profile.py')):
        digest.update(b'host/' + path.name.encode() + b'\0' + path.read_bytes() + b'\0')
    digest.update(json.dumps(current, sort_keys=True).encode())
    return current, 'matrix-folder-v1.' + digest.hexdigest()


def descriptor(capability, environ=None):
    from gpu_worker import manifests
    folder = _folder_manifest(capability) if capability not in IDS else None
    if folder is not None:
        m = folder
        current, generation = _folder_descriptor(m, environ)
        return _shape(m, current, generation)
    if capability not in IDS:
        raise ValueError('Unknown bundled matrix capability')
    m = manifests.manifests().get(capability)
    if m is None or m.runner != 'builtin-cpu':
        raise ValueError('The bundled matrix capability declaration is unavailable')
    current = runtime(capability, environ)
    digest = hashlib.sha256()
    for path in (BASE / 'catalog' / 'models' / capability / 'model.toml',
                 Path(__file__).with_name('engine.py'), Path(__file__).with_name('cell_evaluation.py'), Path(__file__).with_name('worker.py'),
                 Path(__file__).with_name('resource_profile.py'), Path(__file__).with_name('vcc_packaging.py'),
                 Path(__file__).with_name('reservation.py'), Path(__file__).with_name('aggregate_profiles.py'),
                 Path(__file__).with_name('bounded_h5.py'), Path(__file__).with_name('effect_evaluation.py'), Path(__file__).with_name('development_protocol.py'), Path(__file__).with_name('development_bundle.py'), Path(__file__).with_name('matrix_assembly.py'), Path(__file__).with_name('matrix_projection.py'), Path(__file__).with_name('count_emission.py'), Path(__file__).with_name('count_diagnostics.py'),
                 BASE / 'services' / 'orchestrator' / 'matrix_capability_runs.py', Path(__file__)):
        digest.update(path.name.encode() + b'\0' + path.read_bytes())
    digest.update(json.dumps(current, sort_keys=True).encode())
    return _shape(m, current, 'matrix-v1.' + digest.hexdigest())


def implementation(capability):
    """Where a folder capability's code is, for the confined worker only (never listed: it is a host path)."""
    m = _folder_manifest(capability) if capability not in IDS else None
    return None if m is None else {'folder': m.folder, 'adapter': m.adapter}


def _shape(m, current, generation):
    reason = current['reason']
    return {'id': m.id, 'capability': m.id, 'name': m.name,
            'generation': generation, 'inputs': [{'id': p.id, 'type': p.type} for p in m.data_inputs],
            'outputs': [{'id': p.id, 'type': p.type} for p in m.outputs],
            'parameters': [asdict(p) for p in m.params],
            'parameterSchema': {'type': 'object', 'additionalProperties': False, 'properties': {p.id: {
                'type': {'int': 'integer', 'number': 'number', 'string': 'string', 'choice': 'string', 'bool': 'boolean'}[p.type],
                'default': p.default, **({'enum': list(p.options)} if p.options else {}),
                **({'minimum': p.min} if p.min is not None else {}), **({'maximum': p.max} if p.max is not None else {})
            } for p in m.params}, 'required': [p.id for p in m.params if p.default is None and not p.optional]},
            'ready': not reason, 'reason': reason, 'runtime': current,
            'setup': {'model': current['owner'], 'command': 'model-install'}}


def descriptors(environ=None):
    return [{key: value for key, value in descriptor(name, environ).items() if key != 'manifest'} for name in ids()]


def parameters(capability, supplied):
    from gpu_worker import manifests
    m = manifests.manifests()[capability]
    values, problems = manifests.params_given(m, supplied, agent=True)
    if problems:
        raise ValueError('; '.join(problems))
    return values
