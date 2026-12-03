"""01原生采集的CPU诊断适配；原样保留partial、时钟缺项及raw类型。"""
import hashlib
import json
import math
import re
import struct
from pathlib import Path

SCHEMA = 'piper_native_capture_v1'
MODE = 'kinematic_geometry_proxy'
COMMAND = 'kinematic_state_assignment'
RGB = 'offline_render_replay'


def need(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      allow_nan=False, separators=(',', ':')).encode()


def parse(data: bytes) -> object:
    def unique(items: list) -> dict:
        result = {}
        for k, v in items:
            need(k not in result, 'JSON重复键: ' + k)
            result[k] = v
        return result
    def nonfinite(value: str) -> None:
        raise ValueError('非有限JSON: ' + value)
    return json.loads(data, object_pairs_hook=unique, parse_constant=nonfinite)


def safe_file(root: Path, name: str) -> Path:
    need(isinstance(name, str) and bool(name), '文件名无效')
    p = Path(name)
    need(not p.is_absolute() and '..' not in p.parts, '文件路径越界')
    path = root / p
    need(path.resolve().is_relative_to(root.resolve()), '符号链接越界')
    need(path.is_file(), '缺文件: ' + name)
    return path


def numeric(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def vector(value: object, size: int, name: str) -> None:
    need(isinstance(value, list) and len(value) == size and all(numeric(x) for x in value), name + '形状/数值错误')


def clock(value: object, path: str, gaps: list, integer: bool = False) -> None:
    if value is None:
        gaps.append('missing_clock:' + path)
    else:
        need(numeric(value) and value >= 0 and (not integer or type(value) is int), '时钟值无效: ' + path)


def ordered(a: object, b: object, message: str, strict: bool = False) -> None:
    if a is not None and b is not None:
        need(a < b if strict else a <= b, message)


def dtype_info(row: dict) -> tuple[str, int]:
    match = re.fullmatch(r'([<>|])([uifb])([1248])', str(row['dtype_str']))
    need(match is not None, '不支持或无显式端序的dtype_str')
    endian, kind, width_text = match.groups()
    width = int(width_text)
    formats = {'u1': 'B', 'u2': 'H', 'u4': 'I', 'u8': 'Q',
               'i1': 'b', 'i2': 'h', 'i4': 'i', 'i8': 'q',
               'f2': 'e', 'f4': 'f', 'f8': 'd', 'b1': '?'}
    key = kind + width_text
    need(key in formats and (endian != '|' or width == 1), 'dtype宽度/端序无效')
    names = {'u': 'uint', 'i': 'int', 'f': 'float'}
    expected = 'bool' if kind == 'b' else names[kind] + str(width * 8)
    need(row['dtype'] == expected and row['array_order'] == 'C', 'dtype名称或array_order不一致')
    shape = row['shape']
    need(isinstance(shape, list) and len(shape) == 3 and
         all(type(n) is int and n > 0 for n in shape), 'raw shape必须为正整数HWC')
    return ('<' if endian == '|' else endian) + formats[key], width


def verify_payload(folder: Path, meta: dict, gaps: list) -> dict:
    hashes = meta.get('payload_sha256')
    need(isinstance(hashes, dict), '缺payload hash清单；不能验证源完整性')
    blobs = {'metadata.json': (folder / 'metadata.json').read_bytes()}
    for name, expected in hashes.items():
        need(name != 'metadata.json' and not name.startswith('adapter_'), 'payload清单自引用或保留名冲突')
        data = safe_file(folder, name).read_bytes()
        need(digest(data) == expected, 'payload hash错误: ' + name)
        blobs[name] = data
    for name in ('commands.jsonl', 'steps.jsonl', 'render_mapping.jsonl'):
        if name not in blobs:
            gaps.append('missing_file:' + name)
    if (folder / 'adapter_manifest.json').exists():
        raw = (folder / 'adapter_manifest.json').read_bytes()
        need(digest(raw) == (folder / 'adapter_manifest.sha256').read_text().strip(), 'adapter manifest hash错误')
        manifest = parse(raw)
        need(manifest['schema'] == 'native_diagnostic_archive_v1', 'adapter schema错误')
        need(set(manifest['files']) == set(blobs) | {'adapter_report.json'}, 'adapter文件清单不完整')
        for name, expected in manifest['files'].items():
            need(digest(safe_file(folder, name).read_bytes()) == expected, 'adapter文件hash错误: ' + name)
    return blobs


def rows_from(blobs: dict, name: str) -> list:
    return [parse(line) for line in blobs.get(name, b'').splitlines() if line.strip()]


def check_commands(commands: list, dimension: int, gaps: list) -> dict:
    by_id = {}
    previous = None
    for row in commands:
        ident = row['command_id']
        need(type(ident) is int and ident >= 0 and ident not in by_id, 'command_id重复或无效')
        if previous is not None:
            need(ident > previous['command_id'], 'command_id倒序')
            ordered(previous['recorded_engine_time_s'], row['recorded_engine_time_s'], 'command时钟倒序')
            ordered(previous['global_engine_step'], row['global_engine_step'], 'command引擎step倒序')
        need(row['command_application_type'] == COMMAND and row['sample_order'] == 'before_set_joint_positions', 'command语义/顺序错误')
        need(isinstance(row['phase'], str) and bool(row['phase']), '缺command phase')
        vector(row['command_q'], dimension, 'command_q')
        clock(row['recorded_engine_time_s'], f'command:{ident}:time', gaps)
        clock(row['global_engine_step'], f'command:{ident}:step', gaps, True)
        by_id[ident] = row
        previous = row
    return by_id


def check_steps(steps: list, commands: dict, meta: dict, gaps: list) -> None:
    previous = None
    for i, row in enumerate(steps):
        need(type(row['episode_step']) is int and row['episode_step'] == i, 'episode_step不连续')
        need(type(row['command_id']) is int and row['command_id'] in commands, '悬空command引用')
        cmd = commands[row['command_id']]
        need(row['command_q'] == cmd['command_q'] and row['command_issue_engine_time_s'] == cmd['recorded_engine_time_s'], 'command映射内容错误')
        need(row['command_application_type'] == COMMAND and row['mode'] == MODE and
             row['sample_order'] == 'post_world_step_after_cube_follow', 'step语义/顺序错误')
        need(row['phase'] == cmd['phase'], 'command/step phase不一致')
        for field in ('DOF_names', 'units', 'coordinate_frames'):
            need(row[field] == meta[field], field + '不一致')
        vector(row['command_q'], len(meta['DOF_names']), 'step command_q')
        vector(row['state_joint_position'], len(meta['DOF_names']), 'state_joint_position')
        vector(row['cube_position_m'], 3, 'cube_position_m')
        vector(row['tcp_world_m'], 3, 'tcp_world_m')
        poses = row['link_world_matrices']
        need(len(poses) == len(row['link_names']), 'link/pose长度不一致')
        for matrix in poses:
            need(len(matrix) == 4, 'pose矩阵形状错误')
            for values in matrix:
                vector(values, 4, 'pose矩阵')
        need(digest(canonical(poses)) == row['pose_sha256'], 'pose hash错误')
        check_step_clocks(row, cmd, previous, gaps)
        previous = row


def check_step_clocks(row: dict, cmd: dict, previous: dict | None, gaps: list) -> None:
    i = row['episode_step']
    for key in ('global_engine_step', 'recorded_engine_time_s', 'episode_start_engine_time_s',
                'episode_start_engine_step', 'command_issue_engine_time_s'):
        clock(row[key], f'step:{i}:{key}', gaps, key.endswith('step'))
    for key in ('global_engine_step', 'recorded_engine_time_s'):
        clock(row['pre_step_clock'][key], f'step:{i}:pre:{key}', gaps, key.endswith('step'))
        ordered(cmd[key], row['pre_step_clock'][key], 'command晚于pre_step')
        ordered(row['pre_step_clock'][key], row[key], 'pre/post时钟未递增', True)
        start_key = 'episode_start_engine_step' if key.endswith('step') else 'episode_start_engine_time_s'
        ordered(row[start_key], row[key], 'episode起点晚于采样')
        if previous is not None:
            need(row[start_key] == previous[start_key], 'episode起点不一致')
            ordered(previous[key], row[key], 'post_step时钟未递增', True)
            ordered(previous[key], row['pre_step_clock'][key], 'pre_step早于前一次post_step')
            need(row['command_id'] >= previous['command_id'], 'command引用倒序')


def check_renders(renders: list, steps: list, blobs: dict, gaps: list) -> dict:
    raw_images = {}
    for i, row in enumerate(renders):
        need(type(row['render_frame']) is int and row['render_frame'] == i, 'render_frame不连续')
        state = row['state_step']
        need(type(state) is int and 0 <= state < len(steps), '悬空state引用')
        need(row['rgb_source'] == RGB and row['sensor_capture_time_s'] is None, '离线render不能冒充在线sensor')
        source = steps[state]
        for name, key in [('represented_engine_time_s', 'recorded_engine_time_s'),
                          ('represented_global_engine_step', 'global_engine_step'),
                          ('pose_sha256', 'pose_sha256'), ('cube_position_m', 'cube_position_m')]:
            need(row[name] == source[key], 'render/state映射错误: ' + name)
        need(isinstance(row['missing'], list), 'render missing类型错误')
        gaps.extend(f'render:{i}:' + str(v) for v in row['missing'])
        name = row['image_file']
        if name is None:
            gaps.append(f'render:{i}:image_missing')
            continue
        need(name in blobs and name not in raw_images, 'raw未列hash或重复引用')
        need(digest(blobs[name]) == row['image_sha256'], 'raw image hash错误')
        _, width = dtype_info(row)
        need(len(blobs[name]) == math.prod(row['shape']) * width, 'raw长度与dtype/shape不匹配')
        raw_images[name] = blobs[name]
    if {r['state_step'] for r in renders} != set(range(len(steps))):
        gaps.append('render_state_coverage_incomplete')
    return raw_images


def completeness(meta: dict, blobs: dict, steps: list, gaps: list) -> None:
    if meta['status'] != 'complete' or meta.get('error') is not None:
        gaps.append('capture_status:' + meta['status'])
    if not steps:
        gaps.append('empty_episode')
    if meta['source_kind'] == 'synthetic_fixture':
        gaps.append('synthetic_fixture_not_runtime_evidence')
    for key in ('clock_domain', 'engine_clock_source', 'asset_sha256', 'config',
                'seed_scopes', 'commit', 'dirty_diff_sha256', 'isaac_version_file'):
        if not meta.get(key):
            gaps.append('metadata_missing:' + key)
    for name in ('camera.json', 'result.json', 'source-dirty.patch'):
        if name not in blobs:
            gaps.append('missing_file:' + name)
    if 'camera.json' in blobs:
        camera = parse(blobs['camera.json'])
        gaps.extend('camera:' + str(x) for x in camera.get('missing', []))
        if not camera.get('calibration_validated'):
            gaps.append('camera_calibration_unvalidated')
    # v1只记录入口/URDF/root USD；不能把空missing当成mesh/runtime验收。
    gaps.extend(['referenced_mesh_hashes_unvalidated', 'runtime_capture_unvalidated',
                 'offline_render_mapping_runtime_unvalidated'])


def read_native(folder: Path, require_complete: bool = False) -> dict:
    """partial只允许结构一致且hash完整的数据；不修补/推测缺失值。"""
    meta = parse(safe_file(folder, 'metadata.json').read_bytes())
    need(meta['schema'] == SCHEMA and meta['mode'] == MODE, '原生schema/mode不符')
    need(meta['training_ready'] is False and meta['physical_success'] is None and
         meta['command_application_type'] == COMMAND and meta['rgb_source'] == RGB, '原生诊断边界被升级')
    need(meta['status'] in ('partial', 'exception', 'complete'), 'status无效')
    need(isinstance(meta['source_kind'], str) and bool(meta['source_kind']), '缺source_kind')
    gaps = list(meta['missing'])
    need(isinstance(meta['missing'], list) and all(isinstance(x, str) for x in meta['missing']), 'metadata missing类型错误')
    need(isinstance(meta['coordinate_frames'], dict) and bool(meta['coordinate_frames']), '缺坐标系声明')
    need(all(isinstance(n, str) and n for n in meta['DOF_names']), 'DOF名称无效')
    for i, unit in enumerate(meta['units']):
        if unit is None:
            gaps.append(f'missing_unit:{i}')
        else:
            need(isinstance(unit, str) and bool(unit), 'unit类型无效')
    dimension = len(meta['DOF_names'])
    need(dimension > 0 and len(set(meta['DOF_names'])) == dimension and len(meta['units']) == dimension, 'DOF/units维度错误')
    blobs = verify_payload(folder, meta, gaps)
    commands, steps, renders = [rows_from(blobs, n) for n in ('commands.jsonl', 'steps.jsonl', 'render_mapping.jsonl')]
    need(type(meta['steps_recorded']) is int and meta['steps_recorded'] == len(steps), 'steps_recorded不符')
    need(type(meta['renders_recorded']) is int and meta['renders_recorded'] == len(renders), 'renders_recorded不符')
    by_id = check_commands(commands, dimension, gaps)
    check_steps(steps, by_id, meta, gaps)
    images = check_renders(renders, steps, blobs, gaps)
    completeness(meta, blobs, steps, gaps)
    gaps = sorted(set(gaps))
    report = {'valid': True, 'readable_partial': bool(gaps), 'complete': not gaps,
              'source_kind': meta['source_kind'], 'source_status': meta['status'],
              'error': meta.get('error'), 'steps': len(steps), 'commands': len(commands),
              'renders': len(renders), 'raw_images': len(images), 'missing_or_unvalidated': gaps,
              'metadata_missing_original': meta['missing'], 'mode': meta['mode'],
              'command_application_type': COMMAND, 'rgb_source': RGB,
              'training_ready': False, 'physical_success': None}
    if require_complete:
        need(not gaps, '完整性拒绝: ' + '; '.join(gaps))
    return {'metadata': meta, 'commands': commands, 'steps': steps, 'renders': renders,
            'raw_images': images, 'report': report}


def validate_native(folder: Path, require_complete: bool = False) -> dict:
    return read_native(folder, require_complete)['report']


def decode_raw(row: dict, data: bytes) -> tuple:
    """按dtype_str端序解码为一维C-order标量；不转RGB8或PNG。"""
    fmt, width = dtype_info(row)
    need(len(data) == math.prod(row['shape']) * width, 'raw长度错误')
    return tuple(v[0] for v in struct.iter_unpack(fmt, data))


def preview_raw(row: dict, data: bytes) -> tuple:
    """完整字节长度验证后仅解码前8标量；不宣称完整图像解码认证。"""
    fmt, width = dtype_info(row)
    need(len(data) == math.prod(row['shape']) * width, 'raw长度错误')
    return tuple(v[0] for v in struct.iter_unpack(fmt, memoryview(data)[:8 * width]))


def export_native(source: Path, output: Path, require_complete: bool = False) -> dict:
    data = read_native(source, require_complete)
    names = ['metadata.json', *data['metadata']['payload_sha256']]
    blobs = {n: safe_file(source, n).read_bytes() for n in names}
    output.mkdir(parents=True, exist_ok=False)
    for name, blob in blobs.items():
        path = output / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(blob)
    report = canonical(data['report']) + b'\n'
    (output / 'adapter_report.json').write_bytes(report)
    manifest = {'schema': 'native_diagnostic_archive_v1', 'source_path': str(source.resolve()),
                'adapter_sha256': digest(Path(__file__).read_bytes()),
                'files': {n: digest(b) for n, b in blobs.items()}}
    manifest['files']['adapter_report.json'] = digest(report)
    raw = canonical(manifest) + b'\n'
    (output / 'adapter_manifest.json').write_bytes(raw)
    (output / 'adapter_manifest.sha256').write_text(digest(raw) + '\n')
    return validate_native(output, require_complete)
