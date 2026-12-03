"""L1 毛坯首验。--plan 只解 URDF 运动学；--run 先按 AGENTS.md 检查共享节点。"""
import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path


def validate_cube_config(config: dict) -> list[str]:
    """纯 CPU、失败关闭；不把 null 或未冻结候选当运行参数。"""
    import math
    errors = []
    model = config.get('geometry_model', {})
    if (model.get('id') != 'symmetric_box_17x30x4mm_v1' or model.get('dimensions_m') != [.017,.03,.004]
            or model.get('centers_local_m') != {'Link7':[0,.00477,-.002],'Link8':[0,-.00477,-.002]}
            or model.get('pure_simulation_proxy') is not True or model.get('original_CAD_validated') is not False):
        errors.append('geometry_model')
    if config.get('schema') != 'n03_cube40_candidate_v1':
        errors.append('schema')
    if config.get('frozen') is not True:
        errors.append('frozen')
    if config.get('mode') != 'dynamic_contact':
        errors.append('mode')
    keys = ('mass_kg', 'physics_dt_s', 'max_force_per_finger_N',
            'finger_stiffness', 'finger_damping', 'lift_command_m',
            'retreat_command_m', 'static_friction', 'dynamic_friction',
            'restitution', 'open_per_finger_m', 'closed_per_finger_m')
    nonnegative = ('static_friction', 'dynamic_friction', 'restitution')
    for key in keys:
        value = config.get(key)
        if (isinstance(value, bool) or not isinstance(value, (float, int))
                or not math.isfinite(value) or value < 0
                or (key not in nonnegative and value == 0)):
            errors.append(key)
    for key in ('base_m', 'raw_m', 'goal_m', 'object_size_m'):
        value = config.get(key)
        if (not isinstance(value, list) or len(value) != 3 or
                any(isinstance(x, bool) or not isinstance(x, (int, float))
                    or not math.isfinite(x) for x in value)):
            errors.append(key)
    if config.get('object_size_m') != [.04, .04, .04]:
        errors.append('object_size_m:not_cube40')
    if config.get('friction_combine_mode') not in ('average','min','multiply','max'):
        errors.append('friction_combine_mode')
    for key in ('lift_mm','hold_s','slip_mm','opening_tolerance_mm','xy_mm',
                'angle_deg','retreat_mm','object_shift_mm','contact_min_N','cycle_s'):
        value = config.get('thresholds', {}).get(key)
        if (isinstance(value, bool) or not isinstance(value, (int, float))
                or not math.isfinite(value) or value <= 0):
            errors.append('thresholds.' + key)
    if not errors:
        if not 0 < config['closed_per_finger_m'] < config['open_per_finger_m'] < .035:
            errors.append('finger_limits')
        if config['restitution'] > 1:
            errors.append('restitution_range')
        if config['lift_command_m'] * 1000 < config['thresholds']['lift_mm']:
            errors.append('lift_command_below_gate')
        if config['retreat_command_m'] * 1000 < config['thresholds']['retreat_mm']:
            errors.append('retreat_command_below_gate')
    return errors


def read_cube_config(path: Path) -> dict:
    config = json.loads(path.read_text())
    errors = validate_cube_config(config)
    if errors:
        raise ValueError('CUBE40_CONFIG_BLOCKED: ' + ', '.join(errors))
    return config


# 在第三方/Isaac 导入前执行；标准库 Python 可验证未冻结候选。
if __name__ == '__main__' and '--validate-config' in __import__('sys').argv:
    parser = argparse.ArgumentParser()
    parser.add_argument('--validate-config', type=Path, required=True)
    args = parser.parse_args()
    try:
        read_cube_config(args.validate_config)
    except (ValueError, OSError, TypeError) as exc:
        print(json.dumps({'outcome':'CONFIG_BLOCKED','reason':str(exc)}, ensure_ascii=False))
        raise SystemExit(2)
    print('CONFIG_VALID_CPU_ONLY')
    raise SystemExit(0)

_OWNED_GUARD = None


def require_run_guard(record_dir: Path | None = None) -> dict:
    """仅验证统一 launcher 授权；不复制资源采样、锁或运行监控。"""
    global _OWNED_GUARD
    if _OWNED_GUARD is not None:
        return _OWNED_GUARD
    try:
        from resource_guard import require_owned_guard
        proof = require_owned_guard()
        _OWNED_GUARD = {'parent_pid': proof['parent_pid'],
                        'child_pid': proof['child_pid'],
                        'authorization': 'resource_guard.require_owned_guard'}
        return _OWNED_GUARD
    except Exception as error:
        report = {'outcome': 'NOT_RUN', 'status': 'NOT_RUN',
                  'reason': 'shared_guard_authorization_failed: ' + str(error),
                  'episodes': 0, 'steps': 0, 'simulation_exit_code': None,
                  'entry_exit_code': 75, 'physical_success': None,
                  'complete': False, 'training_ready': False}
        folder = record_dir or (Path.home() / 'experiments/N03-resource-denied' /
            datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
        try:
            folder.mkdir(parents=True, exist_ok=False)
            for name in ('metadata.json', 'result.json'):
                (folder / name).write_text(json.dumps(report, ensure_ascii=False, indent=2))
        except OSError as write_error:
            report['record_error'] = str(write_error)
        print(json.dumps(report, ensure_ascii=False))
        raise SystemExit(75) from error


# Direct --run cannot reach third-party or Isaac imports without launcher proof.
if __name__ == '__main__' and '--run' in __import__('sys').argv:
    require_run_guard()

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

HERE = Path(__file__).resolve().parent
BASES = {'Loader': (0.0, -0.18, 0.985)}
DT = 1 / 120
OPEN, CLOSED = .034, .028
TASKS = {
    'light_load': {
        'scene': Path.home() / 'experiments/P1-05-L1-20261118/loading_cell.usda',
        'folder': Path.home() / 'experiments/P1-05-L1-20261118',
        'raw': (0.30, -0.20, 0.920),
        'goal': (0.27, 0.035, 0.920),
        'arm_path': '/World/Loader',
        'object_path': '/World/Billet',
        'support_path': '/World/Fixture/Seat',
        'object_half_height': .020,
        'rim_top': .913,
        'grasp_z': 0, 'approach': .130, 'lift': .125, 'align': .010,
        'place': .0005, 'retreat_vector': (0, 0, .165),
        'closed': .028, 'max_force_per_finger': 25,
        'slip_mm': 2, 'xy_mm': 2, 'angle_deg': 2, 'retreat_mm': 150,
    },
    'heavy_scaled': {
        'scene': Path.home() / 'experiments/P1-05-scenes-20261119/heavy_workcell.usda',
        'folder': Path.home() / 'experiments/P1-05-scenes-20261119/heavy-scaled',
        'raw': (0.32, -0.18, 0.875),
        'goal': (0.48, -0.05, 0.875),
        'arm_path': '/World/Scaled/Loader',
        'object_path': '/World/Scaled/Box',
        'support_path': '/World/Scaled/Shelf/Shelf0',
        'object_half_height': .075,
        'rim_top': None,
        'grasp_z': .060, 'approach': .110, 'lift': .100, 'align': .010,
        'place': .0005, 'retreat_vector': (0, 0, .170),
        'closed': .025, 'max_force_per_finger': 25,
        'transfer_steps': 240,
        'slip_mm': 3, 'xy_mm': 10, 'angle_deg': 5, 'retreat_mm': 100,
    },
}
ACTIVE = TASKS['light_load']
DEFAULT = ACTIVE['scene']
RAW = ACTIVE['raw']
GOAL = ACTIVE['goal']
WAYPOINTS = []


def configure_task(name: str) -> None:
    """设置本次任务，同时保留共享控制器与记录字段。"""
    global ACTIVE, DEFAULT, RAW, GOAL, WAYPOINTS, BASES, DT, OPEN
    ACTIVE = TASKS[name]
    BASES = {'Loader': (0.0, -0.18, 0.985)}
    DT, OPEN = 1/120, .034
    if name == 'cube40':
        BASES = {'Loader': ACTIVE['base']}
        DT, OPEN = ACTIVE['physics_dt'], ACTIVE['open']
    DEFAULT = ACTIVE['scene']
    RAW = ACTIVE['raw']
    GOAL = ACTIVE['goal']
    WAYPOINTS = [
        ('approach', RAW, ACTIVE['grasp_z'] + ACTIVE['approach']),
        ('grasp', RAW, ACTIVE['grasp_z']),
        ('lift', RAW, ACTIVE['grasp_z'] + ACTIVE['lift']),
        ('transfer', GOAL, ACTIVE['grasp_z'] + ACTIVE['lift']),
        ('align', GOAL, ACTIVE['align']),
        ('place', GOAL, ACTIVE['place']),
        ('retreat', np.asarray(GOAL) + ACTIVE['retreat_vector'], 0),
    ]


configure_task('light_load')


def kinematic_model():
    """返回 URDF 正运动学函数和六轴限位。"""
    urdf = ET.parse(HERE / 'piper_x.urdf'); origins, axes, limits = [], [], []
    for i in range(1, 7):
        j=urdf.find(f"joint[@name='joint{i}']"); origin=j.find('origin'); limit=j.find('limit')
        t=np.eye(4); t[:3,3]=np.fromstring(origin.get('xyz'),sep=' ')
        t[:3,:3]=Rotation.from_euler('xyz',np.fromstring(origin.get('rpy'),sep=' ')).as_matrix()
        origins.append(t); axes.append(np.fromstring(j.find('axis').get('xyz'),sep=' ')); limits.append([float(limit.get(k)) for k in ('lower','upper')])
    def pose(q):
        t=np.eye(4)
        for o,a,v in zip(origins,axes,q):
            j=np.eye(4); j[:3,:3]=Rotation.from_rotvec(a*v).as_matrix(); t=t@o@j
        return t[:3,3]+t[:3,:3]@[0,0,.1398], Rotation.from_matrix(t[:3,:3])
    return pose, np.asarray(limits, dtype=float)


def solve_targets(targets, q0) -> dict:
    """解一组世界系 TCP 目标，固定腕部朝下。"""
    pose, limits = kinematic_model()
    out = {}
    previous = np.asarray(q0, dtype=float)
    desired = Rotation.from_euler('x', np.pi)
    for name, target_world in targets:
        target = np.asarray(target_world, dtype=float) - BASES['Loader']
        def error(q):
            p,r=pose(q); return np.r_[p-target,.2*(desired.inv()*r).as_rotvec()]
        result=least_squares(error,previous,bounds=limits.T,max_nfev=250)
        err=error(result.x); mm=float(np.linalg.norm(err[:3])*1000); deg=float(np.degrees(np.linalg.norm(err[3:])/.2))
        if mm>1 or deg>1: raise ValueError(f'{name} IK 不可达: {mm:.2f} mm, {deg:.2f}°')
        previous=result.x; out[name]={'q':previous.tolist(),'position_error_mm':mm,'angle_error_deg':deg}
    return out


def solve_plan() -> dict:
    """离线解固定路点，不移动仿真本体。"""
    targets = [
        (name, np.asarray(position) + (0, 0, height))
        for name, position, height in WAYPOINTS
    ]
    return solve_targets(targets, [0, 1.2, -1.5, .8, 0, 0])




def grasp_checkpoint(rows: list, config: dict, dt: float, raw_z: float) -> dict:
    """使用实测完整carry窗口；失败先终止，禁止把桌上物体偏移当夹持补偿。"""
    import math
    phase = lambda name: [r[1:] for r in rows if r[0] == name]
    hold = phase('hold')
    close = phase('close')[-1]
    carry = phase('lift') + hold
    metrics = {
        'hold_s': len(hold) * dt,
        'min_hold_lift_mm': (min(r[2] for r in hold) - raw_z) * 1000,
        'min_carry_finger_N': min(min(r[13:15]) for r in carry),
        'full_carry_slip_mm': max(math.dist(r[10:13], close[10:13]) for r in carry) * 1000,
        'grasp_opening_mm': close[16] * 1000,
    }
    metrics = {key: float(value) for key, value in metrics.items()}
    checks = {
        'bilateral_contact': metrics['min_carry_finger_N'] >= config['contact_min_N'],
        'opening': abs(metrics['grasp_opening_mm'] - config['object_width_mm']) <= config['opening_tolerance_mm'],
        'lift_hold': metrics['hold_s'] >= config['hold_s'] and metrics['min_hold_lift_mm'] >= config['lift_mm'],
        'slip': metrics['full_carry_slip_mm'] <= config['slip_mm'],
    }
    return {'outcome': 'FAIL' if not all(checks.values()) else 'GRASP_CHECKPOINT_PASS',
            'metrics': metrics, 'checks': checks,
            'failure_reasons': [k for k, value in checks.items() if not value],
            'physical_success': None, 'completed_phases': ['approach','grasp','close','lift','hold'],
            'not_evaluated': ['transfer','placement','retreat','cycle','joint_effort','unexpected_collisions']}


def finite_sample(value, shape):
    """真实 getter 结果须有精确维度和有限数值，不填充缺失项。"""
    array = np.asarray(value)
    if array.shape != shape or not np.all(np.isfinite(array)):
        raise ValueError('invalid sample shape or nonfinite values: ' + str(array.shape))
    return array.tolist()


def contact_buffers(data, friction=False):
    """按安装 API 的 count/start 返回顺序裁剪有效数据，拒绝越界。"""
    if data is None:
        raise ValueError('contact API returned None')
    expected = 4 if friction else 6
    if len(data) != expected:
        raise ValueError('unexpected contact tuple length')
    arrays = [np.asarray(value) for value in data]
    counts, starts = arrays[-2:]
    if counts.shape != starts.shape or counts.ndim != 2:
        raise ValueError('invalid count/start shape')
    if not np.all(np.isfinite(counts)) or not np.all(np.isfinite(starts)) or not np.all(counts == np.floor(counts)) or not np.all(starts == np.floor(starts)):
        raise ValueError('count/start must be finite integers')
    capacity = len(arrays[0]); pairs = []
    widths = (3,3) if friction else (1,3,3,1)
    if any(array.shape != (capacity,width) for array,width in zip(arrays[:-2],widths)):
        raise ValueError('inconsistent contact buffer shape/capacity')
    for row, col in np.ndindex(counts.shape):
        count, start = int(counts[row,col]), int(starts[row,col])
        if count < 0 or (count and (start < 0 or start + count > capacity)):
            raise ValueError('contact buffer overflow or invalid index')
        if count and any(not np.all(np.isfinite(array[start:start+count])) for array in arrays[:-2]):
            raise ValueError('nonfinite valid contact data')
        fields = ('tangent_force_N','point_m') if friction else ('normal_force_N','point_m','normal','separation_m')
        values = {key:array[start:start+count].tolist() if count else []
                  for key,array in zip(fields,arrays[:-2])}
        pairs.append(dict(shape_index=row,filter_index=col,count=count,start=start,**values))
    result = {'pairs':pairs,'pair_index_shape':list(counts.shape),'buffer_capacity':capacity,
              'capacity_reached':int(counts.sum()) >= capacity,
              'coverage':'configured object-to-Link7/Link8/support pairs only'}
    json.dumps(result,allow_nan=False)
    return result


def cartesian_lift_joints(start, target, steps):
    """保持原起终位姿和smoothstep时序，消除关节插值的TCP横向弧线。"""
    pose, _ = kinematic_model()
    begin, _ = pose(start[:6]); end, _ = pose(target[:6])
    previous = np.asarray(start[:6],float); path = []
    for index in range(1, steps + 1):
        u = index / steps; blend = u*u*(3-2*u)
        solved = solve_targets([('lift',begin+(end-begin)*blend)],previous)['lift']
        previous = np.asarray(solved['q'],float); path.append(previous.copy())
    return path


def install_symmetric_colliders(stage, links, material, model):
    """批准的理想化对称碰撞模型；保留visual，不代表原CAD验证。"""
    if model.get('id') != 'symmetric_box_17x30x4mm_v1' or model.get('dimensions_m') != [.017,.03,.004] or model.get('centers_local_m') != {'Link7':[0,.00477,-.002],'Link8':[0,-.00477,-.002]}:
        raise ValueError('unapproved geometry model')
    from pxr import Usd, UsdGeom, UsdPhysics, UsdShade, Gf
    inventory = {'model':'symmetric_box_17x30x4mm_v1','not_original_CAD_validation':True,'fingers':{}}
    for name, y in (('Link7',.00477),('Link8',-.00477)):
        root = stage.GetPrimAtPath(links[name])
        instances = [str(p.GetPath()) for p in Usd.PrimRange(root) if p.IsInstance()]
        for path in instances:
            stage.GetPrimAtPath(path).SetInstanceable(False)
        disabled = []
        for prim in Usd.PrimRange(root):
            if prim.HasAPI(UsdPhysics.CollisionAPI):
                UsdPhysics.CollisionAPI(prim).GetCollisionEnabledAttr().Set(False)
                disabled.append(str(prim.GetPath()))
        if len(disabled) != 4:
            raise ValueError('expected four original finger colliders: '+name)
        cube = UsdGeom.Cube.Define(stage,links[name]+'/SymmetricContactBox')
        cube.CreateSizeAttr(1.0);cube.AddTranslateOp().Set(Gf.Vec3d(0,y,-.002))
        cube.AddScaleOp().Set(Gf.Vec3f(.017,.030,.004))
        UsdPhysics.CollisionAPI.Apply(cube.GetPrim()).CreateCollisionEnabledAttr(True)
        UsdShade.MaterialBindingAPI.Apply(cube.GetPrim()).Bind(material,UsdShade.Tokens.strongerThanDescendants,materialPurpose='physics')
        cube.CreateDisplayColorAttr([(0.15,0.65,0.25)])
        inventory['fingers'][name]={'disabled':disabled,'active':str(cube.GetPath()),
                                   'size_m':[.017,.030,.004],'center_local_m':[0,y,-.002],
                                   'filter_root':links[name],'deinstanced':instances}
    return inventory


def serialize_scene_contacts(headers, data, path_decoder, object_path, finger_paths, support_path, arm_path, known_actor_paths=None, known_shape_paths=None, known_material_paths=None, event_types=None):
    """Installed PhysX contact callback contract; preserve impulse, identity and missing."""
    import math
    result = []
    def integer(v):
        if isinstance(v, bool) or not isinstance(v, (int, np.integer)):
            raise ValueError('noninteger contact index')
        return int(v)
    def vector(v):
        a = [float(x) for x in v]
        if len(a) != 3 or not all(math.isfinite(x) for x in a):
            raise ValueError('contact vector shape/finite')
        return a
    for h in headers:
        item = {'event_type':str(h.type), 'missing':{}, 'raw_identity':{}}
        types=event_types or {x:x for x in ('CONTACT_FOUND','CONTACT_PERSIST','CONTACT_LOST')}
        item['event_name']=types.get(str(h.type))
        item['contact_state']='ended' if item['event_name']=='CONTACT_LOST' else 'active' if item['event_name'] in ('CONTACT_FOUND','CONTACT_PERSIST') else 'unknown'
        if item['event_name'] is None:item['missing']['event_type']='unknown_installed_event_type'
        for key in ('actor0','actor1','collider0','collider1'):
            try:
                value=getattr(h,key);item['raw_identity'][key]=str(value)
                path=str(path_decoder(value))
                if not path.startswith('/') or path == '/':raise ValueError('unresolved prim identity')
                item[key]=path
            except Exception as e:
                item[key]=None;item['missing'][key]=type(e).__name__+': '+str(e)
        item['stage_id']=str(h.stage_id)
        item['raw_segment']={'offset':str(h.contact_data_offset),'count':str(h.num_contact_data)}
        for key in ('actor0','actor1','collider0','collider1'):
            known=known_actor_paths if key.startswith('actor') else known_shape_paths
            if known is not None and item[key] not in known:
                item['missing'][key]='identity_not_in_runtime_inventory'
        try:
            start=integer(h.contact_data_offset);count=integer(h.num_contact_data)
            item.update(contact_data_offset=start,num_contact_data=count,buffer_capacity=len(data))
            if count<0 or (count>0 and (start<0 or start+count>len(data))) or (count==0 and start<0 and item['event_name']!='CONTACT_LOST'):raise ValueError('contact segment bounds')
            points=[]
            for c in (data[start:start+count] if count else []):
                separation=float(c.separation)
                if not math.isfinite(separation):raise ValueError('nonfinite separation')
                materials={}
                for key in ('material0','material1'):
                    materials['raw_'+key]=str(getattr(c,key))
                    try:
                        path=str(path_decoder(getattr(c,key)))
                        if not path.startswith('/') or path=='/' or (known_material_paths is not None and path not in known_material_paths):raise ValueError('unresolved material or nonexistent stage prim')
                        materials[key]=path
                    except Exception as e:materials[key]=None;item['missing'][key]=type(e).__name__+': '+str(e)
                points.append({'position':vector(c.position),'normal':vector(c.normal),'impulse_N_s':vector(c.impulse),
                    'separation_m':separation,'face_index0':str(c.face_index0),'face_index1':str(c.face_index1),
                    **materials})
            item['contacts']=points
        except Exception as e:
            item['contacts']=None;item['missing']['contacts']=type(e).__name__+': '+str(e)
        a,b=item['actor0'],item['actor1'];pair={a,b}
        if item['missing']:
            category='unknown'
        elif object_path in pair and (pair & set(finger_paths)):
            category='expected_finger_object'
        elif pair == {object_path,support_path}:
            category='expected_support_object'
        elif a.startswith(arm_path+'/') and b.startswith(arm_path+'/'):
            category='robot_self_contact'
        elif (a.startswith(arm_path+'/') or b.startswith(arm_path+'/')) and support_path in pair:
            category='robot_support_contact'
        else:
            category='other_contact_review_required'
        if item['contact_state']=='ended' and category.startswith('expected_'):category='expected_pair_ended'
        item['classification']=category;result.append(item)
    return result


def setup_scene_contact_audit(stage, folder, links, active):
    """Logging only; no collision enablement, filtering, controller or gate changes."""
    from pxr import Usd, UsdPhysics, PhysxSchema, PhysicsSchemaTools
    from omni.physx import get_physx_simulation_interface
    from omni.physx.bindings._physx import ContactEventType
    import time
    inventory={'schema':'piper_fullscene_contact_inventory_v1','report_threshold_N':0.0,
        'threshold_purpose':'zero reporting threshold to increase coverage, not an acceptance tolerance',
        'actors':[], 'shapes':[], 'articulations':[], 'missing':{},
        'coverage_limitations':['disabled collision pairs cannot produce events','static-static overlap is not evaluated by solver','zero callback does not prove zero geometric overlap'],
        'coordinate_and_sign':'installed demo exposes position/normal/impulse but does not document frame/sign here; raw values retained, interpretation pending independent verification'}
    for prim in Usd.PrimRange(stage.GetPseudoRoot(),Usd.TraverseInstanceProxies()):
        path=str(prim.GetPath())
        if prim.HasAPI(UsdPhysics.CollisionAPI):
            ancestor=prim
            while ancestor and not ancestor.HasAPI(UsdPhysics.RigidBodyAPI):ancestor=ancestor.GetParent()
            inventory['shapes'].append({'path':path,'type':prim.GetTypeName(),'enabled':UsdPhysics.CollisionAPI(prim).GetCollisionEnabledAttr().Get(),
                'rigid_actor':str(ancestor.GetPath()) if ancestor else None,'static_actor_if_no_rigid':path if not ancestor else None,'instance_proxy':prim.IsInstanceProxy()})
        if prim.HasAPI(UsdPhysics.RigidBodyAPI) or (prim.HasAPI(UsdPhysics.CollisionAPI) and not prim.IsInstanceProxy()):
            try:
                api=PhysxSchema.PhysxContactReportAPI.Apply(prim);api.CreateThresholdAttr().Set(0.0)
                inventory['actors'].append({'path':path,'rigid_body':prim.HasAPI(UsdPhysics.RigidBodyAPI),'report_threshold_readback':api.GetThresholdAttr().Get()})
            except Exception as e:inventory['missing'][path]=type(e).__name__+': '+str(e)
        if prim.HasAPI(UsdPhysics.ArticulationRootAPI):
            api=PhysxSchema.PhysxArticulationAPI(prim)
            inventory['articulations'].append({'path':path,'enabled_self_collisions':api.GetEnabledSelfCollisionsAttr().Get(),
                'interpretation':'false means solver self-collision disabled, not proof of geometric separation'})
    (folder/'fullscene_inventory.json').write_text(json.dumps(inventory,indent=2))
    state={'context':{'phase':'initialization','episode_step':None},'callbacks':0,'events':0,'missing':[]}
    def write(name,payload):
        with (folder/name).open('a') as f:f.write(json.dumps(payload,allow_nan=False)+'\n')
    def callback(headers,data):
        state['callbacks']+=1
        raw={'schema':'piper_fullscene_contact_event_v1','context':dict(state['context']),'real_monotonic_s':time.monotonic(),'wall_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'header_count':len(headers),'missing':{}}
        try:
            raw['events']=serialize_scene_contacts(headers,data,PhysicsSchemaTools.intToSdfPath,active['object_path'],[links['Link7'],links['Link8']],active['support_path'],active['arm_path'],{a['path'] for a in inventory['actors']},{a['path'] for a in inventory['shapes']},{str(p.GetPath()) for p in stage.Traverse()},{str(getattr(ContactEventType,k)):k for k in ('CONTACT_FOUND','CONTACT_PERSIST','CONTACT_LOST')});state['events']+=len(raw['events'])
            state['missing'].extend(str(e['missing']) for e in raw['events'] if e['missing'])
        except Exception as e:raw['events']=None;raw['missing']['callback']=type(e).__name__+': '+str(e);state['missing'].append(raw['missing']['callback'])
        write('fullscene_events.jsonl',raw)
    sub=get_physx_simulation_interface().subscribe_contact_report_events(callback)
    (folder/'fullscene_subscription.json').write_text(json.dumps({'subscription_created':sub is not None,'lifetime':'before world.reset until trial return/unwind','dt_s':DT,'raw_force_kind':'impulse in N*s; not divided by dt in raw','expected_pairs':'object-two fingers and object-table; all others review; no acceptance tolerance added'},indent=2))
    def before(phase,index,world):
        state.update(context={'phase':phase,'episode_step':index,'pre_engine_step':world.current_time_step_index,'pre_engine_time_s':world.current_time},callbacks=0,events=0,missing=[])
    def after(world):
        write('fullscene_steps.jsonl',{'schema':'piper_fullscene_step_coverage_v1',**state['context'],'post_engine_step':world.current_time_step_index,'post_engine_time_s':world.current_time,'callback_count':state['callbacks'],'event_count':state['events'],'missing':state['missing'],'subscription_held':sub is not None,'no_callback_is_not_no_collision':True})
    return sub,before,after


def trial(app, stage_path: Path, folder: Path, plan: dict) -> dict:
    import omni.usd
    from isaacsim.core.api import World
    from isaacsim.core.prims import SingleArticulation, RigidPrim
    from isaacsim.core.utils.types import ArticulationAction
    from pxr import PhysxSchema, Usd, UsdGeom, UsdPhysics, UsdShade
    import csv

    omni.usd.get_context().open_stage(str(stage_path)); app.update()
    stage=omni.usd.get_context().get_stage(); arm_path=ACTIVE['arm_path']; root=stage.GetPrimAtPath(arm_path)
    links={p.GetName():str(p.GetPath()) for p in Usd.PrimRange(root) if p.GetName() in ('Link6','Link7','Link8')}
    # 用可追溯的软质指垫接触参数提高摩擦，不提高 PiPER-X 夹爪力上限。
    # 这些数值是仿真输入，后续必须用实物指垫标定，不能当作真机规格。
    pad_material = UsdShade.Material.Define(stage, '/World/GripperPadPhysics')
    pad_api = UsdPhysics.MaterialAPI.Apply(pad_material.GetPrim())
    pad_api.CreateStaticFrictionAttr(ACTIVE.get('static_friction', 1.2))
    pad_api.CreateDynamicFrictionAttr(ACTIVE.get('dynamic_friction', 1.0))
    pad_api.CreateRestitutionAttr(ACTIVE.get('restitution', 0.0))
    PhysxSchema.PhysxMaterialAPI.Apply(
        pad_material.GetPrim()
    ).CreateFrictionCombineModeAttr(ACTIVE.get('friction_combine_mode', 'max'))
    pad_binding_roots = []
    for finger_name in ('Link7', 'Link8'):
        # PiPER-X 的碰撞网格位于实例代理中；把 physics-purpose 材料绑定
        # 到每个指体根节点，以 strongerThanDescendants 覆盖代理内默认值。
        prim = stage.GetPrimAtPath(links[finger_name])
        UsdShade.MaterialBindingAPI.Apply(prim).Bind(
            pad_material,
            UsdShade.Tokens.strongerThanDescendants,
            materialPurpose='physics',
        )
        pad_binding_roots.append(str(prim.GetPath()))
    if ACTIVE.get('cube40'):
        model_inventory = install_symmetric_colliders(stage,links,pad_material,ACTIVE['geometry_model'])
        (folder/'contact_model_inventory.json').write_text(json.dumps(model_inventory,indent=2))
    # 夹爪驱动上限是试验输入；是否产生双侧接触由 PhysX 力矩阵独立测量。
    for p in Usd.PrimRange(root):
        if p.GetName() in ('joint7','joint8'):
            d=UsdPhysics.DriveAPI.Get(p,'linear'); d.GetMaxForceAttr().Set(ACTIVE['max_force_per_finger']); d.GetStiffnessAttr().Set(ACTIVE.get('finger_stiffness',25000)); d.GetDampingAttr().Set(ACTIVE.get('finger_damping',120))
    audit_sub,audit_before,audit_after=setup_scene_contact_audit(stage,folder,links,ACTIVE)
    world=World(stage_units_in_meters=1.0,physics_dt=DT,rendering_dt=DT,physics_prim_path='/World/PhysicsScene')
    robot=world.scene.add(SingleArticulation(prim_path=arm_path,name='loader'))
    filters=[links['Link7'],links['Link8'],ACTIVE['support_path']]
    obj=world.scene.add(RigidPrim(ACTIVE['object_path'],name='workpiece',contact_filter_prim_paths_expr=filters,max_contact_count=256))
    wrist=world.scene.add(RigidPrim(links['Link6'],name='wrist',reset_xform_properties=False))
    fingers = {name: world.scene.add(RigidPrim(links[name], name='diagnostic_' + name, reset_xform_properties=False)) for name in ('Link7', 'Link8')}
    world.reset(); assert list(robot.dof_names)==[f'joint{i}' for i in range(1,9)]
    drive_evidence={'schema':'piper_actual_drive_evidence_v1','missing':{},'source':'runtime articulation getters; authored runtime USD drive values'}
    for name,getter in [('max_efforts',lambda:robot.get_articulation_controller().get_max_efforts()),('gains',lambda:robot.get_articulation_controller().get_gains())]:
        try:
            value=getter();drive_evidence[name]=[finite_sample(x,(8,)) for x in value] if name=='gains' else finite_sample(value,(8,))
        except Exception as e:drive_evidence[name]=None;drive_evidence['missing'][name]=type(e).__name__+': '+str(e)
    drive_evidence['authored_drives']={str(p.GetPath()):{key:p.GetAttribute(key).Get() for key in ('drive:angular:physics:maxForce','drive:linear:physics:maxForce','drive:linear:physics:stiffness','drive:linear:physics:damping')} for p in Usd.PrimRange(root) if p.GetName() in [f'joint{i}' for i in range(1,9)]}
    (folder/'actual_drive_evidence.json').write_text(json.dumps(drive_evidence,indent=2))
    # 在 reset 后读取真实 articulation 顺序；不从命令或固定字符串补造。
    metadata_path = folder / 'metadata.json'
    capture_metadata = json.loads(metadata_path.read_text())
    capture_metadata['DOF_names'] = list(robot.dof_names)
    metadata_path.write_text(json.dumps(capture_metadata, ensure_ascii=False, indent=2))
    # 静态 authored 碰撞网格范围与真实 PhysX 指体位姿分开保存，非 cooked hull 声明。
    geometry = {}
    cache = UsdGeom.XformCache(Usd.TimeCode.Default())
    for name in ('Link7', 'Link8'):
        link = stage.GetPrimAtPath(links[name]); shapes = []
        link_inverse = cache.GetLocalToWorldTransform(link).GetInverse()
        for prim in Usd.PrimRange(link, Usd.TraverseInstanceProxies()):
            if not prim.HasAPI(UsdPhysics.CollisionAPI):
                continue
            mesh = UsdGeom.Mesh(prim)
            points = mesh.GetPointsAttr().Get() if mesh else None
            item = {'path':str(prim.GetPath()), 'type':prim.GetTypeName(),
                    'collision_enabled':UsdPhysics.CollisionAPI(prim).GetCollisionEnabledAttr().Get(),
                    'approximation':prim.GetAttribute('physics:approximation').Get()}
            if points:
                from pxr import Gf
                transform = cache.GetLocalToWorldTransform(prim) * link_inverse
                local = np.asarray([transform.Transform(Gf.Vec3d(*v)) for v in points])
                item.update(points_count=len(points), link_bounds_min_m=local.min(axis=0).tolist(),
                            link_bounds_max_m=local.max(axis=0).tolist())
            material, relation = UsdShade.MaterialBindingAPI(prim).ComputeBoundMaterial(materialPurpose='physics')
            item['resolved_physics_material'] = str(material.GetPath()) if material else None
            item['material_values'] = {key:material.GetPrim().GetAttribute(key).Get() for key in ('physics:staticFriction','physics:dynamicFriction','physics:restitution','physxMaterial:frictionCombineMode')} if material else None
            shapes.append(item)
        geometry[name] = {'link_path':links[name], 'collision_shapes':shapes}
    (folder/'collision_geometry.json').write_text(json.dumps({
        'source':'USD authored collision mesh vertices in link frame, not cooked PhysX hull',
        'units':'m', 'fingers':geometry}, indent=2))
    episode_start_engine_time = world.current_time
    rows=[]; controller=robot.get_articulation_controller(); q=robot.get_joint_positions().copy()
    # 物理专用采集；与运动学 adapter 不同 schema。每步追加保留异常现场。
    def emit(name, payload):
        with (folder / name).open('a') as stream:
            stream.write(json.dumps(payload, allow_nan=False) + '\n')

    def move(phase,key,opening,steps):
        nonlocal q
        target=np.r_[plan[key]['q'],opening,-opening]; start=q.copy()
        lift_path = cartesian_lift_joints(start,target,steps) if phase == 'lift' and ACTIVE.get('cube40') else None
        for i in range(1,steps+1):
            u=i/steps; q=start+(target-start)*(u*u*(3-2*u)); command_id = len(rows)
            if lift_path is not None:
                q[:6] = lift_path[i-1]
            emit('commands.jsonl', {'command_id':command_id, 'phase':phase,
                'engine_step':world.current_time_step_index, 'engine_time_s':world.current_time,
                'joint_position_target':q.tolist(), 'application':'articulation_position_target'})
            audit_before(phase,len(rows),world)
            controller.apply_action(ArticulationAction(joint_positions=q)); world.step(render=False)
            audit_after(world)
            xyz,rot=obj.get_world_poses(); w,v=wrist.get_world_poses(); wr=Rotation.from_quat(v[0],scalar_first=True); tcp=w[0]+wr.apply([0,0,.1398]); rel=wr.inv().apply(xyz[0]-tcp)
            if ACTIVE.get('cube40') and world.current_time - episode_start_engine_time > ACTIVE['cycle_s']:
                raise TimeoutError('engine_cycle_limit_exceeded')
            contact_matrix=np.asarray(obj.get_contact_force_matrix(dt=DT)).reshape(3,3)
            force=np.linalg.norm(contact_matrix,axis=1)
            detail = {'schema':'piper_contact_diagnostics_v1','episode_step':len(rows),
                      'phase':phase,'engine_step':world.current_time_step_index,
                      'engine_time_s':world.current_time,'sample_order':'post_world_step',
                      'dt_s':DT,'filter_order':filters,'missing':{}}
            def read_detail(key, getter):
                try:
                    value = getter(); json.dumps(value,allow_nan=False); detail[key] = value
                except Exception as error:
                    detail[key] = None
                    detail['missing'][key] = type(error).__name__ + ': ' + str(error)
            read_detail('contact_matrix_N',lambda:finite_sample(contact_matrix,(3,3)))
            read_detail('object_position_m',lambda:finite_sample(xyz,(1,3))[0])
            read_detail('object_quaternion_wxyz',lambda:finite_sample(rot,(1,4))[0])
            read_detail('normal_contacts',lambda:contact_buffers(obj.get_contact_force_data(dt=DT)))
            read_detail('friction_contacts',lambda:contact_buffers(obj.get_friction_data(dt=DT),True))
            read_detail('object_velocity_m_s_rad_s',lambda:finite_sample(obj.get_velocities(),(1,6))[0])
            read_detail('measured_joint_efforts_Nm6_N2',lambda:finite_sample(robot.get_measured_joint_efforts(),(8,)))
            read_detail('applied_joint_position_target',lambda:finite_sample(robot.get_applied_action().joint_positions,(8,)))
            for name, view in fingers.items():
                def body_sample(view=view):
                    position, quaternion = view.get_world_poses()
                    return {'position_m':finite_sample(position,(1,3))[0],
                            'quaternion_wxyz':finite_sample(quaternion,(1,4))[0],
                            'velocity_m_s_rad_s':finite_sample(view.get_velocities(),(1,6))[0]}
                read_detail(name,body_sample)
            emit('contacts.jsonl',detail)
            actual=robot.get_joint_positions(); rows.append([phase,*xyz[0],*rot[0],*tcp,*rel,*force,actual[6]-actual[7],*actual[:6]])
            emit('steps.jsonl', {'schema':'piper_physical_capture_v1',
                'mode':'dynamic_contact', 'episode_step':len(rows)-1, 'command_id':command_id,
                'engine_step':world.current_time_step_index, 'engine_time_s':world.current_time,
                'phase':phase, 'sample_order':'post_world_step',
                'object_motion_source':'PhysX_RigidPrim_get_world_poses',
                'state_joint_position':actual.tolist(), 'object_position_m':xyz[0].tolist(),
                'object_quaternion_wxyz':rot[0].tolist(), 'tcp_world_m':tcp.tolist(),
                'wrist_world_position_m':w[0].tolist(),
                'wrist_quaternion_wxyz':v[0].tolist(),
                'object_relative_to_wrist_m':rel.tolist(), 'contact_force_norms_N':force.tolist(),
                'contact_filter_order':filters, 'opening_m':float(actual[6]-actual[7]),
                'joint_effort':None, 'unexpected_collisions':None,
                'missing':['joint_effort','unexpected_collisions','camera']})
        # 每阶段立即落盘，即使后续报告失败也保留观测。
        with (folder/'trace.csv').open('w') as f:
            writer=csv.writer(f); writer.writerow('phase x y z qw qx qy qz tcp_x tcp_y tcp_z rel_x rel_y rel_z left_N right_N seat_N opening_m joint1 joint2 joint3 joint4 joint5 joint6'.split()); writer.writerows(rows)
        if phase in ('grasp', 'close', 'lift', 'hold'):
            observed = {}
            for name, view in fingers.items():
                position, quaternion = view.get_world_poses()
                observed[name] = {'position_m':position[0].tolist(),
                                  'quaternion_wxyz':quaternion[0].tolist()}
            emit('finger_diagnostics.jsonl', {
                'phase':phase, 'engine_step':world.current_time_step_index,
                'source':'PhysX_RigidPrim_get_world_poses', 'fingers':observed,
                'state_joint_position':robot.get_joint_positions().tolist(),
                'joint_position_target':q.tolist(), 'object_position_m':xyz[0].tolist(),
                'contact_force_norms_N':force.tolist(), 'contact_filter_order':filters})
        if phase in ('grasp', 'close'):
            finger_positions = []
            for name in ('Link7', 'Link8'):
                matrix = UsdGeom.Xformable(
                    stage.GetPrimAtPath(links[name])
                ).ComputeLocalToWorldTransform(0)
                finger_positions.append(tuple(matrix.ExtractTranslation()))
            print('FINGER_POS', phase, finger_positions)
    closed = ACTIVE['closed']
    for phase,key,opening,n in [('approach','approach',OPEN,180),('grasp','grasp',OPEN,120),('close','grasp',closed,120),('lift','lift',closed,150),('hold','lift',closed,round(ACTIVE.get('hold_s',5)/DT))]:
        move(phase,key,opening,n)
    if ACTIVE.get('cube40'):
        checkpoint = grasp_checkpoint(rows, ACTIVE, DT, RAW[2])
        checkpoint['schema'] = 'piper_core_grasp_checkpoint_v1'
        checkpoint['config_sha256'] = hashlib.sha256((HERE.parent/'configs/n03_cube40.json').read_bytes()).hexdigest()
        checkpoint['source'] = {'controller_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                                'window':'close endpoint and every lift/hold post-step',
                                'sample_count':len(rows),'dt_s':DT,'thresholds':{k:ACTIVE[k] for k in ('contact_min_N','lift_mm','hold_s','slip_mm','opening_tolerance_mm')}}
        (folder/'core_grasp_checkpoint.json').write_text(json.dumps(checkpoint,allow_nan=False,indent=2))
        if checkpoint['outcome'] == 'FAIL':
            return checkpoint
    # 闭环补偿物体在指垫中就位后的稳定偏置；放置目标仍是固定夹具中心。
    object_position, _ = obj.get_world_poses()
    wrist_position, wrist_orientation = wrist.get_world_poses()
    wrist_rotation = Rotation.from_quat(wrist_orientation[0], scalar_first=True)
    tcp_position = wrist_position[0] + wrist_rotation.apply([0, 0, .1398])
    object_offset = object_position[0] - tcp_position
    corrected = solve_targets([
        ('transfer', np.asarray(GOAL) + (0, 0, ACTIVE['lift']) - object_offset),
        ('align', np.asarray(GOAL) + (0, 0, ACTIVE['align']) - object_offset),
        ('place', np.asarray(GOAL) + (0, 0, ACTIVE['place']) - object_offset),
    ], q[:6])
    plan.update(corrected)
    transfer_steps = ACTIVE.get('transfer_steps', 150)
    for phase,key,opening,n in [('transfer','transfer',closed,transfer_steps),('align','align',closed,100),('place','place',closed,80),('open','place',OPEN,90),('retreat','retreat',OPEN,140),('settle','retreat',OPEN,120)]:
        move(phase,key,opening,n)
    row=lambda name: np.asarray([r[1:] for r in rows if r[0]==name],float)
    hold=row('hold'); close=row('close')[-1]; end=row('settle')[-1]; opened=row('open')[-1]; carried=np.vstack([row(k) for k in ('lift','hold','transfer')]); retreat=np.vstack([row('retreat'),row('settle')]); final_r=Rotation.from_quat(end[3:7],scalar_first=True)
    # 排除闭合后的初始就位，只对保持后半段与转运段执行滑移门槛。
    stable_carry = np.vstack([hold[len(hold)//2:], row('transfer')])
    full_carry_slip = float(np.linalg.norm(carried[:,10:13]-close[10:13],axis=1).max()*1000)
    rim_clearance = None
    if ACTIVE['rim_top'] is not None:
        rim_clearance = float(
            (hold[:,2].min() - ACTIVE['object_half_height'] - ACTIVE['rim_top'])
            * 1000
        )
    m={'hold_s':len(hold)*DT,'min_hold_lift_mm':float((hold[:,2].min()-RAW[2])*1000),'min_hold_rim_clearance_mm':rim_clearance,'min_finger_N':float(hold[:,13:15].min()),'max_slip_mm':float(np.linalg.norm(stable_carry[:,10:13]-stable_carry[0,10:13],axis=1).max()*1000),'grasp_settle_mm':float(np.linalg.norm(carried[:,10:13]-close[10:13],axis=1).max()*1000),'grasp_opening_mm':float(close[16]*1000),'xy_error_mm':float(np.linalg.norm(end[:2]-GOAL[:2])*1000),'angle_error_deg':float(np.degrees(final_r.magnitude())),'seat_contact_N':float(end[15]),'retreat_mm':float(np.linalg.norm(end[7:10]-opened[7:10])*1000),'object_shift_mm':float(np.linalg.norm(retreat[:,:3]-opened[:3],axis=1).max()*1000),'cycle_s':len(rows)*DT}
    m['full_carry_slip_mm'] = full_carry_slip
    m['min_carry_finger_N'] = float(carried[:,13:15].min())
    if ACTIVE.get('cube40'):
        m['max_slip_mm'] = full_carry_slip
        m['min_finger_N'] = m['min_carry_finger_N']
    lift_hold = m['hold_s'] >= ACTIVE.get('hold_s',5) and m['min_hold_lift_mm'] >= ACTIVE.get('lift_mm',80)
    if rim_clearance is not None:
        lift_hold = lift_hold and rim_clearance >= 100
    gates={'bilateral_contact':m['min_finger_N']>ACTIVE.get('contact_min_N',0),'opening':abs(m['grasp_opening_mm']-ACTIVE.get('object_width_mm',60))<=ACTIVE.get('opening_tolerance_mm',2),'lift_hold':lift_hold,'slip':m['max_slip_mm']<=ACTIVE['slip_mm'],'placement':m['xy_error_mm']<=ACTIVE['xy_mm'] and m['angle_error_deg']<=ACTIVE['angle_deg'] and m['seat_contact_N']>ACTIVE.get('contact_min_N',0),'retreat':m['retreat_mm']>=ACTIVE['retreat_mm'] and m['object_shift_mm']<=ACTIVE.get('object_shift_mm',1),'cycle':m['cycle_s']<=ACTIVE.get('cycle_s',30)}
    contact_model = {
        'pad_static_friction': ACTIVE.get('static_friction',1.2),
        'pad_dynamic_friction': ACTIVE.get('dynamic_friction',1.0),
        'friction_combine_mode': ACTIVE.get('friction_combine_mode','max'),
        'binding_roots': pad_binding_roots,
        'calibration_status': 'simulation_input_pending_real_pad_calibration',
    }
    return {'metrics':m,'checks':{k:bool(v) for k,v in gates.items()},'contact_model':contact_model,'physical_success':None,'failure_reasons':[k for k,v in gates.items() if not v],'outcome':'MEASURED_GATES_PASS_REVIEW_COLLISIONS' if all(gates.values()) else 'FAIL','note':'首次单件；全程干涉/力矩须另行审核，不代表连续十次通过。'}


def register_cube(config_path: Path) -> None:
    c = read_cube_config(config_path)
    folder = Path.home() / 'experiments/20261203-n03-symmetric-audit-01-02/runs'
    TASKS['cube40'] = dict(c['thresholds'], cube40=True, geometry_model=c['geometry_model'], base=c['base_m'],
        scene=folder/'cube40.usda', folder=folder, raw=c['raw_m'], goal=c['goal_m'],
        arm_path='/World/Loader', object_path='/World/Cube40', support_path='/World/Table',
        object_half_height=.020, object_width_mm=40, rim_top=None, grasp_z=0,
        approach=.1, lift=c['lift_command_m'], align=.01, place=.0005,
        retreat_vector=(0,0,c['retreat_command_m']), closed=c['closed_per_finger_m'],
        open=c['open_per_finger_m'], physics_dt=c['physics_dt_s'],
        max_force_per_finger=c['max_force_per_finger_N'],
        **{k:c[k] for k in ('static_friction','dynamic_friction','restitution',
                            'friction_combine_mode','finger_stiffness','finger_damping')})


def build_case_spec(task: str, case: str, waypoints: list) -> dict:
    """只干预抓取目标，绝不改对象初态/质量/驱动/判据；返回独立副本。"""
    if case not in ('normal', 'miss_grasp'):
        raise ValueError('unknown case: ' + case)
    if case != 'normal' and task != 'cube40':
        raise ValueError('miss_grasp is only defined for cube40')
    nominal = [(name, list(position), height) for name, position, height in waypoints]
    effective = [(name, list(position), height) for name, position, height in nominal]
    offset = [0.0, 0.12 if case == 'miss_grasp' else 0.0, 0.0]
    if sum(name == 'grasp' for name, _, _ in effective) != 1:
        raise ValueError('exactly one grasp waypoint required')
    for name, position, _ in effective:
        if name == 'grasp':
            for axis, value in enumerate(offset):
                position[axis] += value
    return {'case': case, 'intervention': {
        'target': 'grasp_waypoint_world_position_only', 'offset_m': offset,
        'source': 'isaac_pick_place.py --miss-grasp world +Y 0.12m',
        'object_initial_state_modified': False,
        'dependent_motion': 'close uses grasp joint target; later closed-loop replanning uses measured state'},
        'nominal_waypoints': nominal, 'effective_waypoints': effective}


def main() -> None:
    global WAYPOINTS
    parser=argparse.ArgumentParser(description=__doc__, allow_abbrev=False); mode=parser.add_mutually_exclusive_group(required=True); mode.add_argument('--plan',action='store_true'); mode.add_argument('--run',action='store_true'); parser.add_argument('--task',choices=(*TASKS, 'cube40'),default='light_load'); parser.add_argument('--case', choices=('normal','miss_grasp'), default='normal'); args=parser.parse_args()
    if args.run:
        require_run_guard()
    if args.task == 'cube40':
        register_cube(HERE.parent/'configs/n03_cube40.json')
    configure_task(args.task)
    case_spec = build_case_spec(args.task, args.case, WAYPOINTS)
    WAYPOINTS = case_spec['effective_waypoints']
    common_config_json = json.dumps(ACTIVE, sort_keys=True, default=str, allow_nan=False)
    common_config_sha256 = hashlib.sha256(common_config_json.encode()).hexdigest()
    ACTIVE['folder'].mkdir(parents=True, exist_ok=True)
    plan=solve_plan(); print('IK_PLAN_OK',len(plan),'poses'); (DEFAULT.parent/'plan.json').write_text(json.dumps(plan,indent=2))
    if not args.run:
        # 离线模式不启动 Kit，可以安全使用系统 OpenUSD 做依赖检查。
        if args.task in ('light_load','cube40'):
            from build_loading_cell import check
        else:
            from build_heavy_scene import check
        if args.task == 'cube40':
            from build_loading_cell import check_cube40
            check_cube40(DEFAULT, read_cube_config(HERE.parent/'configs/n03_cube40.json'))
        else:
            check(DEFAULT)
        return
    folder=ACTIVE['folder']/datetime.datetime.now(datetime.timezone.utc).strftime('trial-%Y%m%dT%H%M%S%fZ'); folder.mkdir()
    (folder/'plan.json').write_text(json.dumps(plan,indent=2))
    meta={'task':args.task,'scene_sha256':hashlib.sha256(DEFAULT.read_bytes()).hexdigest(),'controller_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'git':subprocess.check_output(['git','-C',str(HERE),'rev-parse','HEAD'],text=True).strip(),'seed':None,'seed_scope':'no randomized scene/control streams requested; engine defaults not seeded', 'physics_dt':DT,'steps':0, 'case_spec':case_spec,
          'common_config':json.loads(common_config_json), 'common_config_sha256':common_config_sha256,
          'resource_guard': _OWNED_GUARD}
    def save(**values):
        trace = folder/'steps.jsonl'
        count = sum(1 for _ in trace.open()) if trace.exists() else 0
        (folder/'result.json').write_text(json.dumps(meta|{'steps':count}|values,ensure_ascii=False,indent=2))
        metadata_path = folder/'metadata.json'
        if metadata_path.exists():
            state = json.loads(metadata_path.read_text())
            state.update(status=values.get('outcome'), steps=count, physical_success=None)
            metadata_path.write_text(json.dumps(state,ensure_ascii=False,indent=2))
    os.environ.setdefault('OMNI_KIT_ACCEPT_EULA','YES'); from isaacsim import SimulationApp
    metadata = dict(meta, schema='piper_physical_capture_v1', mode='dynamic_contact',
        source_kind='isaac_runtime', object_motion_source='PhysX_dynamic_rigid_body',
        command_application_type='articulation_position_target', sample_order='post_world_step',
        state_units=['rad']*6+['m']*2, quaternion_order='wxyz', status='STARTING',
        physical_success=None, complete=False, training_ready=False,
        missing=['runtime_capture_validation','asset_dependency_hash_closure',
                 'joint_effort','unexpected_collisions','camera'])
    if args.task == 'cube40':
        config_path = HERE.parent/'configs/n03_cube40.json'
        metadata['config'] = read_cube_config(config_path)
        metadata['config_sha256'] = hashlib.sha256(config_path.read_bytes()).hexdigest()
    (folder/'metadata.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2))
    save(outcome='STARTING'); app = None; process_exit_code = 0
    try:
        app=SimulationApp({'headless':True})
        # 运行模式必须在 SimulationApp 之后导入 pxr，避免外部 USD 与 Kit USD 冲突。
        if args.task in ('light_load','cube40'):
            from build_loading_cell import check
        else:
            from build_heavy_scene import check
        if args.task == 'cube40':
            from build_loading_cell import check_cube40
            check_cube40(DEFAULT, read_cube_config(HERE.parent/'configs/n03_cube40.json'))
        else:
            check(DEFAULT)
        result=trial(app,DEFAULT,folder,plan); save(**result,steps=sum(1 for _ in (folder/'trace.csv').open())-1); print(result['outcome'],folder)
        if result['outcome']=='FAIL': raise SystemExit(1)
    except SystemExit as exc:
        process_exit_code = int(exc.code or 0)
        raise
    except Exception as exc:
        process_exit_code = 1
        save(outcome='ERROR',error=type(exc).__name__+': '+str(exc)); raise
    finally:
        if app is not None:
            app.close(exit_code=process_exit_code)


if __name__=='__main__': main()
