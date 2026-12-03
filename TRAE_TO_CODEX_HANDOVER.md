# Trae to Codex handover guide

## Boundary

The RAX reproduction workspace (`/Users/zongqianxun/IPADS/RAX`) and the Gift Future Scholar simulation project are separate projects. Do not merge their source trees.

The supplied project-history document states that the canonical Gift Future Scholar repository is on `spark-2fa8` at `/home/qzong/projects/kinchaku-sim/`; the Mac copy is a read-only archive. Migration therefore means opening the same remote directory in VS Code with Codex, not copying code out of Trae or creating a parallel local implementation.

## Before leaving Trae

In a Trae Remote-SSH session already attached to `spark-2fa8`, paste the following prompt. It creates one factual handover note only; it must not run a simulator, change source, move files, or expose credentials.

```text
这是一次“Trae → Codex 交接审计”，不是开发任务。当前服务器权威目录是
/home/qzong/projects/kinchaku-sim。请严格遵守仓库 AGENTS.md。

先完成开工前 60 秒：读取 STATUS.md、AGENTS.md、docs/11_PiPER-X仿真接入与首条episode.md，
并执行 git status --short、git log --oneline -5、grep -rn "TODO\|FIXME\|待确认" docs/ sim_isaac/。

不要运行 Isaac Sim、不要执行任何机器人/集群任务、不要移动或删除文件、不要改写既有文件，
不要输出密钥、内网地址或私钥。

只新建一份编号连续的 docs/<下一个两位序号>_Codex交接包_YYYYMMDD.md；若已有同名/同号，
先说明冲突并停止。文档须含版本、日期、适用范围、信息来源和状态声明，并逐项如实写出：
1) HEAD commit、分支、working tree 是否干净；
2) 当前已验证的环境/运行事实（只引用 STATUS.md、docs/11 或本次命令输出）；
3) 代码地图：sim_isaac/、configs/、scripts/、experiments/、logs/ 的职责与关键入口；
4) 最近一次已验证运行及其证据路径；没有证据则写“未找到”；
5) 未完成事项、已知失败、假设及其影响；
6) 不可违反的约束：Isaac Sim 6.2 standalone、只在 sim_isaac/ 主线修改、运行前占用检查、
   服务器为唯一权威、副本不可回写；
7) 给下一位 Codex 的最小安全起步命令，包含只读检查和首个可运行验证命令。

写前按 AGENTS.md 做全库检索确认编号/交叉引用；写后只汇报新文件路径、验证依据和仍需用户确认项。
```

## First Codex session in VS Code

1. Use VS Code **Remote-SSH** to connect to `spark-2fa8`.
2. Open exactly `/home/qzong/projects/kinchaku-sim/`, rather than the Mac archive or the RAX workspace.
3. Start a fresh Codex chat in that remote workspace and paste the following:

```text
你正在接续已有的“擎仓 - Gift Future Scholar Plan”项目，不是新建项目。
服务器目录 /home/qzong/projects/kinchaku-sim 是唯一权威副本；本地 Mac 归档不可回写。

在做任何修改、安装、仿真或集群任务前：
1) 完整读取 AGENTS.md、STATUS.md、最新的 docs/*Codex交接包*.md 和 docs/11_PiPER-X仿真接入与首条episode.md；
2) 执行只读核查：git status --short、git log --oneline -5、ls sim_isaac/、
   grep -rn "<本轮任务关键词>" docs/ sim_isaac/；
3) 用中文输出“当前事实 / 已有实现 / 本轮最小改动方案 / 需我确认项”。

本轮先不要运行 Isaac Sim、不要启动训练或 sbatch、不要移动/删除文件、不要创建平行实现，
也不要输出任何凭据。等我确认具体任务后再执行。
```

## Every later Codex task

Keep the initial prompt short and task-specific after the handover has been read:

```text
在继续前，先按 AGENTS.md 读取 STATUS.md、最新 Codex 交接包和与“<任务>”直接相关的代码/文档。
只修改既有 sim_isaac/ 主线中的必要文件；不要使用 ~/isaac_test/ 或 archive/mujoco/。
先给出影响面、最小验证命令与预期输出；涉及运行前先做四项占用检查并把结果写入本轮记录。
完成后提供修改清单、验证证据、全库旧值检索结果与未决项。
任务：<在这里写具体目标>
```

## Recommended division of labour

- Trae: make the one-time, source-grounded handover package while its remote context is already open.
- VS Code Codex: read the package, work directly in the server canonical checkout, run checks/tests, and maintain the existing `STATUS.md`/documentation rules.
- RAX: remain an independent reproduction project; borrow no environment assumptions from the GB10/aarch64 Isaac Sim 6.2 project without an explicit compatibility check.
