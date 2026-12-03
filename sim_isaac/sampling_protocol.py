"""CPU 混合索引与结构校验；不加载数据、不启动仿真或训练。"""
import argparse
import hashlib
import json
import math
import random
import sys
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

VERSION = '1.0'


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def integer(value: object, name: str) -> int:
    require(type(value) is int and value >= 0, name + ' 必须是非负整数')
    return value


def fraction(value: object, name: str) -> Decimal:
    require(type(value) in (int, float), name + ' 必须是有限数值')
    require(math.isfinite(value) and 0 <= value <= 1, name + ' 必须在[0,1]')
    return Decimal(str(value))


def digest(value: object) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(',', ':'),
                         ensure_ascii=False, allow_nan=False).encode()
    return hashlib.sha256(payload).hexdigest()


def manifest_ids(manifest: dict, unit: str) -> list:
    require(isinstance(manifest, dict), 'manifest 必须是对象')
    require(manifest.get('count_unit') == unit, 'manifest count_unit 不匹配')
    ids = manifest.get('ids')
    require(isinstance(ids, list), 'manifest 缺少 ids')
    require(all(isinstance(x, str) and x.strip() for x in ids), 'ids 须为非空字符串')
    require(len(ids) == len(set(ids)), 'manifest ids 重复')
    digest(manifest)
    return ids


def build_plan(*, real: dict, sim: dict, ratio: float, count_unit: str,
               total: int, seed: int, replacement: bool,
               tolerance: float, tolerance_mode: str) -> dict:
    """half-up 舍入；容差是绝对比例差，边界包含；无自动放宽。"""
    r = fraction(ratio, 'ratio')
    tol = fraction(tolerance, 'tolerance')
    require(tolerance_mode == 'absolute_fraction', '未知容差模式')
    require(count_unit in ('frame', 'episode', 'sample'), '非法计数单位')
    integer(total, 'total')
    integer(seed, 'seed')
    require(type(replacement) is bool, 'replacement 须显式为布尔值')
    pools = {k: manifest_ids(v, count_unit) for k, v in [('real', real), ('sim', sim)]}
    n_sim = int((r * total).to_integral_value(rounding=ROUND_HALF_UP))
    counts = {'sim': n_sim, 'real': total - n_sim}
    actual = Decimal(n_sim) / total if total else None
    require(actual is None or abs(actual - r) <= tol, '有限计数舍入超容差')
    rng = random.Random(seed)
    entries = []
    for source in ('real', 'sim'):
        n, ids = counts[source], pools[source]
        require(not n or ids, source + ' 零容量不能抽样')
        require(replacement or n <= len(ids), source + ' 不放回容量不足')
        chosen = ([rng.choice(ids) for _ in range(n)] if replacement
                  else rng.sample(ids, n))
        entries.extend({'source': source, 'id': x} for x in chosen)
    rng.shuffle(entries)
    plan = dict(version=VERSION, count_unit=count_unit, total=total, seed=seed,
                ratio=ratio, replacement=replacement, tolerance=tolerance,
                tolerance_mode=tolerance_mode, rounding='half_up',
                manifest_hashes={'real': digest(real), 'sim': digest(sim)},
                pool_capacities={k: len(v) for k, v in pools.items()},
                planned_counts=counts, entries=entries)
    plan['plan_hash'] = digest(plan)
    return plan


def audit_consumption(plan: dict, positions: list, *, real: dict, sim: dict) -> dict:
    """positions 是下游成功消费后确认的计划位置；拒绝重复确认。"""
    rebuilt = build_plan(real=real, sim=sim, **{k: plan[k] for k in
                         ('ratio', 'count_unit', 'total', 'seed', 'replacement',
                          'tolerance', 'tolerance_mode')})
    require(plan == rebuilt, '计划或源manifest已改变')
    require(isinstance(positions, list), 'positions 须为列表')
    require(all(type(i) is int and 0 <= i < plan['total'] for i in positions),
            '消费位置越界或非法')
    require(len(set(positions)) == len(positions), '重复消费确认')
    counts = {'real': 0, 'sim': 0}
    unique = {'real': set(), 'sim': set()}
    for i in positions:
        entry = plan['entries'][i]
        counts[entry['source']] += 1
        unique[entry['source']].add(entry['id'])
    n = len(positions)
    actual = Decimal(counts['sim']) / n if n else None
    error = abs(actual - Decimal(str(plan['ratio']))) if n else None
    return dict(plan_hash=plan['plan_hash'], manifest_hashes=plan['manifest_hashes'],
                count_unit=plan['count_unit'], consumed_counts=counts,
                unique_consumed={k: len(v) for k, v in unique.items()},
                consumed_total=n, complete=n == plan['total'],
                actual_ratio=float(actual) if n else None,
                absolute_fraction_error=float(error) if n else None,
                within_tolerance=error <= Decimal(str(plan['tolerance'])) if n else None,
                evidence_kind='caller_acknowledged_index_consumption')


def nonempty(value: object, field: str) -> None:
    require(isinstance(value, str) and bool(value.strip()), field + ' 未明确')


def validate_config(config: dict) -> dict:
    """只校验结构；未知分布/范围保留 null，不能成为 executable。"""
    require(isinstance(config, dict) and type(config.get('schema_version')) is int
            and config.get('schema_version') == 1,
            'schema_version 必须为1')
    assets, ranges = config.get('assets'), config.get('randomization')
    require(isinstance(assets, list) and assets, 'assets 必须为非空列表')
    require(isinstance(ranges, list), 'randomization 必须为列表')
    unresolved, ids = [], set()
    for a in assets:
        require(isinstance(a, dict), 'asset 须为对象')
        for key in ('id', 'uri', 'sha256', 'license'):
            nonempty(a.get(key), 'asset.' + key)
        require(a['id'] not in ids, '重复资产id')
        ids.add(a['id'])
        require(len(a['sha256']) == 64 and all(c in '0123456789abcdef' for c in a['sha256']),
                '非法资产sha256')
    for row in ranges:
        require(isinstance(row, dict), 'randomization项须为对象')
        required = ('dimension', 'asset_id', 'parameter', 'distribution', 'min',
                    'max', 'unit', 'coordinate_frame', 'sample_at', 'seed', 'constraints')
        require(all(k in row for k in required), 'randomization 缺字段')
        require(row['dimension'] in ('object_pose', 'texture', 'lighting', 'background',
                                     'camera'), '不支持的随机化维度')
        require(row['asset_id'] in ids, '未声明资产引用')
        for key in ('parameter', 'unit', 'coordinate_frame', 'constraints'):
            nonempty(row[key], key)
        require(row['sample_at'] in ('episode', 'frame'), '非法 sample_at')
        integer(row['seed'], 'randomization.seed')
        if row['distribution'] is not None:
            nonempty(row['distribution'], 'distribution')
        for key in ('min', 'max'):
            v = row[key]
            require(v is None or (type(v) in (int, float) and math.isfinite(v)),
                    '非法范围值')
        if row['min'] is not None and row['max'] is not None:
            require(row['min'] <= row['max'], '范围上下界倒置')
        if any(row[k] is None for k in ('distribution', 'min', 'max')):
            unresolved.append(row['parameter'])
    return dict(structure_valid=True, unresolved=unresolved,
                execution_validated=False, assets_resolved=False,
                config_hash=digest(config))


# 新接口的版本独立于旧采样计划版本，保证旧计划仍可重放。
LINEAGE_VERSION = '2.0'
SPLITS = ('train', 'calibration', 'selection_validation', 'final_test')


def strict_json(text: str) -> object:
    """拒绝重复键、非JSON常量及溢出到无穷的数字。"""
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, 'duplicate_json_key:' + key)
            result[key] = value
        return result

    def constant(value):
        raise ValueError('invalid_json_constant:' + value)

    value = json.loads(text, object_pairs_hook=pairs, parse_constant=constant)
    digest(value)  # 同时拒绝 1e999 等被JSON解析成inf的数值。
    return value


def identifier(value: object, field: str) -> str:
    nonempty(value, field)
    require(value.strip().lower() not in ('unknown', 'null', 'none', 'unverified'),
            field + ':unknown')
    return value


def hash_string(value: object) -> str:
    require(isinstance(value, str) and len(value) == 64
            and all(c in '0123456789abcdef' for c in value), 'invalid_sha256')
    return value


def string_list(value: object, field: str, empty: bool = True) -> list:
    require(isinstance(value, list), field + ':not_list')
    for item in value:
        identifier(item, field)
    require(len(value) == len(set(value)), field + ':duplicate')
    require(empty or value, field + ':empty')
    return value


def read_bounded(root: Path, uri: str) -> bytes:
    """按dir_fd逐段O_NOFOLLOW打开，拒绝所有符号链接与路径穿越。"""
    import os
    import stat
    identifier(uri, 'uri')
    parts = uri.split('/')
    require(not Path(uri).is_absolute() and all(p not in ('', '.', '..') for p in parts)
            and '\\' not in uri and '://' not in uri, 'unsafe_path:' + uri)
    # 先由可信调用方指定并解析根；根以内不跟随符号链接。
    directory = os.open(str(root.resolve(strict=True)), os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                            dir_fd=directory)
            os.close(directory)
            directory = child
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                     dir_fd=directory)
        with os.fdopen(fd, 'rb') as stream:
            before = os.fstat(stream.fileno())
            require(stat.S_ISREG(before.st_mode), 'not_regular_file:' + uri)
            content = stream.read()
            after = os.fstat(stream.fileno())
            require((before.st_size, before.st_mtime_ns, before.st_ctime_ns) ==
                    (after.st_size, after.st_mtime_ns, after.st_ctime_ns),
                    'file_changed_during_read:' + uri)
            return content
    finally:
        os.close(directory)


def verify_file(item: dict, root: Path, evidence: list) -> bytes:
    require(isinstance(item, dict), 'file_reference:not_object')
    expected = hash_string(item.get('bytesSha256'))
    content = read_bounded(root, item.get('uri'))
    actual = hashlib.sha256(content).hexdigest()
    require(actual == expected, 'bytes_hash_mismatch:' + item['uri'])
    evidence.append(dict(uri=item['uri'], bytesSha256=actual, size=len(content),
                         method='local_direct_bytes_sha256'))
    return content


def source_set_hash(sources: list) -> str:
    pairs = sorted({(s['role'], s['bytesSha256']) for s in sources})
    return digest([dict(role=role, bytesSha256=sha) for role, sha in pairs])


def registry_structure(data: dict) -> tuple:
    require(isinstance(data, dict) and type(data.get('schemaVersion')) is int
            and data['schemaVersion'] == 1, 'schemaVersion:invalid')
    records = data.get('registry')
    require(isinstance(records, list), 'registry:not_list')
    registry = {}
    for row in records:
        require(isinstance(row, dict), 'record:not_object')
        eid = identifier(row.get('episodeId'), 'episodeId')
        require(eid not in registry, 'duplicate_episode:' + eid)
        registry[eid] = row
        require('split' in row and (row['split'] is None or row['split'] in SPLITS),
                'unknown_split:' + eid)
    manifests = data.get('splitManifests')
    require(isinstance(manifests, dict) and set(manifests) == set(SPLITS),
            'four_splits_required')
    selected = set()
    for split in SPLITS:
        ids = manifest_ids(manifests[split], 'episode')
        for eid in ids:
            require(eid in registry, 'unresolved_selected_episode:' + eid)
            require(eid not in selected, 'duplicate_split_assignment:' + eid)
            require(registry[eid]['split'] == split, 'split_mismatch:' + eid)
            selected.add(eid)
    require(all(row['split'] is None or eid in selected for eid, row in registry.items()),
            'assigned_episode_missing_from_manifest')
    return registry, manifests


def verify_record(row: dict, root: Path, allow_fixtures: bool,
                  evidence: list, source_ids: dict) -> None:
    eid = row['episodeId']
    identifier(row.get('sourceSessionId'), 'sourceSessionId')
    require(row.get('sourceDomain') in ('real', 'sim'), 'unknown_domain:' + eid)
    fixture = row.get('dataKind') == 'synthetic_fixture'
    require(row.get('dataKind') in ('synthetic_fixture', 'captured_episode'),
            'unknown_dataKind:' + eid)
    require(not fixture or allow_fixtures, 'fixture_not_allowed:' + eid)
    require(row.get('provenanceStatus') == ('fixture_only' if fixture else 'verified_bytes'),
            'unverified_provenance:' + eid)
    # 外部核验报告未建立可信核验器；不允许靠其替代本次文件读取。
    require(row.get('verificationEvidence') is None, 'external_report_not_supported:' + eid)
    string_list(row.get('parentIds'), 'parentIds')
    string_list(row.get('rootEpisodeIds'), 'rootEpisodeIds', empty=False)
    sources = row.get('sources')
    require(isinstance(sources, list) and sources, 'sources:empty')
    seen = set()
    for source in sources:
        require(isinstance(source, dict), 'source:not_object')
        sid = identifier(source.get('sourceId'), 'sourceId')
        require(sid not in seen, 'duplicate_sourceId:' + sid)
        seen.add(sid)
        require(source.get('role') in ('trajectory', 'observation', 'action', 'state'),
                'unknown_source_role')
        sha = hash_string(source.get('bytesSha256'))
        require(sid not in source_ids or source_ids[sid] == sha, 'sourceId_hash_conflict')
        source_ids[sid] = sha
        verify_file(source, root, evidence)
        evidence[-1].update(episodeId=eid, sourceId=sid)
    require(hash_string(row.get('sourceSetJsonSha256')) == source_set_hash(sources),
            'source_set_json_hash_mismatch:' + eid)
    verify_transform(row, root, evidence)


def verify_transform(row: dict, root: Path, evidence: list) -> None:
    require('transform' in row, 'transform:missing')
    if not row['parentIds']:
        require(row['transform'] is None and row.get('derivedFiles', []) == [],
                'root_has_transform_or_derived_files')
        return
    transform = row['transform']
    require(isinstance(transform, dict) and transform.get('kind') in
            ('crop', 'augmentation', 'resample', 'window'), 'unknown_transform')
    hash_string(transform.get('parametersJsonSha256'))
    hash_string(transform.get('codeBytesSha256'))
    files = row.get('derivedFiles')
    require(isinstance(files, list) and files, 'derivedFiles:empty')
    for item in files:
        verify_file(item, root, evidence)
        evidence[-1].update(episodeId=row['episodeId'], role='derived')


def resolve_ancestors(registry: dict) -> tuple:
    """迭代拓扑计算全祖先/多根；孤立祖先同样检查，不截断父链。"""
    roots, ancestors = {}, {}
    pending = set(registry)
    for eid, row in registry.items():
        require(all(p in registry for p in row['parentIds']), 'missing_ancestor:' + eid)
    while pending:
        ready = sorted(e for e in pending if all(p in roots for p in registry[e]['parentIds']))
        require(ready, 'parent_cycle')
        for eid in ready:
            row = registry[eid]
            parents = row['parentIds']
            roots[eid] = set().union(*(roots[p] for p in parents)) if parents else {eid}
            ancestors[eid] = {eid}.union(*(ancestors[p] for p in parents))
            require(row['rootEpisodeIds'] == sorted(roots[eid]), 'forged_roots:' + eid)
            if parents:
                for aid in ancestors[eid] - {eid}:
                    parent = registry[aid]
                    require(all(row[k] == parent[k] for k in
                                ('sourceSessionId', 'sourceDomain', 'dataKind')),
                            'ancestor_origin_conflict:' + eid)
                inherited = {(s['role'], s['bytesSha256']) for p in parents
                             for s in registry[p]['sources']}
                current = {(s['role'], s['bytesSha256']) for s in row['sources']}
                require(current == inherited, 'inherited_sources_mismatch:' + eid)
            pending.remove(eid)
    return roots, ancestors


def intersections(registry: dict, manifests: dict, roots: dict,
                  ancestors: dict) -> list:
    groups = {}
    for split, manifest in manifests.items():
        ids = manifest['ids']
        lineage = set().union(*(ancestors[e] for e in ids)) if ids else set()
        groups[split] = dict(episode=set(ids),
                            session={registry[e]['sourceSessionId'] for e in lineage},
                            root=set().union(*(roots[e] for e in ids)) if ids else set(),
                            content={s['bytesSha256'] for e in lineage
                                     for s in registry[e]['sources']} |
                                    {f['bytesSha256'] for e in lineage
                                     for f in registry[e].get('derivedFiles', [])})
    result = []
    for i, left in enumerate(SPLITS):
        for right in SPLITS[i + 1:]:
            for kind in ('episode', 'session', 'root', 'content'):
                values = sorted(groups[left][kind] & groups[right][kind])
                result.append(dict(left=left, right=right, kind=kind, values=values))
    return result


def timestamp(value: object) -> object:
    from datetime import datetime
    identifier(value, 'timestamp')
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    require(parsed.tzinfo is not None and parsed.utcoffset() is not None,
            'timestamp_timezone_required')
    return parsed


def selection_check(data: dict, root: Path, evidence: list, allow_fixtures: bool) -> dict:
    digest(data)
    registry, manifests = registry_structure(data)
    require(allow_fixtures or not any(r.get('dataKind') == 'synthetic_fixture'
                                    for r in registry.values()), 'fixture_not_allowed')
    policy = data.get('selectionPolicy')
    require(isinstance(policy, dict), 'selection_policy_missing')
    for key in ('policyVersion', 'seedAggregation', 'tieBreakRule'):
        identifier(policy.get(key), key)
    require(policy.get('allowedSelectionSplits') == ['selection_validation'],
            'selection_validation_only')
    metrics = policy.get('metricDirections')
    require(isinstance(metrics, dict) and metrics, 'metricDirections:missing')
    for metric, direction in metrics.items():
        identifier(metric, 'metric')
        require(direction in ('maximize', 'minimize'), 'metric_direction_invalid')
    steps = policy.get('checkpointSteps')
    require(isinstance(steps, list) and steps and all(type(s) is int and s >= 0 for s in steps)
            and len(steps) == len(set(steps)), 'checkpointSteps:invalid')
    require(type(policy.get('candidateSlots')) is int and policy['candidateSlots'] > 0,
            'candidateSlots:invalid')
    inputs = string_list(policy.get('actualSelectionInputs'), 'actualSelectionInputs', False)
    require(all(e in manifests['selection_validation']['ids'] for e in inputs),
            'selection_input_leak_or_unresolved')
    require(hash_string(policy.get('policyJsonSha256')) ==
            digest({k: v for k, v in policy.items() if k != 'policyJsonSha256'}),
            'policy_json_hash_mismatch')
    timing = strict_json(verify_file(policy.get('executionEvidence'), root, evidence).decode('utf-8'))
    require(isinstance(timing, dict), 'execution_timing:not_object')
    frozen = timestamp(policy.get('frozenAt'))
    require(frozen < timestamp(timing.get('selectionAt')) < timestamp(timing.get('finalEvaluationAt')),
            'freeze_or_execution_order_invalid')
    fixture = any(registry[e].get('dataKind') == 'synthetic_fixture' for e in inputs)
    return dict(E11_status='fixture_only' if fixture else 'policy_inputs_checked',
                execution_authenticated=False, E11_rejections=[],
                note='时间文件仅核验字节和顺序，非事件真实性或研究批准证明')


def audit_lineage(data: dict, *, allowed_root: Path,
                  allow_fixtures: bool = False) -> dict:
    """E01与E11分别失败关闭；直接读取生成证据，不信任调用方报告。"""
    report = dict(version=LINEAGE_VERSION, schema_valid=False, E01_status='blocked',
                  E11_status='blocked', training_ready=False, fixture_only=False,
                  actual_isolation_verified=False, bytes_verified=False,
                  declared_intersections=[], unresolved=[], rejections=[],
                  verification_evidence=[], coverage_by_split={})
    root = Path(allowed_root)
    try:
        require(type(allow_fixtures) is bool, 'allow_fixtures:not_bool')
        digest(data)
        registry, manifests = registry_structure(data)
        report['schema_valid'] = True
        report['coverage_by_split'] = {s: 'nonempty' if manifests[s]['ids'] else 'empty'
                                       for s in SPLITS}
        report['fixture_only'] = any(r.get('dataKind') == 'synthetic_fixture'
                                     for r in registry.values())
        source_ids = {}
        for row in registry.values():
            verify_record(row, root, allow_fixtures, report['verification_evidence'], source_ids)
        roots, ancestors = resolve_ancestors(registry)
        report['bytes_verified'] = bool(registry)
        report['declared_intersections'] = intersections(registry, manifests, roots, ancestors)
        require(not any(x['values'] for x in report['declared_intersections']),
                'cross_split_intersection')
        require(registry, 'empty_registry')
        report['E01_status'] = ('fixture_only' if report['fixture_only']
                                else 'registered_bytes_checked')
        report['registryJsonSha256'] = digest(data)
    except (ValueError, TypeError, KeyError, OSError, AttributeError) as exc:
        report['rejections'].append(str(exc))
        report['unresolved'].append('E01_failed_closed')
    evidence = report['verification_evidence']
    try:
        report.update(selection_check(data, root, evidence, allow_fixtures))
    except (ValueError, TypeError, KeyError, OSError, AttributeError) as exc:
        report['E11_rejections'] = [str(exc)]
    # E11报告不能覆盖E01的拒绝原因。
    report['evidenceJsonSha256'] = digest(evidence)
    report['toolBytesSha256'] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    report['scope'] = 'provided_registry_and_local_bytes_only; provenance_authenticity_not_verified'
    return report


def formal_consumption_gate(data: dict, manifest: dict, *, allowed_root: Path) -> dict:
    """正式用途只做拒绝检查，永远不签发training_ready。"""
    report = audit_lineage(data, allowed_root=allowed_root, allow_fixtures=False)
    errors = []
    try:
        registry, _ = registry_structure(data)
        require(isinstance(manifest, dict), 'consumption_manifest:not_object')
        unit = manifest.get('count_unit')
        require(unit in ('frame', 'sample', 'episode'), 'unknown_count_unit')
        ids = manifest_ids(manifest, unit)
        require(ids, 'empty_consumption')
        # 先验证完整图，不能用子节点重标模式洗掉诊断祖先。
        require(report['E01_status'] == 'registered_bytes_checked', 'E01_not_verified')
        _, ancestors = resolve_ancestors(registry)
        for item in ids:
            episodes = ([item] if unit == 'episode' else
                        manifest.get('indexToEpisode', {}).get(item))
            string_list(episodes, 'indexToEpisode', False)
            require(all(e in registry for e in episodes), 'unresolved_consumption_episode')
            rows = [registry[e] for e in episodes]
            require(len({r['sourceSessionId'] for r in rows}) == 1, 'mixed_session_sample')
            for row in rows:
                require(row['split'] == 'train', 'non_train_consumption')
                require(row.get('dataKind') == 'captured_episode', 'synthetic_consumption')
                for aid in ancestors[row['episodeId']]:
                    ancestor = registry[aid]
                    expected = ('real_capture' if ancestor['sourceDomain'] == 'real'
                                else 'physical_simulation')
                    require(ancestor.get('mode') == expected, 'diagnostic_or_unknown_mode')
        require(report['E01_status'] == 'registered_bytes_checked', 'E01_not_verified')
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        errors.append(str(exc))
    return dict(status='blocked', training_ready=False, mode_rejections=errors,
                E01=report, reason='formal_training_authorization_not_provided_by_this_tool')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=['plan', 'audit', 'check-config', 'lineage', 'formal-gate'])
    parser.add_argument('input', type=Path)
    parser.add_argument('--allowed-root', type=Path)
    parser.add_argument('--allow-fixtures', action='store_true')
    args = parser.parse_args()
    try:
        data = strict_json(args.input.read_text())
        if args.operation in ('lineage', 'formal-gate'):
            require(args.allowed_root is not None, 'allowed_root_required')
            if args.operation == 'lineage':
                result = audit_lineage(data, allowed_root=args.allowed_root,
                                       allow_fixtures=args.allow_fixtures)
            else:
                result = formal_consumption_gate(data['lineage'], data['manifest'],
                                                 allowed_root=args.allowed_root)
        elif args.operation == 'plan':
            result = build_plan(**data)
        elif args.operation == 'audit':
            result = audit_consumption(**data)
        else:
            result = validate_config(data)
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        if args.operation == 'formal-gate':
            return 2
        if args.operation == 'lineage' and (result['E01_status'] == 'blocked'
                                           or result['E11_status'] == 'blocked'):
            return 2
        if args.operation == 'audit' and result['within_tolerance'] is False:
            return 2
        return 0
    except (ValueError, TypeError, KeyError, OSError) as exc:
        print('ERROR: ' + str(exc), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
