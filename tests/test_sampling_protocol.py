"""独立 CPU 测试；合成索引不是仿真 episode。"""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sim_isaac.sampling_protocol import build_plan, audit_consumption, validate_config


def request():
    return dict(real={'count_unit': 'frame', 'ids': ['r0', 'r1']},
                sim={'count_unit': 'frame', 'ids': ['s0', 's1']},
                ratio=0.25, count_unit='frame', total=100, seed=17,
                replacement=True, tolerance=0, tolerance_mode='absolute_fraction')


def config():
    return dict(schema_version=1, assets=[dict(id='fixture', uri='synthetic://fixture',
                sha256='0' * 64, license='synthetic-test-only')], randomization=[dict(
                dimension='object_pose', asset_id='fixture', parameter='position_x',
                distribution=None, min=None, max=None, unit='m',
                coordinate_frame='world', sample_at='episode', seed=17,
                constraints='可达与碰撞约束待01实现；本工具不执行')])


class SamplingTests(unittest.TestCase):
    def test_ratios_replay_and_consumption(self):
        for ratio in (0, .1, .25, .5, .75, 1):
            with self.subTest(ratio=ratio):
                q = request(); q['ratio'] = ratio
                p = build_plan(**q)
                self.assertEqual(p, build_plan(**q))
                a = audit_consumption(p, list(range(100)), real=q['real'], sim=q['sim'])
                self.assertEqual(a['consumed_counts']['sim'], int(ratio * 100))
                self.assertEqual(a['actual_ratio'], ratio)
                self.assertTrue(a['within_tolerance'])
                self.assertTrue(a['complete'])

    def test_partial_and_empty_consumption(self):
        q = request(); p = build_plan(**q)
        a = audit_consumption(p, [], real=q['real'], sim=q['sim'])
        self.assertIsNone(a['actual_ratio']); self.assertIsNone(a['within_tolerance'])
        pos = [i for i, e in enumerate(p['entries']) if e['source'] == 'sim'][:3]
        a = audit_consumption(p, pos, real=q['real'], sim=q['sim'])
        self.assertEqual(a['consumed_counts'], {'real': 0, 'sim': 3})
        self.assertEqual(a['actual_ratio'], 1); self.assertFalse(a['within_tolerance'])
        self.assertFalse(a['complete'])

    def test_manifest_change_and_tampering(self):
        q = request(); p = build_plan(**q)
        q['real']['revision'] = 2
        self.assertNotEqual(p['manifest_hashes'], build_plan(**q)['manifest_hashes'])
        with self.assertRaises(ValueError):
            audit_consumption(p, [0], real=q['real'], sim=q['sim'])
        q = request(); p['entries'][0]['id'] = 'forged'
        with self.assertRaises(ValueError):
            audit_consumption(p, [0], real=q['real'], sim=q['sim'])

    def test_invalid_parameters(self):
        values = {'ratio': [-1, 1.1, float('nan'), float('inf'), True, None, '0.1'],
                  'seed': [-1, 1.2, True, None, float('nan')],
                  'total': [-1, 1.2, True, None, float('inf')],
                  'tolerance': [-1, 1.1, float('nan'), float('inf'), True, None],
                  'replacement': [None, 1, 'true'], 'count_unit': ['window', None],
                  'tolerance_mode': [None, 'relative']}
        for key, bad in values.items():
            for value in bad:
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    q = request(); q[key] = value; build_plan(**q)
        q = request(); del q['tolerance']
        with self.assertRaises(TypeError): build_plan(**q)

    def test_manifest_invalid_capacity(self):
        for ids in (None, -1, [1], [''], ['x', 'x']):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                q = request(); q['real']['ids'] = ids; build_plan(**q)
        q = request(); q['sim']['count_unit'] = 'episode'
        with self.assertRaises(ValueError): build_plan(**q)

    def test_zero_sources_and_zero_total(self):
        q = request(); q['sim']['ids'] = []; q['ratio'] = 0
        self.assertEqual(build_plan(**q)['planned_counts']['sim'], 0)
        q['ratio'] = .25
        with self.assertRaises(ValueError): build_plan(**q)
        q['real']['ids'] = []; q['total'] = 0
        p = build_plan(**q)
        a = audit_consumption(p, [], real=q['real'], sim=q['sim'])
        self.assertTrue(a['complete']); self.assertIsNone(a['actual_ratio'])
        q = request(); q['real']['ids'] = []; q['ratio'] = 1
        self.assertEqual(build_plan(**q)['planned_counts']['real'], 0)
        q['ratio'] = 0
        with self.assertRaises(ValueError): build_plan(**q)

    def test_replacement_and_unique_counts(self):
        q = request(); q['replacement'] = False
        with self.assertRaises(ValueError): build_plan(**q)
        q.update(total=4, ratio=.5)
        p = build_plan(**q)
        a = audit_consumption(p, list(range(4)), real=q['real'], sim=q['sim'])
        self.assertEqual(a['unique_consumed'], {'real': 2, 'sim': 2})
        q = request(); p = build_plan(**q)
        a = audit_consumption(p, list(range(100)), real=q['real'], sim=q['sim'])
        self.assertEqual(a['unique_consumed'], {'real': 2, 'sim': 2})
        self.assertEqual(a['consumed_total'], 100)

    def test_rounding_and_inclusive_boundary(self):
        q = request(); q.update(total=3, ratio=.5)
        with self.assertRaises(ValueError): build_plan(**q)
        q.update(total=2, ratio=.25, tolerance=.25)
        self.assertEqual(build_plan(**q)['planned_counts']['sim'], 1)
        q['tolerance'] = .249
        with self.assertRaises(ValueError): build_plan(**q)

    def test_consumption_positions(self):
        q = request(); p = build_plan(**q)
        for positions in ([0, 0], [-1], [100], [True], [1.1], None):
            with self.subTest(positions=positions), self.assertRaises(ValueError):
                audit_consumption(p, positions, real=q['real'], sim=q['sim'])

    def test_config_unknown_and_structure(self):
        c = config(); a = validate_config(c)
        self.assertEqual(a['unresolved'], ['position_x'])
        self.assertFalse(a['execution_validated'])
        for key in c['randomization'][0]:
            d = copy.deepcopy(c); del d['randomization'][0][key]
            with self.subTest(key=key), self.assertRaises(ValueError): validate_config(d)
        for key, val in [('min', float('nan')), ('max', True), ('unit', None),
                         ('coordinate_frame', ''), ('seed', True), ('asset_id', 'missing'),
                         ('dimension', 'mass'), ('distribution', '')]:
            d = copy.deepcopy(c); d['randomization'][0][key] = val
            with self.subTest(key=key), self.assertRaises(ValueError): validate_config(d)
        c['randomization'][0].update(min=2, max=1)
        with self.assertRaises(ValueError): validate_config(c)
        for key in ('uri', 'sha256', 'license', 'id'):
            c = config(); del c['assets'][0][key]
            with self.assertRaises(ValueError): validate_config(c)

    def test_cli(self):
        script = Path(__file__).resolve().parents[1] / 'sim_isaac/sampling_protocol.py'
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'input.json'
            for data, expected in [(request(), 0), ({}, 2), ({**request(), 'ratio': True}, 2)]:
                path.write_text(json.dumps(data))
                proc = subprocess.run([sys.executable, str(script), 'plan', str(path)],
                                      capture_output=True, text=True)
                self.assertEqual(proc.returncode, expected, proc.stderr)
            path.write_text('{')
            proc = subprocess.run([sys.executable, str(script), 'check-config', str(path)],
                                  capture_output=True)
            self.assertEqual(proc.returncode, 2)

from sim_isaac.sampling_protocol import (
    SPLITS, audit_lineage, digest, formal_consumption_gate, source_set_hash,
    strict_json,
)
import hashlib


def byte_file(root, name, content):
    (root / name).write_bytes(content)
    return dict(uri=name, bytesSha256=hashlib.sha256(content).hexdigest())


def lineage_fixture(root):
    rows, manifests = [], {}
    for i, split in enumerate(SPLITS):
        eid = 'e' + str(i)
        source = dict(sourceId='source' + str(i), role='trajectory',
                      **byte_file(root, eid, ('fixture-' + eid).encode()))
        rows.append(dict(episodeId=eid, sourceSessionId='session' + str(i),
                         dataKind='synthetic_fixture', sourceDomain='sim',
                         provenanceStatus='fixture_only', split=split,
                         parentIds=[], rootEpisodeIds=[eid], sources=[source],
                         sourceSetJsonSha256=source_set_hash([source]), transform=None,
                         mode='synthetic_fixture'))
        manifests[split] = dict(count_unit='episode', ids=[eid])
    timing = byte_file(root, 'timing.json', json.dumps(dict(
        selectionAt='2026-01-02T00:00:00Z', finalEvaluationAt='2026-01-03T00:00:00Z')).encode())
    policy = dict(policyVersion='fixture-policy-v1', frozenAt='2026-01-01T00:00:00Z',
                  allowedSelectionSplits=['selection_validation'],
                  metricDirections={'fixture_metric': 'maximize'},
                  seedAggregation='fixture-only-explicit-rule', tieBreakRule='fixture-only-id-order',
                  checkpointSteps=[1], candidateSlots=1, actualSelectionInputs=['e2'],
                  executionEvidence=timing)
    policy['policyJsonSha256'] = digest(policy)
    return dict(schemaVersion=1, registry=rows, splitManifests=manifests, selectionPolicy=policy)


def derived(root, data, eid, parents, split):
    parent_rows = [next(r for r in data['registry'] if r['episodeId'] == p) for p in parents]
    row = copy.deepcopy(parent_rows[0])
    row.update(episodeId=eid, parentIds=parents, split=split,
               rootEpisodeIds=sorted(set(r for p in parent_rows for r in p['rootEpisodeIds'])),
               transform=dict(kind='crop', parametersJsonSha256=digest({}),
                              codeBytesSha256=hashlib.sha256(b'fixture code').hexdigest()),
               derivedFiles=[byte_file(root, eid, ('derived-' + eid).encode())])
    row['sources'] = list({s['sourceId']: s for p in parent_rows for s in p['sources']}.values())
    row['sourceSetJsonSha256'] = source_set_hash(row['sources'])
    data['registry'].append(row)
    if split is not None:
        data['splitManifests'][split]['ids'].append(eid)
    return row


class LineageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.data = lineage_fixture(self.root)

    def tearDown(self):
        self.temp.cleanup()

    def audit(self):
        return audit_lineage(self.data, allowed_root=self.root, allow_fixtures=True)

    def rejected(self, fragment):
        report = self.audit()
        self.assertEqual(report['E01_status'], 'blocked', report)
        self.assertTrue(any(fragment in x for x in report['rejections']), report)
        self.assertFalse(report['actual_isolation_verified'])
        return report

    def rehash_policy(self):
        policy = self.data['selectionPolicy']
        policy['policyJsonSha256'] = digest({k: v for k, v in policy.items()
                                          if k != 'policyJsonSha256'})

    def test_fixture_positive_and_opt_in(self):
        report = self.audit()
        self.assertEqual(report['E01_status'], 'fixture_only', report)
        self.assertEqual(report['E11_status'], 'fixture_only', report)
        self.assertTrue(report['bytes_verified'])
        self.assertFalse(report['actual_isolation_verified'])
        self.assertFalse(report['training_ready'])
        self.assertEqual(len(report['declared_intersections']), 24)
        self.assertEqual(report['coverage_by_split'], {s: 'nonempty' for s in SPLITS})
        self.assertTrue(report['verification_evidence'])
        report = audit_lineage(self.data, allowed_root=self.root)
        self.assertEqual(report['E01_status'], 'blocked')
        self.assertEqual(report['E11_status'], 'blocked')

    def test_same_session(self):
        self.data['registry'][2]['sourceSessionId'] = 'session0'
        report = self.rejected('cross_split_intersection')
        self.assertTrue(any(x['kind'] == 'session' and x['values'] for x in report['declared_intersections']))
        self.assertEqual(report['E11_status'], 'fixture_only')

    def test_renamed_same_bytes_and_role(self):
        row = self.data['registry'][2]
        row['sources'][0].update(byte_file(self.root, 'renamed', (self.root / 'e0').read_bytes()))
        row['sources'][0]['role'] = 'action'
        row['sourceSetJsonSha256'] = source_set_hash(row['sources'])
        self.rejected('cross_split_intersection')

    def test_cross_split_derived_with_unselected_root(self):
        root = self.data['registry'][0]
        root['split'] = None
        self.data['splitManifests']['train']['ids'] = []
        derived(self.root, self.data, 'crop-a', ['e0'], 'train')
        derived(self.root, self.data, 'crop-b', ['crop-a'], 'final_test')
        self.rejected('cross_split_intersection')

    def test_all_multi_parents_checked(self):
        row = copy.deepcopy(self.data['registry'][0])
        row.update(episodeId='second-root', split=None, rootEpisodeIds=['second-root'])
        row['sources'] = [dict(sourceId='second-source', role='action',
                               **byte_file(self.root, 'second-root', b'other-root'))]
        row['sourceSetJsonSha256'] = source_set_hash(row['sources'])
        self.data['registry'].append(row)
        child = derived(self.root, self.data, 'multi', ['e0', 'second-root'], 'train')
        grandchild = derived(self.root, self.data, 'grandchild', ['multi'], 'train')
        self.assertEqual(self.audit()['E01_status'], 'fixture_only')
        child['sources'] = child['sources'][:1]
        child['sourceSetJsonSha256'] = source_set_hash(child['sources'])
        self.rejected('inherited_sources_mismatch')
        child['sources'] = copy.deepcopy(grandchild['sources'])
        child['sourceSetJsonSha256'] = source_set_hash(child['sources'])
        row['sourceSessionId'] = 'different-session'
        self.rejected('ancestor_origin_conflict')

    def test_missing_ancestor_cycle_and_forged_root(self):
        child = derived(self.root, self.data, 'child', ['e0'], 'train')
        child['parentIds'] = ['missing']
        self.rejected('missing_ancestor')
        child['parentIds'] = ['child']
        self.rejected('parent_cycle')
        child['parentIds'] = ['e0']; child['rootEpisodeIds'] = ['child']
        self.rejected('forged_roots')

    def test_unknown_and_unverified(self):
        original = copy.deepcopy(self.data)
        for key, value in [('sourceSessionId', 'unknown'), ('sourceDomain', 'unknown'),
                           ('provenanceStatus', 'declared_unverified'), ('dataKind', 'unknown'),
                           ('sources', []), ('verificationEvidence', {'verified': True})]:
            with self.subTest(key=key):
                self.data = copy.deepcopy(original); self.data['registry'][0][key] = value
                self.assertEqual(self.audit()['E01_status'], 'blocked')

    def test_byte_change_and_json_hash_not_bytes(self):
        (self.root / 'e0').write_bytes(b'changed')
        self.rejected('bytes_hash_mismatch')
        self.data = lineage_fixture(self.root)
        row = self.data['registry'][0]
        row['sources'][0]['bytesSha256'] = digest({'uri': 'e0'})
        row['sourceSetJsonSha256'] = source_set_hash(row['sources'])
        self.rejected('bytes_hash_mismatch')

    def test_derived_bytes_checked(self):
        child = derived(self.root, self.data, 'child', ['e0'], 'train')
        (self.root / 'child').write_bytes(b'changed-derived')
        self.rejected('bytes_hash_mismatch')
        child['derivedFiles'] = []
        self.rejected('derivedFiles:empty')

    def test_paths_and_symlinks(self):
        original = copy.deepcopy(self.data)
        for path in ('../outside', '/tmp/outside', 'a/../e0', './e0', 'file://e0'):
            with self.subTest(path=path):
                self.data = copy.deepcopy(original)
                self.data['registry'][0]['sources'][0]['uri'] = path
                self.rejected('unsafe_path')
        self.data = copy.deepcopy(original)
        (self.root / 'linked').symlink_to(self.root / 'e0')
        self.data['registry'][0]['sources'][0]['uri'] = 'linked'
        self.assertEqual(self.audit()['E01_status'], 'blocked')
        (self.root / 'dirlink').symlink_to(self.root, target_is_directory=True)
        self.data['registry'][0]['sources'][0]['uri'] = 'dirlink/e0'
        self.assertEqual(self.audit()['E01_status'], 'blocked')

    def test_strict_json_and_cli(self):
        for raw in ('{"x":1,"x":2}', '{"x":NaN}', '{"x":Infinity}', '{"x":1e999}',
                    '{"nested":{"k":0,"k":1}}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError): strict_json(raw)
        path = self.root / 'input.json'; path.write_text('{"x":1,"x":2}')
        script = Path(__file__).resolve().parents[1] / 'sim_isaac/sampling_protocol.py'
        proc = subprocess.run([sys.executable, str(script), 'lineage', str(path),
                               '--allowed-root', str(self.root), '--allow-fixtures'], capture_output=True)
        self.assertEqual(proc.returncode, 2)
        path.write_text(json.dumps(self.data))
        command = [sys.executable, str(script), 'lineage', str(path),
                   '--allowed-root', str(self.root), '--allow-fixtures']
        proc = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertFalse(json.loads(proc.stdout)['training_ready'])
        del self.data['selectionPolicy']; path.write_text(json.dumps(self.data))
        proc = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(json.loads(proc.stdout)['E01_status'], 'fixture_only')

    def test_empty_split_and_missing_manifest(self):
        self.data['registry'][3]['split'] = None
        self.data['splitManifests']['final_test']['ids'] = []
        report = self.audit()
        self.assertEqual(report['coverage_by_split']['final_test'], 'empty')
        self.assertFalse(report['actual_isolation_verified'])
        del self.data['splitManifests']['calibration']
        self.rejected('four_splits_required')

    def test_source_identity_conflict_and_duplicate_episode(self):
        row = self.data['registry'][2]
        row['sources'][0]['sourceId'] = 'source0'
        self.rejected('sourceId_hash_conflict')
        self.data = lineage_fixture(self.root)
        self.data['registry'].append(copy.deepcopy(self.data['registry'][0]))
        self.rejected('duplicate_episode')

    def test_e11_missing_fields_independent_status(self):
        original = copy.deepcopy(self.data)
        for key in original['selectionPolicy']:
            with self.subTest(key=key):
                self.data = copy.deepcopy(original); del self.data['selectionPolicy'][key]
                report = self.audit()
                self.assertEqual(report['E01_status'], 'fixture_only')
                self.assertEqual(report['E11_status'], 'blocked')

    def test_e11_leakage_allowlist_and_time_order(self):
        original = copy.deepcopy(self.data)
        for split in ('train', 'calibration', 'final_test'):
            self.data = copy.deepcopy(original)
            self.data['selectionPolicy']['actualSelectionInputs'] = self.data['splitManifests'][split]['ids']
            self.rehash_policy()
            self.assertEqual(self.audit()['E11_status'], 'blocked')
        self.data = copy.deepcopy(original)
        self.data['selectionPolicy']['allowedSelectionSplits'] = ['train', 'selection_validation']
        self.rehash_policy(); self.assertEqual(self.audit()['E11_status'], 'blocked')
        self.data = copy.deepcopy(original)
        self.data['selectionPolicy']['frozenAt'] = '2026-01-04T00:00:00Z'
        self.rehash_policy(); self.assertEqual(self.audit()['E11_status'], 'blocked')

    def test_ancestor_mode_cannot_be_relabeled(self):
        for row in self.data['registry']:
            row.update(dataKind='captured_episode', provenanceStatus='verified_bytes',
                       mode='physical_simulation')
        root = self.data['registry'][0]
        extra = copy.deepcopy(root)
        extra.update(episodeId='second-root', split=None, rootEpisodeIds=['second-root'])
        self.data['registry'].append(extra)
        child = derived(self.root, self.data, 'multi', ['e0', 'second-root'], 'train')
        manifest = dict(count_unit='episode', ids=['multi'])
        for mode in ('diagnostic', 'unknown', None):
            with self.subTest(mode=mode):
                extra['mode'] = mode
                gate = formal_consumption_gate(self.data, manifest, allowed_root=self.root)
                self.assertIn('diagnostic_or_unknown_mode', gate['mode_rejections'])
                self.assertFalse(gate['training_ready'])
        extra['mode'] = 'physical_simulation'
        root['mode'] = 'kinematic_geometry_proxy'
        gate = formal_consumption_gate(self.data, manifest, allowed_root=self.root)
        self.assertIn('diagnostic_or_unknown_mode', gate['mode_rejections'])

    def test_formal_mode_and_no_training_authorization(self):
        for row in self.data['registry']:
            row.update(dataKind='captured_episode', provenanceStatus='verified_bytes', mode='physical_simulation')
        # 临时fixture字节只能验证分支，报告仍不声称真实采集/真实隔离。
        report = self.audit()
        self.assertEqual(report['E01_status'], 'registered_bytes_checked')
        self.assertFalse(report['actual_isolation_verified'])
        manifest = dict(count_unit='episode', ids=['e0'])
        gate = formal_consumption_gate(self.data, manifest, allowed_root=self.root)
        self.assertFalse(gate['training_ready']); self.assertEqual(gate['status'], 'blocked')
        self.assertEqual(gate['mode_rejections'], [])
        for mode in ('synthetic', 'diagnostic', 'kinematic_geometry_proxy', 'unknown', None):
            self.data['registry'][0]['mode'] = mode
            gate = formal_consumption_gate(self.data, manifest, allowed_root=self.root)
            self.assertIn('diagnostic_or_unknown_mode', gate['mode_rejections'])
        self.data['registry'][0]['mode'] = 'physical_simulation'
        manifest = dict(count_unit='frame', ids=['frame0'])
        gate = formal_consumption_gate(self.data, manifest, allowed_root=self.root)
        self.assertTrue(gate['mode_rejections'])
        manifest['indexToEpisode'] = {'frame0': ['e0']}
        gate = formal_consumption_gate(self.data, manifest, allowed_root=self.root)
        self.assertFalse(gate['mode_rejections']); self.assertFalse(gate['training_ready'])
        manifest['indexToEpisode']['frame0'] = ['e0', 'e2']
        gate = formal_consumption_gate(self.data, manifest, allowed_root=self.root)
        self.assertIn('mixed_session_sample', gate['mode_rejections'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
