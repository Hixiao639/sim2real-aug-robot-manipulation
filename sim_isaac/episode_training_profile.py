"""候选训练接口的独立严格校验；不授予训练或物理可信性验收。"""
import hashlib
import json
import math
from pathlib import Path

SCHEMA = 'episode_training_candidate_v1'
UNITS = {'rad', 'm', 'rad/s', 'm/s', 'N', 'Nm', '1'}
ACTION_SOURCES = {'controller_command', 'teleoperation_command', 'policy_command'}
TIME_SOURCES = {'recorded_sim_clock', 'recorded_device_clock'}


def need(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def number(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def load_json(path: Path) -> dict:
    def invalid(value: str) -> None:
        raise ValueError('JSON非有限值: ' + value)
    def unique(pairs: list) -> dict:
        result = {}
        for key, value in pairs:
            need(key not in result, 'JSON重复键: ' + key)
            result[key] = value
        return result
    return json.loads(path.read_bytes(), parse_constant=invalid, object_pairs_hook=unique)


def file_bytes(root: Path, name: str) -> bytes:
    need(text(name), '文件引用为空')
    relative = Path(name)
    need(not relative.is_absolute() and '..' not in relative.parts, '文件路径越界')
    candidate = root / relative
    need(candidate.resolve().is_relative_to(root.resolve()), '文件链接越界')
    need(candidate.is_file(), '缺文件: ' + name)
    return candidate.read_bytes()


def check_profile(profile: dict, allow_fixture: bool) -> bool:
    need(profile.get('schema') == SCHEMA, 'profile schema不符')
    fixture = profile.get('status') == 'synthetic_fixture'
    need((fixture and allow_fixture) or profile.get('status') == 'confirmed',
         'profile候选动作/容差尚未确认，或fixture未显式允许')
    need(text(profile.get('decision_reference')), '缺profile决定来源')
    need(text(profile.get('mode')), 'profile缺模式')
    for field in ('state', 'action'):
        desc = profile[field]
        need(type(desc['dimension']) is int and desc['dimension'] > 0, '维度无效')
        need(len(desc['units']) == desc['dimension'] and
             all(u in UNITS for u in desc['units']), '单位无效或未明确')
        need(text(desc['coordinate_frame']), '缺坐标系')
        need(text(desc['semantics']), '缺字段语义')
    for name in ('rgb_state_max_skew_s', 'action_state_max_skew_s'):
        need(number(profile['sync'][name]) and profile['sync'][name] >= 0, '同步容差未确认或无效')
    need(number(profile['sync']['action_time_offset_s']), '动作时序偏移未定义')
    need(profile['sync']['timestamp_unit'] == 's', '时间戳单位必须显式为s')
    shape = profile['rgb']['shape']
    need(isinstance(shape, list) and len(shape) == 3 and shape[2] == 3 and
         all(type(v) is int and v > 0 for v in shape), 'RGB形状无效')
    need(profile['rgb']['encoding'] == 'raw_rgb8', '候选接口要求解码后的raw_rgb8')
    return fixture


def check_files(root: Path, manifest: dict) -> dict:
    files = manifest['files']
    need(isinstance(files, dict) and bool(files), '文件清单缺失')
    blobs = {}
    for name, meta in files.items():
        blob = file_bytes(root, name)
        need(type(meta['bytes']) is int and len(blob) == meta['bytes'], '文件长度不符: ' + name)
        need(hashlib.sha256(blob).hexdigest() == meta['sha256'], '文件hash不符: ' + name)
        blobs[name] = blob
    return blobs


def evidence(ref: object, blobs: dict) -> None:
    need(isinstance(ref, dict) and ref.get('file') in blobs and
         text(ref.get('description')), '缺可校验的来源证据引用')


def check_metadata(m: dict, p: dict, blobs: dict, fixture: bool) -> None:
    need(m.get('schema') == SCHEMA, '不是完整候选训练数据schema；诊断v2不能strict通过')
    need(type(m['steps']) is int and m['steps'] > 0, 'steps无效')
    need(m['complete_episode'] is True and not m['missing_fields'], 'episode不完整或有缺字段')
    need(m['data_kind'] == ('synthetic_fixture' if fixture else 'captured_episode'), 'fixture与采集来源不符')
    need(m['mode'] == p['mode'], '采集模式与profile不匹配')
    need(m['state'] == p['state'] and m['action'] == p['action'], '单位/坐标系/语义/维度不匹配')
    need(m['rgb'] == p['rgb'], 'RGB规格不匹配')
    for field in ('state', 'action', 'rgb'):
        source = m['sources'][field]
        evidence(source['evidence'], blobs)
        need(text(source['clock_domain']), '缺时钟域')
        need(source['timestamp_unit'] == 's', '时间单位不符')
        need(source['time_source'] in TIME_SOURCES, '必须记录时钟，不能由frame或文件名合成')
        evidence(source['time_evidence'], blobs)
    need(m['sources']['action']['kind'] in ACTION_SOURCES, '状态差分/replay_joint不能作为action')
    need(m['sources']['action']['application'] == 'actuator_command', '瞬移/回放不是已施加的控制动作')
    need(m['sources']['state']['kind'] == 'measured_state', '必须是采样状态')
    need(m['sources']['rgb']['kind'] == 'sensor_capture', '必须是传感器观测')
    domains = {m['sources'][f]['clock_domain'] for f in ('state', 'action', 'rgb')}
    need(len(domains) == 1, '跨时钟域映射尚未支持，不能直接比较')
    evidence(m['synchronization_evidence'], blobs)
    for name in ('capture_config', 'calibration', 'label_evidence', 'capture_code'):
        evidence(m[name], blobs)
    need(type(m['seed']) is int, 'seed缺失或无效')
    need(text(m['episode_id']) and text(m['mode']), 'episode标识或模式缺失')
    need(type(m['success']) is bool and isinstance(m['failure_reasons'], list) and
         all(text(v) for v in m['failure_reasons']), '缺成功/失败标注')
    need(m['success'] == (len(m['failure_reasons']) == 0), '成功标注与原因矛盾')


def check_rows(rows: list, m: dict, p: dict, blobs: dict) -> None:
    need(isinstance(rows, list) and len(rows) == m['steps'], '记录长度不符')
    previous = {k: None for k in ('state', 'action', 'rgb')}
    rgb_paths = set()
    for i, row in enumerate(rows):
        need(type(row['step']) is int and row['step'] == i, 'step序号错误')
        need(text(row['phase']), '缺采集phase')
        need(all(type(row[k]) is int and row[k] == i for k in
                 ('state_step', 'action_step', 'rgb_state_step')), '状态/动作/RGB映射错帧')
        for field in previous:
            stamp = row[field + '_time_s']
            need(number(stamp), '时间戳非有限或类型错误')
            need(previous[field] is None or stamp > previous[field], '时间戳不严格递增')
            previous[field] = stamp
        for field in ('state', 'action'):
            values = row[field]
            need(isinstance(values, list) and len(values) == p[field]['dimension'] and
                 all(number(v) for v in values), '状态/动作形状或数值无效')
        sync = p['sync']
        need(abs(row['rgb_time_s'] - row['state_time_s']) <= sync['rgb_state_max_skew_s'], 'RGB与状态不同步')
        need(abs(row['action_time_s'] - row['state_time_s'] - sync['action_time_offset_s']) <=
             sync['action_state_max_skew_s'], 'action与状态不同步')
        name = row['rgb_file']
        need(name in blobs and name not in rgb_paths, '缺RGB或复用同一观测文件')
        rgb_paths.add(name)
        need(len(blobs[name]) == math.prod(p['rgb']['shape']), 'RGB字节/形状不完整')


def validate_training(folder: Path, profile_path: Path,
                      allow_fixture: bool = False) -> dict:
    """只确认结构与声明的证据一致性；确认来源的真实性仍需独立审阅。"""
    if not (folder / 'training_manifest.json').exists() and (folder / 'manifest.json').exists():
        diagnostic = load_json(folder / 'manifest.json')
        raise ValueError('诊断v2拒绝strict；缺完整训练manifest、记录时间与同步证据；missing_fields=' +
                         str(diagnostic.get('missing_fields', ['action', 'synchronized_rgb'])))
    profile = load_json(profile_path)
    fixture = check_profile(profile, allow_fixture)
    raw_manifest = (folder / 'training_manifest.json').read_bytes()
    need(hashlib.sha256(raw_manifest).hexdigest() ==
         (folder / 'training_manifest.sha256').read_text().strip(), 'training manifest hash不符')
    manifest = load_json(folder / 'training_manifest.json')
    need(manifest.get('profile_sha256') == hashlib.sha256(profile_path.read_bytes()).hexdigest(), 'profile hash不匹配')
    blobs = check_files(folder, manifest)
    check_metadata(manifest, profile, blobs, fixture)
    need(manifest['records_file'] in blobs, 'records不在文件清单')
    rows = load_json(folder / manifest['records_file'])
    check_rows(rows, manifest, profile, blobs)
    return {'valid': True, 'profile': SCHEMA, 'validation_scope': 'synthetic_fixture_only' if fixture else 'declared_capture_structure_only',
            'steps': len(rows), 'training_ready': False, 'physical_success': None,
            'remaining_gate': '真实采集来源、研究动作定义和物理可信性须独立验收；本工具不授予训练许可'}


def read_training(folder: Path, profile_path: Path,
                  allow_fixture: bool = False) -> tuple[dict, list]:
    """严格校验后回读，测试fixture仍不代表可训练样例。"""
    validate_training(folder, profile_path, allow_fixture)
    manifest = load_json(folder / 'training_manifest.json')
    return manifest, load_json(folder / manifest['records_file'])
