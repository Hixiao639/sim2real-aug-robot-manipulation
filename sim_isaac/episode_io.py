"""既有 Isaac 轨迹的 CPU 诊断归档；不运行仿真，不生成训练动作。"""
import argparse
import csv
import hashlib
import io
import json
import math
from datetime import datetime, timezone
from pathlib import Path

MODE = 'kinematic_diagnostic_not_physical_grasp'
RATE = 60
TRAJECTORY = ['frame', 'time_s'] + [f'{p}_{a}_m' for p in ('cube', 'tcp') for a in 'xyz']
JOINTS = ['frame'] + [f'{p}_joint{i}' for p in ('measured', 'replay') for i in range(1, 9)]
MISSING = ['action', 'hardware_timestamp', 'synchronized_rgb', 'depth',
           'camera_calibration', 'real_dataset', 'N', 'S', 'model', 'split_manifest',
           'seed', 'config', 'success_reason']
SOURCES = ('trajectory.csv', 'joints.csv', 'contract.json', 'observe.py')


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def encode(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + '\n').encode()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def parse_csv(data: bytes, fields: list[str]) -> list[dict]:
    reader = csv.DictReader(io.StringIO(data.decode('utf-8')))
    require(reader.fieldnames == fields, 'CSV字段不匹配')
    result = []
    for i, row in enumerate(reader):
        require(None not in row and None not in row.values(), 'CSV列数损坏')
        parsed = {k: float(v) for k, v in row.items()}
        require(all(math.isfinite(v) for v in parsed.values()), '非有限值')
        require(parsed['frame'] == i, 'frame必须从0连续递增')
        parsed['frame'] = i
        if 'time_s' in parsed:
            require(abs(parsed['time_s'] - i / RATE) < 1e-9, '时间戳不符合frame/60')
        result.append(parsed)
    require(bool(result), '空轨迹')
    return result


def make_records(trajectory: bytes, joints: bytes) -> list[dict]:
    motion = parse_csv(trajectory, TRAJECTORY)
    angles = parse_csv(joints, JOINTS)
    require(len(motion) == len(angles), '源文件长度不一致')
    return [{'frame': m['frame'], 'time_s': m['time_s'],
             'cube_xyz': [m[f'cube_{a}_m'] for a in 'xyz'],
             'tcp_xyz': [m[f'tcp_{a}_m'] for a in 'xyz'],
             'measured_joints': [j[f'measured_joint{i}'] for i in range(1, 9)],
             'replay_joints': [j[f'replay_joint{i}'] for i in range(1, 9)]}
            for m, j in zip(motion, angles)]


def check_contract(data: bytes) -> dict:
    contract = json.loads(data)
    require(contract['mode'] == MODE, '仅接受运动学诊断契约')
    names = {f['name'] for f in contract['fields']}
    require({'frame', 'time_s', 'cube_xyz', 'tcp_xyz', 'measured_joint1..8',
             'replay_joint1..8'} <= names, '契约缺少字段')
    return contract


def export_episode(source: Path, contract: Path, output: Path, steps: int,
                   commit: str, dirty: bool) -> dict:
    """完整保留来源，截取前steps行；新建目录避免覆盖已有证据。"""
    require(isinstance(steps, int) and steps > 0, 'steps必须为正整数')
    paths = {'trajectory.csv': source / 'trajectory.csv',
             'joints.csv': source / 'joints.csv', 'contract.json': contract,
             'observe.py': source.parent / 'observe.py'}
    blobs = {name: path.read_bytes() for name, path in paths.items()}
    check_contract(blobs['contract.json'])
    records = make_records(blobs['trajectory.csv'], blobs['joints.csv'])
    require(steps <= len(records), '请求长度超出源轨迹')
    require(len(commit) == 40 and all(c in '0123456789abcdef' for c in commit), 'commit格式错误')
    output.mkdir(parents=True, exist_ok=False)
    (output / 'sources').mkdir()
    for name, data in blobs.items():
        (output / 'sources' / name).write_bytes(data)
    payload = encode(records[:steps])
    (output / 'records.json').write_bytes(payload)
    manifest = build_manifest(paths, blobs, payload, steps, len(records), commit, dirty)
    manifest_bytes = encode(manifest)
    (output / 'manifest.json').write_bytes(manifest_bytes)
    (output / 'manifest.sha256').write_text(sha256(manifest_bytes) + '\n')
    return validate_episode(output)


def build_manifest(paths: dict, blobs: dict, payload: bytes, steps: int,
                   source_steps: int, commit: str, dirty: bool) -> dict:
    return {'schema_version': '1.0', 'mode': MODE, 'training_ready': False,
            'episode_count': 1, 'steps': steps, 'source_steps': source_steps,
            'selection': {'start': 0, 'stop': steps, 'complete_source': steps == source_steps},
            'time_source': {'kind': 'synthetic_frame_index', 'formula': 'frame / 60',
                            'rate_hz': RATE, 'hardware_sync_verified': False},
            'missing_fields': MISSING, 'git_commit_at_export': commit,
            'git_dirty_at_export': dirty,
            'source_capture_commit': None,
            'source_capture_commit_note': '历史采集commit未核实；当前commit仅标识导出时仓库',
            'exported_at': datetime.now(timezone.utc).isoformat(),
            'exporter_sha256': sha256(Path(__file__).read_bytes()),
            'units': {'cube_xyz': 'm', 'tcp_xyz': 'm',
                      'joint1..6': 'rad', 'joint7..8': 'm'},
            'sources': {name: {'path': str(paths[name].resolve()), 'sha256': sha256(data),
                               'bytes': len(data)} for name, data in blobs.items()},
            'records_sha256': sha256(payload), 'records_bytes': len(payload)}


def validate_episode(folder: Path) -> dict:
    """校验离线快照与映射；摘要检测意外损坏，不提供签名认证。"""
    manifest_data = (folder / 'manifest.json').read_bytes()
    require(sha256(manifest_data) == (folder / 'manifest.sha256').read_text().strip(), 'manifest hash不符')
    m = json.loads(manifest_data)
    require(m['schema_version'] == '1.0' and m['mode'] == MODE, 'schema/mode不符')
    require(m['training_ready'] is False and m['missing_fields'] == MISSING, '诊断缺字段标识损坏')
    require(m['episode_count'] == 1 and type(m['steps']) is int and m['steps'] > 0, 'episode长度无效')
    require(m['time_source'] == {'kind': 'synthetic_frame_index', 'formula': 'frame / 60',
                                'rate_hz': RATE, 'hardware_sync_verified': False}, '时间来源不符')
    require(set(m['sources']) == set(SOURCES), 'source清单不完整')
    blobs = {}
    for name in SOURCES:
        data = (folder / 'sources' / name).read_bytes()
        require(sha256(data) == m['sources'][name]['sha256'], f'{name} source hash不符')
        require(len(data) == m['sources'][name]['bytes'], f'{name} source长度不符')
        blobs[name] = data
    check_contract(blobs['contract.json'])
    expected = make_records(blobs['trajectory.csv'], blobs['joints.csv'])
    require(m['source_steps'] == len(expected) and m['steps'] <= len(expected), 'source长度不符')
    require(m['selection'] == {'start': 0, 'stop': m['steps'],
                              'complete_source': m['steps'] == len(expected)}, '截取范围不符')
    payload = (folder / 'records.json').read_bytes()
    require(sha256(payload) == m['records_sha256'], 'records hash不符')
    require(len(payload) == m['records_bytes'], 'records字节长度不符')
    records = json.loads(payload)
    require(len(records) == m['steps'], 'records长度不符')
    require(records == expected[:m['steps']], '字段/时间戳/源数据映射不符')
    return {'valid': True, 'mode': MODE, 'steps': len(records),
            'training_ready': False, 'missing_fields': MISSING}


def read_episode(folder: Path) -> tuple[dict, list[dict]]:
    """先校验再回读，避免把损坏数据交给下游。"""
    validate_episode(folder)
    return json.loads((folder / 'manifest.json').read_bytes()), json.loads((folder / 'records.json').read_bytes())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    export = sub.add_parser('export')
    export.add_argument('--source', type=Path, required=True)
    export.add_argument('--contract', type=Path, required=True)
    export.add_argument('--output', type=Path, required=True)
    export.add_argument('--steps', type=int, default=100)
    export.add_argument('--commit', required=True)
    export.add_argument('--dirty', action='store_true')
    check = sub.add_parser('validate')
    check.add_argument('folder', type=Path)
    check.add_argument('--profile', choices=('diagnostic', 'training-strict'), default='diagnostic')
    check.add_argument('--training-profile', type=Path)
    check.add_argument('--allow-synthetic-fixture', action='store_true')
    for operation in ('native-validate', 'native-read', 'native-export'):
        native = sub.add_parser(operation)
        if operation == 'native-export':
            native.add_argument('--source', type=Path, required=True)
            native.add_argument('--output', type=Path, required=True)
        else:
            native.add_argument('folder', type=Path)
        native.add_argument('--require-complete', action='store_true')
    for operation in ('physical-validate', 'physical-read', 'physical-export'):
        physical = sub.add_parser(operation)
        if operation == 'physical-export':
            physical.add_argument('--source', type=Path, required=True)
            physical.add_argument('--output', type=Path, required=True)
        else:
            physical.add_argument('folder', type=Path)
        physical.add_argument('--require-complete', action='store_true')
        physical.add_argument('--manifest-sha256')
    args = parser.parse_args()
    if args.command.startswith('physical-'):
        from episode_physical_capture import export_physical, read_physical, validate_physical
        try:
            if args.command == 'physical-export':
                result = export_physical(args.source, args.output, args.require_complete, args.manifest_sha256)
            elif args.command == 'physical-validate':
                result = validate_physical(args.folder, args.require_complete, args.manifest_sha256)
            else:
                result = read_physical(args.folder, args.require_complete, args.manifest_sha256)
        except (ValueError, KeyError, TypeError, OSError) as error:
            parser.error('physical拒绝: ' + str(error))
        print(json.dumps(result, ensure_ascii=False))
        return
    if args.command.startswith('native-'):
        from episode_native_capture import export_native, read_native, validate_native, preview_raw
        try:
            if args.command == 'native-export':
                result = export_native(args.source, args.output, args.require_complete)
            elif args.command == 'native-validate':
                result = validate_native(args.folder, args.require_complete)
            else:
                result = read_native(args.folder, args.require_complete)
                images = result.pop('raw_images')
                result['raw_previews'] = [dict(image_file=r['image_file'], dtype_str=r['dtype_str'],
                    shape=r['shape'], values=list(preview_raw(r, images[r['image_file']])))
                    for r in result['renders'] if r['image_file'] is not None]
        except (ValueError, KeyError, TypeError, OSError) as error:
            parser.error('native拒绝: ' + str(error))
        print(json.dumps(result, ensure_ascii=False))
        return
    if args.command == 'export':
        result = export_episode(args.source, args.contract, args.output, args.steps, args.commit, args.dirty)
    elif args.profile == 'training-strict':
        from episode_training_profile import validate_training
        if args.training_profile is None:
            parser.error('training-strict需要显式--training-profile；无默认动作或同步容差')
        try:
            result = validate_training(args.folder, args.training_profile, args.allow_synthetic_fixture)
        except (ValueError, KeyError, TypeError, OSError) as error:
            parser.error('strict拒绝: ' + str(error))
    else:
        result = validate_episode(args.folder)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
