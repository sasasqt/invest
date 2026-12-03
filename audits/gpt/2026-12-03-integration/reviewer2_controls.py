"""Independent analytical model of selected archive predicates, not product execution."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re


# Read a declaration as inert text for the file names. No repository imports or execution.
source = (Path(__file__).resolve().parents[1] / 'src' / 'save.txt').read_text(encoding='utf-8')
required_block = re.search(r'^REQUIRED = \((.*?)^\)', source, re.MULTILINE | re.DOTALL)[1]
required_paths = frozenset(re.findall(r'^    "([^"]+)"', required_block, re.MULTILINE))
assert len(required_paths) == 27


def digest(label):
    return sha256(label.encode()).hexdigest()


def bundle(name, label, metadata=None):
    return {'dataset_id': name, 'content_sha256': digest(label), 'metadata': metadata or {}}


def evaluator_reference(bundle_manifest):
    return {
        'id': bundle_manifest['dataset_id'],
        'sha256': bundle_manifest['content_sha256'],
        'metadata': deepcopy(bundle_manifest['metadata']),
    }


def coherent_case():
    expression = 'close / delay(close, 5) - 1'
    orientation, horizon, operator = -1, 5, 'synthetic-v1'
    factor_id = 'f_' + digest(f'{expression}|{orientation}|{operator}')[:12]
    factor = {
        'factor_id': factor_id, 'expression': expression, 'orientation': orientation,
        'horizon_days': horizon, 'operator_version': operator, 'dataset_id': '',
        'dataset_sha256': None, 'training_end': '', 'training_start': '',
        'selection': {'method': 'fixed_formula', 'n_proposals': 1},
    }
    market = bundle('synthetic-market', 'market rows A')
    benchmark = bundle('synthetic-benchmark', 'benchmark rows A')
    signals = bundle(f'signals-{factor_id}', 'same synthetic score rows', {
        'factor_id': factor_id, 'expression': expression, 'horizon_days': horizon,
        'operator_version': operator, 'training_end': '', 'n_trials': 1,
    })
    signals['provenance'] = {'market_dataset_id': market['dataset_id'], 'factor': deepcopy(factor)}
    common = {
        'market_dataset': evaluator_reference(market), 'signals': evaluator_reference(signals),
        'code_revision': 'a' * 40, 'code_dirty': False, 'delisting_settlements': None,
    }
    evaluated = deepcopy(common)
    evaluated['external_benchmark'] = {**evaluator_reference(benchmark), 'instrument': 'SYNBENCH'}
    evaluated['n_trials'] = 1
    quantiles = deepcopy(common)
    config = {'annualization': 252, 'strategy': {'min_names': 12}, 'execution': {'min_price': 0.0}}
    files = {
        'data/market/manifest.json': market,
        'data/benchmark/manifest.json': benchmark,
        'signals/manifest.json': signals,
        'mining/factor.json': factor,
        'mining/diagnostics/config.json': {
            'dataset_id': market['dataset_id'], 'dataset_sha256': market['content_sha256'],
            'horizon': horizon, 'orientation': orientation,
            'buckets': 10, 'min_tail_names': 5, 'min_cross_section': 12,
        },
        'mining/diagnostics/metrics.json': {'expression': expression, 'orientation': orientation},
        'eval/manifest.json': evaluated,
        'quantiles/manifest.json': quantiles,
        'eval/config.json': config,
        'quantiles/config.json': {'backtest': deepcopy(config), 'quantiles': {'n_buckets': 10}},
        'eval/verdict.json': {'factor': {'status': 'not_confirmed'}, 'portfolio': {'status': 'inconclusive'}},
    }
    return {path: files.get(path, 'synthetic present artifact') for path in required_paths | files.keys()}


def documented_gate_model(files):
    # Only predicates established in save.txt:131–152. No path-copying or runtime verification.
    if 'eval/manifest.json' not in files:
        return 'missing-eval-manifest'
    evaluated = files['eval/manifest.json']
    expected_paths = required_paths.union({'data/benchmark/manifest.json'} if evaluated.get('external_benchmark') else ())
    if expected_paths.difference(files):
        return 'missing-required-output'
    code_values = [files[f'{name}/manifest.json'] for name in ('eval', 'quantiles')]
    if any(not entry.get('code_revision') for entry in code_values):
        return 'missing-code-revision'
    if any(entry.get('code_dirty') is not False for entry in code_values):
        return 'unclean-code'
    return 'accept'


def selected_coherence_checks(files):
    # Only compare fields with a shared meaning under the fixed historical workflow.
    mismatches = set()
    eval_manifest = files['eval/manifest.json']
    quantile_manifest = files['quantiles/manifest.json']
    market = files['data/market/manifest.json']
    signals = files['signals/manifest.json']
    factor = files['mining/factor.json']
    diagnostics = files['mining/diagnostics/config.json']
    metrics = files['mining/diagnostics/metrics.json']
    for family, manifest in [('eval', eval_manifest), ('quantiles', quantile_manifest)]:
        for field, producer in [('market_dataset', market), ('signals', signals)]:
            if manifest[field] != evaluator_reference(producer):
                mismatches.add(f'{family}.{field}')
    if eval_manifest['external_benchmark']:
        benchmark_ref = evaluator_reference(files['data/benchmark/manifest.json'])
        if any(eval_manifest['external_benchmark'][key] != value for key, value in benchmark_ref.items()):
            mismatches.add('eval.external_benchmark')
    if eval_manifest['code_revision'] != quantile_manifest['code_revision']:
        mismatches.add('shared.evaluator_revision')
    if files['eval/config.json'] != files['quantiles/config.json']['backtest']:
        mismatches.add('shared.backtest_config')
    if signals['provenance']['factor'] != factor:
        mismatches.add('signals.provenance.factor')
    if any(signals['metadata'][name] != factor[name] for name in ('factor_id', 'expression', 'horizon_days', 'operator_version')):
        mismatches.add('signals.factor_metadata')
    if (diagnostics['dataset_id'], diagnostics['dataset_sha256']) != (market['dataset_id'], market['content_sha256']):
        mismatches.add('diagnostics.market')
    if (metrics['expression'], diagnostics['orientation'], diagnostics['horizon']) != (factor['expression'], factor['orientation'], factor['horizon_days']):
        mismatches.add('diagnostics.factor_settings')
    return sorted(mismatches)


def report_labels(files):
    manifest = files['eval/manifest.json']
    return {name: manifest[name] for name in ('code_revision', 'market_dataset', 'signals')}


base = coherent_case()
assert documented_gate_model(base) == 'accept'
assert selected_coherence_checks(base) == []
original_report_labels = report_labels(base)
results = [{'case': 'coherent baseline', 'modeled gate': 'accept', 'coherence disagreements': []}]

# Isolates swaps/mismatches without source invocation, data, or on-disk fake repos.
replacements = [
    ('quantile signals, same ID and clean revision', ('quantiles/manifest.json', 'signals', 'sha256'), digest('scores B'), ['quantiles.signals']),
    ('quantile market, same ID and clean revision', ('quantiles/manifest.json', 'market_dataset', 'sha256'), digest('market B'), ['quantiles.market_dataset']),
    ('copied benchmark, same ID', ('data/benchmark/manifest.json', 'content_sha256'), digest('benchmark B'), ['eval.external_benchmark']),
    ('quantile backtest, same inputs', ('quantiles/config.json', 'backtest', 'annualization'), 365, ['shared.backtest_config']),
    ('copied diagnostics, same market ID', ('mining/diagnostics/config.json', 'dataset_sha256'), digest('market B'), ['diagnostics.market']),
    ('copied diagnostics, different forward label horizon', ('mining/diagnostics/config.json', 'horizon'), 10, ['diagnostics.factor_settings']),
    ('quantile signal metadata, same ID and score hash', ('quantiles/manifest.json', 'signals', 'metadata', 'horizon_days'), 10, ['quantiles.signals']),
    ('copied factor, same ID and score hash', ('mining/factor.json', 'horizon_days'), 10, ['diagnostics.factor_settings', 'signals.factor_metadata', 'signals.provenance.factor']),
    ('copied factor selection, same ID and horizon', ('mining/factor.json', 'selection', 'n_proposals'), 47, ['signals.provenance.factor']),
    ('known duplicate: quantile clean revision differs', ('quantiles/manifest.json', 'code_revision'), 'b' * 40, ['shared.evaluator_revision']),
]
for label, path, replacement, expected_mismatches in replacements:
    files = deepcopy(base)
    current = files
    for part in path[:-1]:
        current = current[part]
    current[path[-1]] = replacement
    gate_result = documented_gate_model(files)
    mismatches = selected_coherence_checks(files)
    assert gate_result == 'accept' and mismatches == expected_mismatches, (label, gate_result, mismatches)
    assert report_labels(files) == original_report_labels
    results.append({'case': label, 'modeled gate': gate_result, 'coherence disagreements': mismatches})

for label, path in [('missing report', 'eval/report.md'), ('missing external benchmark manifest', 'data/benchmark/manifest.json')]:
    files = deepcopy(base)
    del files[path]
    gate_result = documented_gate_model(files)
    assert gate_result == 'missing-required-output'
    results.append({'case': label, 'modeled gate': gate_result})

files = deepcopy(base)
files['quantiles/manifest.json']['code_dirty'] = True
assert documented_gate_model(files) == 'unclean-code'
results.append({'case': 'dirty quantile evaluation', 'modeled gate': 'unclean-code'})

files = deepcopy(base)
files['quantiles/manifest.json']['code_revision'] = None
assert documented_gate_model(files) == 'missing-code-revision'
results.append({'case': 'missing quantile revision', 'modeled gate': 'missing-code-revision'})

files = deepcopy(base)
files['eval/manifest.json']['external_benchmark'] = None
del files['data/benchmark/manifest.json']
assert documented_gate_model(files) == 'accept' and selected_coherence_checks(files) == []
results.append({'case': 'coherent baseline without optional benchmark', 'modeled gate': 'accept', 'coherence disagreements': []})

print(json.dumps({'scope': __doc__, 'required_paths': len(required_paths), 'cases': results}, indent=2))
