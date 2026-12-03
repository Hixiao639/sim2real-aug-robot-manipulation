"""Isaac Sim 6.2 最小离屏渲染 demo。

场景：地面 + 3 个带物理的立方体自由落体，固定相机，逐帧输出 RGB。
目的：验证 "建场景 -> 物理步进 -> RTX 渲染 -> 落盘" 整条链路。

运行（必须经 Slurm，不要在登录节点直接跑）：
    bash ~/projects/run_render_demo.sh

可调环境变量：
    NUM_FRAMES  渲染帧数，默认 72（1.2 秒 @60fps）
    OUT_DIR     输出目录，默认 ~/experiments/render_demo
    W / H       分辨率，默认 1280x720
"""
import math
import os
import time

NUM_FRAMES = int(os.environ.get("NUM_FRAMES", "72"))
OUT_DIR = os.environ.get("OUT_DIR", os.path.expanduser("~/experiments/render_demo"))
WIDTH = int(os.environ.get("W", "1280"))
HEIGHT = int(os.environ.get("H", "720"))
DT = 1.0 / 60.0

from isaacsim import SimulationApp  # noqa: E402

app = SimulationApp({"headless": True})

import omni.replicator.core as rep  # noqa: E402
import omni.usd  # noqa: E402
from pxr import Gf, Sdf, UsdGeom, UsdLux, UsdPhysics, UsdShade  # noqa: E402


def make_material(stage, path, color, roughness=0.45):
    """建一个 UsdPreviewSurface 材质并返回，用于给物体上色。"""
    mat = UsdShade.Material.Define(stage, path)
    shader = UsdShade.Shader.Define(stage, path + "/Surface")
    shader.CreateIdAttr("UsdPreviewSurface")
    shader.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*color))
    shader.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(roughness)
    shader.CreateInput("metallic", Sdf.ValueTypeNames.Float).Set(0.0)
    mat.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), "surface")
    return mat


def make_box(stage, path, position, scale, dynamic=True, material=None):
    """建一个立方体；dynamic=True 时加刚体 + 碰撞。"""
    cube = UsdGeom.Cube.Define(stage, path)
    cube.CreateSizeAttr(1.0)
    xform = UsdGeom.Xformable(cube.GetPrim())
    xform.AddTranslateOp().Set(Gf.Vec3d(*position))
    xform.AddScaleOp().Set(Gf.Vec3f(*scale))
    prim = cube.GetPrim()
    if material is not None:
        UsdShade.MaterialBindingAPI.Apply(prim).Bind(material)
    if dynamic:
        UsdPhysics.CollisionAPI.Apply(prim)
        UsdPhysics.RigidBodyAPI.Apply(prim)
        UsdPhysics.MassAPI.Apply(prim).CreateMassAttr(1.0)
    return prim


def main():
    os.makedirs(OUT_DIR, exist_ok=True)

    omni.usd.get_context().new_stage()
    stage = omni.usd.get_context().get_stage()
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)

    # ---- 物理场景 ----
    scene = UsdPhysics.Scene.Define(stage, "/World/PhysicsScene")
    scene.CreateGravityDirectionAttr(Gf.Vec3f(0.0, 0.0, -1.0))
    scene.CreateGravityMagnitudeAttr(9.81)

    # ---- 光照 ----
    dome = UsdLux.DomeLight.Define(stage, "/World/DomeLight")
    dome.CreateIntensityAttr(320.0)
    sun = UsdLux.DistantLight.Define(stage, "/World/Sun")
    sun.CreateIntensityAttr(1500.0)
    UsdGeom.Xformable(sun.GetPrim()).AddRotateXYZOp().Set(Gf.Vec3f(-50.0, 20.0, 0.0))

    # ---- 地面 ----
    ground_mat = make_material(stage, "/World/Looks/GroundMat", (0.28, 0.30, 0.34), 0.7)
    make_box(
        stage, "/World/Ground", (0.0, 0.0, -0.05), (12.0, 12.0, 0.1),
        dynamic=False, material=ground_mat,
    )
    UsdPhysics.CollisionAPI.Apply(stage.GetPrimAtPath("/World/Ground"))

    # ---- 三个落体（错开高度，形成先后落地）----
    red = make_material(stage, "/World/Looks/Red", (0.85, 0.18, 0.16))
    green = make_material(stage, "/World/Looks/Green", (0.20, 0.65, 0.32))
    blue = make_material(stage, "/World/Looks/Blue", (0.18, 0.42, 0.85))
    drops = [
        ("/World/Box0", (-1.1, 0.0, 2.4), (0.55, 0.55, 0.55), red),
        ("/World/Box1", (0.0, 0.35, 1.7), (0.7, 0.7, 0.7), green),
        ("/World/Box2", (1.15, -0.3, 1.2), (0.45, 0.45, 0.45), blue),
    ]
    for path, pos, scale, mat in drops:
        make_box(stage, path, pos, scale, material=mat)

    # ---- 相机 + 渲染产品（抬高机位，保证能看到顶面）----
    camera = rep.create.camera(position=(5.2, -5.2, 4.6), look_at=(0.0, 0.0, 1.0))
    render_product = rep.create.render_product(camera, (WIDTH, HEIGHT))
    print(f"[demo] render_product = {render_product}", flush=True)

    writer = rep.WriterRegistry.get("BasicWriter")
    writer.initialize(output_dir=OUT_DIR, rgb=True)
    writer.attach([render_product])

    # ---- 物理步进接口 ----
    physx = None
    try:
        from omni.physx import get_physx_interface

        physx = get_physx_interface()
        print("[demo] 使用 PhysX 步进", flush=True)
    except Exception as exc:  # 接口变动时退化为纯动画
        print(f"[demo] PhysX 不可用（{exc}），退化为解析动画", flush=True)

    t0 = time.time()
    for frame in range(NUM_FRAMES):
        sim_time = frame * DT
        if physx is not None:
            physx.update_simulation(DT, sim_time)
            physx.update_transformations(True, True)
        else:
            # 解析自由落体：z = z0 - 0.5*g*t^2，落到地面后停住
            for path, (x, y, z0), _scale, _mat in drops:
                drop = max(0.0, z0 - 0.5 * 9.81 * sim_time ** 2)
                z = max(drop, 0.0)
                UsdGeom.Xformable(stage.GetPrimAtPath(path)).GetTranslateOp().Set(
                    Gf.Vec3d(x, y, z)
                )

        # 关键：必须用 orchestrator.step 才会真正出像素
        rep.orchestrator.step(rt_subframes=4)

        if frame % 12 == 0:
            print(f"[demo] frame {frame}/{NUM_FRAMES}  {time.time() - t0:.1f}s", flush=True)

    writer.detach()
    render_product.destroy()

    pngs = sorted(f for f in os.listdir(OUT_DIR) if f.endswith(".png"))
    print(f"[demo] 完成：{len(pngs)} 张 PNG -> {OUT_DIR}", flush=True)
    print(f"[demo] 总耗时 {time.time() - t0:.1f}s", flush=True)


if __name__ == "__main__":
    try:
        main()
    finally:
        app.close()
