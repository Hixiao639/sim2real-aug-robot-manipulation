"""构建重载缩比版与原规格参考版共用的可编辑 OpenUSD 场景。"""
import argparse
import json
import os
from pathlib import Path

from pxr import Gf, Usd, UsdGeom, UsdLux, UsdPhysics, UsdShade, UsdUtils

from build_loading_cell import MODEL, box

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DEFAULT = Path.home() / 'experiments/P1-05-scenes-20261119/heavy_workcell.usda'
SPECS = ROOT / 'configs/task_specs.json'
# 200×150×60 mm 箱体侧放：X=60 mm 与 PiPER-X 当前夹爪开合轴对齐。
SCALED_BOX = (0.06, 0.20, 0.15)
SCALED_MASS = 0.8
REFERENCE_BOX = (0.50, 0.40, 0.30)


def material(stage, path, static_friction, dynamic_friction):
    result = UsdShade.Material.Define(stage, path)
    physics = UsdPhysics.MaterialAPI.Apply(result.GetPrim())
    physics.CreateStaticFrictionAttr(static_friction)
    physics.CreateDynamicFrictionAttr(dynamic_friction)
    physics.CreateRestitutionAttr(0.0)
    return result


def rigid_box(stage, name, xyz, dims, mass, color, physics_material):
    prim = box(stage, name, xyz, dims, color, physics_material)
    UsdPhysics.RigidBodyAPI.Apply(prim)
    UsdPhysics.MassAPI.Apply(prim).CreateMassAttr(mass)
    return prim


def add_shelf(stage, prefix, center_x, center_y, width, depth, levels):
    steel = (.17, .22, .26)
    height = max(levels) + .35
    for index, x in enumerate((center_x - width / 2, center_x + width / 2)):
        for side, y in enumerate((center_y - depth / 2, center_y + depth / 2)):
            box(stage, f'{prefix}/Post{index}{side}', (x, y, height / 2),
                (.05, .05, height), steel)
    for index, level in enumerate(levels):
        box(stage, f'{prefix}/Shelf{index}', (center_x, center_y, level - .015),
            (width, depth, .03), steel)


def add_robot(stage, output_path):
    position = (0.0, -0.18, .985)
    box(stage, 'Scaled/Riser', (position[0], position[1], .9375),
        (.16, .16, .095), (.48, .53, .59))
    arm = UsdGeom.Xform.Define(stage, '/World/Scaled/Loader')
    arm.GetPrim().GetReferences().AddReference(
        os.path.relpath(MODEL, output_path.parent)
    )
    arm.GetPrim().GetVariantSets().GetVariantSet('Physics').SetVariantSelection(
        'physics'
    )
    arm.AddTranslateOp().Set(Gf.Vec3d(*position))
    root_joint = next(
        UsdPhysics.FixedJoint(prim)
        for prim in Usd.PrimRange(arm.GetPrim())
        if prim.GetName() == 'root_joint'
    )
    root_joint.GetBody0Rel().SetTargets([])
    root_joint.CreateLocalPos0Attr().Set(Gf.Vec3f(*position))
    root_joint.CreateLocalRot0Attr().Set(Gf.Quatf(1))


def build(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    stage = Usd.Stage.CreateNew(str(path))
    stage.SetDefaultPrim(UsdGeom.Xform.Define(stage, '/World').GetPrim())
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    scene = UsdPhysics.Scene.Define(stage, '/World/PhysicsScene')
    scene.CreateGravityDirectionAttr((0, 0, -1))
    scene.CreateGravityMagnitudeAttr(9.81)
    cardboard = material(stage, '/World/CardboardPhysics', .55, .42)
    plastic = material(stage, '/World/PlasticPhysics', .45, .35)

    box(stage, 'Floor', (1.15, 0, -.025), (3.4, 2.2, .05), (.28, .29, .31))
    box(stage, 'Scaled/Bench', (.42, 0, .775), (1.25, .78, .05), (.15, .23, .28))
    box(stage, 'Scaled/PickPad', (.32, -.18, .795), (.26, .18, .01),
        (.42, .45, .48), cardboard)
    add_robot(stage, path)
    # 单层开放式缩比货架：层板和后挡板保留存取语义，抓取侧不设立柱。
    box(stage, 'Scaled/Shelf/Shelf0', (.48, -.05, .785),
        (.22, .28, .03), (.17, .22, .26))
    box(stage, 'Scaled/Shelf/BackStop', (.48, .105, .925),
        (.22, .03, .28), (.17, .22, .26))
    scaled = rigid_box(
        stage, 'Scaled/Box', (.32, -.18, .875), SCALED_BOX, SCALED_MASS,
        (.72, .49, .25), cardboard,
    )
    scaled.SetCustomDataByKey('deployment_scope', 'piper_x_scaled_validation')

    # 原规格区只验证场景、质量、接触、观测和数据管线。
    add_shelf(stage, 'Reference/Shelf', 2.0, .08, .90, .70, (.35, .80, 1.30))
    reference = rigid_box(
        stage, 'Reference/Box', (2.0, -.55, .15), REFERENCE_BOX, 10.0,
        (.67, .39, .18), cardboard,
    )
    reference.SetCustomDataByKey(
        'validation_scope', 'original_scale_scene_reference_only'
    )
    reference.SetCustomDataByKey('piper_x_deployable', False)
    tote = rigid_box(
        stage, 'Reference/Tote', (2.0, .08, .975), (.60, .40, .28), 12.0,
        (.18, .39, .62), plastic,
    )
    tote.SetCustomDataByKey('validation_scope', 'support_contact_reference')

    for name, eye, target in (
        ('Overview', (3.1, -2.5, 2.1), (1.15, 0, .72)),
        ('Scaled', (1.25, -1.15, 1.45), (.35, 0, .95)),
        ('Reference', (3.2, -1.35, 1.75), (2.0, .05, .80)),
    ):
        camera = UsdGeom.Camera.Define(stage, '/World/Cameras/' + name)
        camera.CreateFocalLengthAttr(24)
        camera.CreateClippingRangeAttr((.01, 40))
        transform = Gf.Matrix4d().SetLookAt(
            Gf.Vec3d(*eye), Gf.Vec3d(*target), Gf.Vec3d(0, 0, 1)
        ).GetInverse()
        camera.AddTransformOp().Set(transform)
    UsdLux.DomeLight.Define(stage, '/World/Fill').CreateIntensityAttr(700)
    key = UsdLux.DistantLight.Define(stage, '/World/Key')
    key.CreateIntensityAttr(1800)
    key.AddRotateXYZOp().Set((-45, 30, 0))
    stage.GetRootLayer().Save()


def check(path: Path) -> None:
    specs = json.loads(SPECS.read_text())
    required = {'heavy_scaled_store', 'heavy_reference_store'}
    if not required.issubset(specs['tasks']):
        raise ValueError('TaskSpec 缺少重载任务')
    stage = Usd.Stage.Open(str(path))
    layers, _, missing = UsdUtils.ComputeAllDependencies(str(path))
    if missing:
        raise ValueError(f'存在未解析依赖：{missing}')
    cache = UsdGeom.BBoxCache(0, ['default'])
    expected = {
        '/World/Scaled/Box': (SCALED_BOX, SCALED_MASS),
        '/World/Reference/Box': (REFERENCE_BOX, 10.0),
        '/World/Reference/Tote': ((.60, .40, .28), 12.0),
    }
    for prim_path, (dimensions, mass) in expected.items():
        prim = stage.GetPrimAtPath(prim_path)
        actual = cache.ComputeWorldBound(prim).ComputeAlignedRange().GetSize()
        if max(abs(a - b) for a, b in zip(actual, dimensions)) > 1e-7:
            raise ValueError(f'{prim_path} 尺寸错误：{actual}')
        actual_mass = UsdPhysics.MassAPI(prim).GetMassAttr().Get()
        if abs(actual_mass - mass) > 1e-6:
            raise ValueError(f'{prim_path} 质量错误：{actual_mass}')
    reference = stage.GetPrimAtPath('/World/Reference/Box')
    if reference.GetCustomDataByKey('piper_x_deployable') is not False:
        raise ValueError('原规格重载必须明确禁止 PiPER-X 部署声明')
    cameras = [prim for prim in stage.Traverse() if prim.IsA(UsdGeom.Camera)]
    print(
        f'HEAVY_STATIC_OK scaled_kg={SCALED_MASS} reference_kg=10 tote_kg=12 '
        f'cameras={len(cameras)} layers={len(layers)} unresolved=0 '
        'reference_claim=scene_only'
    )


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=DEFAULT)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    target = args.output.resolve()
    if not args.check:
        build(target)
    check(target)
