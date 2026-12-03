# Spark 账号使用说明（本项目专用）

> 2026-12-03 桌面共存规则（用户在项目总控直接变更，优先于旧占用快照）：2026-12-03 用户明确允许已核实的 Xorg、gnome-shell 等 G 类型桌面进程与一个本项目 Isaac 实验共存；它们的存在和少量 CPU 活动不单独触发阻塞。启动前连续采样并记录 uptime、free（按 MemAvailable 字节换算 GiB）、nvidia-smi、ps：每次均须 1 分钟 load ≤ 8、可用内存 ≥ 60 GiB、GPU 利用率 ≤ 20%。这些仅为准入条件，不保证运行后没有竞争。发现其他用户 GPU 计算任务（含 C、M+C）仍须确认共享安排，不能因瞬时利用率低启动；未核实进程类型/身份不得当桌面豁免。本项目 GPU 实验先串行，仅允许一个 Isaac 与轻量桌面共存，多 Isaac/训练并行须另做容量验证。运行中持续监控，资源不足或影响其他任务时只停止本项目自己的任务，不处理他人进程。

> 适用账号：`qzong@spark-2fa8` ｜ 建立日期：2026-11-14
> 用途：本项目（仿真数据生成、模型训练、评测）的算力入口
> 说明依据：2026-11-14 实际登录探测结果 + 服务器侧 `AGENTS.md`
> 当前执行策略：2026-11-18 v1.2。2026-11-18 用户确认：在 spark-2fa8 检查占用后用 bash 运行；当前不使用 Slurm 提交，也不申请 /cluster 写权限。长任务和多 seed 不自动转 sbatch；多 seed 可在本节点依次运行。 下文 Slurm 命令仅为已停用的历史参考。
> 历史修订：2026-11-16 v1.1 执行方式改为「登录节点 bash 直跑 + 跑前占用检查」（导师指示），Slurm 退为备选

---

## 1. 账号定位：它是什么、不是什么

### 1.1 一句话定位

Spark 账号是**一台共享 GPU 集群（3 节点 NVIDIA DGX Spark）上的普通用户账号**，通过 SSH 经 FRP 内网穿透访问，当前检查占用后通过 bash 使用算力。

### 1.2 在本项目中的功能定位

| 角色 | 说明 |
|---|---|
| ✅ 仿真数据生产机 | 批量生成带域随机化的仿真 episode（物体位姿/光照/纹理/背景/相机） |
| ✅ 模型训练机 | 五档配比 × 3 seeds、五维随机化 × 3 强度的训练任务 |
| ✅ 评测机 | 仿真环境内每场景 ≥100 次的自动化评测 |
| ✅ 实验记录存放点 | `results.csv`、日志、checkpoint |
| ❌ 不是代码仓库 | 代码以本地/Git 为准，集群上只放运行副本 |
| ❌ 不是个人电脑 | 无 sudo、无 root、不能改系统 |
| ❌ 不是对外服务 | 不要在上面起 Web 服务/端口监听 |
| ❌ 不是无限容量网盘 | 本地盘 3.7T 为节点本地，共享盘 `/cluster` 12T 且当前无个人写权限 |

### 1.3 为什么这个账号对本项目特别重要

- 本项目 P2/P3 阶段合计约 **69–72 组训练**（每组 3 seeds），本地机器跑不动。
- 集群正好 **3 个节点、每节点 1 张 GPU**，天然对应"3 个随机种子并行"，与实验设计的 3-seed 口径吻合。
- `debug` 分区单作业上限 4 小时，适合冒烟测试；`gpu` 分区 7 天，适合正式训练。

---

## 2. 实测资源规格

### 2.1 集群

| 项 | 值 |
|---|---|
| 调度系统 | Slurm 23.11.4 |
| 节点 | 3 台：`spark-05e4`(spark-0, 10.180.70.10)、`spark-9edf`(spark-1, 10.180.70.11)、`spark-2fa8`(spark-2, 10.180.70.12) |
| 每节点 GPU | 1 × NVIDIA GB10（`--gres=gpu:1`） |
| 每节点 CPU | 20 核 |
| 每节点内存 | 约 116 GB（`free` 显示 121 GB） |
| 分区 | `debug`(4h)、`gpu`(7d)、`compute`(7d)、`all`(14d)、`persistent`(14d) |
| 架构 | **aarch64（ARM64）** |
| 系统 | Ubuntu 24.04.3 LTS |
| 驱动 / CUDA | 580.142 / CUDA 13.0（`/usr/local/cuda`） |
| 共享存储 | `/cluster`，BeeGFS，12T（已用 5.5T） |
| 节点本地盘 | 3.7T（`/`，已用 1.4T） |

### 2.2 账号权限边界（实测）

| 项 | 状态 | 影响 |
|---|---|---|
| 用户 | `qzong`，uid/gid 20008 | — |
| Home | `/home/qzong`（节点本地，仅 spark-2fa8） | 换节点可能读不到 → 见 §4.2 |
| sudo | **无** | 不能 `apt install`，只能 conda/pip |
| docker | 已安装，但**无 socket 权限** | 不能用容器，除非申请入组 |
| `/cluster` 根目录 | **不可写** | 无 `/cluster/home/qzong`，需管理员创建 |
| SSH | 仅私钥登录，密码禁用 | 私钥必须妥善保管 |
| 公网 | pypi、清华镜像可达 | 可直接 pip 安装 |
| 时区 | UTC（比北京时间晚 8 小时） | 日志时间要换算 |

---

## 3. 登录流程

### 3.1 前置：私钥位置与权限

私钥的正式位置是 `~/.ssh/qzong_ed25519`，权限必须是 600（权限不对会被直接拒绝）。

```bash
chmod 600 ~/.ssh/qzong_ed25519
```

项目内 `Spark/qzong_ed25519` 只是备份副本，不要用它登录。相对路径只在该目录下有效，在项目根目录执行会报 `Identity file ... not accessible`，随后变成 `Permission denied (publickey)`。

> **安全要求**：私钥等同账号密码。不要提交到 Git、不要发到群里、不要上传网盘。

### 3.2 主入口（香港 FRP）

```bash
ssh -i ~/.ssh/qzong_ed25519 -p 22123 qzong@frp.kokocloud.top
```

### 3.3 备用入口（腾讯云 FRP，香港不可达时）

```bash
ssh -i ~/.ssh/qzong_ed25519 -p 22035 qzong@frps.tencent.kokocloud.top
```

### 3.4 已配置：只敲 `ssh spark2` 即可登录

`~/.ssh/config` 已写入以下配置，无需再手动指定 `-i/-p`：

```
Host spark2
    HostName frp.kokocloud.top
    Port 22123
    User qzong
    IdentityFile ~/.ssh/qzong_ed25519
    ServerAliveInterval 30
    ServerAliveCountMax 3
    TCPKeepAlive yes

Host spark2-cn
    HostName frps.tencent.kokocloud.top
    Port 22035
    User qzong
    IdentityFile ~/.ssh/qzong_ed25519
    ServerAliveInterval 30
    ServerAliveCountMax 3
```

用法：

```bash
ssh spark2          # 主入口
ssh spark2-cn       # 备用
```

### 3.5 首次登录自检（30 秒）

```bash
hostname                 # 应为 spark-2fa8
whoami                   # qzong
nproc                    # 20
sinfo                    # 看到 debug/gpu/compute 等分区
nvidia-smi               # 看到 NVIDIA GB10
df -h /home /cluster     # 确认磁盘
```

---

## 4. 目录与存储规范

### 4.1 两个存储位置的区别

| 位置 | 类型 | 可见范围 | 用途 |
|---|---|---|---|
| `/home/qzong` | 节点本地 NVMe | **仅 spark-2fa8** | 代码、conda 环境、日志、临时数据 |
| `/cluster` | BeeGFS 共享 | 全部节点 | 跨节点数据、数据集、模型权重（**当前无写权限**） |

> 这是最容易踩的坑：在登录节点（spark-2fa8）用 `/home/qzong` 跑通，提交到 `spark-05e4` 后路径不存在、作业直接失败。

### 4.2 建议的目录结构

```
/home/qzong/
├── projects/kinchaku-sim/     # 代码（git clone）
├── conda-envs/                # 或直接用 /opt/miniforge3/envs
├── data/                      # 历史目录示例；当前产物写 ~/experiments/，空间不足先评估
├── logs/                      # Slurm 日志
├── ckpt/                      # 模型权重
└── results.csv                # 实验总账
```

### 4.3 共享目录（申请已取消，2026-11-18）

当前 `/cluster` 下有 `apps / datasets / home / models / projects / scratch / shared / slurm`，但 `qzong` 在根目录**无写权限**，也不存在 `/cluster/home/qzong`。

当前不申请共享目录；任务在 spark-2fa8 用 bash 运行，产物写 ~/experiments/，日志写 ~/logs/。原申请及跨节点提交方案已作废。

---

## 5. 环境搭建（ARM64 注意事项）

### 5.1 基础环境

系统已预装 miniforge（`/opt/miniforge3`，conda 26.3.2），直接使用，不要自己装 Anaconda。

```bash
source /opt/miniforge3/etc/profile.d/conda.sh
conda create -n qzong-sim python=3.11 -y
conda activate qzong-sim
```

建议写进 `~/.bashrc`，避免每次手动 source：

```bash
echo 'source /opt/miniforge3/etc/profile.d/conda.sh' >> ~/.bashrc
```

### 5.2 pip 镜像

```bash
pip config set global.index-url https://pypi.tuna.tsinghua.edu.cn/simple
pip config set global.trusted-host pypi.tuna.tsinghua.edu.cn
```

### 5.3 PyTorch（重点：aarch64 + CUDA 13）

系统 Python 无 torch，需自行安装。**不要直接 `pip install torch`**——默认可能装上 CPU 版或 x86 轮子。按以下顺序验证：

```bash
# 方案 A：官方 CUDA 轮子索引（确认是否有 aarch64 版本）
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu130

# 方案 B：NVIDIA 官方 PyPI
pip install torch --index-url https://pypi.nvidia.com

# 验证（必须三项都通过）
python -c "import torch; print(torch.__version__, torch.cuda.is_available(), torch.cuda.get_device_name(0))"
```

若 A/B 都不行：

- 查 PyTorch 官网对应 aarch64 + CUDA 13 的安装矩阵；
- 或申请 docker 权限后使用 NGC PyTorch 容器（最稳，但当前无权限）。

> 判定标准：`torch.cuda.is_available()` 必须为 `True`，且设备名为 `NVIDIA GB10`。只看到版本号不算成功。

### 5.4 仿真引擎（ARM64 可行性）

| 引擎 | ARM64 预期 | 备注 |
|---|---|---|
| MuJoCo | 较可行 | `pip install mujoco`；headless 需 `MUJOCO_GL=egl` |
| ManiSkill / SAPIEN | 待验证 | 装完先跑官方 demo |
| Genesis | 待验证 | 较新，注意版本 |
| Isaac Sim / Isaac Lab | **Isaac Sim 6.2 已实测可用** | 用 standalone zip 安装；pip 方式缺扩展不可用。需 `LD_PRELOAD` 与 `VK_ICD_FILENAMES`，详见 [10 文档](file:///Users/zongqianxun/擎仓-Gift%20Future%20Scholar%20Plan/10_BC调研结果_20261116.md) |
| PyBullet | 可行（兜底） | 渲染质量一般 |

> **2026-11-16 实测**：standalone 6.2 在 spark-2fa8 上 headless 启动成功，识别 GB10（sm_121），Replicator RGB 输出正常；pip 安装的 6.2/6.1 均因缺少 `isaacsim.anim.robot.schema` 启动失败。注意 Home 为节点本地盘，另外两个节点需单独安装。

**验证脚本（逐个跑，出图即通过）：**

```bash
MUJOCO_GL=egl python - <<'PY'
import mujoco
print("mujoco", mujoco.__version__)
m = mujoco.MjModel.from_xml_string("<mujoco><worldbody><geom type='plane' size='1 1 .1'/><body pos='0 0 .5'><geom type='sphere' size='.1'/></body></worldbody></mujoco>")
d = mujoco.MjData(m)
r = mujoco.Renderer(m, 256, 256)
mujoco.mj_forward(m, d)
r.update_scene(d)
img = r.render()
print("render ok", img.shape, img.mean())
PY
```

若报 `libEGL.so.1` 缺失：属系统库问题，无 sudo 无法自行 apt 安装，**提交管理员**；临时可试 `MUJOCO_GL=osmesa`。

---

## 6. 作业流程（检查占用后 bash 直跑）

### 6.1 常用命令

跑任何任务前先看占用：

```bash
uptime                                              # 20 核的 load average
free -g                                             # GB10 统一内存，可用内存看这里
nvidia-smi                                          # GPU 利用率与他人进程
ps -eo user,pcpu,pmem,comm --sort=-pcpu | head -8    # 谁在吃 CPU
who                                                 # 还有谁在线
```

Slurm 历史参考（当前停用）：

```bash
sinfo                          # 分区与节点状态
squeue -u qzong                # 我的作业
scontrol show job <JOBID>      # 作业详情（含 StartTime/Reason）
scancel <JOBID>                # 取消
scancel -u qzong               # 取消我的全部作业
```

### 6.2 默认方式：登录节点 bash 直跑

导师指示（2026-11-16）：**用 bash 即可，用之前看一下有没有别人占用。**

```bash
# 1) 占用检查（必做）
uptime; free -g; nvidia-smi; who
ps -eo user,pcpu,pmem,comm --sort=-pcpu | head -8

# 2) 直接跑（长任务挂后台，日志落 logs/）
cd /home/qzong/projects/kinchaku-sim
mkdir -p /home/qzong/logs
setsid nohup bash scripts/run_render_demo.sh > /home/qzong/logs/render_$(date +%m%d_%H%M).log 2>&1 &
tail -f /home/qzong/logs/render_*.log
```

**让行标准**（满足任一条就等，不抢占）：

| 信号 | 阈值 | 怎么看 |
|---|---|---|
| CPU 负载 | 1 分钟 load average > 8（20 核的 40%） | `uptime` |
| 可用内存 | < 60 GiB（MemAvailable 字节换算） | `free -g` |
| GPU | GPU 利用率 > 20%；他人计算任务无共享安排；未核实进程不作桌面豁免 | `nvidia-smi` |
| 其他用户 | 发现其他任务须核实共享安排；已核实桌面G及少量CPU活动不单独阻塞 | `who` + `ps` |

- GB10 是统一内存，`nvidia-smi` 的显存栏不可信，内存一律看 `free -g`。
- bash 直跑可以作正式记录，但日志里必须有 hostname、起止时间、PID，便于追溯。
- 跑完确认进程已退出（`ps -ef | grep <脚本名>`），不留僵尸进程。

> 长任务继续使用 bash 配合 tmux/nohup；多 seed 在本节点依次运行。每次运行前检查占用，不自动切换 sbatch。

### 6.3 历史参考：Slurm 批作业（已停用，以下示例不执行）

`~/jobs/train_mix.sh`：

```bash
#!/bin/bash
#SBATCH -J mix_r25_s0
#SBATCH -p gpu
#SBATCH --gres=gpu:1
#SBATCH -c 8
#SBATCH --mem=48G
#SBATCH -t 24:00:00
#SBATCH -o /home/qzong/logs/%x_%j.out
#SBATCH -e /home/qzong/logs/%x_%j.err
#SBATCH -w spark-2fa8          # 共享目录申请下来前，先锁定节点

set -euo pipefail
source /opt/miniforge3/etc/profile.d/conda.sh
conda activate qzong-sim

cd /home/qzong/projects/kinchaku-sim
python train.py \
  --config configs/P2_r25.yaml \
  --sim-ratio 0.25 \
  --seed 0 \
  --steps 50000 \
  --out /home/qzong/experiments/P2_r25_none_s0
```

提交：

```bash
mkdir -p /home/qzong/logs
sbatch ~/jobs/train_mix.sh
squeue -u qzong
tail -f /home/qzong/logs/mix_r25_s0-*.out
```

### 6.4 3 seeds 并行（利用 3 节点）

```bash
for s in 0 1 2; do
  sbatch --export=ALL,SEED=$s -J mix_r25_s$s ~/jobs/train_mix.sh
done
```

脚本内用 `--seed ${SEED:-0}` 接收。三个作业会分别落到空闲节点，正好对应实验设计的 3 seeds。

> 注意：在共享目录可用之前，用 `-w spark-2fa8` 锁定节点会让 3 个作业排队串行。这是当前现实限制，申请目录后即可并行。

### 6.5 作业状态说明

- `PD (BeginTime)`：正常现象，控制器会给约 1–2 分钟的启动延迟；超过 10 分钟再排查资源请求。
- `PD (Resources)`：资源不足，等或降低 `--mem/-c`。
- `R`：运行中。`CD`：完成。`F`：失败，先看 `.err` 日志。

---

## 7. 数据流转（本机 ↔ 集群）

### 7.1 上传代码（推荐 Git，不用 scp）

```bash
# 本地
git push origin main
# 集群
ssh spark2 'cd ~/projects/kinchaku-sim && git pull'
```

### 7.2 上传/下载数据（rsync）

```bash
# 本机 → 集群
rsync -avP -e "ssh -i ~/.ssh/qzong_ed25519 -p 22123" \
  ./data/local/ qzong@frp.kokocloud.top:/home/qzong/data/incoming/

# 集群 → 本机（取结果）
rsync -avP -e "ssh -i ~/.ssh/qzong_ed25519 -p 22123" \
  qzong@frp.kokocloud.top:/home/qzong/experiments/ ./experiments/
```

### 7.3 大文件与断点

- 数据保存在本节点 ~/experiments/，运行前检查剩余空间；空间不足时暂停并评估，不以申请 /cluster 为前置条件。
- rsync 支持断点续传；FRP 隧道不稳时重跑即可。
- 关键 checkpoint 与 `results.csv` 每周回传本地一份，防止节点故障丢结果。

---

## 8. 本项目标准操作流程（SOP）

### 8.1 每周固定动作

| 步骤 | 动作 | 命令/说明 |
|---|---|---|
| 1 | 在服务器工作区开发（Remote-SSH 打开 `/home/qzong/projects/kinchaku-sim`） | 文档与代码都在服务器，本地只作归档 |
| 2 | 提交改动 | `git commit`（服务器侧仓库，本地无副本可推） |
| 3 | 占用检查 + 小规模验证（1 条 episode / 100 step） | 查 `uptime`/`free -g`/`nvidia-smi` 后 `bash` 直跑 |
| 4 | 正式训练/渲染 | 无占用冲突时 `bash` 直跑；长任务用 tmux/nohup 并记录日志 |
| 5 | 结果回收 | 日志 + `results.csv` + checkpoint |
| 6 | 清理 | 删除临时文件、取消无用作业 |

### 8.2 任务与集群的对应关系

| 项目任务 | 在 Spark 上做什么 | 执行方式建议 |
|---|---|---|
| P1-04 仿真可运行性验证 | 装引擎、跑 demo、出图 | `bash` 直跑（查占用） |
| P1-05 场景搭建 | 调试参数化脚本 | `bash` 直跑（查占用） |
| P1-06 数据生成 | 批量生成 episode（CPU/GPU 均可） | 检查占用后 `bash` 运行 |
| P1-12 纯真机基线 | 3 seeds 训练 | 检查占用后本节点 `bash` 依次运行 3 seeds |
| P2-02 五档混训 | 15 组训练 | 检查占用后本节点 `bash` 串行 |
| P2-03 仿真评测 | 每场景 ≥100 次 | `bash` 直跑（查占用） |
| P3-02/03 随机化扫描 | 21+ 组训练 | 检查占用后本节点 `bash` 串行 |
| P4 真机阶段 | **不用 Spark**（真机在企业） | — |

### 8.3 提交前检查（防白跑）

- [ ] 服务器工作区已 `git commit`（不留未提交状态）
- [ ] `conda activate qzong-sim` 后 `torch.cuda.is_available()` 为 True
- [ ] 已做占用检查（`uptime` / `free -g` / `nvidia-smi` / `ps`），无人占用才开跑
- [ ] 当前采用 bash，按可用资源控制任务规模
- [ ] 输出路径存在且可写
- [ ] 作业名含实验 ID（如 `P2_r25_none_s0`），方便追溯
- [ ] 长任务用 tmux/nohup，日志含主机、PID、起止时间
- [ ] 已设置 checkpoint 间隔与断点续训

---

## 9. 注意事项（务必遵守）

### 9.1 安全

1. **私钥不外传**：不提交 Git、不发群、不上传网盘；权限保持 600。
2. 不在集群上存放企业敏感数据（模型权重、产线数据）的未授权副本。
3. 发现私钥泄露，立即联系管理员更换密钥。

### 9.2 权限

4. **无 sudo**：不要尝试 `apt install`、改系统配置、动 `/opt` 与 `/usr/local`；缺库找管理员。
5. **无 docker**：容器方案暂不可用，环境一律 conda + pip。
6. `/cluster` 根目录不可写：不要反复尝试 `mkdir`，当前使用本节点存储。

### 9.3 共享礼仪（这是 3 人以上共用的机器）

7. **登录节点可以跑任务（含渲染、训练），但跑前必须做占用检查**：`uptime` / `free -g` / `nvidia-smi` / `ps`。依本页最新桌面共存规则连续采样与监控，不把轻量桌面当作重计算占用。
8. 不要占满 CPU/内存：`--mem` 按需申请，别默认拉满。
9. 作业结束后清理临时文件与无用 checkpoint；`/cluster` 已用 5.5T/12T。
10. 不要长期挂交互式会话占着 GPU；调试完 `exit`。

### 9.4 架构与内存

11. **aarch64**：所有 pip 包必须是 ARM 轮子；遇到 `No matching distribution` 先判断是不是架构问题，不要反复重试。
12. **GB10 是统一内存**：CPU 与 GPU 共用约 128GB，`nvidia-smi` 不显示独立显存占用。监控用 `free -g`；OOM 可能是整机内存不足，不只是显存。
13. **无多卡**：每节点 1 张 GPU，不要写死 `CUDA_VISIBLE_DEVICES=0,1`。

### 9.5 网络与稳定性

14. FRP 隧道会断：正式任务用 bash 配合 tmux/nohup 保存日志，交互调试放 `tmux` 里。
15. 香港入口慢/不可达时切 `spark2-cn`。
16. 集群时间为 UTC，比北京时间晚 8 小时，对日志时间要换算。

### 9.6 可复现

17. 每个实验必须记录：`config.yaml`、`git commit`、`seed`、`steps`、数据 manifest hash。
18. 结果写入 `results.csv` 后再离开，不要只留在日志里。
19. conda 环境导出 `environment.yml` 随代码提交。

---

## 10. 常见问题排查

| 现象 | 可能原因 | 处理 |
|---|---|---|
| `Permission denied (publickey)` | 私钥权限不对 / 用错 key / 用户名错 | `chmod 600`；确认 `-i` 路径；用户必须是 `qzong` |
| `Connection timed out` | 香港 FRP 不可达 | 切腾讯云入口（端口 22035） |
| `Host key verification failed` | 主机指纹变化 | `ssh-keygen -R "[frp.kokocloud.top]:22123"` |
| `conda: command not found` | 未 source | `source /opt/miniforge3/etc/profile.d/conda.sh` |
| `torch.cuda.is_available()` 为 False | 装了 CPU 版/x86 轮子 | 按 §5.3 用 CUDA 索引重装，确认 aarch64 |
| `No matching distribution found` | 包无 ARM 轮子 | 找 ARM 替代/源码编译/申请容器权限 |
| `OSError: libEGL.so.1` | headless 渲染缺系统库 | 试 `MUJOCO_GL=osmesa`；仍失败找管理员 |
| 作业一直 `PD (BeginTime)` | 正常启动延迟 | 等 2 分钟；超过 10 分钟查 `scontrol show job` |
| 作业秒退 `F` | 路径不存在/环境未激活/显存不足 | 看 `.err`；确认工作目录在该节点存在 |
| 作业在别的节点失败，登录节点正常 | `/home` 是节点本地 | 当前在 spark-2fa8 用 bash 运行 |
| `CUDA out of memory` | 统一内存被占满 | 降 batch/分辨率；`free -g` 看整机内存 |
| 磁盘写满 | 数据/checkpoint 堆积 | `du -sh ~/*` 定位，清理临时数据 |
| Docker `permission denied` | 不在 docker 组 | 申请权限，或改用 conda |

---

## 11. 待办：需要向管理员申请的事项

| # | 事项 | 原因 | 优先级 |
|---|---|---|---|
| 1 | 共享目录写权限申请 | 本节点 bash 不依赖共享目录 | 已取消（2026-11-18） |
| 2 | docker 权限（可选） | 需要 NGC 容器跑 Isaac/成熟镜像时 | 中 |
| 3 | ~~GPU 使用策略确认（独占/共享、是否有配额）~~ **已确认**：bash 直跑，跑前查占用，共享规则已于2026-12-03由用户更新：核实桌面可共存、其他计算须共享安排、仅单Isaac串行（2026-11-16旧口径保留为来源历史） | 决定 3 seeds 能否并行 | 已关闭 |
| 4 | 数据备份策略（是否有快照/备份） | 防 checkpoint 丢失 | 低 |
| 5 | 缺失系统库的安装（如 EGL/OSMesa） | headless 渲染 | 按需 |

---

## 12. 一页速查（精简版，详细版见 §13）

```bash
# 登录
ssh spark2

# 看资源
sinfo; nvidia-smi; df -h /home /cluster

# 跑前占用检查（必做）
uptime; free -g; nvidia-smi; who

# 直接跑（默认方式，长任务挂后台）
cd /home/qzong/projects/kinchaku-sim
setsid nohup bash scripts/run_render_demo.sh > ~/logs/run_$(date +%m%d_%H%M).log 2>&1 &

# Slurm 提交已停用；继续按上方 bash 流程运行

# 环境
source /opt/miniforge3/etc/profile.d/conda.sh
conda activate qzong-sim
python -c "import torch; print(torch.cuda.is_available())"

# 传数据
rsync -avP -e "ssh -i ~/.ssh/qzong_ed25519 -p 22123" ./data/ qzong@frp.kokocloud.top:/home/qzong/data/
```

---

## 13. 日常命令手册（SSH 登录后照着敲）

> 适用：通过 Remote-SSH 或 `ssh spark2` 进入 spark-2fa8 之后的所有日常操作。
> 原则：**先查占用，再跑任务；长任务挂后台；收工必 commit。**

### 13.0 五分钟上手（最常用的一条龙）

```bash
# ① 登录后在项目根开一个 tmux 会话（断线不丢任务）
tmux new -s work

# ② 进工作区、激活环境
cd /home/qzong/projects/kinchaku-sim
source /opt/miniforge3/etc/profile.d/conda.sh && conda activate qzong-sim

# ③ 跑前占用检查
uptime; free -g; nvidia-smi; who

# ④ 跑任务（示例：渲染 demo）
bash scripts/run_render_demo.sh

# ⑤ 收工：提交改动
git add -A && git commit -m "说明这次改了什么"
```

### 13.1 会话管理（重要：SSH 一断，前台任务就死）

| 场景 | 命令 |
|---|---|
| 新建会话 | `tmux new -s work` |
| 临时离开（任务继续跑） | 按 `Ctrl-b` 松开再按 `d` |
| 查看已有会话 | `tmux ls` |
| 回到会话 | `tmux attach -t work` |
| 彻底结束会话 | 会话内敲 `exit` |
| 列出我的进程 | `ps -u qzong -o pid,etime,pcpu,pmem,cmd --sort=-pcpu \| head` |

> 不用 tmux 时，长任务至少用 `setsid nohup 命令 > 日志 2>&1 &`，否则 SSH 断开任务会被杀。

### 13.2 目录导航

```
/home/qzong/projects/kinchaku-sim/   ← 项目根，Remote-SSH 打开这一层
├── AGENTS.md        项目规则与环境事实（agent 每次先读）
├── docs/            01–10 项目文档 + 首次会议纪要
├── sim/             仿真/训练代码
├── scripts/         run_*.sh 启动脚本
├── configs/         YAML 实验配置
├── experiments -> /home/qzong/experiments   产物（不进 git）
└── logs -> /home/qzong/logs                日志（不进 git）
```

```bash
cd /home/qzong/projects/kinchaku-sim    # 项目根
tree -L 2 ~/experiments                 # 看已有实验产物
ls -lt ~/logs | head                    # 最近 10 个日志
```

### 13.3 环境

**在 Remote-SSH 终端里**：`~/.bashrc` 第 119 行已自动 source conda，直接激活即可：

```bash
conda activate qzong-sim
```

**写进脚本、或用 `ssh spark2 "..."` 单行执行时**：非交互 shell 不会读 `.bashrc`，必须先 source，否则报 `conda: command not found`：

```bash
source /opt/miniforge3/etc/profile.d/conda.sh
conda activate qzong-sim
```

# 自检四项
python -V                                   # 应 3.11.x
python -c "import torch; print(torch.__version__, torch.cuda.is_available())"   # True
python -c "import mujoco; print(mujoco.__version__)"
ffmpeg -version | head -1                    # 5.1，未激活环境时找不到
```

**跑 Isaac Sim 必须用它的解释器，不能用 conda 的 python**：

```bash
export OMNI_KIT_ACCEPT_EULA=YES
export LD_PRELOAD=/lib/aarch64-linux-gnu/libgomp.so.1
export VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/nvidia_icd.json
/home/qzong/isaacsim/python.sh sim/isaac_render_demo.py
```

### 13.4 占用检查（每次动手前，30 秒）

```bash
uptime                                               # 1/5/15 分钟 load average
free -g                                              # 可用内存（GB10 是统一内存，只看这里）
nvidia-smi                                           # GPU 利用率与计算进程
ps -eo user,pcpu,pmem,comm --sort=-pcpu | head -8     # 谁在吃 CPU
who                                                  # 还有谁在线
```

**让行判定**（满足任一条就等）：

| 信号 | 阈值 |
|---|---|
| CPU | load(1min) > 8（20 核的 40%） |
| 内存 | 可用 < 60 GiB（MemAvailable 字节换算） |
| GPU | GPU 利用率 > 20%；他人计算任务无共享安排；未核实进程不作桌面豁免 |
| 其他用户 | 发现其他任务须核实共享安排；已核实桌面G及少量CPU活动不单独阻塞 |

### 13.5 跑任务

```bash
# 前台跑（短任务，几十秒到几分钟，看输出方便）
cd /home/qzong/projects/kinchaku-sim
bash scripts/run_render_demo.sh

# 后台跑（长任务，断开 SSH 也不死）
mkdir -p ~/logs
setsid nohup bash scripts/run_render_demo.sh > ~/logs/render_$(date +%m%d_%H%M).log 2>&1 &

# 看日志
tail -f ~/logs/render_*.log

# 看我的进程
ps -u qzong -o pid,etime,pcpu,pmem,cmd --sort=-pcpu | head

# 停止
kill <PID>              # 温和
kill -9 <PID>           # 强制（先试温和的）

# 一次性停掉自己所有渲染进程
pkill -u qzong -f isaac_render_demo.py
```

**带参数跑**（脚本内用 `${VAR:-默认值}` 接）：

```bash
NUM_FRAMES=120 OUT_DIR=~/experiments/render_120f bash scripts/run_render_demo.sh
```

### 13.6 渲染出图与出视频

```bash
# 1) 渲染出 PNG 序列
NUM_FRAMES=72 OUT_DIR=~/experiments/render_demo bash scripts/run_render_demo.sh

# 2) 编码成 mp4（必须先 conda activate qzong-sim）
cd ~/experiments/render_demo
ffmpeg -y -framerate 15 -pattern_type glob -i "rgb_*.png" \
  -c:v libx264 -pix_fmt yuv420p -vf "scale=trunc(iw/2)*2:trunc(ih/2)*2" demo.mp4

# 3) 看大小、确认可用
ls -lh demo.mp4
```

> 帧文件必须按 `rgb_0000.png` 顺序连续命名，glob 排序才正确。

### 13.7 数据搬运（以下命令在**本地 Mac** 执行，不在服务器执行）

```bash
# 上传（本机 → 服务器）
rsync -avP -e "ssh -i ~/.ssh/qzong_ed25519 -p 22123" \
  ./本地目录/ qzong@frp.kokocloud.top:/home/qzong/projects/kinchaku-sim/目标目录/

# 下载产物（服务器 → 本机，取渲染帧/结果）
rsync -avP -e "ssh -i ~/.ssh/qzong_ed25519 -p 22123" \
  qzong@frp.kokocloud.top:/home/qzong/experiments/渲染实验ID/ ./experiments/

# 只下单个文件
scp -i ~/.ssh/qzong_ed25519 -P 22123 \
  qzong@frp.kokocloud.top:/home/qzong/experiments/render_demo/demo.mp4 ./
```

> **安全提醒**：目标目录不是纯镜像根时，**永远不要加 `--delete`**（会删掉目标里源没有的文件）。

### 13.8 git 日常（服务器侧仓库是唯一权威）

```bash
cd /home/qzong/projects/kinchaku-sim

git status                      # 看改了什么
git diff                        # 看具体差异
git add -A                      # 全部加入暂存
git commit -m "描述本次改动"      # 提交
git log --oneline | head -10    # 最近提交
git show --stat HEAD            # 最近一次改了哪些文件

git checkout -- 某文件.md        # 丢弃对某文件的未提交修改（危险，确认后再用）
git reset --hard HEAD~1         # 回退到上一次提交（会丢工作区改动，慎用）
```

**产物、日志、私钥都不进仓库**，`.gitignore` 已配好（`logs`、`experiments`、`__pycache__`、`*.mp4`）。

### 13.9 Slurm 历史命令（当前停用）

```bash
sinfo                                   # 分区与节点状态
squeue -u qzong                         # 我的作业
scontrol show job <JOBID>               # 作业详情（看 Reason / StartTime）
scancel <JOBID>                         # 取消单个
scancel -u qzong                        # 取消我的全部
tail -f ~/logs/<作业名>-<JOBID>.out     # 看输出
```

### 13.10 磁盘与清理

```bash
df -h /home /cluster                          # 剩余空间
du -sh ~/experiments/*  | sort -h | tail      # 各实验占多少
du -h -d1 ~/experiments | sort -h | tail      # 一级目录排行
find ~/experiments -size +1G -exec ls -lh {} \;   # 找出大于 1G 的文件
rm -rf ~/experiments/确认不要的实验ID          # 删除（先确认！）
```

> `/home` 是节点本地盘（3.7T），`/cluster` 12T 共享但当前**无写权限**。

### 13.11 故障速查

| 现象 | 原因 | 处置 |
|---|---|---|
| `conda: command not found` | 没 source | `source /opt/miniforge3/etc/profile.d/conda.sh` |
| `ffmpeg: command not found` | 环境没激活 | `conda activate qzong-sim` |
| `ModuleNotFoundError: isaacsim` | 用了 conda 的 python | 改用 `/home/qzong/isaacsim/python.sh` |
| Vulkan / EGL 初始化失败 | 缺环境变量 | 设 `VK_ICD_FILENAMES`、`LD_PRELOAD` |
| SSH 断开后任务消失 | 前台跑 | 用 tmux 或 `setsid nohup` |
| `Permission denied (publickey)` | 本地私钥权限/路径 | `chmod 600 ~/.ssh/qzong_ed25519` |
| `No space left on device` | 本地盘满 | 按 13.10 清理 experiments |
| 机器变卡、`free -g` 可用很少 | 内存吃满 | 降 batch size / 减并发，先看 `ps` |
| `slurm_persist_conn_open_without_init` | slurmdbd 连接问题 | 记现象，交管理员，**不要自行重启服务** |
| `Error generating job credential` | 控制端凭证问题 | 改用 bash 直跑，同时报管理员 |
| `cuda out of memory` | 显存/统一内存不足 | 降分辨率、batch 或帧数 |

### 13.12 别做的事

1. 不要 `apt install`、不改 `/opt`、`/usr/local`（无 sudo，找管理员）。
2. 不要在没有占用检查时开跑；更不要和别人的任务抢 GPU。
3. 不要在 `/cluster` 反复 `mkdir`（无写权限，当前不申请）。
4. 不要长期挂着交互式会话占 GPU，跑完 `exit`。
5. 不要把私钥、企业敏感数据传到服务器。
6. 不要对非镜像根目录使用 `rsync --delete`。
