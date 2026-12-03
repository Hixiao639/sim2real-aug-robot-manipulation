"""PiPER-X 取放 episode —— Isaac Sim 6.2 / aarch64

流程: 导入 URDF(缓存 USD) -> 量臂展 -> 量夹爪 -> 接近/下降/夹紧/抬升/搬运/放置/松开/撤离

说明:
  * 臂展按 URDF 语义取"肩到腕"的串联连杆长（Link2->Link6），与规格 669 mm 对比
  * 夹爪开口由实际 USD 限位驱动，满开 = 70 mm
  * 方块通过双指包围盒和 TCP 位置进行几何夹持判断，松开后在当前 XY 落桌。
    本演示属于运动学回放，未测接触力。

用法: python sim_isaac/isaac_pick_place.py [--reimport] [--video]

  --miss-grasp  仅把闭爪抓取目标沿世界 +Y 平移 0.12 m，测量抓空时原程序的响应
  --video  额外挂一个固定机位相机，逐物理步输出 RGB 帧到 ~/experiments/isaac_pick_place_video
"""
import os
os.environ.setdefault("OMNI_KIT_ACCEPT_EULA", "YES")

import sys
import json
from pathlib import Path
import numpy as np
import xml.etree.ElementTree as ET
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

HERE = os.path.dirname(os.path.abspath(__file__))
URDF_PATH = os.path.join(HERE, "piper_x.urdf")
USD_DIR = os.path.join(HERE, "usd")
USD_PATH = os.path.join(USD_DIR, "piper_x", "piper_x.usda")


# 原生采集只在 RESULT_DIR 存在时启用；不改变控制、步长或评分。
import atexit
import hashlib
import math
import subprocess
import time


class NativeCapture:
    """逐行持久化，异常时保留已完成步；不是训练数据格式。"""

    def __init__(self, directory: str, source_kind: str = "fresh_simulation"):
        self.root = Path(directory) / "capture_native_v1"
        self.root.mkdir(parents=True, exist_ok=False)
        self.meta = {"schema": "piper_native_capture_v1", "status": "partial",
                     "source_kind": source_kind, "mode": "kinematic_geometry_proxy",
                     "physical_success": None, "training_ready": False,
                     "command_application_type": "kinematic_state_assignment",
                     "rgb_source": "offline_render_replay", "missing": [],
                     "steps_recorded": 0, "renders_recorded": 0}
        self.done = False
        self.write("metadata.json", self.meta)

    @staticmethod
    def canonical(value: object) -> bytes:
        return json.dumps(value, sort_keys=True, ensure_ascii=False,
                          allow_nan=False, separators=(",", ":")).encode()

    @staticmethod
    def file_hash(path: str) -> str | None:
        try:
            digest = hashlib.sha256()
            with open(path, "rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            return digest.hexdigest()
        except OSError:
            return None

    def write(self, name: str, value: object) -> None:
        data = self.canonical(value)  # 先序列化，异常不会留下半行。
        temp = self.root / (name + ".tmp")
        temp.write_bytes(data + b"\n")
        temp.replace(self.root / name)

    def append(self, name: str, value: object) -> None:
        data = self.canonical(value)
        with (self.root / name).open("ab") as stream:
            stream.write(data + b"\n")
            stream.flush()

    def clock(self, engine: object) -> dict:
        result = {}
        for key, attr in (("recorded_engine_time_s", "current_time"),
                          ("global_engine_step", "current_time_step_index")):
            try:
                value = getattr(engine, attr)
                if not isinstance(value, (int, float)) or not math.isfinite(value):
                    raise ValueError("non-finite/non-numeric engine clock")
                result[key] = value
            except Exception as error:
                result[key] = None
                reason = attr + ":" + type(error).__name__
                if reason not in self.meta["missing"]:
                    self.meta["missing"].append(reason)
        return result

    def finish(self, status: str, error: dict | None = None) -> None:
        self.meta.update(status=status, error=error, finished_wall_time_s=time.time())
        self.meta["payload_sha256"] = {
            f.name: self.file_hash(str(f)) for f in self.root.iterdir()
            if f.is_file() and f.name != "metadata.json" and not f.name.endswith(".tmp")}
        self.write("metadata.json", self.meta)
        self.done = status in ("complete", "exception")

    def on_exit(self) -> None:
        if not self.done:
            self.finish("partial", {"reason": "process exited before capture finalization"})


CAPTURE = NativeCapture(os.environ["RESULT_DIR"]) if os.environ.get("RESULT_DIR") else None
CAPTURE_ROWS = []
SEQUENCE_ROWS = []
SEQUENCE_START = None
CAPTURE_PHASE = "preparation"
CAPTURE_COMMAND = None
CAPTURE_COMMAND_ID = 0
CAPTURE_START = None
rgb_annotator = None
if CAPTURE:
    atexit.register(CAPTURE.on_exit)
    previous_exception_hook = sys.excepthook

    def capture_exception(kind, value, traceback):
        CAPTURE.finish("exception", {"type": kind.__name__, "message": str(value)})
        previous_exception_hook(kind, value, traceback)

    sys.excepthook = capture_exception


def capture_metadata() -> None:
    """来源与配置读取失败保留缺项；不补造外部资产或随机种子。"""
    if not CAPTURE:
        return
    assets = {path: CAPTURE.file_hash(path) for path in (URDF_PATH, USD_PATH, __file__)}
    joints = {j.get("name"): j.get("type") for j in ET.parse(URDF_PATH).findall("joint")}
    units = [{"revolute": "rad", "continuous": "rad", "prismatic": "m"}.get(joints.get(n)) for n in DOF]
    meta = {"DOF_names": list(DOF), "units": units, "asset_sha256": assets,
            "asset_dependency_coverage": "entry, URDF and root USD only; referenced mesh hashes missing",
            "coordinate_frames": {"joint_position": "URDF joint-local axes",
                "object_position": "USD world, meters", "link_matrix": "USD world, Gf row-vector matrix",
                "tcp": "world; Link6 translation plus fixed world [0,0,-0.1398]m"},
            "seed_scopes": {"reachability_default_rng": 0, "other_random_streams": None},
            "argv": sys.argv[1:], "clock_domain": "Isaac World simulation clock since reset/play",
            "engine_clock_source": ["World.current_time", "World.current_time_step_index"],
            "episode_start": CAPTURE_START, "physics_dt_s": world.get_physics_dt(),
            "config": {"cube_size_m": CUBE_SIZE, "cube_start_m": CUBE_POS.tolist(),
                "place_target_m": PLACE_POS.tolist(), "grip_open": GRIP_OPEN_J,
                "grip_close": GRIP_CLOSE_J, "miss_grasp": "--miss-grasp" in sys.argv},
            "isaac_version_file": None, "commit": None, "dirty_diff_sha256": None}
    version = Path.home() / "isaacsim/VERSION"
    if version.exists():
        meta["isaac_version_file"] = version.read_text().strip()
    try:
        repo = str(Path(HERE).parent)
        meta["commit"] = subprocess.check_output(["git", "-C", repo, "rev-parse", "HEAD"], timeout=5, text=True).strip()
        diff = subprocess.check_output(["git", "-C", repo, "diff", "HEAD", "--binary"], timeout=5)
        (CAPTURE.root / "source-dirty.patch").write_bytes(diff)
        meta["dirty_diff_sha256"] = hashlib.sha256(diff).hexdigest()
    except (OSError, subprocess.SubprocessError) as error:
        CAPTURE.meta["missing"].append("git provenance:" + type(error).__name__)
    CAPTURE.meta.update(meta)
    CAPTURE.write("metadata.json", CAPTURE.meta)




def sequence_clock(engine: object) -> dict:
    """读取真实引擎时钟；没有getter时不从frame/dt推算。"""
    values = {}
    for key, attr in (("recorded_engine_time_s", "current_time"),
                      ("global_engine_step", "current_time_step_index")):
        try:
            value = getattr(engine, attr)
            values[key] = value if isinstance(value, (int, float)) and math.isfinite(value) else None
        except Exception:
            values[key] = None
    return values


def initial_timing_band(elapsed: float) -> str:
    """docs/08 v0.1初版参考分类；不等于正式科研阈值冻结。"""
    if elapsed <= 30:
        return "within_initial_30s_target"
    if elapsed <= 60:
        return "above_30s_target_not_over_initial_60s_F5"
    return "over_initial_60s_F5"


def sequence_verdict(rows: list | None, start_clock: dict | None,
                     positions: np.ndarray, timeout_s: float | None,
                     dof_names: list | None) -> dict:
    """运动学连续携物证据，不替代接触/滑移的物理判据。"""
    incomplete = []
    expected_phases = ["home", "pregrasp", "grasp", "close", "lift", "transfer",
                       "place", "release", "settle", "retreat"]
    try:
        if not rows or len(rows) != len(positions):
            raise ValueError("missing_or_mismatched_sequence")
        if not dof_names or "joint7" not in dof_names or "joint8" not in dof_names:
            raise ValueError("missing_gripper_DOF_names")
        a, b = dof_names.index("joint7"), dof_names.index("joint8")
        previous_time = float(start_clock["recorded_engine_time_s"])
        previous_step = start_clock["global_engine_step"]
        if not math.isfinite(previous_time) or type(previous_step) is not int:
            raise ValueError("invalid_start_clock")
        phases = []
        for index, row in enumerate(rows):
            stamp, step = row["recorded_engine_time_s"], row["global_engine_step"]
            pre = row["pre_step_clock"]
            if (type(step) is not int or step != previous_step + 1 or
                    stamp is None or not math.isfinite(stamp) or stamp <= previous_time or
                    pre["recorded_engine_time_s"] != previous_time or
                    pre["global_engine_step"] != previous_step or row["episode_step"] != index):
                raise ValueError("missing_or_discontinuous_engine_clock")
            for name in ("command_q", "state_joint_position"):
                if len(row[name]) != len(dof_names) or not np.isfinite(row[name]).all():
                    raise ValueError("missing_or_invalid_command_state")
            for name in ("cube_position_m", "tcp_world_m"):
                if len(row[name]) != 3 or not np.isfinite(row[name]).all():
                    raise ValueError("missing_or_invalid_world_position")
            if np.linalg.norm(np.asarray(row["cube_position_m"]) - positions[index]) * 1000 > SUCCESS_THRESHOLDS["floor_tolerance_mm"]:
                raise ValueError("sequence_trajectory_mismatch")
            if not phases or phases[-1] != row["phase"]:
                phases.append(row["phase"])
            previous_time, previous_step = stamp, step
        if phases != expected_phases:
            raise ValueError("missing_or_out_of_order_phase")
    except (TypeError, ValueError, KeyError, IndexError) as error:
        incomplete.append(str(error))
    if (isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float)) or
            not math.isfinite(timeout_s) or timeout_s <= 0):
        incomplete.append("timeout_limit_not_explicitly_configured")
    if incomplete:
        return {"evidence_complete": False, "missing_evidence": incomplete,
                "checks": {}, "metrics": {}, "failure_reasons": ["evidence_incomplete"]}
    close_row = next(row for row in reversed(rows) if row["phase"] == "close")
    offset = np.asarray(close_row["cube_position_m"]) - np.asarray(close_row["tcp_world_m"])
    holding = [row for row in rows if row["phase"] in ("lift", "transfer", "place")]
    raw_drift_mm = max(float(np.linalg.norm(np.asarray(row["cube_position_m"]) -
                             np.asarray(row["tcp_world_m"]) - offset) * 1000) for row in holding)
    # 对照既有set_cube_pos的桌面截断：这不是放宽容差或物理滑移门槛。
    expected = np.asarray([np.asarray(row["tcp_world_m"]) + offset for row in holding])
    expected[:, 2] = np.maximum(CUBE_SIZE / 2, expected[:, 2])
    drift_mm = max(float(np.linalg.norm(np.asarray(row["cube_position_m"]) - target) * 1000)
                   for row, target in zip(holding, expected))
    command_open = any(abs(row["command_q"][a] - row["command_q"][b]) > CUBE_SIZE for row in holding)
    state_open = any(abs(row["state_joint_position"][a] - row["state_joint_position"][b]) > CUBE_SIZE for row in holding)
    elapsed = rows[-1]["recorded_engine_time_s"] - start_clock["recorded_engine_time_s"]
    checks = {"no_pre_release_open_command": not command_open,
              "no_pre_release_open_state": not state_open,
              "pre_release_object_tcp_consistent": drift_mm <= SUCCESS_THRESHOLDS["floor_tolerance_mm"],
              "within_configured_timeout": elapsed <= timeout_s}
    return {"evidence_complete": True, "missing_evidence": [], "checks": checks,
            "metrics": {"pre_release_offset_drift_mm": raw_drift_mm,
                        "pre_release_floor_projected_residual_mm": drift_mm, "elapsed_engine_time_s": elapsed,
                        "initial_docs08_timing_band": initial_timing_band(elapsed)},
            "failure_reasons": [key for key, passed in checks.items() if not passed]}


def configured_timeout() -> float | None:
    """30秒目标与60秒F5尚未冻结；不选择默认值、不使用渲染墙钟。"""
    try:
        return float(os.environ["PICK_PLACE_TIMEOUT_S"])
    except (KeyError, ValueError):
        return None


def capture_state(q: object, pre_step_clock: dict | None) -> None:
    SEQUENCE_ROWS.append({"episode_step": len(TRAJ) - 1, **sequence_clock(world),
        "pre_step_clock": pre_step_clock, "phase": CAPTURE_PHASE,
        "command_q": np.asarray(q, dtype=float).tolist(),
        "state_joint_position": ACTUAL_JOINTS[-1].tolist(),
        "cube_position_m": TRAJ[-1][1].tolist(), "tcp_world_m": ee_tcp().tolist()})
    if not CAPTURE:
        return
    poses = [[[float(matrix[i][j]) for j in range(4)] for i in range(4)]
             for matrix in render_poses[-1]]
    row = {"episode_step": len(TRAJ) - 1, **CAPTURE.clock(world),
           "episode_start_engine_time_s": CAPTURE_START["recorded_engine_time_s"],
           "episode_start_engine_step": CAPTURE_START["global_engine_step"],
           "phase": CAPTURE_PHASE, "sample_order": "post_world_step_after_cube_follow",
           "pre_step_clock": pre_step_clock,
           "command_id": CAPTURE_COMMAND["command_id"],
           "command_q": CAPTURE_COMMAND["command_q"],
           "command_issue_global_engine_step": CAPTURE_COMMAND["global_engine_step"],
           "command_issue_engine_time_s": CAPTURE_COMMAND["recorded_engine_time_s"],
           "command_application_type": "kinematic_state_assignment",
           "state_joint_position": ACTUAL_JOINTS[-1].tolist(),
           "cube_position_m": TRAJ[-1][1].tolist(), "tcp_world_m": ee_tcp().tolist(),
           "link_names": list(LINK_NAMES), "link_world_matrices": poses,
           "pose_sha256": hashlib.sha256(CAPTURE.canonical(poses)).hexdigest(),
           "DOF_names": CAPTURE.meta["DOF_names"], "units": CAPTURE.meta["units"],
           "coordinate_frames": CAPTURE.meta["coordinate_frames"],
           "mode": "kinematic_geometry_proxy"}
    CAPTURE.append("steps.jsonl", row)
    CAPTURE_ROWS.append(row)
    CAPTURE.meta["steps_recorded"] = len(CAPTURE_ROWS)


def capture_camera() -> None:
    """只归档真实USD属性，不将look_at或默认值宣称为有效像素标定。"""
    if not CAPTURE:
        return
    cameras = []
    for prim in stage.Traverse():
        if prim.IsA(UsdGeom.Camera):
            mat = UsdGeom.Xformable(prim).ComputeLocalToWorldTransform(0)
            attrs = {}
            for name in ("projection", "focalLength", "horizontalAperture", "verticalAperture",
                         "horizontalApertureOffset", "verticalApertureOffset", "clippingRange"):
                value = prim.GetAttribute(name).Get()
                attrs[name] = (list(value) if name == "clippingRange" and value is not None else value)
            cameras.append({"path": str(prim.GetPath()), "attributes": attrs,
                            "camera_to_world_gf_row_matrix": [[float(mat[i][j]) for j in range(4)] for i in range(4)]})
    CAPTURE.write("camera.json", {"cameras": cameras, "requested_resolution": [VIDEO_WIDTH, VIDEO_HEIGHT],
        "coordinate_convention": "USD camera local right +X, up +Y, view -Z; Gf row-vector local-to-world",
        "optical_attribute_units": "USD focalLength/aperture: tenths of stage unit; clippingRange: stage units",
        "stage_meters_per_unit": UsdGeom.GetStageMetersPerUnit(stage),
        "pixel_intrinsics": None, "distortion": None, "calibration_validated": False,
        "missing": ["pixel_intrinsics", "distortion", "runtime_validation"]})


def capture_render(index: int) -> None:
    if not CAPTURE:
        return
    row = CAPTURE_ROWS[index]
    mapping = {"render_frame": index, "state_step": row["episode_step"],
        "represented_engine_time_s": row["recorded_engine_time_s"],
        "represented_global_engine_step": row["global_engine_step"],
        "pose_sha256": row["pose_sha256"],
        "cube_position_m": row["cube_position_m"],
        "render_wall_time_s": time.time(), "rgb_source": "offline_render_replay",
        "render_call": "rep.orchestrator.step(delta_time=0,pause_timeline=True)",
        "image_file": None, "image_sha256": None, "dtype": None, "shape": None,
        "channel_semantics": None, "dtype_str": None, "array_order": "C",
        "mapping_validation": "render invocation association; independent runtime acceptance pending",
        "sensor_capture_time_s": None,
        "png_mapping": None, "missing": []}
    try:
        data = rgb_annotator.get_data()
        if not isinstance(data, np.ndarray) or data.ndim != 3 or data.size == 0:
            raise ValueError("annotator returned no HWC ndarray")
        mapping.update(dtype=str(data.dtype), dtype_str=data.dtype.str, shape=list(data.shape),
                       channel_semantics="rgb annotator channels; runtime interpretation unvalidated")
        raw = np.ascontiguousarray(data).tobytes()
        name = "render_%06d.raw" % index
        (CAPTURE.root / name).write_bytes(raw)
        mapping.update(image_file=name, image_sha256=hashlib.sha256(raw).hexdigest())
    except Exception as error:
        mapping["missing"].append("annotator:" + type(error).__name__ + ":" + str(error))
    CAPTURE.append("render_mapping.jsonl", mapping)
    CAPTURE.meta["renders_recorded"] += 1


from isaacsim import SimulationApp  # noqa: E402
VIDEO = "--video" in sys.argv
launch = {"headless": True}
if VIDEO:
    # 逐帧渲染采用两倍宽高的空间超采样，不使用跨帧重建。
    launch.update(renderer="RealTimePathTracing", anti_aliasing=0, disable_viewport_updates=True)
app = SimulationApp(launch)

from pxr import UsdGeom, Usd, Gf  # noqa: E402
from isaacsim.core.api import World  # noqa: E402
from isaacsim.core.prims import SingleArticulation  # noqa: E402
import omni.usd  # noqa: E402

if "--reimport" in sys.argv or not os.path.exists(USD_PATH):
    print("导入 URDF -> USD ...")
    from isaacsim.asset.importer.urdf import URDFImporter, URDFImporterConfig
    importer = URDFImporter()
    importer.config = URDFImporterConfig(
        urdf_path=URDF_PATH,
        usd_path=USD_DIR,
        merge_fixed_joints=True,
        collision_from_visuals=True,
        collision_type="convexHull",
        fix_base=True,
        joint_drive_type="position",
        joint_target_type="position",
        override_joint_stiffness=1.0e8,
        override_joint_damping=1.0e5,
    )
    USD_PATH = importer.import_urdf()
    print("已导出:", USD_PATH)
else:
    print("复用已导入 USD:", USD_PATH)

VIDEO_DIR = os.environ.get("VIDEO_DIR", os.path.expanduser("~/experiments/isaac_pick_place_video"))
VIDEO_WIDTH, VIDEO_HEIGHT = 2560, 1440

RECORD = False           # 记录每个物理步的关节角与方块位姿，供渲染回放
TRAJ = []
ACTUAL_JOINTS = []
CUBE_FOLLOW = False      # 夹紧后让方块跟随 TCP（运动学跟随，与最终位姿一致）
carry_offset = None
render_product = None
video_writer = None
rep = None

world = World(stage_units_in_meters=1.0)
stage = omni.usd.get_context().get_stage()

prim = stage.DefinePrim("/World/piper", "Xform")
prim.GetReferences().AddReference(USD_PATH)
prim.GetVariantSets().GetVariantSet("Physics").SetVariantSelection("physics")
for _ in range(3):
    app.update()

world.scene.add_ground_plane(size=5.0, z_position=0.0)
robot = SingleArticulation(prim_path="/World/piper", name="piper")
world.scene.add(robot)
world.reset()

DOF = robot.dof_names
print("DOF =", DOF)
LOW = np.array(robot.dof_properties["lower"], dtype=float)
HIGH = np.array(robot.dof_properties["upper"], dtype=float)


def find_prim(name, root_path="/World/piper"):
    for p in Usd.PrimRange(stage.GetPrimAtPath(root_path)):
        if p.GetName() == name:
            return p
    return None


def prim_pos(name):
    p = find_prim(name)
    if p is None:
        return None
    t = UsdGeom.Xformable(p).ComputeLocalToWorldTransform(0).ExtractTranslation()
    return np.array([t[0], t[1], t[2]], float)


def ee_pose():
    p = find_prim("Link6")
    mat = UsdGeom.Xformable(p).ComputeLocalToWorldTransform(0)
    t = mat.ExtractTranslation()
    r = mat.ExtractRotationMatrix()
    return np.array([t[0], t[1], t[2]], float), np.array(r, float)


# 在实际仿真步末记录全部连杆的世界矩阵；回放不重新推进关节动力学。
LINK_NAMES = ("base_link", *(f"Link{i}" for i in range(1, 9)))
link_prims = [find_prim(name) for name in LINK_NAMES]
render_poses = []


def record_frame(q):
    TRAJ.append((np.array(q, dtype=float).copy(),
                 np.array(cube_xform.GetOrderedXformOps()[0].Get(), dtype=float)))
    ACTUAL_JOINTS.append(np.asarray(robot.get_joint_positions(), dtype=float).copy())
    xf_cache = UsdGeom.XformCache(Usd.TimeCode.Default())
    render_poses.append(tuple(xf_cache.GetLocalToWorldTransform(link) for link in link_prims))


def set_q(q, step=2):
    global CAPTURE_COMMAND, CAPTURE_COMMAND_ID
    if CAPTURE and RECORD:
        CAPTURE_COMMAND = {"command_id": CAPTURE_COMMAND_ID, "command_q": np.asarray(q, dtype=float).tolist(),
                           **CAPTURE.clock(world), "phase": CAPTURE_PHASE,
                           "sample_order": "before_set_joint_positions",
                           "command_application_type": "kinematic_state_assignment"}
        CAPTURE.append("commands.jsonl", CAPTURE_COMMAND)
        CAPTURE_COMMAND_ID += 1
    robot.set_joint_positions(np.array(q, dtype=float))
    for _ in range(step):
        pre_step_clock = sequence_clock(world) if RECORD else None
        world.step(render=False)
        if CUBE_FOLLOW and carry_offset is not None:
            set_cube_pos(ee_tcp() + carry_offset)
        if RECORD:
            record_frame(q)
            capture_state(q, pre_step_clock)


def move_to(q_target, steps=45):
    """按五次时间曲线过渡，段首尾的关节速度和加速度均为零。"""
    q_target = np.asarray(q_target, dtype=float)
    q_start = np.array(robot.get_joint_positions(), dtype=float)
    for i in range(1, steps + 1):
        t = i / steps
        blend = t**3 * (10 - 15 * t + 6 * t**2)
        set_q(q_start + (q_target - q_start) * blend, step=1)


GRIP_OPEN_J = [0.034, -0.034]      # 68 mm；不要顶到 0.035 限位，否则 1e8 刚度的驱动会发散
GRIP_CLOSE_J = [0.0195, -0.0195]   # 39 mm，比方块 40 mm 略紧
# 两指掌面中点（TCP）在 Link6 局部系的 +z 139.8 mm 处；腕部朝下时即世界 -z
TCP_OFFSET = np.array([0.0, 0.0, -0.1398])

# ============ 1. 臂展（URDF 语义：肩->腕 串联连杆）============
print("\n=== 臂展 ===")
set_q([0.0] * 6 + GRIP_OPEN_J, step=5)
pts = [prim_pos(n) for n in ("Link2", "Link3", "Link4", "Link5", "Link6")]
seg = [float(np.linalg.norm(pts[i + 1] - pts[i])) for i in range(4)]
span = sum(seg) * 1000.0
print("  分段 = " + " + ".join("%.3f" % (s * 1000) for s in seg) + " mm")
print("  ARM_SPAN = %.2f mm   （规格 669 mm，偏差 %+.2f mm）" % (span, span - 669.0))

# 最大水平可达（补充信息，与规格口径不同）
best = 0.0
rng = np.random.default_rng(0)
for _ in range(400):
    q = rng.uniform(LOW[:6], HIGH[:6])
    set_q(list(q) + GRIP_OPEN_J, step=1)
    p, _ = ee_pose()
    best = max(best, float(np.hypot(p[0], p[1])))
print("  腕心最大水平可达 = %.1f mm（随机 400 构型）" % (best * 1000))

# ============ 2. 夹爪行程 ============
print("\n=== 夹爪 ===")
set_q([0.0] * 6 + [0.0, 0.0], step=5)
f7, f8 = prim_pos("Link7"), prim_pos("Link8")
closed = float(np.linalg.norm(f7 - f8)) * 1000
set_q([0.0] * 6 + GRIP_OPEN_J, step=5)
f7, f8 = prim_pos("Link7"), prim_pos("Link8")
opened = float(np.linalg.norm(f7 - f8)) * 1000
print("  USD 限位 joint7=%s joint8=%s" % (np.round([LOW[6], HIGH[6]], 4), np.round([LOW[7], HIGH[7]], 4)))
print("  指根间距: 闭合 %.1f mm -> 满开 %.1f mm  （行程 %.1f mm，规格 70 mm）" % (
    closed, opened, opened - closed))

# ============ 3. 取放 episode ============
print("\n=== 取放 episode ===")
CUBE_SIZE = 0.04
CUBE_POS = np.array([0.30, 0.0, CUBE_SIZE / 2])
PLACE_POS = np.array([0.10, 0.30, CUBE_SIZE / 2])

cube_prim = stage.DefinePrim("/World/cube", "Cube")
cube_xform = UsdGeom.Xformable(cube_prim)
cube_xform.AddTranslateOp().Set(Gf.Vec3d(*CUBE_POS))
cube_shape = UsdGeom.Cube(cube_prim)
cube_shape.CreateSizeAttr(CUBE_SIZE)
half = CUBE_SIZE / 2
cube_shape.CreateExtentAttr([Gf.Vec3f(-half), Gf.Vec3f(half)])


def set_cube_pos(pos):
    # 桌面在 z=0；平移且不旋转的方块以中心坐标定位。
    z = max(CUBE_SIZE / 2, float(pos[2]))
    cube_xform.GetOrderedXformOps()[0].Set(Gf.Vec3d(float(pos[0]), float(pos[1]), z))


def fingers_enclose_cube(tcp_offset):
    """运动学夹持代理：末端中心位于块内且两个指体各自的世界包围盒与块相交。"""
    if np.any(np.abs(tcp_offset) > CUBE_SIZE / 2):
        return False
    cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), ["default", "render", "proxy"])
    cube = cache.ComputeWorldBound(cube_prim).ComputeAlignedRange()
    for name in ("Link7", "Link8"):
        finger = cache.ComputeWorldBound(find_prim(name)).ComputeAlignedRange()
        if (finger.IsEmpty() or any(finger.GetMax()[i] < cube.GetMin()[i] or
                                    finger.GetMin()[i] > cube.GetMax()[i] for i in range(3))):
            return False
    return True


def wrist_chain(urdf_path):
    """从当前机器人描述读取 base_link 到 Link6 的六个旋转关节。"""
    root = ET.parse(urdf_path)
    chain = []
    for name in DOF[:6]:
        joint = root.find(f"joint[@name='{name}']")
        origin = joint.find("origin")
        transform = np.eye(4)
        transform[:3, 3] = np.fromstring(origin.get("xyz"), sep=" ")
        rpy = np.fromstring(origin.get("rpy"), sep=" ")
        transform[:3, :3] = Rotation.from_euler("xyz", rpy).as_matrix()
        axis = np.fromstring(joint.find("axis").get("xyz"), sep=" ")
        chain.append((transform, axis))
    return chain


WRIST_CHAIN = wrist_chain(URDF_PATH)


def wrist_pose(q):
    world_from_link = np.eye(4)  # 本场景固定底座位于世界原点
    for (origin, axis), angle in zip(WRIST_CHAIN, q):
        world_from_link = world_from_link @ origin
        world_from_link[:3, :3] = (
            world_from_link[:3, :3] @ Rotation.from_rotvec(axis * angle).as_matrix()
        )
    return world_from_link[:3, 3], world_from_link[:3, 2]


def ik(target_pos, q0=None, iters=120):
    """只对 URDF 正运动学求导；探测不推进仿真或改变夹爪、方块。"""
    seed = np.asarray(q0 if q0 is not None else robot.get_joint_positions()[:6])
    down = np.array([0.0, 0.0, -1.0])

    def residual(q):
        wrist, z_axis = wrist_pose(q)
        return np.concatenate((wrist - target_pos, 0.15 * (z_axis - down),
                               1e-5 * (q - seed)))

    result = least_squares(residual, seed, bounds=(LOW[:6], HIGH[:6]),
                           max_nfev=iters, ftol=1e-10, xtol=1e-10, gtol=1e-10)
    wrist, _ = wrist_pose(result.x)
    return result.x, float(np.linalg.norm(wrist - target_pos)) * 1000


def ik_tcp(tcp_target, q0=None, **kw):
    """按 TCP 给目标：TCP 在 Link6 下方 139.8 mm，腕心需抬高同样的量"""
    return ik(np.asarray(tcp_target, float) - TCP_OFFSET, q0=q0, **kw)


def ee_tcp():
    """TCP 世界坐标：腕心沿世界 -z 偏 139.8 mm（腕部朝下时 Link6 局部 +z 即世界 -z）"""
    p, _ = ee_pose()
    return p + TCP_OFFSET


def measured_tcp_error(target):
    """执行到达关键帧后，在 USD 世界坐标读取实际 TCP 误差（毫米）。"""
    return float(np.linalg.norm(ee_tcp() - target)) * 1000


def setup_video():
    """固定机位 + 灯光 + 逐帧输出；相机斜俯视整个工作区"""
    global rep, render_product, video_writer, rgb_annotator
    import omni.replicator.core as rep_mod
    from pxr import UsdLux

    rep = rep_mod
    rep.orchestrator.set_capture_on_play(False)
    import carb
    settings = carb.settings.get_settings()

    os.makedirs(VIDEO_DIR, exist_ok=True)

    dome = UsdLux.DomeLight.Define(stage, "/World/DomeLight")
    dome.CreateIntensityAttr(400.0)
    sun = UsdLux.DistantLight.Define(stage, "/World/Sun")
    sun.CreateIntensityAttr(1800.0)
    UsdGeom.Xformable(sun.GetPrim()).AddRotateXYZOp().Set(Gf.Vec3f(-55.0, 25.0, 0.0))

    camera = rep.create.camera(position=(1.55, -1.30, 1.05), look_at=(0.16, 0.12, 0.22))
    render_product = rep.create.render_product(camera, (VIDEO_WIDTH, VIDEO_HEIGHT))
    app.reset_render_settings()
    print("  渲染设置 =", settings.get("/rtx/rendermode"), "AA =", settings.get("/rtx/post/aa/op"))
    # 在第一帧姿态预热灯光和材质，预热期间不推进回放时钟。
    for _ in range(4):
        rep.orchestrator.step(delta_time=0.0, rt_subframes=3, pause_timeline=True)
    video_writer = rep.WriterRegistry.get("BasicWriter")
    video_writer.initialize(output_dir=VIDEO_DIR, rgb=True)
    video_writer.attach([render_product])
    if CAPTURE:
        capture_camera()
        try:
            rgb_annotator = rep.AnnotatorRegistry.get_annotator("rgb")
            rgb_annotator.attach([render_product])
        except Exception as error:
            CAPTURE.meta["missing"].append("rgb annotator attach:" + str(error))
    print("  渲染输出 = %s  %dx%d" % (VIDEO_DIR, VIDEO_WIDTH, VIDEO_HEIGHT))


def replay_video():
    """按记录的轨迹逐帧回放并渲染，不回读位姿，避免渲染影响测量"""
    # 仅在回放使用同一 USD 资产的无物理变体。可见网格的姿态完全来自记录。
    import omni.timeline
    from pxr import Sdf
    timeline = omni.timeline.get_timeline_interface()
    timeline.pause()
    source_path = Sdf.Path("/World/piper")
    replay = stage.DefinePrim("/World/piper_replay", "Xform")
    replay.GetReferences().AddReference(USD_PATH)
    replay.GetVariantSets().GetVariantSet("Physics").SetVariantSelection("none")
    UsdGeom.Imageable(stage.GetPrimAtPath(source_path)).MakeInvisible()
    ops = []
    for link in link_prims:
        path = replay.GetPath().AppendPath(link.GetPath().MakeRelativePath(source_path))
        xf = UsdGeom.Xformable(stage.GetPrimAtPath(path))
        ops.append(xf.MakeMatrixXform())
        xf.SetResetXformStack(True)  # 采样值已经在世界坐标系
    if len(render_poses) != len(TRAJ):
        raise ValueError("连杆姿态与方块轨迹帧数不一致")
    for op, mat in zip(ops, render_poses[0]):
        op.Set(mat)
    set_cube_pos(TRAJ[0][1])
    setup_video()
    for render_index, (poses, (_, cube_p)) in enumerate(zip(render_poses, TRAJ)):
        for op, mat in zip(ops, poses):
            op.Set(mat)
        set_cube_pos(cube_p)
        # 让 Hydra 先消费新矩阵。时间线处于暂停状态，等待不会移动场景。
        for _ in range(2):
            app.update()
        rep.orchestrator.step(delta_time=0.0, rt_subframes=4, pause_timeline=True)
        capture_render(render_index)
    rep.orchestrator.wait_until_complete()
    video_writer.detach()
    pngs = sorted(f for f in os.listdir(VIDEO_DIR) if f.endswith(".png"))
    print("  渲染帧数 = %d -> %s" % (len(pngs), VIDEO_DIR))


world.reset()
set_q([0.0] * 6 + GRIP_OPEN_J, step=10)

if "--probe" in sys.argv:
    print("\n=== 可达性探测（腕心目标 -> IK 残差）===")
    print("  关节限位 lower =", np.round(LOW[:6], 3))
    print("  关节限位 upper =", np.round(HIGH[:6], 3))
    for xy in [(0.10, 0.30), (0.20, 0.25), (0.24, 0.20), (0.30, 0.15), (0.15, 0.15)]:
        for dz in (0.34, 0.20):
            q0 = np.array([0.0, 1.2, -1.5, 0.8, 0.0, 0.0])
            q, err = ik(np.array([xy[0], xy[1], dz]), q0=q0, iters=200)
            hit = np.sum(np.abs(q - LOW[:6]) < 1e-6) + np.sum(np.abs(q - HIGH[:6]) < 1e-6)
            print("  (%4.2f,%4.2f) z=%.2f -> %7.2f mm   贴限位轴数=%d" % (xy[0], xy[1], dz, err, hit))
    app.close()
    raise SystemExit(0)

SEQUENCE_START = sequence_clock(world)
if CAPTURE:
    CAPTURE_START = SEQUENCE_START
    capture_metadata()
RECORD = True  # 判据和回归始终记录；是否渲染不影响评分

home_q = np.array([0.0, 1.2, -1.5, 0.8, 0.0, 0.0])
CAPTURE_PHASE = 'home'
move_to(np.concatenate([home_q, GRIP_OPEN_J]), steps=50)

CAPTURE_PHASE = 'pregrasp'
pre_q, err_pre = ik_tcp(CUBE_POS + np.array([0.0, 0.0, 0.10]), q0=home_q)
move_to(np.concatenate([pre_q, GRIP_OPEN_J]), steps=45)
err_pre = measured_tcp_error(CUBE_POS + [0.0, 0.0, 0.10])
grasp_target = CUBE_POS.copy()
if "--miss-grasp" in sys.argv:
    grasp_target[1] += 0.12
    print("  抓空试验：闭爪目标（世界坐标，m） =", grasp_target)
CAPTURE_PHASE = 'grasp'
grasp_q, err_grasp = ik_tcp(grasp_target, q0=pre_q)
move_to(np.concatenate([grasp_q, GRIP_OPEN_J]), steps=40)
err_grasp = measured_tcp_error(grasp_target)
print("  IK 残差（执行后实测）: 预抓取 %.2f mm / 抓取 %.2f mm" % (err_pre, err_grasp))

CAPTURE_PHASE = 'close'
move_to(np.concatenate([grasp_q, GRIP_CLOSE_J]), steps=25)
g_pos = ee_tcp()
carry_offset = np.array(cube_xform.GetOrderedXformOps()[0].Get(), dtype=float) - g_pos
print("  夹持偏移 = %s" % np.array2string(carry_offset, precision=4))
CUBE_FOLLOW = fingers_enclose_cube(carry_offset)
grasp_engaged = CUBE_FOLLOW
print("  几何夹持状态 =", "ENGAGED" if grasp_engaged else "EMPTY")

CAPTURE_PHASE = 'lift'
lift_q, err_lift = ik_tcp(CUBE_POS + np.array([0.0, 0.0, 0.04]), q0=grasp_q)
move_to(np.concatenate([lift_q, GRIP_CLOSE_J]), steps=50)
err_lift = measured_tcp_error(CUBE_POS + [0.0, 0.0, 0.04])
cube_z_lift = float(cube_xform.GetOrderedXformOps()[0].Get()[2])

CAPTURE_PHASE = 'transfer'
above_q, err_above = ik_tcp(PLACE_POS + np.array([0.0, 0.0, 0.04]), q0=lift_q)
move_to(np.concatenate([above_q, GRIP_CLOSE_J]), steps=60)
err_above = measured_tcp_error(PLACE_POS + [0.0, 0.0, 0.04])

CAPTURE_PHASE = 'place'
place_q, err_place = ik_tcp(PLACE_POS, q0=above_q)
move_to(np.concatenate([place_q, GRIP_CLOSE_J]), steps=50)
err_place = measured_tcp_error(PLACE_POS)

CAPTURE_PHASE = 'release'
# 放爪时保留实际位置；高度误差以竖直落桌消除，水平方向不写入目标。
CUBE_FOLLOW = False
release_pos = np.array(cube_xform.GetOrderedXformOps()[0].Get(), dtype=float)
move_to(np.concatenate([place_q, GRIP_OPEN_J]), steps=25)
CAPTURE_PHASE = 'settle'
for i in range(10):
    if grasp_engaged:
        t = (i + 1) * world.get_physics_dt()
        set_cube_pos((release_pos[0], release_pos[1], release_pos[2] - 0.5 * 9.81 * t * t))
    set_q(np.concatenate([place_q, GRIP_OPEN_J]), step=1)

CAPTURE_PHASE = 'retreat'
retreat_q, err_retreat = ik_tcp(PLACE_POS + np.array([0.0, 0.0, 0.06]), q0=place_q)
move_to(np.concatenate([retreat_q, GRIP_OPEN_J]), steps=50)
err_retreat = measured_tcp_error(PLACE_POS + [0.0, 0.0, 0.06])

cf = np.array(cube_xform.ComputeLocalToWorldTransform(0).ExtractTranslation(), dtype=float)
print("\n=== 结果 ===")
print("  抬升后方块 z = %.3f m（起始 %.3f）" % (cube_z_lift, CUBE_POS[2]))
print("  方块最终位置 = %s" % np.array2string(cf, precision=4))
print("  目标位置     = %s" % np.array2string(PLACE_POS, precision=4))
print("  IK 残差（执行后实测）: 抬升 %.2f / 搬运 %.2f / 放置 %.2f / 撤离 %.2f mm" % (
    err_lift, err_above, err_place, err_retreat))
# 演示诊断口径：当前路径只抬升 40 mm，不能满足 docs/08 的 80 mm/5 s 物理协议。
# 放置取 docs/08 最严的 2 mm；其余阈值仅用于此运动学回归，不替代研究评测。
SUCCESS_THRESHOLDS = {
    "ik_mm": 10.0, "lift_min_mm": 30.0, "place_mm": 2.0,
    "floor_tolerance_mm": 0.01, "release_drift_mm": 1.0,
}


def evaluate_success(ik_errors: dict, engaged: bool, lift_z: float,
                     positions: np.ndarray, start: np.ndarray,
                     target: np.ndarray, release: np.ndarray, sequence: list | None = None,
                     start_clock: dict | None = None, timeout_s: float | None = None,
                     dof_names: list | None = None) -> dict:
    """基于已测位姿区分 IK 与运动学取放；不推断接触力或物理成功。"""
    limits = SUCCESS_THRESHOLDS
    finite = bool(np.isfinite(positions).all() and
                  np.isfinite(list(ik_errors.values())).all() and
                  np.isfinite(lift_z) and np.isfinite(release).all())
    metrics = {
        "lift_mm": float((lift_z - start[2]) * 1000),
        "final_target_error_mm": float(np.linalg.norm(positions[-1] - target) * 1000),
        "min_bottom_mm": float((positions[:, 2].min() - CUBE_SIZE / 2) * 1000),
        "release_xy_drift_mm": float(np.linalg.norm(positions[-1, :2] - release[:2]) * 1000),
    }
    checks = {
        "finite_measurements": finite,
        "ik_reached": all(ik_errors[k] < limits["ik_mm"] for k in ("grasp", "lift", "place")),
        "geometry_grasp": bool(engaged),
        "object_lifted": metrics["lift_mm"] >= limits["lift_min_mm"],
        "object_placed": metrics["final_target_error_mm"] <= limits["place_mm"],
        "no_floor_penetration": metrics["min_bottom_mm"] >= -limits["floor_tolerance_mm"],
        "release_xy_stable": metrics["release_xy_drift_mm"] <= limits["release_drift_mm"],
    }
    sequence_result = sequence_verdict(sequence, start_clock, positions, timeout_s, dof_names)
    checks["sequence_evidence_complete"] = sequence_result["evidence_complete"]
    checks.update(sequence_result["checks"])
    return {"mode": "kinematic_geometry_proxy", "physical_success": None,
            "scoring_version": "kinematic_sequence_v3_floor_projection",
            "formal_task_success": None,
            "sequence_tolerance_scope": "kinematic fixed-offset plus existing table-floor projection consistency; unchanged 0.01mm numeric tolerance, not physical slip threshold",
            "evidence_status": "complete" if sequence_result["evidence_complete"] else "incomplete",
            "missing_evidence": sequence_result["missing_evidence"],
            "sequence_metrics": sequence_result["metrics"],
            "timeout_s": timeout_s if isinstance(timeout_s, (float, int)) and math.isfinite(timeout_s) else None,
            "timeout_scope": "explicit diagnostic configuration; formal research threshold not frozen",
            "success": all(checks.values()), "checks": checks, "metrics": metrics,
            "failure_reasons": [k for k, passed in checks.items() if not passed],
            "thresholds": limits, "ik_residual_mm": ik_errors}


positions = np.array([p for _, p in TRAJ])
result = evaluate_success(
    {"grasp": err_grasp, "lift": err_lift, "place": err_place,
     "pre": err_pre, "transfer": err_above, "retreat": err_retreat},
    grasp_engaged, cube_z_lift, positions, CUBE_POS, PLACE_POS, release_pos,
    sequence=SEQUENCE_ROWS, start_clock=SEQUENCE_START,
    timeout_s=configured_timeout(), dof_names=list(DOF))
result.update({"seed": 0, "steps": len(TRAJ), "physics_dt_s": world.get_physics_dt(),
               "arm_span_mm": span, "gripper_closed_mm": closed,
               "gripper_opened_mm": opened, "joint_lower": LOW.tolist(),
               "joint_upper": HIGH.tolist(), "cube_start_m": CUBE_POS.tolist(),
               "place_target_m": PLACE_POS.tolist(), "release_position_m": release_pos.tolist(),
               "grasp_target_m": grasp_target.tolist(), "args": sys.argv[1:]})
if CAPTURE:
    CAPTURE.write("result.json", result)
    CAPTURE.meta["config"]["success_thresholds"] = SUCCESS_THRESHOLDS
    CAPTURE.meta["config"]["timeout_s"] = result["timeout_s"]
    CAPTURE.meta["config"]["scoring_version"] = result["scoring_version"]
ok = result["success"]
print("  IK_REACHED_%s" % ("OK" if result["checks"]["ik_reached"] else "FAIL"))
print("  PICK_PLACE_%s" % ("OK" if ok else "FAIL"))
print("  失败原因 =", result["failure_reasons"])
print("  运动学几何代理结果；physical_success=null，不能证明物理抓取成功。")
print("  RESULT_JSON =", json.dumps(result, ensure_ascii=False))
if os.environ.get("RESULT_DIR"):
    output = Path(os.environ["RESULT_DIR"])
    output.mkdir(parents=True, exist_ok=True)
    (output / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    np.savetxt(output / "cube_positions.csv", positions, delimiter=",", header="x_m,y_m,z_m", comments="")
    np.savetxt(output / "actual_joints.csv", ACTUAL_JOINTS, delimiter=",", header=",".join(DOF), comments="")

if VIDEO:
    print("\n=== 渲染回放 ===")
    print("  轨迹帧数 = %d" % len(TRAJ))
    replay_video()

if CAPTURE:
    CAPTURE.finish("complete")
app.close(exit_code=0 if ok else 1)

raise SystemExit(0 if ok else 1)
