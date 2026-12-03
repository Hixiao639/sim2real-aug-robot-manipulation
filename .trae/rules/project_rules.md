# 项目规则（每次会话自动生效）

本项目是 PiPER-X 机械臂在 **Isaac Sim 6.2** 上的抓取仿真。动手前按顺序做三件事：

1. 读 `STATUS.md`：当前已验证数字、代码地图、已知坑、下一步。
2. 读 `AGENTS.md`：行为规范与红线（本文件只是它的极简前置提示，冲突时以 `AGENTS.md` 为准）。
3. 检索再动手：`git log --oneline -5`、`grep -rn "<关键词>" docs/ sim_isaac/`、`ls sim_isaac/`。

## 硬约束

- 引擎只允许 **Isaac Sim 6.2**，解释器 `~/isaacsim/python.sh`；MuJoCo 只作历史对照。
- 已存在的 `sim_isaac/*.py` 只能修改，不得重写或另建平行实现。
- `~/isaac_test/` 与 `archive/mujoco/` 是作废现场，不得作为实现依据。
- 产物写 `~/experiments/<实验ID>/`，不写进仓库；`sim_isaac/usd/` 已 gitignore。
- 修改仿真代码后必须自检：`~/isaacsim/python.sh sim_isaac/isaac_pick_place.py`
  预期 `ARM_SPAN = 669.53 mm`、`PICK_PLACE_OK`；数字不对先查 `STATUS.md` §6，不要改限位或参数。
- 宣称"已完成"必须附命令与输出片段；未验证只能写"未验证"。

## 已知易错点（详见 STATUS.md §6）

- 关节目标不要顶到限位（0.035 + 1e8 刚度会让 PhysX 发散），满开命令用 0.034。
- TCP 是固定世界向量：Link6 局部 +z 139.8 mm，腕朝下时即世界 −z。
- 不要边算 IK 边渲染；视频用"先记录轨迹、再离线回放"的两段式。
