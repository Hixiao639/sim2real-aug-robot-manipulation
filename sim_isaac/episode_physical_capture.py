"""物理采集 v1 的纯标准库诊断归档；不运行仿真，不裁决物理成功。"""
import csv
import hashlib
import io
import json
import math
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = 'piper_physical_capture_v1'
FILES = {'metadata.json', 'result.json', 'plan.json', 'steps.jsonl',
         'commands.jsonl', 'trace.csv'}
OPTIONAL_DIAGNOSTICS = {'fullscene_inventory.json', 'fullscene_subscription.json',
                        'fullscene_events.jsonl', 'fullscene_steps.jsonl', 'actual_drive_evidence.json', 'contact_model_inventory.json', 'collision_geometry.json', 'finger_diagnostics.jsonl',
                        'contacts.jsonl', 'core_grasp_checkpoint.json'}
PHASES = ['approach', 'grasp', 'close', 'lift', 'hold', 'transfer',
          'align', 'place', 'open', 'retreat', 'settle']
DOFS = [f'joint{i}' for i in range(1, 9)]
UNITS = ['rad'] * 6 + ['m'] * 2
TCP_OFFSET_M = [0.0, 0.0, 0.1398]  # loading_acceptance.py 的实际腕坐标系偏移
F32_EPS = 2.0 ** -23
NUMERICAL = {'quaternion_norm_abs': 8 * F32_EPS, 'opening_abs_m': 1e-8,
             'clock_dt_abs_s': 1e-7, 'pose_reconstruction_abs_m': 1e-9,
             'csv_relative': 4 * F32_EPS, 'csv_absolute': 1e-10,
             'scope': 'float32采样/CSV十进制表示及double重算容差，不是物理成功门槛'}


def need(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def encode(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + '\n').encode()


def unique(pairs: list) -> dict:
    result = {}
    for key, value in pairs:
        need(key not in result, f'JSON重复键: {key}')
        result[key] = value
    return result


def finite_tree(value: object) -> None:
    if isinstance(value, float):
        need(math.isfinite(value), 'JSON非有限数值')
    elif isinstance(value, dict):
        for item in value.values():
            finite_tree(item)
    elif isinstance(value, list):
        for item in value:
            finite_tree(item)


def parse(data: bytes) -> object:
    value = json.loads(data, object_pairs_hook=unique)
    finite_tree(value)
    return value


def safe_file(folder: Path, name: str) -> bytes:
    need(isinstance(name, str) and Path(name).name == name
         and name not in ('.', '..') and '\\' not in name, 'manifest路径越界')
    path = folder / name
    need(not path.is_symlink() and path.resolve().parent == folder.resolve(), 'manifest路径越界或symlink')
    return path.read_bytes()


def load_files(folder: Path, expected_hash: str | None) -> tuple[dict, bool]:
    raw = safe_file(folder, 'raw_manifest.json')
    if expected_hash is not None:
        need(digest(raw) == expected_hash, 'raw_manifest外部hash不符')
    manifest = parse(raw)
    need(isinstance(manifest, dict), 'raw_manifest必须为对象')
    blobs = {'raw_manifest.json': raw}
    for name, expected in manifest.items():
        content = safe_file(folder, name)
        need(isinstance(expected, str) and re.fullmatch('[0-9a-f]{64}', expected), 'payload hash格式错误')
        need(digest(content) == expected, f'payload hash不符: {name}')
        blobs[name] = content
    need(FILES <= set(manifest) <= FILES | OPTIONAL_DIAGNOSTICS,
         'raw_manifest缺核心文件或包含未知附件')
    archived = (folder / 'physical_manifest.json').exists()
    if archived:
        archive_raw = safe_file(folder, 'physical_manifest.json')
        need(digest(archive_raw) == safe_file(folder, 'physical_manifest.sha256').decode().strip(), 'archive manifest hash不符')
        archive = parse(archive_raw)
        need(archive['schema'] == 'physical_diagnostic_archive_v1', 'archive schema不符')
        need(set(archive['files']) == set(blobs) | {'physical_report.json'}, 'archive文件清单不符')
        for name, expected in archive['files'].items():
            need(digest(safe_file(folder, name)) == expected, f'archive payload hash不符: {name}')
        need(archive['source_raw_manifest_sha256'] == digest(raw), 'archive来源manifest不符')
    pinned = expected_hash is not None or (archived and archive.get('source_manifest_externally_pinned') is True)
    return blobs, pinned


def present(doc: dict, field: str, missing: set, label: str) -> bool:
    if doc.get(field) is None:
        missing.add(label + ':' + field)
        return False
    return True


def vector(doc: dict, field: str, width: int, missing: set, label: str) -> list | None:
    if not present(doc, field, missing, label):
        return None
    values = doc[field]
    need(isinstance(values, list) and len(values) == width, f'{label}:{field}维度错误')
    need(all(type(v) in (float, int) and math.isfinite(v) for v in values), f'{label}:{field}非有限数值')
    return values


def string_list(doc: dict, field: str) -> list:
    value = doc.get(field, [])
    need(isinstance(value, list) and all(isinstance(v, str) for v in value), f'{field}必须为字符串列表')
    return value


def rotate(q: list, v: list, inverse: bool = False) -> list:
    norm = math.sqrt(sum(x*x for x in q))
    need(abs(norm-1) <= NUMERICAL['quaternion_norm_abs'], 'wxyz四元数范数错误')
    w, x, y, z = [a/norm for a in q]  # 与生产者Scipy Rotation归一化一致
    if inverse:
        x, y, z = -x, -y, -z
    matrix = [[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
              [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
              [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]]
    return [sum(a*b for a,b in zip(row, v)) for row in matrix]


def clock(row: dict, missing: set, label: str) -> tuple | None:
    available = [present(row, k, missing, label) for k in ('engine_step', 'engine_time_s')]
    if not all(available):
        return None
    step, stamp = row['engine_step'], row['engine_time_s']
    need(type(step) is int and step >= 0, f'{label}:engine_step错误')
    need(type(stamp) in (int, float) and math.isfinite(stamp) and stamp >= 0, f'{label}:engine_time_s错误')
    return step, stamp


def metadata_checks(meta: dict, result: dict, missing: set) -> None:
    need(meta.get('schema') == SCHEMA and meta.get('mode') == 'dynamic_contact', 'physical schema/mode错误')
    for field, expected in [('DOF_names', DOFS), ('state_units', UNITS),
                            ('quaternion_order', 'wxyz'),
                            ('object_motion_source', 'PhysX_dynamic_rigid_body'),
                            ('command_application_type', 'articulation_position_target'),
                            ('sample_order', 'post_world_step')]:
        if present(meta, field, missing, 'metadata'):
            need(meta[field] == expected, f'metadata:{field}不符')
    for doc, label in [(meta, 'metadata'), (result, 'result')]:
        if present(doc, 'common_config', missing, label):
            need(isinstance(doc['common_config'], dict), 'common_config必须为对象')
            # 必须匹配生产者默认空格；不能以紧凑canonical计算。
            raw = json.dumps(doc['common_config'], sort_keys=True, default=str, allow_nan=False).encode()
            need(digest(raw) == doc.get('common_config_sha256'), f'{label}:common_config摘要错误')
    fields = ['case_spec', 'common_config', 'common_config_sha256', 'controller_sha256',
              'scene_sha256', 'git', 'seed', 'seed_scope', 'physics_dt', 'steps']
    for field in fields:
        if field not in meta or field not in result:
            missing.add('meta_result:' + field)
        else:
            need(meta[field] == result[field], f'meta/result {field}不一致')
    if present(meta, 'status', missing, 'metadata') and present(result, 'outcome', missing, 'result'):
        need(meta['status'] == result['outcome'], 'case result/status不一致')
    if meta.get('source_kind') != 'isaac_runtime':
        missing.add('source_kind_not_isaac_runtime')
    for field in ['metrics', 'checks', 'physical_success']:
        if field not in result:
            missing.add('result:' + field)  # ERROR合法缺失，绝不回填原result


def command_checks(commands: list, missing: set) -> dict:
    by_id, previous = {}, None
    for command in commands:
        need(isinstance(command, dict), 'command必须为对象')
        ident = command.get('command_id')
        need(type(ident) is int and ident >= 0 and ident not in by_id, 'command_id重复或非法')
        by_id[ident] = command
        need(command.get('phase') in PHASES, 'command phase非法')
        if present(command, 'application', missing, 'command'):
            need(command['application'] == 'articulation_position_target', 'command application错误')
        vector(command, 'joint_position_target', 8, missing, 'command')
        now = clock(command, missing, 'command')
        if now is not None and previous is not None:
            need(now[0] > previous[0] and now[1] > previous[1], 'command时钟错序')
        previous = now
    return by_id


def pose_checks(row: dict, missing: set, maxima: dict) -> None:
    values = {}
    for field, width in [('state_joint_position',8), ('object_position_m',3),
                         ('tcp_world_m',3), ('wrist_world_position_m',3),
                         ('object_quaternion_wxyz',4), ('wrist_quaternion_wxyz',4),
                         ('object_relative_to_wrist_m',3), ('contact_force_norms_N',3)]:
        values[field] = vector(row, field, width, missing, 'step')
    for field in ['object_quaternion_wxyz', 'wrist_quaternion_wxyz']:
        if values[field] is not None:
            rotate(values[field], [0,0,0])
            maxima['quaternion_norm_error'] = max(maxima['quaternion_norm_error'], abs(math.sqrt(sum(x*x for x in values[field]))-1))
    q, wrist, tcp = (values[k] for k in ['wrist_quaternion_wxyz','wrist_world_position_m','tcp_world_m'])
    if all(v is not None for v in [q, wrist, tcp]):
        expected = [a+b for a,b in zip(wrist, rotate(q, TCP_OFFSET_M))]
        error = math.dist(expected, tcp)
        need(error <= NUMERICAL['pose_reconstruction_abs_m'], '实际wrist重算TCP不符')
        maxima['tcp_error_m'] = max(maxima['tcp_error_m'], error)
    obj, rel = values['object_position_m'], values['object_relative_to_wrist_m']
    if all(v is not None for v in [q, tcp, obj, rel]):
        expected = rotate(q, [a-b for a,b in zip(obj,tcp)], inverse=True)
        error = math.dist(expected, rel)
        need(error <= NUMERICAL['pose_reconstruction_abs_m'], '实际wrist重算relative不符')
        maxima['relative_error_m'] = max(maxima['relative_error_m'], error)
    state = values['state_joint_position']
    if present(row, 'opening_m', missing, 'step'):
        opening = row['opening_m']
        need(type(opening) in (float,int) and math.isfinite(opening), 'opening非法')
        if state is not None:
            error = abs(opening-(state[6]-state[7]))
            need(error <= NUMERICAL['opening_abs_m'], 'float32 opening不符')
            maxima['opening_error_m'] = max(maxima['opening_error_m'], error)
    force = values['contact_force_norms_N']
    if force is not None:
        need(all(x >= 0 for x in force), 'contact norm不能为负')


def step_checks(steps: list, commands: dict, meta: dict, missing: set) -> dict:
    maxima = dict.fromkeys(['dt_error_s','quaternion_norm_error','tcp_error_m','relative_error_m','opening_error_m'], 0.0)
    previous, phases, used = None, [], set()
    dt = meta.get('physics_dt')
    if dt is None:
        missing.add('metadata:physics_dt')
    else:
        need(type(dt) in (float,int) and math.isfinite(dt) and dt > 0, 'physics_dt非法')
    common = meta.get('common_config', {})
    for i, row in enumerate(steps):
        need(isinstance(row, dict), 'step必须为对象')
        need(type(row.get('episode_step')) is int and row['episode_step']==i, 'episode_step错序')
        need(row.get('schema')==SCHEMA and row.get('mode')=='dynamic_contact', 'step schema/mode错误')
        ident = row.get('command_id')
        need(type(ident) is int and ident in commands, '悬空command引用')
        used.add(ident)
        command = commands[ident]
        need(row.get('phase')==command['phase'], 'command/state phase不一致')
        phase = row['phase']
        if not phases or phases[-1] != phase:
            need(not phases or PHASES.index(phase)>PHASES.index(phases[-1]), 'phase错序')
            phases.append(phase)
        if present(row, 'sample_order', missing, 'step'):
            need(row['sample_order']=='post_world_step', 'sample_order错误')
        if present(row, 'object_motion_source', missing, 'step'):
            need(row['object_motion_source']=='PhysX_RigidPrim_get_world_poses', 'object_motion_source错误')
        now, before = clock(row, missing, 'step'), clock(command, missing, 'command')
        if now is not None and before is not None:
            need(now[0]==before[0]+1 and now[1]>before[1], 'pre-command/post-state时钟错误')
            if dt is not None:
                error=abs(now[1]-before[1]-dt)
                need(error<=NUMERICAL['clock_dt_abs_s'], 'command/state dt错误')
                maxima['dt_error_s']=max(maxima['dt_error_s'],error)
        if previous is not None:
            if now is not None:
                need(now[0]==previous[0]+1 and now[1]>previous[1], 'step时钟错序')
            if before is not None:
                need(before==previous, '相邻post/pre时钟映射错误')
        previous=now
        pose_checks(row, missing, maxima)
        if present(row, 'contact_filter_order', missing, 'step'):
            order=row['contact_filter_order']
            if common.get('arm_path') and common.get('support_path'):
                stem=common['arm_path']+'/Geometry/base_link/Link1/Link2/Link3/Link4/Link5/Link6/'
                need(order==[stem+'Link7',stem+'Link8',common['support_path']], 'contact_filter_order不符')
            else:
                missing.add('contact_filter_source_config')
        missing.update(string_list(row, 'missing'))
        for field in ['joint_effort','unexpected_collisions','camera']:
            if row.get(field) is None:
                missing.add(field)
    if used != set(commands):
        missing.add('commands_without_post_state')  # 异常可能发生在发command之后
    missing.update('unfinished_phase:'+phase for phase in PHASES if phase not in phases)
    return {'phases':phases,'phase_counts':dict(Counter(r['phase'] for r in steps)), 'max_numerical_errors':maxima}


def trace_check(data: bytes, steps: list, missing: set, allow_prefix: bool) -> None:
    reader=csv.DictReader(io.StringIO(data.decode()))
    rows=list(reader)
    need(len(rows)<=len(steps), 'trace长于steps')
    if len(rows)<len(steps):
        need(allow_prefix, '完整源trace/steps长度不符')
        missing.add(f'trace_prefix_coverage:{len(rows)}/{len(steps)}')
    groups=[('object_position_m',['x','y','z']),('object_quaternion_wxyz',['qw','qx','qy','qz']),
            ('tcp_world_m',['tcp_x','tcp_y','tcp_z']),('object_relative_to_wrist_m',['rel_x','rel_y','rel_z']),
            ('contact_force_norms_N',['left_N','right_N','seat_N']),('state_joint_position',DOFS[:6])]
    for row, step in zip(rows,steps):
        need(None not in row and None not in row.values(), 'trace列数错误')
        need(row.get('phase')==step['phase'], 'trace phase不符')
        for key,value in row.items():
            if key!='phase': need(math.isfinite(float(value)), 'trace非有限数值')
        for field, columns in groups:
            if step.get(field) is None:
                continue
            for column, expected in zip(columns,step[field]):
                if column not in row:
                    missing.add('trace:'+column)
                else:
                    need(math.isclose(float(row[column]),expected,rel_tol=NUMERICAL['csv_relative'],abs_tol=NUMERICAL['csv_absolute']), 'trace数值不符:'+column)
        if step.get('opening_m') is not None and 'opening_m' in row:
            need(math.isclose(float(row['opening_m']),step['opening_m'],rel_tol=NUMERICAL['csv_relative'],abs_tol=NUMERICAL['csv_absolute']), 'trace opening不符')


def contact_array(value: object, rows: int, width: int, label: str) -> None:
    need(isinstance(value, list) and len(value) == rows, label + ':slice/count不符')
    for entry in value:
        need(isinstance(entry, list) and len(entry) == width, label + ':buffer宽度不符')
        need(all(type(v) in (int, float) and math.isfinite(v) for v in entry), label + ':非有限数值')


def contact_buffer_check(buffer: dict, friction: bool, missing: set) -> dict:
    """只消费已裁剪的有效slot；normal为有符号标量，不施加norm非负规则。"""
    need(isinstance(buffer, dict), 'contact buffer必须为对象')
    capacity, pairs = buffer.get('buffer_capacity'), buffer.get('pairs')
    need(type(capacity) is int and capacity >= 0 and isinstance(pairs, list), 'contact capacity/pairs错误')
    pair_shape = buffer.get('pair_index_shape')
    if pair_shape is None:
        missing.add('contacts:pair_index_shape_missing')
    else:
        need(isinstance(pair_shape,list) and len(pair_shape)==2 and
             all(type(v) is int and v>=0 for v in pair_shape) and pair_shape[1]==3,
             'contact pair_index_shape错误')
    widths = {'tangent_force_N':3, 'point_m':3} if friction else {
        'normal_force_N':1, 'point_m':3, 'normal':3, 'separation_m':1}
    indices, occupied, total, zero = set(), set(), 0, 0
    for pair in pairs:
        need(isinstance(pair, dict), 'contact pair必须为对象')
        shape, filt, count, start = (pair.get(k) for k in ['shape_index','filter_index','count','start'])
        need(all(type(v) is int for v in [shape,filt,count,start]), 'contact索引必须为整数')
        need(shape >= 0 and 0 <= filt < 3 and count >= 0, 'contact pair索引/count错误')
        need((shape,filt) not in indices, 'contact pair重复')
        indices.add((shape,filt))
        if count:
            need(start >= 0 and start+count <= capacity, 'contact buffer越界')
            slots = set(range(start,start+count))
            need(not occupied & slots, 'contact有效slice重叠')
            occupied.update(slots)
        else:
            zero += 1  # count=0时start可为API sentinel；保留原值，不解引用。
        for key,width in widths.items(): contact_array(pair.get(key),count,width,key)
        total += count
    if pair_shape is not None:
        need(indices == {(s,f) for s in range(pair_shape[0]) for f in range(pair_shape[1])}, 'contact pair_index_shape覆盖不符')
    elif indices:
        need(indices == {(s,f) for s in range(max(s for s,f in indices)+1) for f in range(3)}, 'contact pair索引矩形覆盖不符')
    reached = buffer.get('capacity_reached')
    need(type(reached) is bool and reached == (total >= capacity), 'capacity_reached与count不符')
    if reached: missing.add('contacts:capacity_reached_possible_truncation')
    missing.add('contacts:shape_identity_and_frame_sign_unvalidated')
    return {'used_count':total,'zero_count_pairs':zero,'buffer_capacity':capacity,
            'pair_index_shape':pair_shape,'shape_prim_identity':'unknown',
            'capacity_reached':reached,'capture_complete_certified':False}


def contact_value(row: dict, field: str, missing: set) -> bool:
    if row.get(field) is None:
        missing.add('contacts:'+field)
        if not row.get('missing',{}).get(field): missing.add('contacts:missing_reason_absent:'+field)
        return False
    return True


def contact_values_check(row: dict, step: dict | None, command: dict | None,
                         missing: set) -> dict:
    streams = {}
    for key,friction in [('normal_contacts',False),('friction_contacts',True)]:
        if contact_value(row,key,missing): streams[key] = contact_buffer_check(row[key],friction,missing)
    if contact_value(row,'contact_matrix_N',missing):
        contact_array(row['contact_matrix_N'],3,3,'contact_matrix_N')
        if step is not None and step.get('contact_force_norms_N') is not None:
            for v,expected in zip(row['contact_matrix_N'],step['contact_force_norms_N']):
                need(math.isclose(math.sqrt(sum(x*x for x in v)),expected,rel_tol=8*F32_EPS,abs_tol=1e-7), 'contact matrix/norm不符')
    specs = [('object_position_m',3),('object_quaternion_wxyz',4),
             ('object_velocity_m_s_rad_s',6),('measured_joint_efforts_Nm6_N2',8),
             ('applied_joint_position_target',8)]
    for key,width in specs:
        if not contact_value(row,key,missing): continue
        values = vector(row,key,width,missing,'contacts')
        if key=='object_quaternion_wxyz': rotate(values,[0,0,0])
        if step is not None and key in ('object_position_m','object_quaternion_wxyz') and step.get(key) is not None:
            need(all(abs(a-b)<=1e-9 for a,b in zip(values,step[key])), 'contact object pose与step冲突')
        if key=='applied_joint_position_target' and command is not None and command.get('joint_position_target') is not None:
            need(all(math.isclose(a,b,rel_tol=8*F32_EPS,abs_tol=1e-7) for a,b in zip(values,command['joint_position_target'])), 'contact applied target与command冲突')
    for finger in ['Link7','Link8']:
        if not contact_value(row,finger,missing): continue
        body=row[finger];need(isinstance(body,dict),'finger sample必须为对象')
        for key,width in [('position_m',3),('quaternion_wxyz',4),('velocity_m_s_rad_s',6)]:
            values=vector(body,key,width,missing,'contacts:'+finger)
            if key=='quaternion_wxyz' and values is not None: rotate(values,[0,0,0])
    return streams


def contacts_check(rows: list, steps: list, commands: dict, meta: dict,
                   missing: set) -> dict:
    seen_ep, seen_engine, joined, unmatched, streams = set(), set(), [], [], []
    previous_ep = -1
    for index,row in enumerate(rows):
        need(isinstance(row,dict) and row.get('schema')=='piper_contact_diagnostics_v1', 'contacts未知schema')
        reasons=row.get('missing',{})
        need(isinstance(reasons,dict) and all(isinstance(k,str) and isinstance(v,str) for k,v in reasons.items()), 'contacts missing理由格式错误')
        ep=row.get('episode_step');now=clock(row,missing,'contacts')
        if ep is not None:
            need(type(ep) is int and ep >= 0 and ep not in seen_ep, 'contacts episode_step重复或非法')
            need(ep > previous_ep,'contacts episode_step错序')
            seen_ep.add(ep);previous_ep=ep
        else: missing.add('contacts:episode_step')
        if now is not None:
            need(now[0] not in seen_engine,'contacts engine_step重复')
            seen_engine.add(now[0])
        for field in ['phase','sample_order','dt_s','filter_order']:
            contact_value(row,field,missing)
        if row.get('sample_order') is not None: need(row['sample_order']=='post_world_step','contacts采样顺序错误')
        if row.get('phase') is not None: need(row['phase'] in PHASES,'contacts phase错误')
        dt=row.get('dt_s')
        if dt is not None:
            need(type(dt) in (int,float) and math.isfinite(dt) and dt>0,'contacts dt错误')
            if meta.get('physics_dt') is not None: need(abs(dt-meta['physics_dt'])<=1e-12,'contacts dt绑定错误')
        step,command=None,None
        if ep is not None and ep < len(steps):
            step=steps[ep]
            command_id=step.get('command_id')
            if command_id is None:
                missing.add('contacts:canonical_command_reference_missing')
            else:
                need(type(command_id) is int and command_id in commands, 'contacts悬空command引用')
                command=commands[command_id]
            for field in ['engine_step','engine_time_s','phase']:
                if row.get(field) is not None and step.get(field) is not None:
                    need(row[field]==step[field], 'contacts/step引用冲突:'+field)
            if row.get('filter_order') is not None and step.get('contact_filter_order') is not None:
                need(row['filter_order']==step['contact_filter_order'],'contacts filter_order冲突')
            if now is not None and row.get('phase') is not None and clock(step,missing,'step') is not None and command is not None:
                joined.append(ep)
            else: unmatched.append({'row':index,'episode_step':ep,'reason':'missing_join_or_command_fields'})
        elif ep is not None:
            need(ep==len(steps) and index==len(rows)-1 and meta.get('complete') is not True,
                 'contacts悬空引用不是合法末端孤行')
            if steps and now is not None and steps[-1].get('engine_step') is not None:
                need(now[0]==steps[-1]['engine_step']+1,'contacts末条engine_step冲突')
                if steps[-1].get('engine_time_s') is not None:
                    need(now[1]>steps[-1]['engine_time_s'],'contacts末条时间错序')
                    if dt is not None: need(abs(now[1]-steps[-1]['engine_time_s']-dt)<=NUMERICAL['clock_dt_abs_s'],'contacts末条dt冲突')
            unmatched.append({'row':index,'episode_step':ep,'engine_step':row.get('engine_step'),
                              'engine_time_s':row.get('engine_time_s'),'phase':row.get('phase'),'reason':'terminal_contact_before_canonical_step'})
        else: unmatched.append({'row':index,'episode_step':None,'reason':'missing_join_fields'})
        streams.append(contact_values_check(row,step,command,missing))
    uncovered=sorted(set(range(len(steps)))-set(joined))
    if uncovered: missing.add('contacts:canonical_steps_without_joined_detail')
    if unmatched: missing.add('contacts:unmatched_rows_partial')
    missing.update(['contacts:force_frame_sign_unknown','contacts:velocity_frame_unknown',
                    'contacts:full_scene_collision_not_observed','contacts:force_balance_not_certified'])
    return {'rows':len(rows),'joined_episode_steps':joined,'unmatched':unmatched,
            'canonical_steps_without_joined_detail':uncovered,'streams':streams,
            'frame_sign_status':'unknown','physical_causality_claimed':False}


def checkpoint_check(checkpoint: dict, steps: list, meta: dict, missing: set) -> dict:
    need(isinstance(checkpoint,dict),'checkpoint必须为对象')
    need(checkpoint.get('schema') in (None,'piper_core_grasp_checkpoint_v1'),'checkpoint未知schema')
    if checkpoint.get('schema') is None: missing.add('checkpoint:schema_unversioned')
    if checkpoint.get('config_sha256') is None or meta.get('config_sha256') is None:
        missing.add('checkpoint:config_sha256')
    else: need(checkpoint['config_sha256']==meta['config_sha256'],'checkpoint config_sha256绑定错误')
    missing.add('checkpoint:metrics_not_independently_recomputed')
    source=checkpoint.get('source')
    if source is None:
        missing.add('checkpoint:source');return {'binding':'partial','full_success_certified':False}
    need(isinstance(source,dict),'checkpoint source必须为对象')
    checked=[]
    for key,expected in [('controller_sha256',meta.get('controller_sha256')),
                         ('window','close endpoint and every lift/hold post-step'),('dt_s',meta.get('physics_dt'))]:
        if source.get(key) is None or expected is None: missing.add('checkpoint:'+key)
        else:
            need(source[key]==expected,'checkpoint绑定不符:'+key);checked.append(key)
    count=source.get('sample_count');hold=[i for i,s in enumerate(steps) if s['phase']=='hold']
    if count is None or not hold: missing.add('checkpoint:sample_window_missing')
    else:
        need(type(count) is int and count==hold[-1]+1,'checkpoint sample_count/window不符')
        need(all(s['phase'] in PHASES[:5] for s in steps[:count]),'checkpoint window phase不符')
        checked.append('sample_count')
    thresholds=source.get('thresholds')
    if thresholds is None: missing.add('checkpoint:thresholds')
    else:
        need(isinstance(thresholds,dict),'checkpoint thresholds格式错误')
        for key in ['contact_min_N','lift_mm','hold_s','slip_mm','opening_tolerance_mm']:
            if key not in thresholds or key not in meta.get('common_config',{}): missing.add('checkpoint:threshold:'+key)
            else: need(thresholds[key]==meta['common_config'][key],'checkpoint threshold绑定不符:'+key)
        checked.append('thresholds')
    checks=checkpoint.get('checks')
    if checks is None: missing.add('checkpoint:checks')
    else:
        need(isinstance(checks,dict) and checks and all(type(v) is bool for v in checks.values()),'checkpoint checks格式错误')
        expected='GRASP_CHECKPOINT_PASS' if all(checks.values()) else 'FAIL'
        need(checkpoint.get('outcome')==expected,'checkpoint outcome/checks冲突')
        need(checkpoint.get('failure_reasons')==[k for k,v in checks.items() if not v],'checkpoint failure_reasons冲突')
    close=[i for i,s in enumerate(steps) if s['phase']=='close']
    carry=[i for i,s in enumerate(steps) if s['phase'] in ('lift','hold')]
    if not close or not any(s['phase']=='lift' for s in steps) or not hold:
        missing.add('checkpoint:required_window_phases_missing')
    return {'checked_source_bindings':checked,'original_outcome':checkpoint.get('outcome'),
            'source_prefix_episode_steps':list(range(count)) if type(count) is int and 0<=count<=len(steps) else None,
            'window_episode_steps':([close[-1]]+carry) if close and carry else None,
            'metrics_recomputed':False,'full_success_certified':False}


def audit_schema(doc: dict, expected: str, label: str) -> None:
    need(isinstance(doc, dict), label + ':必须为对象')
    need(doc.get('schema') == expected, label + ':未知schema')


def audit_count(doc: dict, key: str, missing: set, label: str) -> int | None:
    if not present(doc, key, missing, label):
        return None
    value = doc[key]
    need(type(value) is int and value >= 0, label + ':' + key + '计数错误')
    return value


def audit_clock(row: dict, reference: dict, pairs: list, missing: set) -> None:
    for key, refkey in pairs:
        if not present(row, key, missing, 'fullscene_clock'):
            continue
        value = row[key]
        if key.endswith('step'):
            need(type(value) is int and value >= 0, 'fullscene clock step错误')
        else:
            need(type(value) in (int, float) and value >= 0, 'fullscene clock time错误')
        other = reference.get(refkey)
        if other is None:
            missing.add('fullscene:reference_clock_missing')
        elif key.endswith('step'):
            need(value == other, 'fullscene clock step冲突')
        else:
            need(abs(value-other) <= NUMERICAL['clock_dt_abs_s'], 'fullscene clock time冲突')


def audit_event(event: dict, missing: set) -> None:
    need(isinstance(event, dict), 'fullscene event必须为对象')
    reasons = event.get('missing', {})
    need(isinstance(reasons, dict), 'fullscene event missing必须为对象')
    raw = event.get('raw_identity', {})
    need(isinstance(raw, dict), 'fullscene raw_identity必须为对象')
    for key in ('actor0', 'actor1', 'collider0', 'collider1'):
        value = event.get(key)
        if value is None:
            missing.add('fullscene:unknown_identity:' + key)
        else:
            need(isinstance(value, str) and value.startswith('/') and value != '/', 'fullscene decoded path错误')
        if key not in raw:
            missing.add('fullscene:raw_identity_missing:' + key)
    need(isinstance(event.get('event_type'), str), 'fullscene eventtype缺失')
    for key in reasons:
        missing.add('fullscene:event_missing:' + key)
    start = event.get('contact_data_offset')
    if start is None:
        missing.add('fullscene:contact_data_offset')
    else:
        need(type(start) is int, 'fullscene contact offset类型错误')
    count = audit_count(event, 'num_contact_data', missing, 'fullscene')
    capacity = audit_count(event, 'buffer_capacity', missing, 'fullscene')
    if None not in (start, count, capacity):
        lost_empty = count == 0 and event.get('event_name') == 'CONTACT_LOST'
        need(lost_empty or (start >= 0 and start+count <= capacity), 'fullscene contact segment越界')
    points = event.get('contacts')
    if points is None:
        missing.add('fullscene:contact_payload_missing')
        return
    need(isinstance(points, list), 'fullscene contacts必须为列表')
    if count is not None:
        need(len(points) == count, 'fullscene contacts计数不符')
    for point in points:
        need(isinstance(point, dict), 'fullscene point必须为对象')
        for key in ('position', 'normal', 'impulse_N_s'):
            vector(point, key, 3, missing, 'fullscene_point')
        if present(point, 'separation_m', missing, 'fullscene_point'):
            need(type(point['separation_m']) in (int, float), 'fullscene separation错误')


def audit_drive(doc: dict, missing: set) -> None:
    audit_schema(doc, 'piper_actual_drive_evidence_v1', 'actual_drive')
    need(isinstance(doc.get('missing', {}), dict), 'actual_drive missing必须为对象')
    missing.update('actual_drive:source_missing:' + str(k) for k in doc.get('missing', {}))
    vector(doc, 'max_efforts', 8, missing, 'actual_drive')
    if present(doc, 'gains', missing, 'actual_drive'):
        need(isinstance(doc['gains'], list) and len(doc['gains']) == 2, 'actual_drive gains维度错误')
        for row in doc['gains']:
            vector({'row': row}, 'row', 8, missing, 'actual_drive_gains')
    authored = doc.get('authored_drives')
    if authored is None:
        missing.add('actual_drive:authored_missing')
    else:
        need(isinstance(authored, dict), 'authored_drives必须为对象')
        for attrs in authored.values():
            need(isinstance(attrs, dict), 'authored drive必须为对象')
            for value in attrs.values():
                need(value is None or type(value) in (int, float), 'authored drive数值错误')
                if value is None:
                    missing.add('actual_drive:authored_null')
    missing.add('actual_drive:not_measured_motor_torque')


def fullscene_check(blobs: dict, steps: list, commands: dict, meta: dict,
                    missing: set) -> tuple[dict, dict] | tuple[None, None]:
    names = {'fullscene_inventory.json', 'fullscene_subscription.json',
             'fullscene_events.jsonl', 'fullscene_steps.jsonl', 'actual_drive_evidence.json'}
    found = names & set(blobs)
    if not found:
        return None, None
    documents = {n: ([parse(line) for line in blobs[n].splitlines()]
                    if n.endswith('.jsonl') else parse(blobs[n])) for n in found}
    missing.update('fullscene:attachment_missing:' + n for n in names-found)
    inventory = documents.get('fullscene_inventory.json')
    if inventory is not None:
        audit_schema(inventory, 'piper_fullscene_contact_inventory_v1', 'fullscene_inventory')
        for key in ('actors', 'shapes', 'articulations'):
            need(isinstance(inventory.get(key), list), 'fullscene inventory列表缺失')
            for row in inventory[key]:
                need(isinstance(row, dict), 'fullscene inventory条目错误')
        need(isinstance(inventory.get('missing', {}), dict), 'inventory missing必须为对象')
        missing.update('fullscene:inventory_missing:' + str(k) for k in inventory.get('missing', {}))
        for actor in inventory['actors']:
            threshold = actor.get('report_threshold_readback')
            if threshold is None:
                missing.add('fullscene:report_threshold_readback_unknown')
            else:
                need(type(threshold) in (int, float), 'report threshold类型错误')
                if threshold != 0:
                    missing.add('fullscene:report_threshold_nonzero')
        for shape in inventory['shapes']:
            enabled = shape.get('enabled')
            need(enabled is None or type(enabled) is bool, 'shape enabled类型错误')
            if enabled is None:
                missing.add('fullscene:shape_enabled_unknown')
            if shape.get('rigid_actor') is None:
                missing.add('fullscene:shape_rigid_actor_unknown_or_static')
        for row in inventory['articulations']:
            need(row.get('enabled_self_collisions') is None or type(row['enabled_self_collisions']) is bool,
                 'fullscene selfCollision类型错误')
            if row.get('enabled_self_collisions') is not True:
                missing.add('fullscene:self_collision_disabled_or_unknown')
    subscription = documents.get('fullscene_subscription.json')
    if subscription is not None:
        need(isinstance(subscription, dict), 'fullscene subscription必须为对象')
        # 生产者当前无schema字段；若提供版本则必须是明确支持版本。
        if 'schema' in subscription:
            audit_schema(subscription, 'piper_fullscene_subscription_v1', 'subscription')
        need(type(subscription.get('subscription_created')) is bool, 'subscription_created类型错误')
        if not subscription['subscription_created']:
            missing.add('fullscene:subscription_not_created')
        if present(subscription, 'dt_s', missing, 'subscription'):
            need(type(subscription['dt_s']) in (int, float) and subscription['dt_s'] > 0, 'subscription dt错误')
            if meta.get('physics_dt') is not None:
                need(abs(subscription['dt_s']-meta['physics_dt']) <= NUMERICAL['clock_dt_abs_s'], 'subscription dt冲突')
    if 'actual_drive_evidence.json' in documents:
        audit_drive(documents['actual_drive_evidence.json'], missing)
    coverage = documents.get('fullscene_steps.jsonl', [])
    events = documents.get('fullscene_events.jsonl', [])
    by_ep, joined, orphan = {}, [], []
    for row in coverage:
        audit_schema(row, 'piper_fullscene_step_coverage_v1', 'fullscene_steps')
        ep = row.get('episode_step')
        need(type(ep) is int and 0 <= ep <= len(steps), 'fullscene episode_step越界')
        need(ep not in by_ep, 'fullscene重复coverage')
        need(not by_ep or ep > max(by_ep), 'fullscene coverage时间顺序错误')
        by_ep[ep] = row
        audit_clock(row, row, [(k, k) for k in ('pre_engine_step', 'pre_engine_time_s', 'post_engine_step', 'post_engine_time_s')], missing)
        audit_count(row, 'callback_count', missing, 'coverage')
        audit_count(row, 'event_count', missing, 'coverage')
        if row.get('missing'):
            missing.add('fullscene:callback_or_coverage_missing')
        if row.get('subscription_held') is not True:
            missing.add('fullscene:subscription_not_held')
        if ep == len(steps):
            orphan.append(ep)
            missing.add('fullscene:unmatched_tail')
        else:
            state = steps[ep]
            need(row.get('phase') == state['phase'], 'fullscene phase冲突')
            audit_clock(row, state, [('post_engine_step', 'engine_step'), ('post_engine_time_s', 'engine_time_s')], missing)
            command = commands.get(state.get('command_id'), {})
            audit_clock(row, command, [('pre_engine_step', 'engine_step'), ('pre_engine_time_s', 'engine_time_s')], missing)
            joined.append(ep)
        for key in ('step', 'time_s'):
            pre, post = row.get('pre_engine_'+key), row.get('post_engine_'+key)
            if pre is not None and post is not None:
                need(post > pre, 'fullscene pre/post clock顺序错误')
    counts, totals, initial, event_orphan = Counter(), Counter(), 0, []
    previous_ep = -1
    previous_monotonic = None
    for callback in events:
        audit_schema(callback, 'piper_fullscene_contact_event_v1', 'fullscene_events')
        need(isinstance(callback.get('missing', {}), dict), 'callback missing必须为对象')
        missing.update('fullscene:callback_source_missing:' + str(k) for k in callback.get('missing', {}))
        monotonic = callback.get('real_monotonic_s')
        if monotonic is None:
            missing.add('fullscene:callback_monotonic_missing')
        else:
            need(type(monotonic) in (int, float) and monotonic >= 0, 'fullscene monotonic错误')
            if previous_monotonic is not None:
                need(monotonic >= previous_monotonic, 'fullscene monotonic时间错序')
            previous_monotonic = monotonic
        if callback.get('wall_utc') is None:
            missing.add('fullscene:callback_wall_utc_missing')
        context = callback.get('context')
        need(isinstance(context, dict), 'fullscene context缺失')
        ep = context.get('episode_step')
        if ep is None:
            need(context.get('phase') == 'initialization', 'null episode_step仅限initialization')
            initial += 1
            missing.add('fullscene:initialization_unjoined')
        else:
            need(type(ep) is int and 0 <= ep <= len(steps) and ep >= previous_ep, 'fullscene callback引用/顺序错误')
            previous_ep = ep
            audit_clock(context, context, [(k, k) for k in ('pre_engine_step', 'pre_engine_time_s')], missing)
            reference = by_ep.get(ep)
            if reference is None:
                event_orphan.append(ep)
                missing.add('fullscene:callback_without_coverage')
                if ep < len(steps):
                    need(context.get('phase') == steps[ep]['phase'], 'fullscene callback phase冲突')
                    command = commands.get(steps[ep].get('command_id'), {})
                    audit_clock(context, command, [('pre_engine_step', 'engine_step'), ('pre_engine_time_s', 'engine_time_s')], missing)
            else:
                need(context.get('phase') == reference.get('phase'), 'fullscene callback phase冲突')
                audit_clock(context, reference, [('pre_engine_step', 'pre_engine_step'), ('pre_engine_time_s', 'pre_engine_time_s')], missing)
            counts[ep] += 1
        count = audit_count(callback, 'header_count', missing, 'callback')
        items = callback.get('events')
        if items is None:
            missing.add('fullscene:callback_payload_missing')
        else:
            need(isinstance(items, list), 'fullscene events必须为列表')
            if count is not None:
                need(len(items) == count, 'fullscene header_count不符')
            if ep is not None:
                totals[ep] += len(items)
            for item in items:
                audit_event(item, missing)
    if 'fullscene_events.jsonl' in documents:
        for ep, row in by_ep.items():
            for key, value in [('callback_count', counts[ep]), ('event_count', totals[ep])]:
                if row.get(key) is not None:
                    need(row[key] == value, 'fullscene callback/event计数不符')
    uncovered = sorted(set(range(len(steps)))-set(joined))
    if uncovered:
        missing.add('fullscene:steps_without_coverage')
    missing.update(['fullscene:zero_callbacks_not_collision_clearance', 'fullscene:frame_sign_unvalidated',
                    'fullscene:collision_semantics_unvalidated'])
    return documents, {'joined_episode_steps': joined, 'unmatched_tail': orphan,
                       'callback_without_coverage': event_orphan, 'initialization_callbacks': initial,
                       'steps_without_coverage': uncovered, 'impulse_units': 'N*s; not converted to force',
                       'collision_clearance_certified': False, 'motor_torque_certified': False}


def inspect(blobs: dict, pinned: bool) -> dict:
    meta, result, plan = (parse(blobs[n]) for n in ['metadata.json','result.json','plan.json'])
    need(all(isinstance(x,dict) for x in [meta,result,plan]), 'metadata/result/plan必须为对象')
    commands, steps = ([parse(line) for line in blobs[n].splitlines()] for n in ['commands.jsonl','steps.jsonl'])
    missing = set(string_list(meta,'missing'))
    attachments = {name: {'sha256': digest(blobs[name]), 'bytes': len(blobs[name]),
                         'validation': 'byte-preserved diagnostic; semantics unvalidated'}
                   for name in sorted(OPTIONAL_DIAGNOSTICS & set(blobs))}
    if 'contact_model_inventory.json' in blobs:
        inventory = parse(blobs['contact_model_inventory.json'])
        need(isinstance(inventory, dict), 'contact_model_inventory必须为JSON对象')
        # 保留模型身份声明；字节摘要不等于配置摘要，不认证运行时碰撞/CAD。
        attachments['contact_model_inventory.json']['original_json'] = inventory
    if attachments:
        missing.add('diagnostic_attachment_semantics_unvalidated')
    missing.update(['runtime_capture_validation','asset_dependency_hash_closure','camera_calibration_unvalidated'])
    if not pinned: missing.add('raw_manifest_external_binding_missing')
    metadata_checks(meta,result,missing)
    for doc in [meta,result]:
        if doc.get('steps') is None: missing.add('steps_count_missing')
        else: need(type(doc['steps']) is int and doc['steps']==len(steps), 'steps计数不符')
    by_id=command_checks(commands,missing)
    sequence=step_checks(steps,by_id,meta,missing)
    contacts = [parse(line) for line in blobs['contacts.jsonl'].splitlines()] if 'contacts.jsonl' in blobs else None
    contact_report = contacts_check(contacts,steps,by_id,meta,missing) if contacts is not None else None
    checkpoint = parse(blobs['core_grasp_checkpoint.json']) if 'core_grasp_checkpoint.json' in blobs else None
    checkpoint_report = checkpoint_check(checkpoint,steps,meta,missing) if checkpoint is not None else None
    trace_check(blobs['trace.csv'],steps,missing,
                meta.get('complete') is False or result.get('outcome') in ('ERROR','PARTIAL','STARTING'))
    if result.get('outcome')=='ERROR': missing.add('source_ERROR:'+str(result.get('error','missing_error_reason')))
    if meta.get('complete') is not True: missing.add('source_declared_incomplete')
    fullscene, fullscene_report = fullscene_check(blobs,steps,by_id,meta,missing)
    report={'valid':True,'readable_partial':True,'complete':False,'classification':'physical_partial_failed' if result.get('outcome')=='ERROR' else 'physical_diagnostic',
            'source_kind':meta.get('source_kind'),'schema':meta['schema'],'mode':meta['mode'],
            'source_status':meta.get('status'),'source_error':result.get('error'),
            'source_physical_success':result.get('physical_success'),'source_physical_success_present':'physical_success' in result,
            'case':meta.get('case_spec',{}).get('case'),'steps':len(steps),'commands':len(commands),
            'source_raw_manifest_sha256':digest(blobs['raw_manifest.json']),
            'missing_or_unvalidated':sorted(missing),'metadata_missing_original':meta.get('missing'),
            'command_application_type':meta.get('command_application_type'),
            'contact_semantics':'left/right/support force-vector norms N; not joint effort, signed normal force or full-scene collision clearance',
            'relative_semantics':'R(wrist)^T*(object_world-tcp_world); TCP=wrist_world+R(wrist)*[0,0,0.1398]',
            'numeric_tolerances':NUMERICAL,'sequence':sequence,
            'diagnostic_attachments':attachments,
            'contacts_validation':contact_report,'checkpoint_validation':checkpoint_report,
            **({'fullscene_validation':fullscene_report} if fullscene is not None else {}),
            'training_ready':False,'physical_success':None}
    return {'metadata':meta,'result':result,'plan':plan,'commands':commands,'steps':steps,
            'contacts':contacts,'core_grasp_checkpoint':checkpoint,
            **({'fullscene_attachments':fullscene} if fullscene is not None else {}),
            'report':report,'file_hashes':{n:digest(b) for n,b in blobs.items()}}


def read_physical(folder: Path, require_complete: bool = False,
                  manifest_sha256: str | None = None) -> dict:
    blobs,pinned=load_files(Path(folder),manifest_sha256)
    data=inspect(blobs,pinned)
    if require_complete:
        raise ValueError('完整性拒绝: '+'; '.join(data['report']['missing_or_unvalidated']))
    return data


def validate_physical(folder: Path, require_complete: bool = False,
                      manifest_sha256: str | None = None) -> dict:
    return read_physical(folder,require_complete,manifest_sha256)['report']


def export_physical(source: Path, output: Path, require_complete: bool = False,
                    manifest_sha256: str | None = None) -> dict:
    blobs,pinned=load_files(Path(source),manifest_sha256)
    data=inspect(blobs,pinned)
    if require_complete:
        raise ValueError('完整性拒绝: '+'; '.join(data['report']['missing_or_unvalidated']))
    report=encode(data['report'])
    manifest={'schema':'physical_diagnostic_archive_v1','source_path':str(Path(source).resolve()),
              'source_raw_manifest_sha256':digest(blobs['raw_manifest.json']),
              'source_manifest_externally_pinned':pinned,
              'reader_sha256':digest(Path(__file__).read_bytes()),
              'exported_at_utc':datetime.now(timezone.utc).isoformat(),
              'files':{**data['file_hashes'],'physical_report.json':digest(report)}}
    Path(output).mkdir(parents=True,exist_ok=False)
    for name,raw in blobs.items(): (Path(output)/name).write_bytes(raw)
    (Path(output)/'physical_report.json').write_bytes(report)
    raw=encode(manifest)
    (Path(output)/'physical_manifest.json').write_bytes(raw)
    (Path(output)/'physical_manifest.sha256').write_text(digest(raw)+'\n')
    return data['report']
