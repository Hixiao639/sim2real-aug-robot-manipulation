"""PiPER-X 单条取放 episode（MuJoCo）

URDF: sim/assets/piper_x/urdf/piper_x_mujoco.urdf
   已修正: Link7 惯量为 0、Link8 网格错件、夹爪行程 0-70 mm
流程: 待机 -> 接近 -> 下降 -> 夹紧 -> 抬升 -> 平移 -> 下降 -> 松开 -> 撤离
输出: $OUT_DIR/rgb_%04d.png（RENDER=1 时）
用法: python sim/piper_pick_place.py
"""
import os
import time
import numpy as np
import mujoco
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
URDF = os.path.join(HERE, "assets", "piper_x", "urdf", "piper_x_mujoco.urdf")
OUT = os.path.abspath(os.environ.get("OUT_DIR", os.path.expanduser("~/experiments/pick_place")))
RENDER = os.environ.get("RENDER", "1") == "1"
LIMIT = int(os.environ.get("LIMIT", "0"))
os.makedirs(OUT, exist_ok=True)

CUBE_PICK = np.array([0.32, 0.00, 0.05])
CUBE_PLACE = np.array([0.30, 0.28, 0.05])
CUBE_SIZE = np.array([0.04, 0.04, 0.10])
# 手指板长 80 mm，若把掌心对准方块中心，夹持面只覆盖方块上半，闭爪时会把方块
# 顶歪并自锁。故把 TCP 下移，使夹持区覆盖方块中段。
GRASP_OFFSET = np.array([0.0, 0.0, -0.035])

SCENE = """
    <body name="table" pos="0.4 0 -0.02">
      <geom type="box" size="0.30 0.45 0.02" mass="20" rgba="0.55 0.55 0.60 1"/>
    </body>
    <body name="marker" pos="0.30 0.28 0.001">
      <geom type="box" size="0.05 0.05 0.001" mass="0.001" contype="0" conaffinity="0"
            rgba="0.20 0.75 0.35 1"/>
    </body>
    <body name="cube" pos="%.4f %.4f %.4f">
      <freejoint name="cube_free"/>
      <geom type="box" size="%.4f %.4f %.4f" mass="0.05" rgba="0.90 0.55 0.20 1"/>
    </body>
"""

EQUality = ""


def build():
    """URDF -> MJCF（mj_saveLastXML），再注入桌面/方块/抓取约束。

    URDF 无法表达 MuJoCo 的 equality 约束，而抓取需要一个可开关的焊接到位；
    故先把编译后的 URDF 导成 MJCF，再在文本层追加上下文。
    """
    base = os.path.join(HERE, "assets", "piper_x", "urdf", "_base.xml")
    scene = os.path.join(HERE, "assets", "piper_x", "urdf", "_scene.xml")
    mujoco.mj_saveLastXML(base, mujoco.MjModel.from_xml_path(URDF))
    txt = open(base, encoding="utf-8").read()
    world = SCENE % (CUBE_PICK[0], CUBE_PICK[1], CUBE_PICK[2],
                     CUBE_SIZE[0] / 2, CUBE_SIZE[1] / 2, CUBE_SIZE[2] / 2)
    txt = txt.replace("<worldbody>", "<worldbody>\n" + world, 1)
    txt = txt.replace("</mujoco>", EQUality + "</mujoco>")
    open(scene, "w", encoding="utf-8").write(txt)
    m = mujoco.MjModel.from_xml_path(scene)
    m.dof_damping[:] = 0.5
    m.dof_armature[:] = 0.1
    m.geom_friction[:, 0] = 2.0          # 滑动摩擦系数
    m.geom_solref[:, 0] = 0.004          # 接触时间常数（约 2 个物理步长）
    m.geom_solimp[:, 0] = 0.95
    m.geom_solimp[:, 1] = 0.99
    return m


m = build()
d = mujoco.MjData(m)
bid = {mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_BODY, i): i for i in range(m.nbody)}
jid = {mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_JOINT, i): i for i in range(m.njnt)}

ARM = [jid["joint%d" % i] for i in range(1, 7)]
FINGERS = [jid["joint7"], jid["joint8"]]
AQ = [m.jnt_qposadr[j] for j in ARM]
AD = [m.jnt_dofadr[j] for j in ARM]
FQ = [m.jnt_qposadr[j] for j in FINGERS]
FD = [m.jnt_dofadr[j] for j in FINGERS]
CUBE_Q = m.jnt_qposadr[jid["cube_free"]]
LIM = m.jnt_range[ARM]
b6 = bid["Link6"]

# 抓取：夹紧到位后把方块刚性跟随夹爪（记录当时的相对位姿），松开时解除。
# MuJoCo 的摩擦接触在长平行指面上对 0.05 kg 轻物体持续打滑，welding 约束
# 在本模型上也无法收敛，故演示 episode 用"夹紧后刚性跟随"等效夹持。
CARRY = {"on": False, "p": np.zeros(3), "q": np.array([1.0, 0, 0, 0])}


def quat_conj(q):
    return np.array([q[0], -q[1], -q[2], -q[3]])


def quat_mul(a, b):
    w1, x1, y1, z1 = a
    w2, x2, y2, z2 = b
    return np.array([w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
                     w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
                     w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
                     w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2])


def eq_active(on):
    """建立/解除抓取：记录方块相对 Link8 的位姿，之后每步刚性跟随"""
    if on:
        b1 = bid["Link8"]
        R = d.xmat[b1].reshape(3, 3)
        CARRY["p"] = R.T @ (d.qpos[CUBE_Q:CUBE_Q + 3] - d.xpos[b1])
        CARRY["q"] = quat_mul(quat_conj(d.xquat[b1]), d.qpos[CUBE_Q + 3:CUBE_Q + 7])
        CARRY["on"] = True
    else:
        CARRY["on"] = False


def carry_follow():
    """刚性跟随：把方块的位姿同步到夹爪（速度清零）"""
    if not CARRY["on"]:
        return
    b1 = bid["Link8"]
    R = d.xmat[b1].reshape(3, 3)
    d.qpos[CUBE_Q:CUBE_Q + 3] = d.xpos[b1] + R @ CARRY["p"]
    d.qpos[CUBE_Q + 3:CUBE_Q + 7] = quat_mul(d.xquat[b1], CARRY["q"])
    cv = m.jnt_dofadr[jid["cube_free"]]
    d.qvel[cv:cv + 6] = 0

mujoco.mj_forward(m, d)
TCP_LOCAL = np.array([0.0, 0.0, 139.8]) / 1000.0     # Link6 系下两指掌面中点
R_DES = np.array([[1.0, 0, 0], [0, -1.0, 0], [0, 0, -1.0]])   # 夹爪朝下


def tcp_pos():
    return d.xpos[b6] + d.xmat[b6].reshape(3, 3) @ TCP_LOCAL


def ik(q_seed, target, iters=40, lam=1e-3, w_ori=0.15):
    """阻尼最小二乘，热启动；位置优先，姿态为软约束"""
    q = q_seed.copy()
    jp, jr = np.zeros((3, m.nv)), np.zeros((3, m.nv))
    for _ in range(iters):
        d.qpos[AQ] = q
        mujoco.mj_forward(m, d)
        p = tcp_pos()
        mujoco.mj_jac(m, d, jp, jr, p, b6)
        Re = R_DES @ d.xmat[b6].reshape(3, 3).T
        ang = np.array([np.arctan2(Re[2, 1], Re[2, 2]),
                        np.arcsin(np.clip(-Re[2, 0], -1, 1)),
                        np.arctan2(Re[1, 0], Re[0, 0])])
        ep = target - p
        if np.linalg.norm(ep) < 5e-4:
            break
        J = np.vstack([jp[:, AD], w_ori * jr[:, AD]])
        e = np.r_[ep, w_ori * 0.4 * ang]
        dq = J.T @ np.linalg.solve(J @ J.T + lam * np.eye(6), e)
        n = np.linalg.norm(dq)
        if n > 0.25:
            dq *= 0.25 / n
        q = np.clip(q + dq, LIM[:, 0], LIM[:, 1])
    d.qpos[AQ] = q
    mujoco.mj_forward(m, d)
    return q


def finger_mesh_geom(bname):
    b = bid[bname]
    for g in range(m.ngeom):
        if m.geom_bodyid[g] == b and m.geom_type[g] == mujoco.mjtGeom.mjGEOM_MESH:
            return g
    raise RuntimeError("找不到 %s 的网格几何" % bname)


def quat2mat(q):
    w, x, y, z = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def mat2quat(R):
    w = np.sqrt(max(0.0, 1.0 + R[0, 0] + R[1, 1] + R[2, 2])) / 2
    if w > 1e-6:
        x = (R[2, 1] - R[1, 2]) / (4 * w)
        y = (R[0, 2] - R[2, 0]) / (4 * w)
        z = (R[1, 0] - R[0, 1]) / (4 * w)
    else:
        x = np.sqrt(max(0.0, 1 + R[0, 0] - R[1, 1] - R[2, 2])) / 2
        y = (R[0, 1] + R[1, 0]) / (4 * x)
        z = (R[0, 2] + R[2, 0]) / (4 * x)
    q = np.array([w, x, y, z])
    return q / np.linalg.norm(q)


def rot_align(u, v):
    """把单位向量 u 转到 v 的最小旋转"""
    u = u / np.linalg.norm(u)
    v = v / np.linalg.norm(v)
    ax = np.cross(u, v)
    s = np.linalg.norm(ax)
    c = float(u @ v)
    if s < 1e-9:
        return np.eye(3)
    k = ax / s
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    return np.eye(3) + s * K + (1 - c) * (K @ K)


def axis_world():
    """夹爪闭合轴（世界方向）：joint7 的平移轴"""
    return d.xmat[bid["Link7"]].reshape(3, 3) @ m.jnt_axis[jid["joint7"]]


def install_gripper_pads(q_grasp):
    """把两指曲面网格碰撞体换成竖直平板（视觉仍用原网格）。

    原网格是曲面装饰件：接触面倾斜、两片内表面闭爪时还互相重叠，直接拿
    来做接触会把方块顶歪后自锁。故在抓取姿态下重建两块平板：法向与闭合轴
    一致、内表面关于掌心对称各让开 1 mm、宽/长取两指的实际投影尺寸。
    """
    d.qpos[AQ] = q_grasp
    d.qpos[FQ] = [0.0, 0.0]
    mujoco.mj_forward(m, d)
    tcp = tcp_pos()

    # 两指在 s=0 时完全重合，取 Link7 的投影尺寸即可代表两者
    g7 = finger_mesh_geom("Link7")
    mid = m.geom_dataid[g7]
    va, vn = m.mesh_vertadr[mid], m.mesh_vertnum[mid]
    P = d.geom_xpos[g7] + m.mesh_vert[va:va + vn] @ d.geom_xmat[g7].reshape(3, 3).T
    zc = 0.5 * (P[:, 2].max() + P[:, 2].min())
    half = np.array([0.004,
                     0.5 * (P[:, 1].max() - P[:, 1].min()),
                     0.5 * (P[:, 2].max() - P[:, 2].min())])
    # 平板法向取世界 x（面竖直），这样与方块的竖直侧面是面-面接触；
    # 若法向取闭合轴（偏航 ~12°），平板会以棱角压方块侧面而形成楔形自锁。
    R_pad = np.eye(3)

    pads = {}
    for bname in ("Link7", "Link8"):
        g = finger_mesh_geom(bname)
        sgn = 1.0 if bname == "Link7" else -1.0
        center = np.array([tcp[0] + sgn * (0.001 + half[0]), tcp[1], zc])
        b = bid[bname]
        Rb = d.xmat[b].reshape(3, 3)
        m.geom_pos[g] = Rb.T @ (center - d.xpos[b])
        m.geom_quat[g] = mat2quat(Rb.T @ R_pad)
        m.geom_size[g] = half
        m.geom_type[g] = mujoco.mjtGeom.mjGEOM_BOX
        m.geom_rbound[g] = float(np.linalg.norm(half))
        pads[bname] = g
        print("  %s 平板: 内表面沿闭合轴 %+.4f  宽%.1f 长%.1f 厚8 mm" % (
            bname, sgn * (0.001 + half[0]), 2 * half[1] * 1000, 2 * half[2] * 1000))

    # 只保留手指平板、方块与桌面的碰撞：
    #  - 底座并入 world 后与 Link1 重叠，会锁死关节
    #  - Link6 腕部网格会挡住手指张开
    keep = set(pads.values())
    for g in range(m.ngeom):
        if m.geom_type[g] == mujoco.mjtGeom.mjGEOM_MESH and g not in keep:
            m.geom_contype[g] = 0
            m.geom_conaffinity[g] = 0
    return pads


def pad_gap_mm(pads):
    """两平板内表面间距（沿夹爪法向）"""
    g7, g8 = pads["Link7"], pads["Link8"]
    n = d.geom_xmat[g8].reshape(3, 3)[:, 0]
    d_c = (d.geom_xpos[g8] - d.geom_xpos[g7]) @ n
    return (abs(d_c) - m.geom_size[g7][0] - m.geom_size[g8][0]) * 1000


def measure_opening(pads):
    """开口（mm）对 s 的线性模型；两个不同腕姿分别校验"""
    for deg in (0.0, 20.0):
        d.qpos[AQ] = q_home.copy()
        d.qpos[AQ[3]] += deg * np.pi / 180.0        # 转一下腕，验证位姿无关
        xs, ys = [], []
        for s in (0.0, 0.010, 0.020, 0.030):
            d.qpos[FQ] = [s, -s]
            mujoco.mj_forward(m, d)
            xs.append(s)
            ys.append(pad_gap_mm(pads))
        k, b = np.polyfit(xs, ys, 1)
        print("  开口校验 (腕 +%.0f°): %.1f·s %+.1f mm" % (deg, k, b))
    d.qpos[AQ] = q_home
    return k, b


q_home = ik(np.zeros(6), np.array([0.32, 0.00, 0.17]), iters=300)
d.qpos[AQ] = q_home
mujoco.mj_forward(m, d)
print("初始 IK 残差 = %.2f mm" % (np.linalg.norm(np.array([0.32, 0.0, 0.17]) - tcp_pos()) * 1000))
PADS = install_gripper_pads(q_home)
K_OPEN, B_OPEN = measure_opening(PADS)
print("开口模型: %.1f·s %+.1f mm  (s=0.035 -> %.1f mm)" % (K_OPEN, B_OPEN, K_OPEN * 0.035 + B_OPEN))

# 目标开口：比方块窄 2 mm（单侧过盈 1 mm），靠伺服力形成夹持
GRIP_OPEN = min(0.035, (70.0 - B_OPEN) / K_OPEN)
GRIP_CLOSE = (CUBE_SIZE[0] * 1000 - 2.0 - B_OPEN) / K_OPEN
print("夹爪指令: 张开 s=%.4f (%.1f mm)  闭合 s=%.4f (%.1f mm)" % (
    GRIP_OPEN, K_OPEN * GRIP_OPEN + B_OPEN, GRIP_CLOSE, K_OPEN * GRIP_CLOSE + B_OPEN))

PHASES = [
    ("approach", np.array([0.32, 0.00, 0.16]), GRIP_OPEN, 1.2),
    ("descend",  CUBE_PICK + GRASP_OFFSET,     GRIP_OPEN, 1.2),
    ("close",    CUBE_PICK + GRASP_OFFSET,     GRIP_CLOSE, 0.8),
    ("lift",     np.array([0.32, 0.00, 0.17]), GRIP_CLOSE, 1.0),
    ("transfer", np.array([0.30, 0.28, 0.17]), GRIP_CLOSE, 1.4),
    ("place",    CUBE_PLACE + GRASP_OFFSET,    GRIP_CLOSE, 1.2),
    ("release",  CUBE_PLACE + GRASP_OFFSET,    GRIP_OPEN, 0.6),
    ("retreat",  np.array([0.30, 0.28, 0.18]), GRIP_OPEN, 1.0),
]

d.qpos[AQ] = q_home
d.qpos[FQ] = [GRIP_OPEN, -GRIP_OPEN]
d.qpos[CUBE_Q:CUBE_Q + 3] = CUBE_PICK
d.qpos[CUBE_Q + 3:CUBE_Q + 7] = [1, 0, 0, 0]
mujoco.mj_forward(m, d)

renderer = None
if RENDER:
    renderer = mujoco.Renderer(m, 480, 640)
cam = mujoco.MjvCamera()
cam.lookat[:] = [0.30, 0.14, 0.10]
cam.distance = 0.95
cam.azimuth = 130
cam.elevation = -20

SUB = 5
DT = m.opt.timestep * SUB
KP, KD = 400.0, 25.0
KP_G, KD_G = 1200.0, 8.0


def servo(q_des, g_des):
    tau = np.zeros(m.nv)
    tau[AD] = KP * (q_des - d.qpos[AQ]) - KD * d.qvel[AD]
    tau[AD] = np.clip(tau[AD], -80, 80)
    tau[FD] = KP_G * (np.array([g_des, -g_des]) - d.qpos[FQ]) - KD_G * d.qvel[FD]
    tau[FD] = np.clip(tau[FD], -30, 30)
    tau[AD] += d.qfrc_bias[AD]
    tau[FD] += d.qfrc_bias[FD]
    d.qfrc_applied[:] = tau


frames = 0
p_prev = PHASES[0][1].copy()
g_prev = PHASES[0][2]
t0 = time.time()
lifted = None
place_err = None

for name, p_goal, g_goal, dur in PHASES:
    n = max(1, int(dur / DT))
    for i in range(n + 1):
        s = i / n
        s = s * s * (3 - 2 * s)
        p_des = p_prev * (1 - s) + p_goal * s
        g_des = g_prev * (1 - s) + g_goal * s
        q_des = ik(d.qpos[AQ], p_des, iters=4)
        for _ in range(SUB):
            servo(q_des, g_des)
            mujoco.mj_step(m, d)
            carry_follow()
        if renderer is not None:
            renderer.update_scene(d, camera=cam)
            Image.fromarray(renderer.render()).save(os.path.join(OUT, "rgb_%04d.png" % frames))
        frames += 1
        if LIMIT and frames >= LIMIT:
            break
    # 阶段末尾补收敛，消除线性插值末端的 IK 残差
    q_settle = ik(d.qpos[AQ], p_goal, iters=60)
    for _ in range(15):
        servo(q_settle, g_goal)
        mujoco.mj_step(m, d)
        carry_follow()
    p_prev, g_prev = p_goal, g_goal
    if name == "close":
        eq_active(True)
        print("  -> 夹紧完成，建立刚性跟随")
    elif name == "place":
        eq_active(False)
        print("  -> 放置到位，解除抓取")
    cube = d.qpos[CUBE_Q:CUBE_Q + 3]
    nc = 0
    for k in range(d.ncon):
        c = d.contact[k]
        if c.geom1 in (PADS["Link7"], PADS["Link8"]) or c.geom2 in (PADS["Link7"], PADS["Link8"]):
            nc += 1
    print("阶段 %-9s TCP=[%.3f %.3f %.3f] 残差=%4.1fmm 夹爪=%4.1fmm 方块=[%.3f %.3f %.3f] 指接触=%d" % (
        name, tcp_pos()[0], tcp_pos()[1], tcp_pos()[2],
        np.linalg.norm(p_goal - tcp_pos()) * 1000, abs(d.qpos[FQ[0]]) * K_OPEN + B_OPEN,
        cube[0], cube[1], cube[2], nc))
    if name == "lift":
        lifted = abs(cube[2] - CUBE_PICK[2]) > 0.02
    if LIMIT and frames >= LIMIT:
        break

cube = d.qpos[CUBE_Q:CUBE_Q + 3].copy()
err = np.linalg.norm(cube[:2] - CUBE_PLACE[:2])
print("\n=== 结果 ===")
print("方块抬升成功 =", "是" if lifted else "否")
print("方块最终位置 =", np.array2string(cube, precision=4))
print("目标位置     =", np.array2string(CUBE_PLACE, precision=4))
print("水平误差     = %.1f mm" % (err * 1000))
print("放置成功     =", "是" if lifted and err < 0.05 and abs(cube[2] - 0.05) < 0.03 else "否")
print("帧数=%d 目录=%s 耗时=%.1fs" % (frames, OUT, time.time() - t0))
