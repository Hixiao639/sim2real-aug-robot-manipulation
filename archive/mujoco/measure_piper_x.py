"""量取 PiPER-X 的关键几何参数（直接读 URDF，不依赖仿真状态）

输出:
  1. 臂展 — 肩(joint3)到腕(joint5)的串联连杆长度之和
  2. 最大水平/三维可达 — 由 MuJoCo 正运动学在伸展姿态下实测
  3. 夹爪行程 — joint7/joint8 的限位之和
用法: python sim/measure_piper_x.py
"""
import os
import xml.etree.ElementTree as ET
import numpy as np
import mujoco

HERE = os.path.dirname(os.path.abspath(__file__))
URDF = os.path.join(HERE, "assets", "piper_x", "urdf", "piper_x_mujoco.urdf")

# ---- 1. 串联连杆长度（URDF 里相邻关节原点的平移量）----
tree = ET.parse(URDF)
origin = {}
for j in tree.getroot().findall("joint"):
    o = j.find("origin")
    xyz = np.array([float(v) for v in (o.get("xyz") or "0 0 0").split()]) if o is not None else np.zeros(3)
    origin[j.get("name")] = xyz

chain = ["joint3", "joint4", "joint5", "joint6"]
segs = [np.linalg.norm(origin[n]) for n in chain]
print("=== 臂展（肩 joint3 -> 腕 joint5 的串联连杆）===")
for n, s in zip(chain, segs):
    print("  %-6s 连杆长度 = %8.3f mm" % (n, s * 1000))
print("  合计 = %.3f mm   （规格 669 mm）" % (sum(segs) * 1000))

# ---- 2. MuJoCo 正运动学：最大可达 ----
m = mujoco.MjModel.from_xml_path(URDF)
d = mujoco.MjData(m)
bid = {mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_BODY, i): i for i in range(m.nbody)}
jid = {mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_JOINT, i): i for i in range(m.njnt)}
AQ = [m.jnt_qposadr[jid["joint%d" % i]] for i in range(1, 7)]
LIM = m.jnt_range[[jid["joint%d" % i] for i in range(1, 7)]]
TIPS = {"腕心(Link6)": bid["Link6"], "指尖TCP": bid["Link6"]}
TCP_LOCAL = np.array([0.0, 0.0, 139.8]) / 1000.0
rng = np.random.default_rng(0)
best = {"腕心(Link6)": 0.0, "指尖TCP": 0.0}
for _ in range(20000):
    d.qpos[AQ] = rng.uniform(LIM[:, 0], LIM[:, 1])
    mujoco.mj_forward(m, d)
    p6 = d.xpos[bid["Link6"]]
    r_wrist = np.linalg.norm(p6)
    r_tcp = np.linalg.norm(p6 + d.xmat[bid["Link6"]].reshape(3, 3) @ TCP_LOCAL)
    r_hor = np.linalg.norm((p6 + d.xmat[bid["Link6"]].reshape(3, 3) @ TCP_LOCAL)[:2])
    best["腕心(Link6)"] = max(best["腕心(Link6)"], r_wrist)
    best["指尖TCP"] = max(best["指尖TCP"], r_tcp)
    best["水平"] = max(best.get("水平", 0.0), r_hor)
print("\n=== 随机采样 20000 个关节构型的最远可达（相对底座原点）===")
print("  肩->腕最远        = %.1f mm" % (best["腕心(Link6)"] * 1000))
print("  指尖最远(三维)    = %.1f mm" % (best["指尖TCP"] * 1000))
print("  指尖最远(水平投影) = %.1f mm" % (best["水平"] * 1000))

# ---- 3. 夹爪行程 ----
lo7, hi7 = m.jnt_range[jid["joint7"]]
lo8, hi8 = m.jnt_range[jid["joint8"]]
stroke = (hi7 - lo7) + (hi8 - lo8)
print("\n=== 夹爪 ===")
print("  joint7 限位 = [%.3f, %.3f] m" % (lo7, hi7))
print("  joint8 限位 = [%.3f, %.3f] m" % (lo8, hi8))
print("  单指行程 = %.1f mm，总开口 = %.1f mm   （规格 70 mm）" % (stroke / 2 * 1000, stroke * 1000))
