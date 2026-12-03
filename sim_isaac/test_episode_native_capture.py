"""使用01实际交付的2step异常夹具；不生成或运行Isaac episode。"""
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from episode_native_capture import canonical, digest, read_native, validate_native, export_native, decode_raw


class NativeCaptureTest(unittest.TestCase):
    def setUp(self):
        source = Path(os.environ.get('NATIVE_CAPTURE_FIXTURE', str(Path(__file__).parent/'source_fixture')))
        if not source.exists():
            self.fail('需要01实际夹具：设置NATIVE_CAPTURE_FIXTURE')
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)/'source'
        shutil.copytree(source, self.root)
        self.meta = json.loads((self.root/'metadata.json').read_bytes())

    def rewrite(self, name, mutate):
        rows=[json.loads(x) for x in (self.root/name).read_bytes().splitlines()]
        mutate(rows)
        (self.root/name).write_bytes(b''.join(canonical(x)+b'\n' for x in rows))
        self.rehash()

    def rehash(self):
        self.meta['payload_sha256']={n:digest((self.root/n).read_bytes()) for n in self.meta['payload_sha256']}
        (self.root/'metadata.json').write_bytes(canonical(self.meta)+b'\n')

    def test_actual_fixture_partial_read(self):
        data=read_native(self.root)
        self.assertEqual([s['command_id'] for s in data['steps']],[0,0])
        self.assertEqual(data['report']['commands'],1)
        self.assertEqual(data['report']['steps'],2)
        self.assertEqual(data['metadata']['status'],'exception')
        self.assertEqual(data['metadata']['missing'],[])
        self.assertFalse(data['report']['complete'])
        self.assertFalse(data['report']['training_ready'])
        self.assertIn('render:1:image_missing',data['report']['missing_or_unvalidated'])
        row=data['renders'][0]
        self.assertEqual(row['dtype_str'],'<u2')
        self.assertEqual(row['shape'],[2,3,4])
        values=decode_raw(row,data['raw_images'][row['image_file']])
        self.assertEqual(len(values),24)
        self.assertEqual(values,tuple(range(24)))

    def test_complete_rejects_actual_exception(self):
        with self.assertRaisesRegex(ValueError,'完整性拒绝'):
            validate_native(self.root,True)

    def test_export_roundtrip_exact_bytes(self):
        output=Path(self.tmp.name)/'export'
        export_native(self.root,output)
        actual=read_native(output)
        self.assertEqual(actual,read_native(self.root))
        for name in ['metadata.json',*self.meta['payload_sha256']]:
            self.assertEqual((self.root/name).read_bytes(),(output/name).read_bytes())
        with self.assertRaises(FileExistsError):
            export_native(self.root,output)

    def test_complete_export_refuses_before_write(self):
        output=Path(self.tmp.name)/'export'
        with self.assertRaises(ValueError):export_native(self.root,output,True)
        self.assertFalse(output.exists())

    def test_bad_hash(self):
        (self.root/'render_000000.raw').write_bytes(b'broken')
        with self.assertRaisesRegex(ValueError,'hash'):
            read_native(self.root)

    def test_missing_raw(self):
        (self.root/'render_000000.raw').unlink()
        with self.assertRaisesRegex(ValueError,'缺文件'):
            read_native(self.root)

    def test_dangling_command_rehashed(self):
        self.rewrite('steps.jsonl',lambda r:r[1].update(command_id=88))
        with self.assertRaisesRegex(ValueError,'悬空command'):
            read_native(self.root)

    def test_dangling_render_rehashed(self):
        self.rewrite('render_mapping.jsonl',lambda r:r[0].update(state_step=88))
        with self.assertRaisesRegex(ValueError,'悬空state'):
            read_native(self.root)

    def test_missing_clock_partial_only(self):
        def nulls(rows):
            for row in rows:
                for k in ['recorded_engine_time_s','global_engine_step','episode_start_engine_time_s',
                          'episode_start_engine_step','command_issue_engine_time_s',
                          'represented_engine_time_s','represented_global_engine_step']:
                    if k in row:row[k]=None
                if 'pre_step_clock' in row:
                    row['pre_step_clock']={'global_engine_step':None,'recorded_engine_time_s':None}
        for name in ('commands.jsonl','steps.jsonl','render_mapping.jsonl'):
            self.rewrite(name,nulls)
        result=read_native(self.root)['report']
        self.assertTrue(any(x.startswith('missing_clock:') for x in result['missing_or_unvalidated']))
        with self.assertRaisesRegex(ValueError,'missing_clock'):
            read_native(self.root,True)

    def test_time_reverse(self):
        self.rewrite('steps.jsonl',lambda r:r[1].update(recorded_engine_time_s=42.0))
        with self.assertRaisesRegex(ValueError,'时钟'):
            read_native(self.root)

    def test_mapping_time_mismatch(self):
        self.rewrite('render_mapping.jsonl',lambda r:r[0].update(represented_engine_time_s=99.0))
        with self.assertRaisesRegex(ValueError,'映射'):
            read_native(self.root)

    def test_shape_rehashed(self):
        self.rewrite('render_mapping.jsonl',lambda r:r[0].update(shape=[2,3,3]))
        with self.assertRaisesRegex(ValueError,'dtype/shape'):
            read_native(self.root)

    def test_no_rgb8_cast(self):
        self.rewrite('render_mapping.jsonl',lambda r:r[0].update(dtype='uint8',dtype_str='|u1'))
        with self.assertRaisesRegex(ValueError,'dtype/shape'):
            read_native(self.root)

    def test_dtype_name_mismatch(self):
        self.rewrite('render_mapping.jsonl',lambda r:r[0].update(dtype='uint8'))
        with self.assertRaisesRegex(ValueError,'dtype名称'):
            read_native(self.root)

    def test_pose_corruption(self):
        self.rewrite('steps.jsonl',lambda r:r[0]['link_world_matrices'][0][0].__setitem__(0,9))
        with self.assertRaisesRegex(ValueError,'pose hash'):
            read_native(self.root)

    def test_count_mismatch(self):
        self.meta['steps_recorded']=3;self.rehash()
        with self.assertRaisesRegex(ValueError,'steps_recorded'):
            read_native(self.root)

    def test_no_training_upgrade(self):
        self.meta['training_ready']=True;self.rehash()
        with self.assertRaisesRegex(ValueError,'升级'):
            read_native(self.root)

    def test_source_kind_preserved(self):
        self.meta['status']='partial';self.rehash()
        data=read_native(self.root)
        self.assertEqual(data['report']['source_status'],'partial')
        self.assertEqual(data['report']['source_kind'],'synthetic_fixture')
        with self.assertRaises(ValueError):read_native(self.root,True)

    def test_path_traversal(self):
        self.meta['payload_sha256']['../escape']='0'*64
        (self.root/'metadata.json').write_bytes(canonical(self.meta))
        with self.assertRaisesRegex(ValueError,'越界'):
            read_native(self.root)


class NativePreviewTest(unittest.TestCase):
    def setUp(self):
        import sys
        import struct
        self.endian = '>' if sys.byteorder == 'little' else '<'
        self.values = [1, 256, 513, 65535, 4096, 42, 257, 32768] + list(range(16))
        self.row = {'dtype': 'uint16', 'dtype_str': self.endian+'u2',
                    'array_order': 'C', 'shape': [2, 3, 4]}
        self.raw = struct.pack(self.endian+'24H', *self.values)

    def test_non_native_endian_first_eight(self):
        from episode_native_capture import preview_raw
        self.assertEqual(preview_raw(self.row, self.raw), tuple(self.values[:8]))

    def test_only_eight_scalars_decoded(self):
        import struct
        from unittest.mock import patch
        from episode_native_capture import preview_raw
        actual = struct.iter_unpack
        sizes = []
        def track(fmt, buffer):
            sizes.append(len(buffer))
            return actual(fmt, buffer)
        with patch('episode_native_capture.struct.iter_unpack', side_effect=track):
            preview_raw(self.row, self.raw)
        self.assertEqual(sizes, [16])

    def test_full_decode_api_unchanged(self):
        self.assertEqual(decode_raw(self.row, self.raw), tuple(self.values))

    def test_full_length_still_checked(self):
        from episode_native_capture import preview_raw
        for bad in (self.raw[:-2], self.raw+b'xx'):
            with self.subTest(length=len(bad)):
                with self.assertRaisesRegex(ValueError, 'raw长度'):
                    preview_raw(self.row, bad)

    def test_shape_mismatch_rejected(self):
        from episode_native_capture import preview_raw
        self.row['shape'] = [2, 3, 3]
        with self.assertRaisesRegex(ValueError, 'raw长度'):
            preview_raw(self.row, self.raw)

    def test_invalid_shape_rejected(self):
        from episode_native_capture import preview_raw
        self.row['shape'] = [True, 3, 8]
        with self.assertRaisesRegex(ValueError, 'shape'):
            preview_raw(self.row, self.raw)

    def test_fewer_than_eight(self):
        import struct
        from episode_native_capture import preview_raw
        self.row['shape'] = [1, 1, 4]
        self.assertEqual(preview_raw(self.row, struct.pack(self.endian+'4H', *self.values[:4])), tuple(self.values[:4]))


if __name__=='__main__':
    unittest.main(verbosity=2)
