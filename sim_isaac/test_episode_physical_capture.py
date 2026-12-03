"""真实partial正例；所有修改副本均为合成负例，不是新增实验。"""
import hashlib
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from episode_physical_capture import read_physical, export_physical, validate_physical

FIXTURES = Path(os.environ.get('PHYSICAL_FIXTURES', Path(__file__).resolve().parent.parent/'inputs'))


class PhysicalCaptureTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)/'synthetic_negative_copy'
        shutil.copytree(FIXTURES/'normal', self.root)

    def refresh(self):
        manifest = json.loads((self.root/'raw_manifest.json').read_text())
        for name in manifest:
            manifest[name] = hashlib.sha256((self.root/name).read_bytes()).hexdigest()
        (self.root/'raw_manifest.json').write_text(json.dumps(manifest))

    def mutate(self, filename, function):
        path = self.root/filename
        if filename.endswith('.jsonl'):
            data = [json.loads(line) for line in path.read_text().splitlines()]
            function(data)
            path.write_text(''.join(json.dumps(row)+'\n' for row in data))
        else:
            data = json.loads(path.read_text())
            function(data)
            path.write_text(json.dumps(data))
        self.refresh()

    def reject(self, pattern):
        with self.assertRaisesRegex(ValueError, pattern):
            read_physical(self.root)

    def test_real_pair_partial_and_complete_rejection(self):
        for case in ('normal','miss_grasp'):
            with self.subTest(case=case):
                source=FIXTURES/case
                pin=hashlib.sha256((source/'raw_manifest.json').read_bytes()).hexdigest()
                data=read_physical(source,manifest_sha256=pin)
                self.assertEqual(data['report']['steps'],1170)
                self.assertEqual(data['report']['case'],case)
                self.assertEqual(data['report']['source_status'],'ERROR')
                self.assertIsNone(data['report']['physical_success'])
                self.assertFalse(data['report']['training_ready'])
                self.assertFalse(data['report']['complete'])
                self.assertNotIn('physical_success',data['result'])
                self.assertLessEqual(data['report']['sequence']['max_numerical_errors']['opening_error_m'],1e-8)
                with self.assertRaisesRegex(ValueError,'完整性拒绝'):
                    validate_physical(source,True,pin)

    def test_pair_export_original_seven_files_equal(self):
        for case in ('normal','miss_grasp'):
            source=FIXTURES/case; dest=Path(self.temp.name)/case
            pin=hashlib.sha256((source/'raw_manifest.json').read_bytes()).hexdigest()
            export_physical(source,dest,manifest_sha256=pin)
            self.assertEqual(read_physical(source,manifest_sha256=pin),read_physical(dest))
            for filename in json.loads((source/'raw_manifest.json').read_text()) | {'raw_manifest.json':None}:
                self.assertEqual((source/filename).read_bytes(),(dest/filename).read_bytes())

    def test_hash_damage(self):
        with (self.root/'steps.jsonl').open('ab') as stream: stream.write(b' ')
        self.reject('payload hash')

    def test_external_manifest_hash(self):
        with self.assertRaisesRegex(ValueError,'外部hash'):
            read_physical(self.root,manifest_sha256='0'*64)

    def test_manifest_path_escape(self):
        (self.root/'raw_manifest.json').write_text(json.dumps({'../outside':'0'*64}))
        self.reject('路径越界')

    def test_manifest_absolute_path(self):
        (self.root/'raw_manifest.json').write_text(json.dumps({str(self.root/'plan.json'):'0'*64}))
        self.reject('路径越界')

    def test_symlink_rejected(self):
        target=self.root/'plan.json'; raw=target.read_bytes();target.unlink()
        external=Path(self.temp.name)/'plan.json';external.write_bytes(raw);target.symlink_to(external)
        self.reject('symlink')

    def test_duplicate_json_key(self):
        (self.root/'raw_manifest.json').write_text('{"x":"a","x":"b"}')
        self.reject('重复键')

    def test_nonfinite_json_number(self):
        self.mutate('steps.jsonl',lambda rows:rows[0].update(opening_m=float('nan')))
        self.reject('非有限')

    def test_command_duplicate(self):
        self.mutate('commands.jsonl',lambda rows:rows[1].update(command_id=0))
        self.reject('command_id重复')

    def test_dangling_command(self):
        self.mutate('steps.jsonl',lambda rows:rows[0].update(command_id=999999))
        self.reject('悬空command')

    def test_phase_mismatch(self):
        self.mutate('steps.jsonl',lambda rows:rows[0].update(phase='hold'))
        self.reject('phase不一致')

    def test_clock_out_of_order(self):
        self.mutate('steps.jsonl',lambda rows:rows[1].update(engine_time_s=0.0))
        self.reject('时钟')

    def test_missing_clock_is_partial(self):
        self.mutate('steps.jsonl',lambda rows:rows[1].pop('engine_time_s'))
        report=validate_physical(self.root)
        self.assertIn('step:engine_time_s',report['missing_or_unvalidated'])
        with self.assertRaisesRegex(ValueError,'完整性拒绝'):
            validate_physical(self.root,True)

    def test_missing_wrist_is_partial(self):
        self.mutate('steps.jsonl',lambda rows:rows[0].pop('wrist_world_position_m'))
        self.assertIn('step:wrist_world_position_m',validate_physical(self.root)['missing_or_unvalidated'])

    def test_missing_dof_is_partial(self):
        self.mutate('metadata.json',lambda meta:meta.pop('DOF_names'))
        self.assertIn('metadata:DOF_names',validate_physical(self.root)['missing_or_unvalidated'])

    def test_wrong_dof(self):
        self.mutate('metadata.json',lambda meta:meta.update(DOF_names=list(reversed(meta['DOF_names']))))
        self.reject('DOF_names')

    def test_wrong_units(self):
        self.mutate('metadata.json',lambda meta:meta.update(state_units=['rad']*8))
        self.reject('state_units')

    def test_bad_wxyz(self):
        self.mutate('steps.jsonl',lambda rows:rows[0].update(wrist_quaternion_wxyz=[0,0,0,0]))
        self.reject('四元数')

    def test_wrong_quaternion_order(self):
        self.mutate('metadata.json',lambda meta:meta.update(quaternion_order='xyzw'))
        self.reject('quaternion_order')

    def test_tcp_corruption(self):
        self.mutate('steps.jsonl',lambda rows:rows[0].update(tcp_world_m=[0,0,0]))
        self.reject('重算TCP')

    def test_relative_corruption(self):
        self.mutate('steps.jsonl',lambda rows:rows[0].update(object_relative_to_wrist_m=[0,0,0]))
        self.reject('重算relative')

    def test_negative_contact_norm(self):
        self.mutate('steps.jsonl',lambda rows:rows[0].update(contact_force_norms_N=[-1,0,0]))
        self.reject('norm不能为负')

    def test_contact_filter_order(self):
        self.mutate('steps.jsonl',lambda rows:rows[0].update(contact_filter_order=list(reversed(rows[0]['contact_filter_order']))))
        self.reject('contact_filter_order')

    def test_common_config_compact_digest_rejected(self):
        def compact(meta):
            meta['common_config_sha256']=hashlib.sha256(json.dumps(meta['common_config'],sort_keys=True,separators=(',',':')).encode()).hexdigest()
        self.mutate('metadata.json',compact)
        self.reject('common_config摘要')

    def test_case_result_consistency(self):
        self.mutate('result.json',lambda result:result['case_spec'].update(case='miss_grasp'))
        self.reject('case_spec')

    def test_opening_error_beyond_roundoff(self):
        self.mutate('steps.jsonl',lambda rows:rows[0].update(opening_m=0.1))
        self.reject('opening不符')

    def test_archive_damage(self):
        output=Path(self.temp.name)/'archive'
        export_physical(self.root,output)
        (output/'physical_report.json').write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError,'archive payload hash'):
            read_physical(output)

    def test_mid_phase_csv_prefix_partial(self):
        trace=self.root/'trace.csv'
        original=trace.read_text().splitlines()
        trace.write_text('\n'.join(original[:1001])+'\n')
        self.refresh()
        self.assertIn('trace_prefix_coverage:1000/1170',validate_physical(self.root)['missing_or_unvalidated'])
        # 前缀本身仍严格比对，不因partial忽略已记录的错误。
        trace.write_text(trace.read_text().replace('approach,','hold,',1))
        self.refresh()
        self.reject('trace phase')
        trace.write_text('\n'.join(original+[original[-1]])+'\n')
        self.refresh()
        self.reject('trace长于steps')

    def test_source_classification_not_promoted_to_fresh(self):
        for kind in ['synthetic_fixture','unknown']:
            self.mutate('metadata.json',lambda meta:meta.update(source_kind=kind))
            report=validate_physical(self.root)
            self.assertEqual(report['source_kind'],kind)
            self.assertEqual(report['classification'],'physical_partial_failed')
            self.assertNotIn('fresh',report['classification'])


class PhysicalAttachmentTest(unittest.TestCase):
    """仅运行本类；actual第二对正例，变造副本为合成负例。"""
    setUp = PhysicalCaptureTest.setUp
    refresh = PhysicalCaptureTest.refresh
    reject = PhysicalCaptureTest.reject

    def test_actual_two_attachments_export_read(self):
        for case in ['normal','miss_grasp']:
            source=FIXTURES/case;out=Path(self.temp.name)/case
            pin=hashlib.sha256((source/'raw_manifest.json').read_bytes()).hexdigest()
            export_physical(source,out,manifest_sha256=pin)
            data=read_physical(out)
            self.assertEqual(set(data['report']['diagnostic_attachments']),{'collision_geometry.json','finger_diagnostics.jsonl'})
            for name in json.loads((source/'raw_manifest.json').read_text()) | {'raw_manifest.json':None}:
                self.assertEqual((source/name).read_bytes(),(out/name).read_bytes())
            with self.assertRaisesRegex(ValueError,'完整性拒绝'):
                read_physical(out,True)

    def test_attachment_hash_damage(self):
        with (self.root/'finger_diagnostics.jsonl').open('ab') as stream:stream.write(b' ')
        self.reject('payload hash')

    def test_listed_attachment_missing(self):
        (self.root/'collision_geometry.json').unlink()
        with self.assertRaises(FileNotFoundError):read_physical(self.root)

    def test_unknown_attachment_rejected(self):
        (self.root/'unknown.json').write_bytes(b'{}')
        manifest=json.loads((self.root/'raw_manifest.json').read_text())
        manifest['unknown.json']=hashlib.sha256(b'{}').hexdigest()
        (self.root/'raw_manifest.json').write_text(json.dumps(manifest))
        self.reject('未知附件')

    def test_legacy_six_files_compatible(self):
        manifest=json.loads((self.root/'raw_manifest.json').read_text())
        for name in ['collision_geometry.json','finger_diagnostics.jsonl']:
            manifest.pop(name);(self.root/name).unlink()
        (self.root/'raw_manifest.json').write_text(json.dumps(manifest))
        self.assertEqual(read_physical(self.root)['report']['diagnostic_attachments'],{})

    def test_each_attachment_independently_optional(self):
        manifest=json.loads((self.root/'raw_manifest.json').read_text())
        for absent in ['collision_geometry.json','finger_diagnostics.jsonl']:
            reduced={k:v for k,v in manifest.items() if k!=absent}
            (self.root/'raw_manifest.json').write_text(json.dumps(reduced))
            report=read_physical(self.root)['report']
            self.assertEqual(len(report['diagnostic_attachments']),1)




def make_contact_fixture(folder: Path, steps_count: int = 100) -> None:
    """从零构造，不读取历史轨迹、不调用生产者/Isaac；仅候选接口夹具。"""
    import copy
    import csv
    from episode_physical_capture import FILES
    folder.mkdir(parents=True, exist_ok=False)
    dofs=[f'joint{i}' for i in range(1,9)]
    stem='/World/Loader/Geometry/base_link/Link1/Link2/Link3/Link4/Link5/Link6/'
    filters=[stem+'Link7',stem+'Link8','/World/Table']
    common={'arm_path':'/World/Loader','support_path':'/World/Table','raw':[0,0,.16],
            'contact_min_N':.1,'lift_mm':80.,'hold_s':5.,'slip_mm':2.,
            'opening_tolerance_mm':2.,'object_width_mm':40.}
    shared={'task':'synthetic_fixture','controller_sha256':hashlib.sha256(b'synthetic controller NOT RUN').hexdigest(),
            'scene_sha256':hashlib.sha256(b'synthetic scene NOT RUN').hexdigest(),'git':'NOT_RUN_SYNTHETIC',
            'seed':0,'seed_scope':'constructed fixture only','physics_dt':.01,'steps':steps_count,
            'case_spec':{'case':'synthetic_fixture'},'common_config':common,
            'common_config_sha256':hashlib.sha256(json.dumps(common,sort_keys=True,default=str,allow_nan=False).encode()).hexdigest()}
    meta=dict(shared,schema='piper_physical_capture_v1',mode='dynamic_contact',source_kind='synthetic_fixture',
              status='ERROR',complete=False,training_ready=False,physical_success=None,
              DOF_names=dofs,state_units=['rad']*6+['m']*2,quaternion_order='wxyz',
              command_application_type='articulation_position_target',sample_order='post_world_step',
              object_motion_source='PhysX_dynamic_rigid_body',
              fixture_provenance='All values constructed; getter labels describe interface only, no actual getters executed',
              config_sha256=hashlib.sha256(b'synthetic config NOT AN EXPERIMENT').hexdigest(),
              missing=['synthetic_not_runtime','joint_effort','unexpected_collisions','camera'])
    result=dict(shared,outcome='ERROR',error='synthetic fixture intentional partial; NOT AN EXPERIMENT')
    commands,steps,contacts,trace=[],[],[],[]
    def buffer(friction=False):
        pairs=[]
        for f in range(3):
            count=0 if friction or f==2 else 1
            pair={'shape_index':0,'filter_index':f,'count':count,'start':f if count else -1}
            if friction:pair.update(tangent_force_N=[],point_m=[])
            else:pair.update(normal_force_N=[[-1. if f==0 else 1.]] if count else [],point_m=[[0,0,.16]] if count else [],
                             normal=[[0,0,-1. if f==0 else 1.]] if count else [],separation_m=[[0]] if count else [])
            pairs.append(pair)
        return {'pairs':pairs,'pair_index_shape':[1,3],'buffer_capacity':4,'capacity_reached':False,'coverage':'synthetic configured pairs only'}
    for i in range(steps_count):
        phase=['approach','grasp','close','lift','hold'][min(4,i*5//steps_count)]
        q=[0.]*6+[.019,-.019]
        commands.append({'command_id':i,'phase':phase,'engine_step':i,'engine_time_s':i*.01,
                         'joint_position_target':q,'application':'articulation_position_target'})
        step={'schema':meta['schema'],'mode':meta['mode'],'episode_step':i,'command_id':i,
              'phase':phase,'engine_step':i+1,'engine_time_s':(i+1)*.01,'sample_order':'post_world_step',
              'object_motion_source':'PhysX_RigidPrim_get_world_poses','state_joint_position':q,
              'object_position_m':[0.,0.,.16],'object_quaternion_wxyz':[1.,0.,0.,0.],
              'wrist_world_position_m':[0.,0.,0.],'wrist_quaternion_wxyz':[1.,0.,0.,0.],
              'tcp_world_m':[0.,0.,.1398],'object_relative_to_wrist_m':[0.,0.,.16-.1398],
              'contact_force_norms_N':[1.,1.,0.],'contact_filter_order':filters,'opening_m':.038,
              'joint_effort':None,'unexpected_collisions':None,'missing':['joint_effort','unexpected_collisions','camera']}
        steps.append(step)
        body={'position_m':[0.,0.,.1],'quaternion_wxyz':[1.,0.,0.,0.],'velocity_m_s_rad_s':[0.]*6}
        contacts.append({'schema':'piper_contact_diagnostics_v1',**{k:step[k] for k in ['episode_step','phase','engine_step','engine_time_s','sample_order']},
                         'dt_s':.01,'filter_order':filters,'missing':{},'normal_contacts':buffer(),
                         'friction_contacts':buffer(True),'contact_matrix_N':[[0.,0.,1.],[0.,0.,1.],[0.,0.,0.]],
                         'object_position_m':step['object_position_m'],'object_quaternion_wxyz':step['object_quaternion_wxyz'],
                         'object_velocity_m_s_rad_s':[0.]*6,'measured_joint_efforts_Nm6_N2':[0.]*8,
                         'applied_joint_position_target':q,'Link7':copy.deepcopy(body),'Link8':copy.deepcopy(body)})
        trace.append([phase,*step['object_position_m'],*step['object_quaternion_wxyz'],*step['tcp_world_m'],
                      *step['object_relative_to_wrist_m'],*step['contact_force_norms_N'],step['opening_m'],*q[:6]])
    checkpoint={'schema':'piper_core_grasp_checkpoint_v1','config_sha256':meta['config_sha256'],
                'outcome':'FAIL','checks':{'bilateral_contact':True,'opening':True,'lift_hold':False,'slip':True},
                'metrics':{'hold_s':steps_count/5*.01,'min_hold_lift_mm':0.,'min_carry_finger_N':1.,'full_carry_slip_mm':0.,'grasp_opening_mm':38.},
                'failure_reasons':['lift_hold'],'physical_success':None,
                'source':{'controller_sha256':meta['controller_sha256'],'sample_count':steps_count,'dt_s':.01,
                          'window':'close endpoint and every lift/hold post-step',
                          'thresholds':{k:common[k] for k in ['contact_min_N','lift_mm','hold_s','slip_mm','opening_tolerance_mm']}}}
    for name,data in [('metadata.json',meta),('result.json',result),('plan.json',{}),('core_grasp_checkpoint.json',checkpoint)]:
        (folder/name).write_text(json.dumps(data,allow_nan=False,indent=2)+'\n')
    for name,data in [('commands.jsonl',commands),('steps.jsonl',steps),('contacts.jsonl',contacts)]:
        (folder/name).write_text(''.join(json.dumps(row,allow_nan=False)+'\n' for row in data))
    with (folder/'trace.csv').open('w') as f:
        writer=csv.writer(f);writer.writerow('phase x y z qw qx qy qz tcp_x tcp_y tcp_z rel_x rel_y rel_z left_N right_N seat_N opening_m joint1 joint2 joint3 joint4 joint5 joint6'.split());writer.writerows(trace)
    names=FILES|{'contacts.jsonl','core_grasp_checkpoint.json'}
    (folder/'raw_manifest.json').write_text(json.dumps({n:hashlib.sha256((folder/n).read_bytes()).hexdigest() for n in sorted(names)},indent=2)+'\n')


class ContactDiagnosticsTest(unittest.TestCase):
    """仅本类为本轮定点测试；所有样例为从零生成的synthetic_fixture。"""
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/'synthetic_fixture'
        make_contact_fixture(self.root)
    refresh=PhysicalCaptureTest.refresh
    mutate=PhysicalCaptureTest.mutate
    reject=PhysicalCaptureTest.reject

    def test_synthetic_export_read_and_signed_normal(self):
        dest=Path(self.temp.name)/'export'
        pin=hashlib.sha256((self.root/'raw_manifest.json').read_bytes()).hexdigest()
        export_physical(self.root,dest,manifest_sha256=pin)
        data=read_physical(dest)
        self.assertEqual(data['metadata']['source_kind'],'synthetic_fixture')
        self.assertEqual(len(data['report']['contacts_validation']['joined_episode_steps']),100)
        self.assertEqual(data['contacts'][0]['normal_contacts']['pairs'][0]['normal_force_N'],[[-1.]])
        self.assertFalse(data['report']['training_ready']);self.assertIsNone(data['report']['physical_success'])
        for n in json.loads((self.root/'raw_manifest.json').read_text()) | {'raw_manifest.json':None}:
            self.assertEqual((self.root/n).read_bytes(),(dest/n).read_bytes())
        with self.assertRaisesRegex(ValueError,'完整性拒绝'):read_physical(dest,True)

    def test_terminal_orphan_preserved(self):
        import copy
        def tail(rows):
            row=copy.deepcopy(rows[-1]);row.update(episode_step=100,engine_step=101,engine_time_s=1.01);rows.append(row)
        self.mutate('contacts.jsonl',tail)
        data=read_physical(self.root)
        self.assertEqual(len(data['steps']),100);self.assertEqual(len(data['contacts']),101)
        self.assertEqual(data['report']['contacts_validation']['unmatched'][0]['episode_step'],100)

    def test_null_missing_reasons_and_uncovered_rows(self):
        def change(rows):
            rows.pop(2);rows[0]['normal_contacts']=None;rows[0]['missing']['normal_contacts']='synthetic API failure'
            rows[0].pop('object_velocity_m_s_rad_s')
        self.mutate('contacts.jsonl',change)
        data=read_physical(self.root)
        self.assertIsNone(data['contacts'][0]['normal_contacts'])
        self.assertIn(2,data['report']['contacts_validation']['canonical_steps_without_joined_detail'])
        self.assertIn('contacts:object_velocity_m_s_rad_s',data['report']['missing_or_unvalidated'])

    def test_conflicting_reference(self):
        self.mutate('contacts.jsonl',lambda rows:rows[0].update(engine_step=99))
        self.reject('引用冲突')

    def test_duplicate_reference(self):
        self.mutate('contacts.jsonl',lambda rows:rows.insert(1,rows[0].copy()))
        self.reject('重复')

    def test_nonterminal_dangling_reference(self):
        self.mutate('contacts.jsonl',lambda rows:rows[-1].update(episode_step=110))
        self.reject('悬空引用')

    def test_unknown_schema(self):
        self.mutate('contacts.jsonl',lambda rows:rows[0].update(schema='unknown_v9'))
        self.reject('未知schema')

    def test_bad_hash(self):
        with (self.root/'contacts.jsonl').open('ab') as f:f.write(b' ')
        self.reject('payload hash')

    def test_count_slice_mismatch(self):
        self.mutate('contacts.jsonl',lambda rows:rows[0]['normal_contacts']['pairs'][0].update(count=2))
        self.reject('slice/count')

    def test_wrong_buffer_width(self):
        self.mutate('contacts.jsonl',lambda rows:rows[0]['friction_contacts']['pairs'][0].update(count=1,start=2,tangent_force_N=[[1,2]],point_m=[[0,0,0]]))
        self.reject('宽度')

    def test_capacity_overflow(self):
        self.mutate('contacts.jsonl',lambda rows:rows[0]['normal_contacts']['pairs'][0].update(start=4))
        self.reject('越界')

    def test_overlapping_slices(self):
        self.mutate('contacts.jsonl',lambda rows:rows[0]['normal_contacts']['pairs'][1].update(start=0))
        self.reject('重叠')

    def test_saturation_is_partial_not_complete(self):
        self.mutate('contacts.jsonl',lambda rows:rows[0]['normal_contacts'].update(buffer_capacity=2,capacity_reached=True))
        self.assertIn('contacts:capacity_reached_possible_truncation',read_physical(self.root)['report']['missing_or_unvalidated'])

    def test_zero_contacts_negative_unused_start(self):
        from episode_physical_capture import contact_buffer_check
        data=json.loads((self.root/'contacts.jsonl').read_text().splitlines()[0])['friction_contacts']
        result=contact_buffer_check(data,True,set())
        self.assertEqual(result['used_count'],0);self.assertEqual(result['zero_count_pairs'],3)
        self.assertFalse(result['capture_complete_certified'])

    def test_nonfinite_used_values(self):
        self.mutate('contacts.jsonl',lambda rows:rows[0]['normal_contacts']['pairs'][0].update(normal_force_N=[[float('nan')]]))
        self.reject('非有限')

    def test_matrix_and_applied_target_binding(self):
        self.mutate('contacts.jsonl',lambda rows:rows[0].update(applied_joint_position_target=[1.]*8))
        self.reject('applied target')

    def test_checkpoint_wrong_controller(self):
        self.mutate('core_grasp_checkpoint.json',lambda c:c['source'].update(controller_sha256='0'*64))
        self.reject('controller_sha256')

    def test_checkpoint_wrong_count(self):
        self.mutate('core_grasp_checkpoint.json',lambda c:c['source'].update(sample_count=99))
        self.reject('sample_count')

    def test_checkpoint_wrong_window_dt_threshold(self):
        for key,bad in [('window','unknown'),('dt_s',.02),('thresholds',{})]:
            original=(self.root/'core_grasp_checkpoint.json').read_bytes()
            self.mutate('core_grasp_checkpoint.json',lambda c:c['source'].update({key:bad}))
            if key=='thresholds':self.assertIn('checkpoint:threshold:lift_mm',read_physical(self.root)['report']['missing_or_unvalidated'])
            else:self.reject('checkpoint绑定')
            (self.root/'core_grasp_checkpoint.json').write_bytes(original);self.refresh()

    def test_checkpoint_corepass_never_full_success(self):
        def change(c):
            c['outcome']='GRASP_CHECKPOINT_PASS';c['checks']={k:True for k in c['checks']};c['failure_reasons']=[]
        self.mutate('core_grasp_checkpoint.json',change)
        report=read_physical(self.root)['report']
        self.assertFalse(report['complete']);self.assertIsNone(report['physical_success'])
        self.assertFalse(report['checkpoint_validation']['metrics_recomputed'])

    def test_pair_shape_conflict(self):
        self.mutate('contacts.jsonl',lambda rows:rows[0]['normal_contacts'].update(pair_index_shape=[2,3]))
        self.reject('pair_index_shape')

    def test_checkpoint_config_conflict(self):
        self.mutate('core_grasp_checkpoint.json',lambda c:c.update(config_sha256='0'*64))
        self.reject('config_sha256')

    def test_checkpoint_unknown_schema(self):
        self.mutate('core_grasp_checkpoint.json',lambda c:c.update(schema='unknown'))
        self.reject('未知schema')

    def test_contact_consumer_missing_command_reference(self):
        # 单独测试附加消费者防KeyError；既有canonical step_checks的必需引用规则不变。
        from episode_physical_capture import contacts_check
        data=read_physical(self.root);data['steps'][0].pop('command_id')
        missing=set();by={c['command_id']:c for c in data['commands']}
        report=contacts_check(data['contacts'],data['steps'],by,data['metadata'],missing)
        self.assertIn('contacts:canonical_command_reference_missing',missing)
        self.assertEqual(report['unmatched'][0]['episode_step'],0)
        data['steps'][0]['command_id']=99999
        with self.assertRaisesRegex(ValueError,'悬空command'):
            contacts_check(data['contacts'],data['steps'],by,data['metadata'],set())


if __name__=='__main__':
    unittest.main(verbosity=2)


class ProxyInventoryTest(unittest.TestCase):
    """仅合成接口测试，不执行代理几何或真实采集。"""
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'synthetic_fixture'
        make_contact_fixture(self.root)
        self.inventory = {'model': 'symmetric_box_17x30x4mm_v1',
                          'not_original_CAD_validation': True, 'fingers': {},
                          'fixture_provenance': 'synthetic_fixture; NOT RUN'}
        self.add('contact_model_inventory.json', json.dumps(self.inventory).encode())

    def add(self, name, raw):
        (self.root / name).write_bytes(raw)
        path = self.root / 'raw_manifest.json'
        manifest = json.loads(path.read_text())
        manifest[name] = hashlib.sha256(raw).hexdigest()
        path.write_text(json.dumps(manifest))

    def test_export_read_bytes(self):
        out = Path(self.temp.name) / 'export'
        export_physical(self.root, out)
        data = read_physical(out)
        item = data['report']['diagnostic_attachments']['contact_model_inventory.json']
        self.assertEqual(item['original_json'], self.inventory)
        self.assertEqual(item['validation'], 'byte-preserved diagnostic; semantics unvalidated')
        for name in json.loads((self.root / 'raw_manifest.json').read_text()) | {'raw_manifest.json': None}:
            self.assertEqual((self.root / name).read_bytes(), (out / name).read_bytes())
        self.assertFalse(data['report']['complete'])
        self.assertFalse(data['report']['training_ready'])
        self.assertIsNone(data['report']['physical_success'])
        with self.assertRaisesRegex(ValueError, '完整性拒绝'):
            read_physical(out, True)

    def test_hash_corruption(self):
        (self.root / 'contact_model_inventory.json').write_text('{}')
        with self.assertRaises(ValueError): read_physical(self.root)

    def test_missing_payload(self):
        (self.root / 'contact_model_inventory.json').unlink()
        with self.assertRaises((ValueError, FileNotFoundError)): read_physical(self.root)

    def test_unknown_attachment(self):
        self.add('unapproved_inventory.json', b'{}')
        with self.assertRaises(ValueError): read_physical(self.root)

    def test_old_format(self):
        path = self.root / 'raw_manifest.json'
        manifest = json.loads(path.read_text())
        del manifest['contact_model_inventory.json']
        path.write_text(json.dumps(manifest))
        (self.root / 'contact_model_inventory.json').unlink()
        self.assertNotIn('contact_model_inventory.json', read_physical(self.root)['report']['diagnostic_attachments'])

    def test_bad_json(self):
        for raw in [b'{"model":1,"model":2}', b'{"v":NaN}', b'[]']:
            self.add('contact_model_inventory.json', raw)
            with self.assertRaises(ValueError): read_physical(self.root)

def make_fullscene_fixture(folder: Path) -> None:
    """从零合成5附件，绝非runtime。"""
    make_contact_fixture(folder)
    coverage=[];callbacks=[]
    for i,step in enumerate(json.loads(line) for line in (folder/'steps.jsonl').read_text().splitlines()):
        ctx={'episode_step':i,'phase':step['phase'],'pre_engine_step':i,'pre_engine_time_s':i*.01}
        coverage.append({'schema':'piper_fullscene_step_coverage_v1',**ctx,'post_engine_step':i+1,'post_engine_time_s':(i+1)*.01,'callback_count':1,'event_count':1,'missing':[],'subscription_held':True,'no_callback_is_not_no_collision':True})
        ev={'event_type':'SYNTHETIC_FOUND','stage_id':'synthetic','missing':{},'raw_identity':{k:str(j) for j,k in enumerate(['actor0','actor1','collider0','collider1'])},'actor0':'/World/Object','actor1':'/World/Finger','collider0':'/World/Object/Shape','collider1':'/World/Finger/Shape','contact_data_offset':0,'num_contact_data':1,'buffer_capacity':1,'classification':'synthetic_unvalidated','contacts':[{'position':[0,0,0],'normal':[0,0,-1],'impulse_N_s':[0,0,-.01],'separation_m':-.001,'material0':'','material1':'','face_index0':'0','face_index1':'0'}]}
        callbacks.append({'schema':'piper_fullscene_contact_event_v1','context':ctx,'real_monotonic_s':i*.01,'wall_utc':'synthetic-not-runtime','header_count':1,'events':[ev],'missing':{}})
    docs={'fullscene_inventory.json':{'schema':'piper_fullscene_contact_inventory_v1','actors':[],'shapes':[],'articulations':[{'path':'/World/Arm','enabled_self_collisions':False}],'missing':{},'fixture_provenance':'synthetic_fixture; no runtime'},'fullscene_subscription.json':{'subscription_created':True,'dt_s':.01,'raw_force_kind':'impulse in N*s; not divided by dt in raw'},'actual_drive_evidence.json':{'schema':'piper_actual_drive_evidence_v1','missing':{},'max_efforts':[25.]*8,'gains':[[1.]*8,[1.]*8],'authored_drives':{'/joint1':{'drive:linear:physics:maxForce':None}}}}
    for n,d in docs.items():(folder/n).write_text(json.dumps(d,indent=2))
    for n,rows in [('fullscene_steps.jsonl',coverage),('fullscene_events.jsonl',callbacks)]:
        (folder/n).write_text(''.join(json.dumps(r)+'\n' for r in rows))
    names=json.loads((folder/'raw_manifest.json').read_text())|{n:None for n in [*docs,'fullscene_steps.jsonl','fullscene_events.jsonl']}
    (folder/'raw_manifest.json').write_text(json.dumps({n:hashlib.sha256((folder/n).read_bytes()).hexdigest() for n in names},indent=2))


class FullsceneAuditTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/'synthetic';make_fullscene_fixture(self.root)

    def change(self,name,fn):
        path=self.root/name;rows=[json.loads(line) for line in path.read_text().splitlines()] if name.endswith('.jsonl') else json.loads(path.read_text())
        fn(rows)
        path.write_text(''.join(json.dumps(r)+'\n' for r in rows) if name.endswith('.jsonl') else json.dumps(rows))
        m=self.root/'raw_manifest.json';d=json.loads(m.read_text());d[name]=hashlib.sha256(path.read_bytes()).hexdigest();m.write_text(json.dumps(d))

    def test_five_attachments_roundtrip(self):
        out=Path(self.temp.name)/'export';export_physical(self.root,out)
        data=read_physical(out);self.assertEqual(len(data['fullscene_attachments']),5)
        self.assertEqual(data['report']['fullscene_validation']['joined_episode_steps'],list(range(100)))
        for n in json.loads((self.root/'raw_manifest.json').read_text())|{'raw_manifest.json':None}:
            self.assertEqual((self.root/n).read_bytes(),(out/n).read_bytes())
        self.assertEqual(data['fullscene_attachments']['fullscene_events.jsonl'][0]['events'][0]['contacts'][0]['impulse_N_s'],[0,0,-.01])
        self.assertFalse(data['report']['training_ready']);self.assertIsNone(data['report']['physical_success'])
        with self.assertRaisesRegex(ValueError,'完整性拒绝'):read_physical(out,True)

    def test_bad_hash(self):
        (self.root/'fullscene_events.jsonl').write_text('')
        with self.assertRaises(ValueError):read_physical(self.root)

    def test_wrong_clock(self):
        self.change('fullscene_steps.jsonl',lambda r:r[0].update(post_engine_time_s=9))
        with self.assertRaises(ValueError):read_physical(self.root)

    def test_wrong_join(self):
        self.change('fullscene_events.jsonl',lambda r:r[0]['context'].update(episode_step=999))
        with self.assertRaises(ValueError):read_physical(self.root)

    def test_bad_segment(self):
        self.change('fullscene_events.jsonl',lambda r:r[0]['events'][0].update(contact_data_offset=1))
        with self.assertRaises(ValueError):read_physical(self.root)

    def test_bad_count(self):
        self.change('fullscene_steps.jsonl',lambda r:r[0].update(event_count=2))
        with self.assertRaises(ValueError):read_physical(self.root)

    def test_unknown_schema(self):
        self.change('actual_drive_evidence.json',lambda r:r.update(schema='unknown'))
        with self.assertRaises(ValueError):read_physical(self.root)

    def test_nullable_unknown_callback_and_clock(self):
        def edit(rows):
            rows[0]['events'][0].update(actor0=None,missing={'actor0':'decode failed'})
            rows[1].update(events=None,missing={'callback':'getter failed'})
        self.change('fullscene_events.jsonl',edit)
        self.change('fullscene_steps.jsonl',lambda r:(r[1].update(event_count=0,missing=['callback failed']),r[2].update(post_engine_time_s=None)))
        self.change('actual_drive_evidence.json',lambda d:d.update(max_efforts=None,gains=None,missing={'max_efforts':'getter failed','gains':'getter failed'}))
        data=read_physical(self.root)
        self.assertFalse(data['report']['fullscene_validation']['collision_clearance_certified'])
        self.assertIn('fullscene:unknown_identity:actor0',data['report']['missing_or_unvalidated'])
        self.assertIn('fullscene_clock:post_engine_time_s',data['report']['missing_or_unvalidated'])

    def test_initialization_orphan_and_uncovered(self):
        def edit(rows):
            init=dict(rows[0]);init['context']={'phase':'initialization','episode_step':None};rows.insert(0,init)
            tail=dict(rows[-1]);tail['context']={'phase':'transfer','episode_step':100,'pre_engine_step':100,'pre_engine_time_s':1.};rows.append(tail)
        self.change('fullscene_events.jsonl',edit)
        self.change('fullscene_steps.jsonl',lambda r:(r.pop(50),r.append({'schema':'piper_fullscene_step_coverage_v1','episode_step':100,'phase':'transfer','pre_engine_step':100,'pre_engine_time_s':1.,'post_engine_step':101,'post_engine_time_s':1.01,'callback_count':1,'event_count':1,'missing':[],'subscription_held':True})))
        report=read_physical(self.root)['report']['fullscene_validation']
        self.assertEqual(report['unmatched_tail'],[100]);self.assertEqual(report['initialization_callbacks'],1)
        self.assertEqual(report['steps_without_coverage'],[50])

    def test_zero_callback_no_clearance(self):
        self.change('fullscene_events.jsonl',lambda r:r.clear())
        self.change('fullscene_steps.jsonl',lambda r:[v.update(callback_count=0,event_count=0) for v in r])
        self.assertFalse(read_physical(self.root)['report']['fullscene_validation']['collision_clearance_certified'])

    def test_old_format_unchanged(self):
        old=Path(self.temp.name)/'old';make_contact_fixture(old)
        self.assertNotIn('fullscene_validation',read_physical(old)['report'])


    def test_lost_zero_count_sentinel(self):
        self.change('fullscene_events.jsonl',lambda r:r[0]['events'][0].update(event_name='CONTACT_LOST',contact_state='ended',contact_data_offset=-1,num_contact_data=0,contacts=[]))
        data=read_physical(self.root)
        self.assertEqual(data['fullscene_attachments']['fullscene_events.jsonl'][0]['events'][0]['contact_data_offset'],-1)

    def test_nonlost_negative_offset_rejected(self):
        self.change('fullscene_events.jsonl',lambda r:r[0]['events'][0].update(event_name='CONTACT_FOUND',contact_data_offset=-1,num_contact_data=0,contacts=[]))
        with self.assertRaises(ValueError):read_physical(self.root)


    def test_present_payload_missing_reasons_and_unknown_inventory(self):
        self.change('fullscene_inventory.json',lambda r:r.update(missing={'api':'partial'},actors=[{'path':'/A','report_threshold_readback':None}],shapes=[{'path':'/S','enabled':None,'rigid_actor':None}]))
        self.change('fullscene_events.jsonl',lambda r:r[0].update(missing={'partial':'present payload still partial'}))
        self.change('actual_drive_evidence.json',lambda r:r.update(missing={'api':'getter warning despite values'}))
        missing=read_physical(self.root)['report']['missing_or_unvalidated']
        for item in ['fullscene:inventory_missing:api','fullscene:callback_source_missing:partial','actual_drive:source_missing:api','fullscene:report_threshold_readback_unknown','fullscene:shape_enabled_unknown','fullscene:shape_rigid_actor_unknown_or_static']:
            self.assertIn(item,missing)
