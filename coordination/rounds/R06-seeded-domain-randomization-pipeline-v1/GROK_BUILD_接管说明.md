# Grok Build 接管说明｜擎仓仿真增强研究

**首版交接快照：2026-12-09 00:42；全项目增补：2026-12-09（Asia/Shanghai）。第 8–14 节更新本轮接管规则，R06 最终验收后仍需再核最终 pin。** 工作区为 `/Users/zongqianxun/擎仓-Gift Future Scholar Plan`。本文件和同目录 `grok_build_handoff_source_pins.json` 是跨宿主交接快照，不是 R06 最终验收，也不产生新的 GPU 授权。若 Grok Build 无法读取这台电脑的本地路径，请由用户提供此工作区中的 `coordination/`、所需源场景与代码；不要假定 Codex 聊天 ID 或本机路径在新宿主可直接访问。

## 给接管者的第一条指令

> 接手已有项目，不要新建平行任务树或把候选包当成最终结果。先读本文件、`coordination/tree.json`、`coordination/rounds/R08-R09-evidence-grounded-deliverables-v1/r_status_matrix.json`、本轮 `baseline_gap.json`、`grok_build_handoff_source_pins.json`，逐项复核来源 SHA。沿既有 01–05 分工继续 R06 `R06-seeded-domain-randomization-pipeline-v1`：01 冻结五因素实际 USDA 生成，02 用兼容 OpenUSD 的环境核原始属性/材质/相机与来源闭包，03 运行 100-seed 预注册诊断和分布/泄漏负例，04 独立挑战，05 从空目录串联 01→02→03 并封包。旧 120/140 秒 GPU 授权均关闭；目前不授权 GPU、训练、真机、企业数据访问或外发消息。正式效果、正式成功率和真实泛化均保持 null。需要新资源时先给具体、可审查的门禁与预算，取得用户新授权后再执行。

## 1. 项目目标和权威边界

研究问题是：在**同一批获准企业真实数据 N、相同训练步数 S、模型/初始权重和评测协议**下，研究 PiPER-X 桌面单臂操作策略的仿真数据配比及域随机化对真实泛化的影响。仿真主线是 Spark 上的 Isaac Sim 6.2。当前公开 DROID 样例仅用于字段/适配器工程研究，不能计入企业同批 N；历史仿真诊断、CPU 夹具、短探针均不能自动成为正式训练样本或策略试次。

本地 `agent.md` 是项目规则的旧本地副本，顶部记有用户后来的资源共存修订；Spark 远端 `AGENTS.md`（先前记录 v1.8）和实际源码/运行原件在远端事项上更权威。重新进行远端部署或执行前必须重读远端规则、资源占用和当前安装字节。此工作区顶层**不是 Git 仓库**（本次 `git status` 返回 not a git repository）；不要假设可以从这里拿到 commit 或安全地 `git reset`。已有冻结件保持原字节，新修订写版本化目录。项目中的 `IPADS_RAX` 不属于本任务，勿触碰。

Codex 原管理根聊天 ID `01a2374c-9012-7bc3-8988-7f21d00e75b2`，来源人类聊天 ID `01a23748-cb53-7a21-bbb2-5bb2c12316cb`；原阶段聊天依次为 01 `01a23750-7d9e-7cd3-959d-114939e809f4`、02 `01a23750-9079-7f62-84de-381b52015da3`、03 `01a23750-aa7e-7ae1-a21d-9ef7f1c94f69`、04 `01a23750-c2f0-78e3-a6a3-4788d349a209`、05 `01a23750-e2e9-7e03-a300-236d9b904e8c`。这些 ID 只供追溯，不能当作 Grok Build 的宿主会话或授权凭据。00:42 首版快照曾观察 01–05 为 notLoaded；此后用户要求继续推进，R06 的 01–05 已在原聊天恢复工作。接管时必须重新查询实时状态，不能沿用旧快照。

## 2. 已验收事实，避免误报

最新整项 R01–R09 口径见 `coordination/rounds/R08-R09-evidence-grounded-deliverables-v1/r_status_matrix.json`（SHA `1e536cf0fc5e0885c56d9b3b14557837bbb3a210955c40399584d25ffddbe997`）。**整项验收 1/9** 指任务状态，不是实验成功比例：R01 仅在代理模型仿真范围内整项接受；R02 部分交付；R03 部分且正式样本受阻；R04 受阻；R05 仅候选；R06 部分；R07 受阻；R08 内部研究稿部分；R09 内部论文/结题草稿部分。R08/R09 本轮内部草稿包获独立验收，不等于发表、提交或研究效应成立。

- R02 工程仿真 `full_001` 为一条固定条件轨迹，1850 条 transition、1851 个 online observation；其 `physical_success` 仍 null。公开 DROID 单个调试 TFRecord 为 1 条 119 步，缺该样例的逐步时钟、K/T 和与 PiPER 等价动作语义；企业 N 贡献 0。证据为 `coordination/rounds/R02-data-bridge-v1/acceptance.json`。
- R03 正式合格独立 episode **0/10**，独立原生 scene draw **0**；工程上可回读的旧 episode 不抵正式数量。证据为 `coordination/stages/03/rounds/R03-multi-episode-qualification-v2/status.json`。
- 历史 R03/R06 短原生包有一组 neutral/checker 配对与相机 X+20 mm 单列，9 帧属于同次执行的相关帧；纹理差为描述性像素值，噪声与物体可见覆盖未独立标定，因果/统计阳性 null。相机 X 位移伴随 look-at 朝向变化。证据为 `coordination/rounds/R03-R06-native-factor-v1/acceptance.json`。
- 后续四槽原生计划仅 A1 启动，21.7158180847764 秒后在首条命令前 `Gf.Vec3f` JSON 序列化失败：0 command、0 在线 PNG、0 visibility NPZ。B1/B2/A2 未执行，剩余预算关闭且不复用。旧原件在 `coordination/stages/01/rounds/R03-R06-four-probe-native-140s-v1/partial_handoff_v1.json`，资源关闭在同轮根目录 `resource_closure.json`。CPU 正规化修复通过回归，但上一版战役准入指出实际 native runner 尚未安装该修复；不得把 CPU 修复说成原生已验证。
- R04/R05 只完成 episode 契约、0% 仿真主基线和配比/随机化试验注册。0% 仿真指**固定同一获准企业真实集的纯真实主基线**；100% 纯仿真是另组。企业 N、S、模型/权重、具体训练 seed、许可和正式试次分子/分母均 null；没有正式训练或真机泛化结论。证据为 `coordination/rounds/R04-R05-simulation-first-prereg-v2/final_evidence_index.json`。

## 3. R06 首版交接时点记录（00:42；当前进展见第 10 节）

唯一 dispatch key 为 `R06-seeded-domain-randomization-pipeline-v1`，总控目录 `coordination/rounds/R06-seeded-domain-randomization-pipeline-v1/`。本轮先前的 R06 扫描只有 CPU 静态候选和历史观测，因而开始补可运行的**五因素生成→来源核验→统计审计→独验→一命令复建**。`baseline_gap.json`（SHA `e74884f25703c7c50e7959aa2d3f78beb0953997390fd511c0a3e743b8690cf1`）把旧成果与真实缺口分开。

### 01 生成端在 00:42 的状态：有可运行候选，尚未最终冻结

路径 `coordination/stages/01/rounds/R06-seeded-domain-randomization-pipeline-v1/materialized_v2/`。`build_draw.py` 当前 SHA `7a099bc9f70c7d19fb93be227134ac5d85beb7869c86b0cffe50489ecda1e322`，把对象中心、checker/neutral 材质连接、DomeLight intensity、背景线性 RGB、相机完整 look-at 矩阵这五个**两水平候选**写入单层 USDA，复制项目自生成 `checker32.png`，用 `/usr/bin/usdcat`（本机 Apple USD Tools 0.25.11）重开并读回已写属性。种子仅驱动 Python 的候选值选择，不种 Isaac physics/renderer RNG。

`build_factor_matrix.py` 从 seed 空间选出 32 个覆盖所有 2^5 组合的 seed，输出 `factor_matrix_32_v2/matrix_report.json`，当前 SHA `1543b27913662b0206256de10ba2c628495455f7da17bc420144e346ec3c19d0`。这 **32 个是后选 seed 的 CPU 覆盖夹具，不是 IID 随机实验、原生场景 draw 或 episode**。本次总控对 32/32 包逐个运行 `verify_draw.py` exit 0，核 32 个不同因素位型和 32 个 seed；回执 `handoff_cpu_spotcheck.json` SHA `30b29b6f5df0f6d6490473fc20ab1a48c4435c05de62462f9c442377758074c6`。`cpu_selfcheck.py` 也 exit 0，复现了同 seed 不同 draw ID 的有效因素相同，以及改 USD 数值并重签文件哈希仍会被请求值比对拒绝。

转接前又按 03 已写的固定 seed 范围 **0–99** 实际运行当前 01 生成器并逐包运行 `verify_draw.py`：100/100 构建与 USD 重开校验通过，得到 32 种有效二值配置；03 协议中每因素 20–80 次、每对候选格至少 5 次的 CPU 烟测门均通过。逐项频数与交叉格在 `handoff_100_seed_cpu_diagnostic.json`（SHA `9749163a1e24ba501acc587a9148e460fe21109c6f715ecce495a2f0462427d0`）。这是**总控候选诊断**，并非 02/03 的冻结联合验收，也没有任何原生 draw 或 episode。

总控另从当前生成器独立复现：seed 20261210、不同 draw ID 的场景文件 SHA 分别 `89f39e67…`/`160bf1f8…`，五因素读回完全相同。`effective_identity_challenge.json` SHA `5c80f72520d617bbfe453aeb8a35bc06b582185b7b837d1b4392aff15be61989`。**场景文件 SHA 可能只因 drawId metadata 不同；不能把不同文件哈希当成不同有效因素，更不能当成独立物理场景。**

这仍是单层 USD authored 属性资格。机器人引用后的 composed root、真实材质显示/UV、灯光曝光、渲染器实际输出、物理重置及原生 draw 尚未验证。旧正式低/中/高范围没有因这两个 CPU 水平而解锁。

### 02–05 在 00:42 的状态

02 的 `verify_package.py` 当前 SHA `a1a4d512979707af59d11edd6897631320754158ab699910d1caf0352b52144f`，意图用 OpenUSD 读取实际属性、相机内外参、材质绑定与依赖，并连接现有 episode 契约；`status.json` 仍为 `in_progress`，无本轮 freeze/acceptance。当前默认 `/opt/homebrew/bin/python3` 是 3.14.5 且 `import pxr` 失败，不能直接宣称 02 入口已运行；应寻找实际兼容 OpenUSD/Isaac SDK 的 Python 并记录版本/命令，或在 Spark 上仅作 CPU/只读验证。02 的 README 仍停在早期 draft，不能用其陈旧描述覆盖现有生成件。

03 已写 `protocol.json`（SHA `5e6ce985fe37d38dec852b9fe3fb11aeba31b04a39ce5de3afef5a702e1fc64d`）：预注册 100 个固定 seed 的配置选择烟测，逐因素二值覆盖各 20–80 次、每对候选格至少 5 次；区别 `config_record_id/reset_plan_id` 与真正 native scene draw/reset。总控已按此范围做候选诊断（见上），但 03 自己的统计入口与 02 同包消费、独立验收尚未完成。32 全因子夹具不能代替正式的 100-seed 联合验收。

04 有规则 `rules.json`（SHA `038329572fb46856210dcdafde1924cf0f396bd671d5411f05161014a30b6159`）和一份 `materialized_v2_review.json`；但该回执绑定的是旧 `build_draw.py` SHA `b6dd5bdb…`，现址为 `7a099bc9…`，只能作历史候选观察，**不是当前源最终独验**。需在 01–03 冻结后重跑错 USD 值、错纹理 URI/PNG、相机只移平移、相同有效因素不同 metadata、重复 seed/共变/退化/泄漏等负例，并注明完整 CLI 拒收还是独立数值诊断。

05 仅有 README、导师摘要、来源 inventory 和 `native_validation_proposal.json`；`package_status.json`（SHA `35a33af93a6462a8eae74a1dae6179eea082e2568be4e456683115a574eeea55`）明确 `integrated_replay=false`、`final_manifest=null`、`next_native_proposal_request_ready=false`。草案的 3×35 秒=105 秒仅为 baseline/drawA/drawB 的**候选申请**，0 自动重试、首败停批；未申请/未批准。修复版在真实 Spark 安装、SDK 类型与首帧门禁没有证据前不能升 request-ready。

## 4. 接管后最短可执行路线

1. **重新取证，不盲信路径现址。** 运行 `shasum -a 256 -c` 或读取 `grok_build_handoff_source_pins.json` 自行比对；发现候选源码变化就另封版本，不回写历史回执。读取远端 Spark 规则与本地 `agent.md` 的后续修订。先明确 Grok Build 的工作区映射和唯一写入者，避免与 Codex 端并发编辑。
2. **01 冻结生产件。** 固定 `build_draw.py`、`verify_draw.py`、32 组合夹具及所有外部基础 USDA/PNG/contract pin，给稳定输出位置与独立重建命令。把 factor 值、单位、支持范围、seed_scope、完整相机矩阵、checker 接线和 UV、USD 输出/依赖逐项写入 manifest。让同 seed 不同 draw ID 的有效因素指纹相同。
3. **02 真消费 01 的同一包。** 以独立 OpenUSD API 读实际 scene/依赖，而非只比生成器自报 JSON；请求值、USD 属性、材质连接、UV、相机 K/T、PNG 原字节及包外来源 SHA 均须同一闭包。对当前 Apple `usdcat` 的单层解析和 Spark composed-root 分层标注。输出 `scene_config_qualified`，不得生成虚构的 episode/clock/动作/终态。
4. **03 跑预注册 100-seed 烟测。** 核每维频数、成对格覆盖、唯一 config-plan ID 与来源族 train/validation/test 不交叉；坏 seed、超界、同源复制、因素共变、退化分布和伪物理 reset 要实际拒。32 全因子夹具只作为结构覆盖正控；正式随机化低/中/高范围、策略样本量仍待用户和资源确定。
5. **04 独立挑战、05 封一命令包。** 04 以冻结源码、两次全新目录和同输入旧新负例独验。05 的唯一入口必须真的串 01→02→03、输出固定索引/源哈希/导师报告；坏 pin 或既存输出拒收且无半成品发布。总控再更新 R01–R09 状态；预计 R06 仍为“CPU 生成/审计部分交付，原生效果未证”。
6. **原生验证另开资源决策。** 先把 A1 的 Vec3f 修复实际安装到可回滚的 Spark staging tree，核当前 launcher/guard/预算/ProjectLock、Kit SDK 类型、同帧 render/semantic/depth、material/light/camera getters、首命令前止损及完整原件/partial 回读，再提交具体秒数和停止条件给用户。旧预算不可续用。即使随后跑 3 个短配置集成槽，也只证明采集链与已写配置可见，不足以估五因素效应或成功率。

## 5. 当前可复现命令与环境限制

在项目根运行，仅做 CPU：

```bash
python3 -B coordination/stages/01/rounds/R06-seeded-domain-randomization-pipeline-v1/materialized_v2/cpu_selfcheck.py
python3 -B coordination/stages/01/rounds/R06-seeded-domain-randomization-pipeline-v1/materialized_v2/verify_draw.py coordination/stages/01/rounds/R06-seeded-domain-randomization-pipeline-v1/materialized_v2/factor_matrix_32_v2/matrix-00000
python3 -B coordination/stages/01/rounds/R06-seeded-domain-randomization-pipeline-v1/materialized_v2/build_factor_matrix.py --output /private/tmp/r06-matrix-fresh-UNIQUE
```

前两命令本次分别 exit 0；第三命令属于可运行入口，本次交接未重复运行整套生成。选择一个**不存在**的输出目录。默认 Homebrew Python 可运行 01，但不能 import `pxr`；`usdcat` 在 `/usr/bin/usdcat`。02 的 OpenUSD reader 需另找确实有 `pxr` 的解释器并实测，不能把 `usdcat` 成功偷换为 composed-root 或 renderer 验证。

## 6. Grok Build 需要向用户重新确认的事项

跨宿主权限不能靠复制本说明自动继承。用户已要求转接项目，可在新宿主授权读取所交付工作区并继续当前 CPU 整理；任何新增 Spark GPU 秒数、训练、真机动作、企业数据访问、外部发送或正式实验参数决定仍须新明确授权。尤其企业 N/S/model/weights/许可、正式 seed 和评测分母仍未知，不能填假值。若 Grok Build 无法连 Spark 或读取某些本地大文件，保留具体受限证据和可独立完成的 CPU 分支，不用合成夹具顶替原生。

## 7. 本次 Codex 端小额收尾与停止点

本次已独立执行 01 当前 `cpu_selfcheck.py` exit 0、`verify_draw.py` 单例 exit 0、32/32 全因子候选包逐包 `verify_draw` exit 0，及固定 seed 0–99 的 100/100 实际生成与校验，并固定对应总控回执。另固定上述 23 项来源哈希清单。当前 R06 仍无 01/02/03/05 的联合冻结包与 04 对当前版的最终独验；Codex durable goal 曾因用量限制变为 `usageLimited`，后续用户将其恢复为 `active`；它**未标 complete**，转接不代表本轮联合验收完成。原 01–05 Codex 聊天在交接检查时均为 `notLoaded`；本说明不宣称仍有后台执行。接管者可从本节的确定性输入和第 4 节继续，无需重做此前已验的 R02/R03/R04/R08/R09 包。

---

## 8. 全项目地图与接管顺序（2026-12-09 增补）

本节是交接时的新索引；前面的 00:42 快照保留为历史，凡“当前”“未运行”“源码 SHA”与本节或后续最终验收不一致时，以对应版本的原文件 SHA、独立验收回执和本节更新后的状态为准。请勿按文件修改时间自动认定科学证据升级。

### 8.1 三处权威与一处共享仓库

| 层 | 位置 | 作用 | 接管规则 |
|---|---|---|---|
| 实际 Isaac 仿真源码与安装 | Spark 的 /home/qzong/projects/kinchaku-sim 与当次安装树 | 仿真/物理/运行时的事实来源 | 开工重读服务器 AGENTS.md、STATUS.md、源码 SHA 和当前进程；本机归档不能代替安装回读 |
| 原始实验 | Spark 的 /home/qzong/experiments/<实验 ID> | 原始 command、post、contact、PNG、frame_clock、guard、预算账 | 原包只读，复制品须逐字节绑定原清单；失败和 partial 不修饰成完整试次 |
| 本机协调与镜像 | 本工作区的 coordination/，另有 Spark/、准备资料/、outputs/ | 任务树、决定、阶段 01–05、冻结证据和导师草稿 | 01–05 各写自己的阶段目录，总控写 coordination/rounds/ 与 tree.json；历史 freeze 不原位修改 |
| GitHub 共享副本 | https://github.com/Hixiao639/sim2real-aug-robot-manipulation | 跨宿主代码、文档和可公开清单交接 | 这是公开仓库，当前远端仅有约 72 个树条目；不能把 3.9 GB 原始镜像、凭据或未获分发权资料盲目推入，详见第 12 节 |

项目的研究问题是：在同一批获准企业真实数据 N、相同训练步数 S、同一模型与初始权重、同一评测协议下，比较仿真数据配比和域随机化对 PiPER-X 桌面操作策略真实泛化的影响。执行路径是 P0 准备，P1 仿真和数据资格，P2 配比，P3 域随机化，P4 真机评测，P5 报告与论文。当前仍处于 P1 证据建设；R06 有 CPU 因素生成研究，但未进入正式 P3 效果比较。项目的正式成功率分子、分母和比值均为 null。

本机顶层并非 Git 仓库。不要在这里执行 git reset，也不要假定这份本地归档与服务器权威 Git 工作树相同。GitHub 同步应由单独的、已审查的公开副本工作树进行；若 Grok Build 在新宿主创建副本，先记录原始来源、未跟踪改动和目标分支。

### 8.2 任务树、文件所有权和判定口径

根为 coordination/tree.json 所记 00；阶段 01 可信仿真与采集，02 数据契约与原字节回读，03 配比/随机化/抽样协议，04 独立挑战及评测，05 可重建封包与导师材料。阶段之间共享接口，不共享写入所有权。用户已授权这棵树内部主动交接；这不等于允许 Grok Build 对外发送邮件、提交论文、启动新 GPU 或替用户决定正式实验参数。跨宿主后请把各阶段映射为 Grok Build 可用的真实会话或顺序工作单，不照抄 Codex 聊天 ID 作为执行入口。

R01–R09 整项状态以 coordination/rounds/R08-R09-evidence-grounded-deliverables-v1/r_status_matrix.json 为当前总表；它的 1/9 是“九项中整项接受一项”的交付数，不是项目完成百分比，更不是抓取成功率。某轮 CPU 包被验收，只表示该包注明的工程范围可用，不自动把对应 R 整项标为完成。

| R 项 | 当前整项 | 已证实内容 | 尚缺决定性证据 |
|---|---|---|---|
| R01 | 限定代理模型范围接受 | 40 mm 方块与对称指垫代理模型的仿真取放/抓空物理证据 | 原 CAD 与真机不在该验收范围 |
| R02 | 部分 | 一条 Isaac 固定条件轨迹的工程字段桥接；DROID 公共样例字段研究 | 企业真实 episode、许可、K/T/时钟、跨本体动作定义 |
| R03 | 部分且正式阻塞 | 旧工程轨迹、采集器与 episode 资格审计 | 10 条预分配、带 seed、独立 scene/reset、完整终态的合格 episode；当前 0/10 |
| R04 | 阻塞 | 0% 仿真主基线的结构注册 | 同一企业真实 N、S、模型/初权、具体三 seed、许可与资源 |
| R05 | 候选 | 0/10/25/50/75% 仿真配比方案 | 固定 R04 条件下的训练、评测与正式分母 |
| R06 | 部分 | 历史原生单配对的描述性像素差；本轮 CPU 五因素物化正在整合 | 完整来源闭包、原生 scene draw/渲染/物理、独立噪声、正式因素效果 |
| R07 | 阻塞 | 真机评测清单和失败判据准备 | 获准模型、现场人员/机时/安全放行与正式试次 |
| R08 | 内部稿部分 | 证据约束的研究综合与可复建稿件 | 正式实验和真机结果 |
| R09 | 内部草稿部分 | 论文、结题与导师摘要初稿 | 作者/渠道/许可决定、实际提交回执与正式结果 |

### 8.3 最容易混淆的计数

- 2026-12-04 旧批次记录“10/10 工程采集请求回读”及同轨迹 18,500 动作/18,510 PNG，这证明当时的采集工具可回读；十条的动作和物理状态字节相同，seed 只抽灰度，不符合后来的独立研究资格。R03 后续逐行谱系审计的正式合格数为 0/10。这两个数字描述不同验收层，均保留原证据。
- R02 full_001 的 1,850 command/post/contact 和 1,851 online observation 属同一条固定条件轨迹，不是 1,850 次独立试验，原 physical_success 仍为 null。
- DROID 的一条 119 步公开示教只作字段和许可研究，企业同批 N 的贡献为 0；所选片段缺逐步时间戳、相机 K/T 和与 PiPER 等价的控制语义。平铺 action 与发布方的 joint-velocity 注释存在实测冲突，按具名字段谨慎桥接。
- 三场景短原生探针各 8 动作/9 图，一对 neutral/checker 的 9 帧是同次执行相关帧。相机 X+20 mm 同时重新 look-at。像素差是描述值，不是纹理因果阳性。
- 四槽 ABBA 原生试验只启动 A1，首命令前 Gf.Vec3f JSON 序列化失败，21.7158180847764 秒，0 command/0 online PNG/0 visibility NPZ；后 3 槽未启动，旧 140 秒授权已关闭。后续 CPU normalizer 回归不等于修复已安装/原生验证。
- R06 当前 100 个 seed 配置及 32 种二值有效组合，是 CPU 配置选择和单层 USDA 物化；独立原生 scene draw、physics reset、可正式训练 episode 均为 0。不同 drawId/seed 的文件 SHA 可不同而有效因素完全相同。

## 9. 关键证据与可复现入口

优先从这些文件追溯，不要只读后来的摘要：

| 问题 | 原始索引或独立验收 |
|---|---|
| R01 限定仿真物理结论 | coordination/rounds/20261203-R01-completion/acceptance.json |
| R02 数据桥接与公开样例 | coordination/rounds/R02-data-bridge-v1/acceptance.json；coordination/stages/02/rounds/R02-data-bridge-v1/acceptance.json |
| R03 资格 0/10 | coordination/stages/03/rounds/R03-multi-episode-qualification-v2/status.json；同轮 04/package_review.json |
| R04/R05 结构注册 | coordination/rounds/R04-R05-simulation-first-prereg-v2/final_evidence_index.json |
| R03/R06 历史因子 | coordination/rounds/R03-R06-native-factor-v1/acceptance.json；同轮 05/release_v1/figures/ |
| 四槽 A1 技术中止 | coordination/stages/01/rounds/R03-R06-four-probe-native-140s-v1/partial_handoff_v1.json；同轮 04/a1_stop_review.json；根 resource_closure.json |
| Gf CPU 修复与采集准入 | coordination/stages/01/rounds/R03-native-capture-repair-v1/repair_manifest.json；coordination/stages/01/rounds/R03-native-campaign-admission-v1/campaign_manifest_v1.json |
| R08/R09 内部稿 | coordination/stages/05/rounds/R08-R09-evidence-grounded-deliverables-v1/；04 同轮 acceptance.json |
| R06 当前 | coordination/rounds/R06-seeded-domain-randomization-pipeline-v1/；阶段 01–05 同名 rounds/ |

本机 coordination/ 约 3.8 GiB、44,000 余文件，大量为历史 trial 镜像、PNG、NPZ、USD 运行层和双重封包。索引中有 SHA 并不表示仓库已上传原字节。复现某条结论时先检查所需原包是否在新宿主存在，再按其 freeze/README 命令运行。缺原包时写明“来源原字节不可访问”，不得用后来的 summary 代替独立验收。

## 10. R06 这轮真正需要完成什么

本轮 dispatch key 为 R06-seeded-domain-randomization-pipeline-v1。目标是五因素 CPU 生成及审计链，不是 R06 正式消融效果。本节在 2026-12-09 写入时仍有活跃 01/02/03 阶段工作，后续以新版本验收更新。

1. 01 冻结单一不可变生产者及 0–99 seed 的 100 个真实 USDA 包；五因素分别是物体中心、neutral/checker 材质连接与 UV、DomeLight 强度、背景线性 RGB、完整 look-at 相机矩阵。每包固定外部基础 USDA/PNG/contract、生成器源码 SHA、scene/manifest/asset SHA。32 全二值覆盖矩阵仅作结构正控。
2. 02 用兼容 pxr 的 Python 独立读取同一 100 包，核 package manifest、生产者包外源码 pin、OpenUSD 实际物体/光/背景/材质绑定/UV/相机全矩阵、PNG 原字节与来源清单。缺生产者源码核验时只能给诊断结果，不可给“静态配置已合格”。01/02 曾有 manifest.json 与 draw_manifest.json 文件名不兼容，必须以最终实包 CLI 通路证明已经对齐。
3. 03 对 02 的独立 PXR 回执逐行核源包 SHA、seed/draw、实际因素和有效指纹，然后按冻结 protocol.json 对 seed 0–99 做频数、每对四格最低计数、重复身份、同源 split 泄漏、伪 native 和越界负例。不能直接复制 01 自报 actual_readback 充当 PXR 解析值；USD float32 RGB 需要明确容差和原值保留。
4. 04 对最终冻结源码和同一包独立复跑，挑战坏 USDA、纹理 URI/PNG/UV、相机只改平移、配置不同而有效场景相同、同 seed 不同 draw ID、缺源码 pin、重复 seed、因素共变和 train/eval 泄漏。旧 04/materialized_v2_review.json 只审旧 SHA，不放行新版。
5. 05 真正串联 01→02→03，从两个全新目录重建同字节结果，固定 source manifest、生成索引、读回/统计报告、导师说明；坏 pin、既存输出或缺原包不发布。04 再独立审最终 05 包。

截至本节写入时已观察到一次来源漂移：01 的 materialized_v3/freeze_v1.json 在落盘后 build_draw.py、verify_draw.py 继续修改，导致清单和现址 SHA 不一致。该 v3 是历史失败快照，不能当最终 freeze。01 正改用独立新目录重建；02/03 的早期 100 包 PXR/分布诊断在生产者源码未固定时仅是诊断。接管者先看最终 01–05 acceptance 是否已齐全，再决定是直接复验还是继续修复。

即使 01–05 全部 CPU 验收通过，仍须明确 source_closure_complete=false（机器人外部引用和 composed root 未在本机闭合）、native_scene_draw_verified=false、physical_reset_verified=false、formal_episode=false、纹理统计效应和正式成功率 null。两水平候选不是 R06 已注册但尚未定范围的低/中/高正式扫描。

## 11. 新 GPU 资源前置与失败止损

旧 120 秒和 140 秒批准均已消耗或按停止规则关闭，剩余时间不得迁移。05 的 baseline + 两个配置、3×35 秒 = 105 秒是独立候选，不是已批准预算；在 Gf normalizer 的真实 Spark 安装/源码 pin、已安装 SDK 类型 CPU 回归、回滚清单、当前 ProjectLock/资源检查、同帧材质/灯/相机/语义/深度/时钟首命令门、原始/partial 回读及 04 独验完成前，request_ready=false。获用户新的明确授权、固定 grant 和部署回读后仍须每槽重新准入；任一技术或科学失败按申请书的首败停止，不自动补槽、重试或改阈值。不得把 CPU 配置生成或短探针写成正式训练/真机效果。

## 12. GitHub 同步：必须执行的工作流

目标仓库由用户本轮确认：**https://github.com/Hixiao639/sim2real-aug-robot-manipulation**，当前为公开仓库。用户要求以后每次改完代码都同步 GitHub。这个要求适用于 Grok Build 接管后的每一个可发布代码、配置、文档和来源清单改动，不能只在对话里声称“已同步”。本机顶层尚无 .git；GitHub 上的 AGENTS.md 与 Spark 权威源码也可能不同。接管时先 clone 目标仓库到新工作树、核默认分支和权限、检查是否有人并发提交，再导入本轮可发布修改；不要把本机归档直接 git init 后覆盖远端历史。

**自动执行机制。** 在 GitHub 工作树运行仓库内的 coordination/github_sync/install_hooks.sh，启用 pre-commit 来源/秘密/体积检查和 post-commit 自动 push。Grok Build 每完成一次逻辑代码修改，必须运行 coordination/github_sync/sync_after_change.sh "简短提交说明"；该脚本将暂存可发布改动、检查、提交，post-commit 自动推送，并读回远端 HEAD 验证。任何一步失败时停止继续改写、保存本地 commit 和错误回执，向用户报告未同步，不得说“已上传”。在新的宿主没有 shell、git 或 GitHub 写权限时，先用其可用 GitHub API 实现等效 commit/tree/ref 更新及远端 SHA 读回；没有真实写入能力就明确标未同步，不用自然语言承诺后台自动化。

**公开范围守卫。** 同步“所有修改”指该公开仓库中经审查可发布的版本化代码、配置、文档和轻量清单。绝不提交私钥、凭据、token、个人隐私、企业未许可数据、未经确认分发权的资产、原始大包或临时运行镜像。当前本机约 3.9 GiB/44,000 余文件，含大量 33.6 MiB 运行层，既不适合直接入 Git，也不应把相同 trial 的多份镜像作为不同研究样本。大包留在受控实验存储，GitHub 放内容寻址的 manifest、SHA、获取授权说明和复现命令。若用户日后明确要求公开大数据，先核每个来源的分发许可与 Git LFS/对象存储方案，再单独执行；不借“同步全部”绕过安全边界。

同步脚本还会默认拒绝图片、视频、NPZ/TFRecord、压缩包与办公文档等常见二进制或数据素材；即使很小，也须先独立核分发权。文本 `.usda`/`.json` 仍需提交者人工审查来源，自动检查不能证明版权或隐私合规。

**同步完成的验收**同时要求：本地提交 SHA、目标分支、GitHub 远端 HEAD SHA 相等；新加文档可从 GitHub 读取；本地 git status 对可发布文件干净；未上传清单和原因有记录。自动推送不是自动发布论文、训练模型或分发企业数据。不同宿主应保持单一写入者，Grok Build 开始前先确认 Codex 01–05 已收口，避免一边生成一边推送变化中的 freeze。

## 13. 给 Grok Build 的可直接复制接管提示词

下面整段可作为 Grok Build 新任务的首条消息。用户对 GitHub 同步的授权已在本次人类消息中明确；GPU、训练、真机、企业数据访问与外发授权没有随之增加。

    你接管“擎仓-Gift Future Scholar Plan”已有项目，目标仓库是
    https://github.com/Hixiao639/sim2real-aug-robot-manipulation（公开）。
    先读取工作区内 coordination/rounds/R06-seeded-domain-randomization-pipeline-v1/
    GROK_BUILD_接管说明.md 的全部内容，再读 coordination/tree.json、
    coordination/全周期总控任务单.md、最新 R01–R09 状态矩阵、
    GitHub 仓库 AGENTS.md 与 Spark 服务器当前 AGENTS.md/STATUS.md。
    不要新建平行项目树；沿已有 00 总控和 01–05 分工/文件所有权继续，
    将 Codex 聊天 ID 只作历史追溯，不作新宿主授权凭据。

    先检查 01–05 本轮 R06 最终 freeze/acceptance 的原字节 SHA。
    若完整且经 04 独验，复跑 05 的空目录一命令入口与坏 pin 反例；
    若未齐，完成五因素 USDA 生产者的不可变冻结、02 对同一 0–99
    seed 100 包的独立 PXR 回读、03 对02回执的预注册覆盖/泄漏审计、
    04负例挑战及05两次空目录逐字节复建。特别检查历史 v3 冻结
    源码漂移、manifest 文件名兼容、包内生成器 SHA 与实际源码字节、
    同 seed/不同 draw ID 的有效因素一致性、USD float32 RGB 容差。
    32个组合夹具和100个配置是CPU配置结果，不是原生episode。

    继续区分已验工程能力、历史原生短探针、CPU fixture、技术失败、
    正式政策试次。R03正式合格episode仍0/10；企业N、S、模型/权重、
    具体训练seed、正式分子/分母/成功率仍为null。R06没有独立原生
    scene draw和因素因果效果。旧120/140秒GPU授权已关闭；不要启动
    GPU、训练、真机、读取企业未授权数据或联系外部人员。若需要
    原生验证，只先交可审查的版本pin、安装回滚、资源秒数、首动作
    止损和独立验收计划，等用户单独授权。

    每完成一次可发布代码/配置/文档改动，立即在目标GitHub工作树
    运行 coordination/github_sync/sync_after_change.sh 并核远端HEAD。
    首次克隆后先运行 coordination/github_sync/install_hooks.sh；
    其post-commit会自动push，pre-commit会拒绝私钥/凭据/大文件。
    不得把原始试次镜像、未获许可资产或秘密推到公开仓库；
    用SHA清单说明未公开的大包。若push失败，停止并报告未同步，
    不能将本地commit当成GitHub已更新。每次阶段交付都写明本地
    commit、远端commit、分支、被排除的文件、验证命令与结果。
    不要覆盖他人并发提交；先fetch/rebase或做冲突审查。

    最终向用户交付：R06统一CPU包及04独验、R01–R09真实状态、
    明确null结论、下一笔原生验证的门禁/预算、GitHub同步SHA与
    未同步清单。用户没有要求提交论文或发送外部消息。

## 14. 接管前的逐项检查单

- [ ] 目标工作树、GitHub 仓库与 Spark 实际源码分别定位；AGENTS/STATUS 重新读取。
- [ ] 01–05 的当前轮次状态与唯一写入者核对；没有对同一 freeze 并发改字节。
- [ ] R01–R09 矩阵每条证据 SHA 与现址一致，旧索引错误按 04 index_pin_audit 显式标明。
- [ ] R06 01 生产包首/末 seed 与源码 SHA 匹配；02 独立 PXR；03 仅消费该回执；04 负例；05 两次空目录一致。
- [ ] 正式成功率、企业 N/S/model、原生 scene draw、合格 episode 等未证值仍为 null/0 的正确字段，不混用。
- [ ] 公开 GitHub 同步的文件白名单、未上传原始资料清单、私钥/凭据检查及远端 HEAD 验证完成。
- [ ] 新 GPU/训练/真机/外部联系仍有独立人类授权门，不因交接或 GitHub 同步自动放行。

## 15. 本次公开同步与 R06 增量核查

本说明及 `coordination/github_sync/` 中六个同步说明/脚本/钩子文件，已写入用户指定公开仓库 `main`，提交为 [`7e1d5f9fafa0b728bfbeae43a635a682b0dfa5b0`](https://github.com/Hixiao639/sim2real-aug-robot-manipulation/commit/7e1d5f9fafa0b728bfbeae43a635a682b0dfa5b0)，远端 HEAD 已独立读回一致。上传范围仅这七个可公开文本文件。原始试次镜像、私钥、企业资料、尚未核定分发权的资产及 3.9 GiB 本地归档未上传；本机目录不是 Git 工作树，不能把“本机 git status 干净”当作已完成条件。同步脚本在隔离 Git 仓库验证：七个安全文件通过，凭据样式 `.key` 文件被拒绝。Grok Build 必须在其实际 clone 中安装钩子并逐次执行同步命令；本机的测试不能代替新宿主的自动同步验收。

01 随后形成 `materialized_v4/freeze_v1.json`，SHA256 `dc8c10f1f3d9df481674f19a27971aea05e8048cbaea6b8507da1e3e4b59e473`。总控逐项复核其中六个生成源码 pin 与现址原字节一致，并用其固定 `seed_corpus_0_99_frozen/`、报告 SHA `f460e495481409885527e964c146ba1d83e082563ba7b0e4960104ba3a87d317`、生成器 SHA `6761d6dac4c576b956aedd6837d292407cc0215a49b7df5f04d1cf4f64583861` 实跑 02 当前 PXR `audit_corpus.py`：exit 0，100 包、32 种有效因素、`generator_source_byte_verified=true`，输出 SHA `127629aa82350be36fc4b5c211ab7bf6d40d4fd35d1aa018957a0e299beb80b2`。这个结果仍是当前 02 CLI 的定点复核，不能自动替代 02/03 新版冻结和 04/05 最终独验；外部 PiPER-X USD 引用仍未在本机闭合。

总控还以同一 v4 首包运行 02 当前 `challenge.py`，发现合成正控只重签 `draw_manifest.json`、没有同步双清单别名 `manifest.json`，因此脚本 exit 1，报 `aliases differ`。这是负例测试夹具的版本兼容缺口，已交 02 修订；不能把它写成 8 案最终通过。02/03/04/05 正在按同一 v4 冻结包继续收敛。接管前检查最新各阶段 acceptance、最终脚本 SHA 与 GitHub 提交；以最新验收取代本节过程回执，但保留此失败作为历史修订证据。
