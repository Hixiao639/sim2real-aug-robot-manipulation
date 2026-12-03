"""数值仅是校验器合成fixture，绝非研究动作/容差决定。"""
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from episode_training_profile import validate_training, read_training, SCHEMA


def write(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2)+'\n')


def fixture(root: Path) -> tuple[dict, dict, list]:
    profile = {'schema': SCHEMA, 'status': 'synthetic_fixture', 'mode': 'synthetic_fixture',
               'decision_reference': 'TEST_ONLY_NOT_A_RESEARCH_DECISION',
               'state': {'dimension': 2, 'units': ['rad', 'm'], 'coordinate_frame': 'fixture_joint', 'semantics': 'test measured state'},
               'action': {'dimension': 2, 'units': ['rad/s', 'm/s'], 'coordinate_frame': 'fixture_joint', 'semantics': 'test command'},
               'sync': {'timestamp_unit': 's', 'rgb_state_max_skew_s': 0.001,
                        'action_state_max_skew_s': 0.001, 'action_time_offset_s': 0.0},
               'rgb': {'shape': [1, 1, 3], 'encoding': 'raw_rgb8'}}
    rows = [{'step': i, 'phase': 'fixture_phase', 'state_step': i, 'action_step': i, 'rgb_state_step': i, 'state_time_s': i/10, 'action_time_s': i/10, 'rgb_time_s': i/10,
             'state': [0.1, 0.2], 'action': [0.3, 0.4], 'rgb_file': f'{i}.rgb'} for i in range(4)]
    ref = {'file': 'fixture_evidence.txt', 'description': '仅测试用虚构证据，不是真实采集'}
    manifest = {'schema': SCHEMA, 'steps': 4, 'complete_episode': True, 'missing_fields': [],
                'data_kind': 'synthetic_fixture', 'episode_id': 'fixture', 'mode': 'synthetic_fixture',
                'state': profile['state'], 'action': profile['action'], 'rgb': profile['rgb'],
                'seed': 0, 'success': True, 'failure_reasons': [], 'records_file': 'records.json',
                'synchronization_evidence': ref, 'capture_config': ref, 'calibration': ref,
                'label_evidence': ref, 'capture_code': ref, 'sources': {}}
    for field, kind in [('state', 'measured_state'), ('action', 'controller_command'), ('rgb', 'sensor_capture')]:
        manifest['sources'][field] = {'kind': kind, 'evidence': ref, 'clock_domain': 'fixture_clock',
                                     'timestamp_unit': 's', 'time_source': 'recorded_sim_clock',
                                     'time_evidence': ref}
    manifest['sources']['action']['application'] = 'actuator_command'
    (root/'fixture_evidence.txt').write_text('SYNTHETIC UNIT TEST ONLY\n')
    for row in rows:
        (root/row['rgb_file']).write_bytes(b'\x01\x02\x03')
    return profile, manifest, rows


class TrainingProfileTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.p, self.m, self.rows = fixture(self.root)
        self.save()

    def save(self):
        write(self.root/'profile.json', self.p)
        write(self.root/'records.json', self.rows)
        self.m['profile_sha256'] = hashlib.sha256((self.root/'profile.json').read_bytes()).hexdigest()
        names = ['records.json', 'fixture_evidence.txt']+[f'{i}.rgb' for i in range(4)]
        self.m['files'] = {n: {'bytes': (self.root/n).stat().st_size,
                             'sha256': hashlib.sha256((self.root/n).read_bytes()).hexdigest()} for n in names}
        write(self.root/'training_manifest.json', self.m)
        (self.root/'training_manifest.sha256').write_text(hashlib.sha256((self.root/'training_manifest.json').read_bytes()).hexdigest())

    def check(self):
        return validate_training(self.root, self.root/'profile.json', True)

    def test_positive_fixture_never_training_ready(self):
        result=self.check()
        self.assertFalse(result['training_ready'])
        self.assertEqual(result['validation_scope'], 'synthetic_fixture_only')
        self.assertEqual(len(read_training(self.root, self.root/'profile.json', True)[1]),4)

    def test_default_refuses_fixture(self):
        with self.assertRaisesRegex(ValueError,'fixture'):
            validate_training(self.root,self.root/'profile.json')

    def test_candidate_profile_not_confirmed(self):
        self.p['status']='candidate'
        self.save()
        with self.assertRaisesRegex(ValueError,'未确认'):
            self.check()

    def test_metadata_negative_cases(self):
        cases = [
            ('no_sync', lambda m: m.update(synchronization_evidence={'file':'absent','description':'bad'})),
            ('mode', lambda m: m.update(mode='different')),
            ('offline_rgb', lambda m: m['sources']['rgb'].update(kind='offline_render_replay')),
            ('state_diff', lambda m: m['sources']['action'].update(kind='state_difference')),
            ('replay', lambda m: m['sources']['action'].update(kind='replay_joint')),
            ('teleport', lambda m: m['sources']['action'].update(application='position_teleport')),
            ('filename_clock', lambda m: m['sources']['rgb'].update(time_source='frame_index')),
            ('clock_domain', lambda m: m['sources']['rgb'].update(clock_domain='another')),
            ('timestamp_unit', lambda m: m['sources']['action'].update(timestamp_unit='ms')),
            ('missing_fields', lambda m: m.update(missing_fields=['action'])),
            ('partial', lambda m: m.update(complete_episode=False)),
            ('false_capture', lambda m: m.update(data_kind='captured_episode')),
            ('no_calibration', lambda m: m.update(calibration={'file':'absent','description':'bad'})),
            ('no_seed', lambda m: m.update(seed=None)),
            ('bad_label', lambda m: m.update(success=False)),
            ('coordinate', lambda m: m['state'].update(coordinate_frame='other')),
            ('unit', lambda m: m['action'].update(units=['m','m'])),
        ]
        original=copy.deepcopy(self.m)
        for name, mutate in cases:
            with self.subTest(name=name):
                self.m=copy.deepcopy(original)
                mutate(self.m)
                self.save()
                with self.assertRaises(ValueError):
                    self.check()

    def test_rows_negative_cases_rehashed(self):
        cases = [lambda r:r.pop(), lambda r:r[1].update(rgb_state_step=0),
                 lambda r:r[1].pop('action_time_s'), lambda r:r[1].update(rgb_time_s=0.15),
                 lambda r:r[1].update(action_time_s=0.15), lambda r:r[1].update(state_time_s=0.0),
                 lambda r:r[1].update(state=[1]), lambda r:r[1].update(action=[True,1]),
                 lambda r:r[1].update(rgb_file='0.rgb'), lambda r:r[1].pop('action'),
                 lambda r:r[1].update(action_time_s=float('nan'))]
        original=copy.deepcopy(self.rows)
        for index,mutate in enumerate(cases):
            with self.subTest(index=index):
                self.rows=copy.deepcopy(original)
                mutate(self.rows)
                self.save()
                with self.assertRaises((ValueError, KeyError)):
                    self.check()

    def test_rgb_incomplete_even_rehashed(self):
        (self.root/'1.rgb').write_bytes(b'x')
        self.save()
        with self.assertRaisesRegex(ValueError,'RGB字节'):
            self.check()

    def test_missing_rgb_file(self):
        (self.root/'1.rgb').unlink()
        with self.assertRaisesRegex(ValueError,'缺文件'):
            self.check()

    def test_hash_corruption(self):
        (self.root/'records.json').write_bytes(b'x')
        with self.assertRaisesRegex(ValueError,'长度|hash'):
            self.check()

    def test_manifest_corruption(self):
        with (self.root/'training_manifest.json').open('a') as f:
            f.write(' ')
        with self.assertRaisesRegex(ValueError,'manifest hash'):
            self.check()

    def test_profile_unknown_tolerance(self):
        self.p['sync']['rgb_state_max_skew_s']=None
        self.save()
        with self.assertRaisesRegex(ValueError,'容差'):
            self.check()

    def test_path_escape(self):
        self.m['files']['../outside']={'bytes':0,'sha256':'x'}
        write(self.root/'training_manifest.json',self.m)
        (self.root/'training_manifest.sha256').write_text(hashlib.sha256((self.root/'training_manifest.json').read_bytes()).hexdigest())
        with self.assertRaisesRegex(ValueError,'越界'):
            self.check()


if __name__ == '__main__':
    unittest.main(verbosity=2)
