"""通过 Isaac Sim WebRTC 循环播放轻载与重载项目场景。"""
import argparse
import datetime
import json
import os
import time
from pathlib import Path

from loading_acceptance import resources

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--fps', type=int, default=30)
parser.add_argument('--test-cycles', type=int, default=0)
args, _ = parser.parse_known_args()

LIGHT = Path.home() / 'experiments/P1-05-L1-20261118/loading_cell.usda'
HEAVY = Path.home() / 'experiments/P1-05-scenes-20261119/heavy_workcell.usda'
RECORD = Path.home() / 'logs/kinchaku_stream'
RECORD.mkdir(parents=True, exist_ok=True)
reasons = resources(RECORD)
if reasons:
    print('STREAM_NOT_RUN', *reasons, flush=True)
    raise SystemExit(75)
if not LIGHT.is_file() or not HEAVY.is_file():
    raise FileNotFoundError('轻载或重载可编辑 USD 不存在')

os.environ.setdefault('OMNI_KIT_ACCEPT_EULA', 'YES')
from isaacsim import SimulationApp

kit = SimulationApp({
    'width': 1280,
    'height': 720,
    'window_width': 1280,
    'window_height': 720,
    'headless': True,
    'hide_ui': False,
    'renderer': 'RaytracedLighting',
    'display_options': 3286,
})

import omni.usd
from isaacsim.core.experimental.utils.app import enable_extension
from omni.kit.viewport.utility import get_active_viewport
from pxr import Gf, UsdGeom

kit.set_setting('/app/window/drawMouse', True)
kit.set_setting('/exts/omni.services.livestream.session/quitOnSessionEnded', False)
enable_extension('omni.kit.livestream.app')
for _ in range(30):
    kit.update()


def set_translation(stage, prim_path: str, xyz) -> None:
    prim = stage.GetPrimAtPath(prim_path)
    if not prim.IsValid():
        raise ValueError(f'动画 Prim 不存在：{prim_path}')
    operations = UsdGeom.Xformable(prim).GetOrderedXformOps()
    translate = next(
        operation for operation in operations
        if operation.GetOpType() == UsdGeom.XformOp.TypeTranslate
    )
    translate.Set(Gf.Vec3d(*xyz))


def interpolate(start, end, frame: int, total: int):
    u = frame / max(total - 1, 1)
    u = u * u * (3 - 2 * u)
    return tuple(a + (b - a) * u for a, b in zip(start, end))


def play_scene(name: str, path: Path, camera: str, prim: str, points) -> None:
    omni.usd.get_context().open_stage(str(path))
    for _ in range(30):
        kit.update()
    stage = omni.usd.get_context().get_stage()
    stage.SetEditTarget(stage.GetSessionLayer())
    viewport = get_active_viewport()
    if viewport is None:
        raise RuntimeError('没有活动 viewport，无法输出 WebRTC 画面')
    viewport.camera_path = camera
    frames = 3 * args.fps
    print(f'STREAM_PHASE scene={name} camera={camera}', flush=True)
    for start, end in zip(points, points[1:]):
        for frame in range(frames):
            started = time.monotonic()
            set_translation(stage, prim, interpolate(start, end, frame, frames))
            kit.update()
            delay = 1 / args.fps - (time.monotonic() - started)
            if delay > 0:
                time.sleep(delay)
    for _ in range(args.fps):
        kit.update()
        time.sleep(1 / args.fps)


manifest = {
    'started_at_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
    'resolution': [1280, 720],
    'fps': args.fps,
    'light_scene': str(LIGHT),
    'heavy_scene': str(HEAVY),
    'heavy_reference_claim': 'scene_reference_only_not_piper_operation',
}
(RECORD / 'manifest.json').write_text(json.dumps(
    manifest, ensure_ascii=False, indent=2
))
print('STREAM_READY resolution=1280x720 scenes=light,heavy', flush=True)

cycles = 0
try:
    while kit._app.is_running() and not kit.is_exiting():
        play_scene(
            'light', LIGHT, '/World/Cameras/Overview', '/World/Billet',
            [
                (.30, -.20, .920),
                (.30, -.20, 1.045),
                (.27, .035, 1.045),
                (.27, .035, .920),
            ],
        )
        play_scene(
            'heavy_scaled', HEAVY, '/World/Cameras/Scaled',
            '/World/Scaled/Box',
            [
                (.32, -.18, .875),
                (.32, -.18, .975),
                (.48, -.05, .975),
                (.48, -.05, .875),
            ],
        )
        # 原规格区域只展示静态物理参考，不播放或暗示 PiPER-X 搬运。
        viewport = get_active_viewport()
        viewport.camera_path = '/World/Cameras/Reference'
        print('STREAM_PHASE scene=heavy_reference claim=scene_only', flush=True)
        for _ in range(3 * args.fps):
            kit.update()
            time.sleep(1 / args.fps)
        cycles += 1
        if args.test_cycles and cycles >= args.test_cycles:
            break
finally:
    kit.close()
