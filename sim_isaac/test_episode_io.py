"""CPU单元测试：合成fixture仅用于校验器测试，不作为episode实验证据。"""
import csv
import json
import tempfile
import unittest
from pathlib import Path

import episode_io as ep


class EpisodeIOTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'baseline'
        self.source.mkdir()
        (self.root / 'observe.py').write_text('# 合成测试fixture\n')
        for name, fields in [('trajectory.csv', ep.TRAJECTORY), ('joints.csv', ep.JOINTS)]:
            with (self.source / name).open('w') as f:
                writer = csv.writer(f)
                writer.writerow(fields)
                for i in range(101):
                    writer.writerow([i] + [i / 60 if k == 'time_s' else 0.01 for k in fields[1:]])
        self.contract = self.root / 'contract.json'
        self.contract.write_bytes(ep.encode({'mode': ep.MODE, 'fields': [
            {'name': n} for n in ('frame', 'time_s', 'cube_xyz', 'tcp_xyz',
                                 'measured_joint1..8', 'replay_joint1..8')]}))
        self.output = self.root / 'episode'
        ep.export_episode(self.source, self.contract, self.output, 100, 'a' * 40, True)

    def rewrite_records(self, change) -> None:
        path = self.output / 'records.json'
        records = json.loads(path.read_bytes())
        change(records)
        payload = ep.encode(records)
        path.write_bytes(payload)
        m = json.loads((self.output / 'manifest.json').read_bytes())
        m['records_sha256'] = ep.sha256(payload)
        m['records_bytes'] = len(payload)
        self.rewrite_manifest(m)

    def rewrite_manifest(self, manifest: dict) -> None:
        data = ep.encode(manifest)
        (self.output / 'manifest.json').write_bytes(data)
        (self.output / 'manifest.sha256').write_text(ep.sha256(data))

    def test_roundtrip(self) -> None:
        m, rows = ep.read_episode(self.output)
        self.assertEqual(len(rows), 100)
        self.assertEqual(rows[-1]['frame'], 99)
        self.assertFalse(m['selection']['complete_source'])
        self.assertFalse(m['training_ready'])
        self.assertTrue({'seed', 'config', 'success_reason'} <= set(m['missing_fields']))
        self.assertNotIn('action', rows[0])

    def test_length_even_with_updated_hash(self) -> None:
        self.rewrite_records(lambda rows: rows.pop())
        with self.assertRaisesRegex(ValueError, '长度'):
            ep.read_episode(self.output)

    def test_timestamp_even_with_updated_hash(self) -> None:
        self.rewrite_records(lambda rows: rows[4].update(time_s=0.0))
        with self.assertRaisesRegex(ValueError, '映射'):
            ep.read_episode(self.output)

    def test_missing_field_even_with_updated_hash(self) -> None:
        self.rewrite_records(lambda rows: rows[4].pop('tcp_xyz'))
        with self.assertRaisesRegex(ValueError, '映射'):
            ep.read_episode(self.output)

    def test_records_hash(self) -> None:
        with (self.output / 'records.json').open('ab') as f:
            f.write(b' ')
        with self.assertRaisesRegex(ValueError, 'hash'):
            ep.read_episode(self.output)

    def test_manifest_hash(self) -> None:
        with (self.output / 'manifest.json').open('ab') as f:
            f.write(b' ')
        with self.assertRaisesRegex(ValueError, 'hash'):
            ep.read_episode(self.output)

    def test_source_hash(self) -> None:
        (self.output / 'sources/joints.csv').write_text('broken')
        with self.assertRaisesRegex(ValueError, 'hash'):
            ep.read_episode(self.output)

    def test_missing_file(self) -> None:
        (self.output / 'sources/contract.json').unlink()
        with self.assertRaises(FileNotFoundError):
            ep.read_episode(self.output)

    def test_source_bad_timestamp(self) -> None:
        data = (self.source / 'trajectory.csv').read_bytes().replace(b'0,0.0,', b'0,9.0,')
        with self.assertRaisesRegex(ValueError, '时间戳'):
            ep.make_records(data, (self.source / 'joints.csv').read_bytes())

    def test_source_length(self) -> None:
        data = b'\n'.join((self.source / 'joints.csv').read_bytes().splitlines()[:-1])
        with self.assertRaisesRegex(ValueError, '长度'):
            ep.make_records((self.source / 'trajectory.csv').read_bytes(), data)

    def test_nonfinite_source(self) -> None:
        data = (self.source / 'trajectory.csv').read_bytes().replace(b'0.01', b'nan', 1)
        with self.assertRaisesRegex(ValueError, '非有限'):
            ep.make_records(data, (self.source / 'joints.csv').read_bytes())

    def test_refuse_overwrite(self) -> None:
        with self.assertRaises(FileExistsError):
            ep.export_episode(self.source, self.contract, self.output, 100, 'a' * 40, True)

    def test_out_of_bounds(self) -> None:
        with self.assertRaisesRegex(ValueError, '超出'):
            ep.export_episode(self.source, self.contract, self.root / 'bad', 102, 'a' * 40, True)
        self.assertFalse((self.root / 'bad').exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)
