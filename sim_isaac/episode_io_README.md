# CPU episode 诊断归档

新增组件只读取已有 sim_isaac 轨迹，使用 Python 标准库，不导入 Isaac、CUDA 或训练库。正式 N04 和真机基线未完成；N、S、模型待确认。100 step 是数据管线最小示例的记录数，不是训练预算 S。

导出读取 trajectory.csv、joints.csv、父目录 observe.py 和 02.01 的 observation_contract.json。归档保存原始字节、每文件 SHA-256、导出器 hash、导出时 commit/dirty、UTC 导出时间、源绝对路径和缺字段。历史采集 commit 未确认，明确为 null；不能把导出 commit 当采集 commit。时间字段直接来自 CSV，严格校验 frame/60，属于合成记录时间，不是设备时间戳。

仅导出 frame、time_s、cube_xyz、tcp_xyz、measured_joints、replay_joints。关节前六维 rad、末两维 m；位置世界坐标 m。replay_joints 不是训练 action。没有 action 或同步 RGB，不把状态差分和独立视频填入缺失字段。现有运动学数据不能证明物理夹持。

最小示例截取405行来源的前100行，selection.complete_source=false：它是1个诊断 episode 容器，未覆盖完整取放动作。原始完整CSV仍保存在 sources。真实采集数据的同步、动作、标定和划分要求仍待完成。

```bash
cd /home/qzong/projects/kinchaku-sim
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s sim_isaac -p test_episode_io.py -v
python3 sim_isaac/episode_io.py export --source /home/qzong/experiments/20261202-motion-repair-lOXlfm/baseline --contract /home/qzong/experiments/20261202-episode-io-02-02/observation_contract.json --output /home/qzong/experiments/20261202-episode-io-02-02/episode_100_v2 --steps 100 --commit 8c6e8005d430bea47ea61ce3faeb0c3fc38b0106 --dirty
python3 sim_isaac/episode_io.py validate /home/qzong/experiments/20261202-episode-io-02-02/episode_100_v2
```

输出目录必须不存在；重跑请给出新的独占目录。validate 先核对 manifest 摘要、源快照摘要、字段和源长度，再重建映射比对每行；read_episode 同样先校验，返回 (manifest, records)。不需要访问原始绝对路径即可离线回读。缺文件或数据损坏抛出异常，CLI 非零退出。摘要用于检测损坏，不能防御同时重写数据和摘要的恶意篡改；不代表签名认证。

测试使用明确标注的合成fixture；真实100步交付来自已有baseline CSV。正例回读以及长度、重复时间戳、字段缺失、records/manifest/source摘要、缺文件、源长度、非有限值、覆盖和超限反例应全部通过。模块不改取放入口，因此不运行URDF/臂展/夹爪仿真验收，不声称本轮重新验证这些结果。

修订版缺字段还明确包括 seed、config、success_reason：当前没有确认随机种子、完整采集配置或正式成功判据来源，未将历史run-values中的几何夹持布尔量升级为成功标签。既有episode_100/episode_405保留作为初版审阅记录，当前交付使用_v2目录。

完整405帧导出与回读命令：

```bash
cd /home/qzong/projects/kinchaku-sim
python3 sim_isaac/episode_io.py export --source /home/qzong/experiments/20261202-motion-repair-lOXlfm/baseline --contract /home/qzong/experiments/20261202-episode-io-02-02/observation_contract.json --output /home/qzong/experiments/20261202-episode-io-02-02/episode_405_v2 --steps 405 --commit 8c6e8005d430bea47ea61ce3faeb0c3fc38b0106 --dirty
python3 sim_isaac/episode_io.py validate /home/qzong/experiments/20261202-episode-io-02-02/episode_405_v2
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=sim_isaac python3 -c 'from pathlib import Path; from episode_io import read_episode; m,r=read_episode(Path("/home/qzong/experiments/20261202-episode-io-02-02/episode_405_v2")); assert len(r)==405 and r[-1]["frame"]==404 and m["selection"]["complete_source"]; print(len(r), m["missing_fields"])'
```

修订版实际执行证据见实验目录 evidence_v2/revision_validation.log；100步与405步均执行了导出、validate与read_episode。

## R02 候选严格训练接口（2026-12-03）

`validate` 默认仍是原诊断v2，原read_episode函数和导出不变。新增：

```bash
python3 sim_isaac/episode_io.py validate /path/to/episode --profile training-strict --training-profile /path/to/confirmed_profile.json
```

严格接口是候选schema `episode_training_candidate_v1`，不是已经冻结的研究数据约定。profile必须显式指定mode，state/action的dimension、units、coordinate_frame、semantics，以及sync的timestamp_unit、rgb_state_max_skew_s、action_state_max_skew_s、action_time_offset_s；未提供时无默认值。status必须confirmed且给出decision_reference；这些声明的真实性仍须父级独立核查，不是工具自动授予批准。

目录需要training_manifest.json及training_manifest.sha256；manifest有profile_sha256、files清单（相对路径、bytes、sha256）、records_file、steps、complete_episode、missing_fields、data_kind、episode_id、mode、state/action/rgb规格、seed、success/failure_reasons。sources中state/action/rgb均有kind、evidence、clock_domain、timestamp_unit、time_source、time_evidence；同步、config、calibration、label、capture_code均引用files中可校验文件及description。行格式见测试fixture：step/phase、state/action数组、三个time_s、rgb_file。所有证据和图像必须在包内，禁止跨目录路径。

此候选支持以同一实测模拟时钟或设备时钟记录的逐步观测；不强求真机硬件时钟。不接受frame/60或PNG编号替代记录时间。跨时钟域转换、离线渲染映射尚未实现，明确拒绝，不能伪称在线同步。RGB校验当前支持已解码raw_rgb8，shape=[H,W,3]，验证长度与hash，不提供PNG解码器；上游保留原PNG和转换工具hash，另行提供明确解码得到的raw bytes。文件格式限定是候选校验器实现范围，不是研究采集方案冻结。

action.kind仅支持真实记录的controller_command/teleoperation_command/policy_command且application=actuator_command。当前01入口set_joint_positions为直接设置状态，不能把q改名成驱动action；当前运动学数据保持诊断，不会因导出command_q而自动通过strict。具体动作定义和对齐容差仍待确认。state来源必须measured_state；RGB必须sensor_capture。01的暂停离线render只记录为离线回放，此版本strict拒绝；映射扩展需独立审阅。

`validate_training`/`read_training`只校验结构及声明来源的一致性，不验证证据文字的真实性，不认证标定数值、许可或物理可信性。任何返回均training_ready=false、physical_success=null，完整训练样例仍需独立验收。

测试允许`--allow-synthetic-fixture`与status=synthetic_fixture配套，用于人工构造的完整正例；返回validation_scope=synthetic_fixture_only，绝不能作为训练样例。fixture的维度、单位及0.001s容差只是测试值，不是研究决定。候选profile status=candidate或容差null时一律拒绝。

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s sim_isaac -p 'test_episode*.py' -v
```

当前未实现跨域时钟转换、PNG解析、异步多频率重采样、离线render→state映射验证；发现这些模式时失败关闭。对源manifest进行同时篡改无法靠hash认证，来源和批准需人工/父级核验。

## R02 原生诊断适配（2026-12-03）

新增独立native命令，不改原v2导出/回读和training-strict：

```bash
python3 sim_isaac/episode_io.py native-validate /path/to/capture_native_v1
python3 sim_isaac/episode_io.py native-export --source /path/to/capture_native_v1 --output /path/to/new_native_archive
python3 sim_isaac/episode_io.py native-read /path/to/new_native_archive
python3 sim_isaac/episode_io.py native-validate /path/to/new_native_archive --require-complete
```

默认允许结构一致、文件hash正确的partial/exception归档回读，不允许损坏文件、悬空command/state引用、已知时钟倒序、raw形状或dtype矛盾。null引擎时钟原样保留并列入missing_or_unvalidated，绝不按frame推算。一个command可对应多个post-step；按command_id连接并检查内容、phase和发令→pre-step→post-step时序。

`read_native`返回原metadata/commands/steps/renders与raw_images字节，`decode_raw`按dtype_str（含端序）、shape和C-order解码一维标量。CLI native-read只打印前8个标量预览，完整字节保留在raw文件。uint16不会转换为RGB8/PNG；通道数不必为3，不验证其颜色语义。render关联检查state_step、引擎time/step、cube和pose hash，不能据此宣称独立runtime同步验收通过。

export以独占新目录原样复制metadata和payload，不覆盖旧包，生成adapter_report及manifest/hash，回读导出包同时验证源metadata哈希。原始metadata没有自带签名，hash仅检查意外损坏和来源一致性，不认证真实性。

完整性要求比“文件可读”更严格：exception/partial、缺图、缺clock、缺相机/result/config/资产/来源以及未验证runtime均会让`--require-complete`非零退出。当前piper_native_capture_v1未包含独立mesh/runtime验收证据，适配器始终明确保留这三项未验证状态：referenced_mesh_hashes_unvalidated、runtime_capture_unvalidated、offline_render_mapping_runtime_unvalidated；不能只把metadata.status改成complete就关闭完整性。这是当前证据范围限制，不代表检查器运行了仿真。未来完整性验收须另行对齐可信的runtime证据接口。

实际交付fixture来自01 capture_increment/synthetic_fixture_final/capture_native_v1，是故意异常的2步合成测试：1 command→2 post-step，1张[2,3,4]小端uint16 raw（48字节），第2次渲染缺图。metadata.missing=[]不能覆盖render级缺项、缺相机/mesh/runtime的事实。所有结果保持source_kind=synthetic_fixture、kinematic_state_assignment、offline_render_replay、training_ready=false、physical_success=null。不是完整或成功episode，不是新Isaac运行。

CPU测试指定01实际夹具（可为本地副本）：

```bash
NATIVE_CAPTURE_FIXTURE=/path/to/capture_native_v1 PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s sim_isaac -p test_episode_native_capture.py -v
```
