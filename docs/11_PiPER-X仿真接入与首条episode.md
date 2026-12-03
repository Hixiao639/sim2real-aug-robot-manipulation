# 11. PiPER-X 资产修补与 Isaac Sim 首条取放 episode

<!-- QC_CURRENT_STATE_START -->
> 总控当前状态（更新时间 2026-12-03T15:20:07.214215+00:00；以下旧段落保留为历史）
> 当前 P1 环境与基线，R01 已整项验收，R 整项 1/9（不是加权项目完成度）；验收时间2026-12-03 23:16北京时间。
> 适用范围：PiPER-X、40mm方块、17×30×4mm对称平面指垫代理模型及本次轨迹；不代表原CAD、真机泛化或全空间安全验证。所有原始REVIEW/physical_success:null及历史失败保留，范围结论由总控外置验收给出。
> 最终新物理normal1850步完整取放七门槛通过，child/wrapper0/0；同冻结配置miss1170步正确失败，1/1，仅抓取偏移+Y0.12m。正常最低保持抬升99.983852mm、5s、滑移0.304798mm、落点XY0.368839mm、撤离119.569657mm。3020步及34原文件、五类接触附件已由02独立回读，根另在新目录实际回读exit0。
> 13条真实物理运行分别留存：原CAD失败9条、代理首版2条、观测增强2条。两视频保持原e42c来源，最终6a6f两组五状态文件逐字节一致，显式映射；视频为代理模型离线回放。源代码/配置/资产及18项冻结输入验证通过，--run入口继续受共享锁与资源门禁限制；本轮GPU已释放。
> 本次额外底座-table接触已核固定世界安装约束；自碰authored false/旧接口null和solver有效标志未独立测量等边界完整披露。effort是仿真求解器反力，不是标定电机力矩。N04完整训练数据、R02/R03正式协议及后续研究阶段仍未完成，暂无真机数据，未启动正式训练或真机操作。
> 本地统一证据入口coordination/deliveries/20261203-R01-final/README.md；总控裁决coordination/rounds/20261203-R01-completion/acceptance.json。下一就绪工作为R02完整数据契约及R03受控实验准备，不重复已验R01运行。
<!-- QC_CURRENT_STATE_END -->


> 2026-12-03 N02新双例及回读已验收，N03方案A获用户批准：runtime002以同源码/资产/种子作用域/阈值正常与抓空各405步，真实child/wrapper为0/0与1/1、driver0。01独立逐帧复算与02同源数据核验通过；正常411payload/405raw完整导出回读exit0，完整性检查仍exit2。评分v3_floor_projection保留原始偏移及按既有桌面截断的残差，0.01mm与动作不变；入口e38e6bf166ad196b8242f867d72b8ec147814319db33aeebef6a8f75bcbb61c6。首次runtime001评分失败/退出不一致永久留存，本批累计3条新仿真episode，不是历史回放。N01/N02仅运动学诊断通过；物理、完整训练字段不自动通过。导出包/home/qzong/experiments/20261203-episode-readback-02-02/runtime002/baseline_native_export，回读入口及证据coordination/stages/02/deliveries/20261203-runtime002-pair/README.txt。
> 用户直接回复“采用方案 A 推进纯仿真”（消息01a239a0-a7ad-76c1-9afa-159f1bf80347），批准原包SHA256 0327cee32b89c29deb521cb2bd9a7827aedd0e5587cd6b1ab8d73c0695027605：40mm方块64g、摩擦1.2/1.0、夹指25N/刚度25000/阻尼120及原包全部数值，验收80mm抬升/5s保持/2mm滑移/100mm撤离/0.1N接触等，明确未标定纯仿真假设。原01.02现为唯一GPU执行者，原01.01已结束；沿既有配置/物理入口冻结并准备真实normal/miss接触实验，使用AGENTS v1.8同锁、连续采样、监控和仅清自身任务。不得用运动学跟随替代接触，不事后放宽门槛。N03尚未实跑验收；实际力矩/非预期碰撞及02物理schema回读仍需证据。决定和批准快照见coordination/decisions/20261203-n03-assumption-a/。


> 2026-12-03 桌面共存首次实跑 runtime001：共享guard/串行锁/自停及受控Kit启动器已通过阶段独立20+6+5项CPU检查，总控核对8份源码hash。连续3次准入load约0.08–0.10、MemAvailable约110.7GiB、GPU0%均通过，核实Xorg/gnome-shell共存。新正常例实际运行405步/405次离线回放图像；kinematic_sequence_v2判据FAIL（原动作地板截断使raw object-TCP drift约0.151947mm，按既有clamp残差0），实际child exit0、wrapper75（残留自身子进程已清理），抓空尚NOT_RUN。此失败证据保留，01正修复评分解释与真实退出处理，父审后有限一次新同版双例；02已消费失败真实样例进行原生导出/回读，不等成功。本条新实跑优先于下文旧0新增/NOT_RUN快照，不关闭N02/N03或训练许可。证据coordination/decisions/20261203-desktop-coexistence/runtime001_root_review.json；远端/home/qzong/experiments/20261203-desktop-coexist-01-01/runtime001/。


> 2026-12-03 桌面共存规则（用户在项目总控直接变更，优先于旧占用快照）：2026-12-03 用户明确允许已核实的 Xorg、gnome-shell 等 G 类型桌面进程与一个本项目 Isaac 实验共存；它们的存在和少量 CPU 活动不单独触发阻塞。启动前连续采样并记录 uptime、free（按 MemAvailable 字节换算 GiB）、nvidia-smi、ps：每次均须 1 分钟 load ≤ 8、可用内存 ≥ 60 GiB、GPU 利用率 ≤ 20%。这些仅为准入条件，不保证运行后没有竞争。发现其他用户 GPU 计算任务（含 C、M+C）仍须确认共享安排，不能因瞬时利用率低启动；未核实进程类型/身份不得当桌面豁免。本项目 GPU 实验先串行，仅允许一个 Isaac 与轻量桌面共存，多 Isaac/训练并行须另做容量验证。运行中持续监控，资源不足或影响其他任务时只停止本项目自己的任务，不处理他人进程。
> 规则已变更；门禁脚本与监控正由01沿原叶更新，未凭规则变更宣称新运行成功。旧NOT_RUN保留当时结论。

> 2026-12-03 N02/N03 解阻轮次CPU验收：01阶段独立复跑24项序列评分、16项物理配置/门禁、8项case隔离测试全部通过；总控核对4份源码/配置hash与日志。主取放入口评分升级kinematic_sequence_v2（SHA256 ed9f71b5fcee6de9a10a026d68098b911eade86351c4fbad7dee9fae581ebd2c），新增真实逐步phase/command/state/clock序列证据，提前开爪、中途掉落后恢复、缺必要序列/时钟、未显式配置诊断时限均不判成功；动作与原数值门槛保留。30秒任务目标、>60秒初版F5、独立工程墙钟看门狗分开；诊断时限30/60及墙钟1200秒为待确认候选，未自动冻结科研阈值。旧历史405帧样例保留其旧评分版本，不能声称已满足新v2序列要求。证据coordination/stages/01/rounds/20261203-n02-n03-unblock/acceptance.json和01.01/unblock_round/sequence_fix/。
> 同轮在既有build_loading_cell.py/loading_acceptance.py增量准备40mm物理profile及configs/n03_cube40.json：修正仅拦C计算进程的旧门禁，未获例外时他人G图形进程同样阻止启动；物体保持PhysX动态刚体，未用物体位姿setter/跟随代替接触。新增物理command/state/contact JSONL、全携物窗口滑移/双指接触检查，以及normal/miss_grasp独立case（唯一抓取目标+Y0.12m干预、common_config hash与每trial计划）。正式配置仍frozen=false/未定值null。完整纯仿真假设方案A已写为待审核候选：64g、历史摩擦/驱动数值明确为未标定假设，80mm/5s/2mm/100mm验收门槛不降低；命令100/120mm，七路点离线IK可达但不证明路径碰撞/动力学。物理入口SHA256 c0a4771168c3442aa2ce52b37d234a06cbbf4ca0e9e0ccf3effa228adfddf499；方案及日志schema见01.02/unblock_round/。力矩/非预期碰撞、真实运行、标定和完整数据验收仍缺，不关闭N03或训练许可。后续腕姿/DOF日志窄增量另有6项针对性CPU父审通过：post-step实际腕部位置/四元数、实际DOF_names可供独立复算；剥除新增日志后AST与已验收前版一致。02已准备N02-v2和独立物理schema消费清单，实际物理回读仍待新数据，未冒充已实现的物理校验CLI。
> 本轮资源新查时间06:21:57（北京时间）：load0.15、可用内存110GB、GPU总利用率0%，仅查到他人Xorg/gnome-shell两项G进程，显示GPU占用77+48=125MiB；逐进程利用率不可读，不推定为0。现行AGENTS v1.7 §2.4–2.5及账号说明没有桌面共存例外或自动换节点许可。用户随后明确“暂无可用窗口或共存许可，保持现行门禁”。因此本轮不再复查或启动GPU，新episode=0、steps=0、baseline/miss仿真退出码null；N02/N03/R02未完成。后续触发为已确认资源窗口/合法例外或既有每3小时巡检的一次低成本复查，满足条件后才新N02，验收后按依赖续N03及02真实回读。具体解除方案、责任节点和待确认配置集中于coordination/rounds/20261203-n02-n03-unblock/round.json及resource_unblock_decision.json。飞书07:00/项目巡检3小时设置保持。

> 2026-12-03 01:28:38（北京时间）单次原生运行尝试：当次load0.13、可用内存110GB、GPU利用率0%，但GPU仍有他人Xorg PID8890及gnome-shell PID9048，按AGENTS v1.7 §2.4让行，NOT_RUN。未启动regress/Isaac，新增episode=0、steps=0；正常/抓空仿真退出码均null，资源命令exit0不代表仿真成功。入口hash仍4a53591cd6e653b715c4e731762fe5260536bc81e90e971f4a561b715009305c。阶段与总控核对原始四查/所有者及10文件SHA；证据~/experiments/20261203-native-runtime-attempt-01-01-qcDIUO/，本地coordination/stages/01/lifecycle/native_runtime_attempt_acceptance.json。此次尝试已结束，不循环重试；待资源变化后再调度。当前可复现取放仍为历史双例，CPU采集/回读/谱系工具成果保留，N02/N03/R02等正式门禁未关闭。

> 2026-12-03 采集与谱系工具增量验收：01.01已在既有isaac_pick_place.py增量实现command_q、post-step状态、引擎getter时间/step、phase及offline_render_replay映射、raw图像dtype/shape/hash和来源配置记录。入口SHA256=4a53591cd6e653b715c4e731762fe5260536bc81e90e971f4a561b715009305c；阶段独立12项CPU测试及真实采集函数的合成夹具通过，总控复核源码/夹具hash。夹具是故意异常结束的2步synthetic_fixture，不是完整Isaac episode；运行时、像素内参/畸变、完整mesh hash仍未验收。产物~/experiments/20261203-capture-increment-01-01/；本地验收coordination/stages/01/lifecycle/capture_acceptance/acceptance.json。02.02原生诊断适配已获阶段独立验收：远端43项测试（13诊断+11strict+19原生）、本地19项原生测试及8个CLI检查符合预期；源夹具/快照/exported_partial五文件逐字节一致。1command→2post-step、2renders中仅1张图，<u2 [2,3,4] C-order 48字节原样保留；metadata.missing=[]不表示完整。partial可回读，require-complete和training-strict均exit2拒绝。新增sim_isaac/episode_native_capture.py及test_episode_native_capture.py；验收coordination/stages/02/lifecycle/native_adapter_parent_acceptance.json，标准库离线样例coordination/stages/02/lifecycle/native_adapter/exported_partial/。这仍是synthetic_fixture/exception，非新Isaac或完整episode，runtime/mesh/offline映射门禁保持。
> R02严格候选工具此前24项CPU测试及5项父级CLI/API通过，旧405帧诊断v2回读兼容、strict拒绝保持。R03第二批谱系工具已验收28项本地测试（含原11项）和父级8项独立案例：四用途、完整父图/根/会话/内容交集与受限文件字节hash检查、全部祖先模式拒绝；父审修复诊断祖先经派生改标绕过问题。E11只检查冻结输入、selection_validation用途与时间文件顺序，不认证政策批准或事件真实性。外部verificationEvidence报告不受理；actual_isolation_verified=false、training_ready=false始终保持。源码SHA256=b970a532dd9f0f679f2d584b6e9d6e03288aec253f3e95f6d8bebb93056d7839，远端测试NOT_RUN；产物~/experiments/20261203-R03-03-01-lineage-v2/，本地验收coordination/stages/03/lifecycle/e01_acceptance.json。第一批36个CPU案例为历史独立检查，不与本批8例混算。
> 本批新增Isaac episode=0、训练=0。R03等待01/02可核验实际采集manifest与场景接口；原生回读可先用明确标注的部分合成夹具开发。新仿真N01/N02、物理N03、完整训练N04/R02、实际10条采集R03均未关闭。运动学状态赋值、离线回放不得改名成驱动action或在线sensor_capture；GPU与N02→N03门禁不变。用户真机数据/模型“暂无”；独立仿真不因此暂停，正式基线/受控混训仍待N/S/模型/数据/协议。下文较早状态保留为历史快照，以本条限定验收范围为准。

> 2026-12-03 本轮样例验收：按GPU不可用时先历史轨迹的用户要求，同一评分配置对2026-12-02两组405帧轨迹重评分，正常exit0、抓空exit1（未夹持/未抬升/未落位）。正常抬升39.9994mm、落点误差0.04434mm；抓空抬升0。历史代码/URDF/USD哈希与共同命令一致，仅--miss-grasp干预，完整历史环境未归档。本轮CPU评分、导出与完整405帧离线回读通过，总控另验证zip脱离项目目录复跑。新Isaac仍NOT_RUN（当次他人GPU进程门禁），不关闭新仿真N01/N02、物理N03或完整训练N04。远端双例~/experiments/20261203-pick-place-01-01/；本地完整自包含包coordination/deliveries/20261203-pick-place/，验收acceptance.json。


> 总控首轮更新（2026-12-02）：N01 判据及 N02 回归驱动已实现，历史405帧CPU重评分正常通过/抓空失败，四项负例通过；新的Isaac双例运行因他人GPU进程门禁返回75/NOT_RUN，N01/N02未关闭。N03仅完成现状审计，40mm方块物理验收未通过。N04诊断组件已获阶段独立验收：13项CPU测试通过，100步及完整405帧v2包均校验回读通过（~/experiments/20261202-episode-io-02-02/episode_100_v2、episode_405_v2）；training_ready=false，缺action、硬件同步/标定、seed/config/success_reason等，正式N04未完成；真机数据、N/S及模型未锁定。证据：~/experiments/20261202-N01-N02/；本地新管理区coordination/stages/01、02。
> 历史事实修正：L1目录已有两次FAIL、两次MEASURED_GATES_PASS_REVIEW_COLLISIONS，均1850步；最新trial-20261119T005809953057Z，不能概括为物理从未运行。碰撞、力矩、历史滑移窗口仍待审核，60mm毛坯不能替代40mm N03。当前USD仅Loader，旧双臂静态报告及哈希是历史快照。证据：~/experiments/P1-05-L1-20261118/及本地coordination/stages/01/01.02/。下文更早状态与本条冲突时保留为历史记录，以本条限定的验收范围为准。


> 当前修订（2026-12-02）。2026-12-02 视频修复：当前取放入口已改用离线 URDF IK、五次关节过渡、实测连杆位姿的无物理渲染回放。方块实际边长 40 mm，空夹组 405 帧位置恒定、底面 z=0；双指包围盒/TCP 用作运动学夹持近似。九处动作交界的最大单帧 TCP 位移：原始目标 0.056 mm，空夹 0.135 mm。两组原始 IK 判据输出 OK，几何夹持分别为 ENGAGED/EMPTY。 高分辨率采集 2560×1440，发布视频经 Lanczos 缩至 1280×720。下文保留 11 月历史实现与数值。验收与新旧差异见 /home/qzong/experiments/20261202-motion-repair-lOXlfm/验收记录.txt、quality.json 和 comparison.mp4。

日期：2026-11-17　环境：spark-2fa8 / Isaac Sim 6.2 standalone（aarch64）/ `~/isaacsim/python.sh` / headless

## 1. 目标与结果

| 要求 | 结果 | 依据 |
| --- | --- | --- |
| 导入 PiPER-X URDF | 完成，生成 USD 缓存 | `sim_isaac/make_urdf.py` → `sim_isaac/usd/piper_x/piper_x.usda` |
| 臂展 669 mm | **669.53 mm**（+0.53 mm） | `sim_isaac/isaac_pick_place.py` |
| 夹爪 70 mm | URDF/USD 限位 0–70 mm；实测指根间距 0–68 mm | 同上 |
| 跑通一条取放 episode | `PICK_PLACE_OK`，六阶段 IK 残差 ≤ 0.59 mm | 同上 |
| 出渲染视频 | 1280×720 / 60 fps / 405 帧（6.75 s） | `sim_isaac/isaac_pick_place.py --video`；本地 `Spark/isaac_pick_place.mp4` |

三点口径必须先说清，否则数字会被误读：

- **臂展**取"肩→腕"（Link2→Link6）的串联连杆长，不含夹爪与指尖。
- **夹爪 70 mm** 指 URDF 限位（joint7 `+0.035`、joint8 `−0.035`，两指反向平移）。实测满开停在 **68 mm**：Isaac 里把关节目标正好顶到限位值、再叠 1e8 驱动刚度，会触发 PhysX `Illegal BroadPhaseUpdateData - non-finite bounds` 并使整场景发散，所以脚本留 1 mm 余量。
- **episode 的抓取是运动学粘贴**：方块不参与接触，位姿由脚本同步到 TCP；放置点是由构造得到的，**不能作为物理抓取能力的证据**。物理夹持需要另做带真实指垫几何与接触参数的一版。

## 2. 资产缺陷（引擎无关，共三处）

源资产 `~/isaac_test/piper_isaac_sim-master/piper_x_description` 有三处硬伤，均已用尺寸/包围盒数据核实：

1. **Link7 质量与惯量为 0**。补 `mass=0.0264822021416248`、`ixx=iyy=izz=1.4210192754512e-05`。
2. **Link8 网格是错件**：原引用 `J8.dae`，实测尺寸 268 × 93.5 × 42.1 mm、中心 (105.98, 24.78, −21.05)，是腕部外壳件而非手指。改为与 Link7 相同的 `J7.dae`（56 × 76.5 × 24.5 mm、中心 (0, −33.28, −12.25)），并加 `origin=(0.005693928, 0.066954596, 0.000000562)`，使两指在 q=0 时完全重合、沿 y 对称。
3. **夹爪限位超规格**：原 joint7 `[0, 0.05]`、joint8 `[−0.05, 0]`，合计 100 mm。改为 `[0, 0.035]` / `[−0.035, 0]`，总开口 70 mm。两指为**反向**平移，控制时必须 `q8 = −q7`；同号会让两指相向穿越。

修补由 `sim_isaac/make_urdf.py` 从原始 URDF 自动生成，不手改上游文件；生成的 `sim_isaac/piper_x.urdf` 纳入 git，便于审计与重放。

## 3. 量测方法

- **臂展**：加载 USD 后读 Link2…Link6 的世界坐标，四段欧氏距离求和
  `285.030 + 272.640 + 76.860 + 35.000 = 669.530 mm`。
  这与 URDF 中 joint3…joint6 相邻原点的平移量一致，两种口径互验。
- **可达性（补充，口径不同）**：随机 400 个构型下腕心最大水平可达 659.5 mm。受 joint1 的 123 mm 竖直偏置与各关节横向偏置影响，不要与"串联长 669 mm"混用。
- **夹爪**：q=0 与 q=±0.034 下分别读 Link7/Link8 原点间距，得 0.0 → 68.0 mm。

## 4. 场景与 episode

- 方块 40 × 40 × 40 mm，起点 `(0.30, 0, 0.02)`；放置点 `(0.10, 0.30, 0.02)`
- 阶段：home → 预抓取（TCP +100 mm）→ 抓取 → 夹紧（39 mm）→ 抬升（+40 mm）→ 搬运 → 放置 → 松开 → 撤离（+60 mm）
- IK：阻尼最小二乘（有限差分 6×6 雅可比，`damp=0.05`、`step=0.6`、≤120 次），位置误差 + 腕部 z 轴朝下的软姿态约束；TCP 目标经 `ik_tcp` 换算为腕心目标
- 控制：`move_to` 在关节空间做线性插值（每段 25–60 个物理步），再逐帧 `world.step(render=False)` 推进

实测残差：预抓取 0.03 / 抓取 0.03 / 抬升 0.26 / 搬运 0.16 / 放置 0.59 / 撤离 0.17 mm；夹持偏移 ≈ 2e−5 m；方块最终 `(0.10, 0.30, 0.02)` 与目标一致。

## 5. 复现时的注意事项

1. **腕心可达高度上限约 0.20 m**。z=0.34 在偏航大的位置 IK 残差达 150–260 mm（`--probe` 可复现），所以抬升/搬运只能给 TCP +40 mm，不能凭直觉给 +180 mm。
2. **TCP 偏移是固定世界向量**：TCP 在 Link6 局部 `+z 139.8 mm`，腕部朝下时即世界 `−z`。写成 `p + R @ [0, 0, 0.1398]` 会因旋转把 TCP 翻到上方（曾实测夹持偏移 −279.6 mm）。
3. **不要把关节目标设到限位值**：见 §1 的 PhysX 发散。
4. **USD 导入缓存**：`sim_isaac/usd/` 由 `--reimport` 重建，已 gitignore；改过 URDF 必须带 `--reimport`，否则会复用旧 USD 继续报旧限位。
5. **不要边算 IK 边渲染**：在同一物理步里插 `rep.orchestrator.step()` 会让 `ComputeLocalToWorldTransform(0)` 读到过期位姿，IK 残差直接从 0.15 mm 涨到 200 mm 以上（曾出现机械臂停在 home、夹持偏移 z=−0.318 m 的假结果）。`--video` 因此改为两段式：先纯物理跑完 episode 并把每步关节角与方块位姿记进 `TRAJ`，再离线回放渲染，测量结果与渲染互不影响。
6. **轨迹要插值，否则视频一顿一顿**：驱动刚度 1e8，若每段只把目标设到终点，两三个物理步就到位，其余几十帧原地不动。`move_to` 把目标按步摊开，相邻帧差分实测无一帧静止（405 帧中 <0.05 的帧数为 0）。编码用 60 fps，正好对应物理步长 1/60 s，即实时速度。

## 6. 运行方式

```bash
ssh spark2
cd ~/projects/kinchaku-sim

~/isaacsim/python.sh sim_isaac/make_urdf.py                      # 生成/校验修补后的 piper_x.urdf
~/isaacsim/python.sh sim_isaac/isaac_pick_place.py --reimport    # 首次或改 URDF 后
~/isaacsim/python.sh sim_isaac/isaac_pick_place.py               # 复用 USD，数秒出结果
~/isaacsim/python.sh sim_isaac/isaac_pick_place.py --probe       # 可达性探测
```

出渲染视频（需要 Vulkan/EGL 环境变量，`--video` 会在逻辑跑完后回放 405 帧）：

```bash
export LD_PRELOAD=/lib/aarch64-linux-gnu/libgomp.so.1
export VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/nvidia_icd.json
~/isaacsim/python.sh sim_isaac/isaac_pick_place.py --video

cd ~/experiments/isaac_pick_place_video && \
  ~/.conda/envs/qzong-sim/bin/ffmpeg -y -framerate 60 -i rgb_%04d.png \
  -c:v libx264 -pix_fmt yuv420p -crf 20 -movflags +faststart \
  ~/experiments/isaac_pick_place.mp4
```

视频规格：1280×720、60 fps、405 帧（6.75 s，对应物理步长 1/60 s）；本地副本 `Spark/isaac_pick_place.mp4`。

## 7. 与历史脚本的关系

- `~/isaac_test/piper_pick_place.py`（2026-11-16 17:45）是更早的 Isaac 版本，已由本文脚本取代。它有三处问题：IK 目标是腕心而非 TCP、方块用瞬移改位置、夹爪取 ±0.035 顶限位；因此它当时的 `PICK_PLACE_OK` 不能说明抓取能力。该文件仅留作参考，不再维护。
- MuJoCo 版实现已归档到 `archive/mujoco/`，属于非目标引擎的探索记录，不是本课题主线，也不再按其运行方式操作。

## 8. 尚未完成

- 抓取仍为运动学粘贴；要做"能证明物理抓取"的版本，需引入带真实指垫几何的碰撞体与接触参数，并对 40 mm 方块重新标定夹持力与摩擦。视频里的"夹住"同样是运动学跟随，不能当作接触力证据。
