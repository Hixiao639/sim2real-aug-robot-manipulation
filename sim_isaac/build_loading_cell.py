"""轻载可编辑工位：OpenUSD 搭站与静态检查，不启动 Kit。单位 m、kg。"""
import argparse
import os
from pathlib import Path

from pxr import Gf, Usd, UsdGeom, UsdLux, UsdPhysics, UsdShade, UsdUtils

HERE = Path(__file__).resolve().parent
MODEL = HERE / 'usd/piper_x/piper_x.usda'
DEFAULT = Path.home() / 'experiments/P1-05-L1-20261118/loading_cell.usda'
RAW = (0.30, -0.20, 0.920)
GOAL = (0.27, 0.035, 0.920)
SIZE = (0.06, 0.06, 0.04)
# 本阶段只有一台执行臂。主臂用于后续遥操作采集，不放进作业工位；
# 第二执行臂只预留接口，不在场景中创建，避免误写成双臂协同。
BASES = {'Loader': (0.0, -0.18, 0.985)}


def box(stage, name, xyz, dims, color, material=None):
    cube = UsdGeom.Cube.Define(stage, '/World/' + name)
    cube.CreateSizeAttr(1.0)
    cube.AddTranslateOp().Set(Gf.Vec3d(*xyz))
    cube.AddScaleOp().Set(Gf.Vec3f(*dims))
    cube.CreateDisplayColorAttr([Gf.Vec3f(*color)])
    UsdPhysics.CollisionAPI.Apply(cube.GetPrim())
    if material:
        UsdShade.MaterialBindingAPI.Apply(cube.GetPrim()).Bind(material, materialPurpose='physics')
    return cube.GetPrim()


def cylinder(stage, name, xyz, radius, height, color, material=None):
    shape = UsdGeom.Cylinder.Define(stage, '/World/' + name)
    shape.CreateRadiusAttr(radius)
    shape.CreateHeightAttr(height)
    shape.CreateAxisAttr('Z')
    shape.AddTranslateOp().Set(Gf.Vec3d(*xyz))
    shape.CreateDisplayColorAttr([Gf.Vec3f(*color)])
    shape.CreateDisplayOpacityAttr([0.35])
    UsdPhysics.CollisionAPI.Apply(shape.GetPrim())
    if material:
        UsdShade.MaterialBindingAPI.Apply(shape.GetPrim()).Bind(
            material, materialPurpose='physics'
        )
    return shape.GetPrim()


def build(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    stage = Usd.Stage.CreateNew(str(path))
    stage.SetDefaultPrim(UsdGeom.Xform.Define(stage, '/World').GetPrim())
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    scene = UsdPhysics.Scene.Define(stage, '/World/PhysicsScene')
    scene.CreateGravityDirectionAttr((0, 0, -1)); scene.CreateGravityMagnitudeAttr(9.81)
    mat = UsdShade.Material.Define(stage, '/World/WorkpieceMaterial')
    phys = UsdPhysics.MaterialAPI.Apply(mat.GetPrim())
    phys.CreateStaticFrictionAttr(0.65); phys.CreateDynamicFrictionAttr(0.50)
    phys.CreateRestitutionAttr(0.0)
    steel, slate, brass = (.48,.53,.59), (.15,.23,.28), (.77,.48,.14)
    box(stage, 'Bench/Top', (.43,0,.865), (1.40,.85,.05), slate)
    for i, x in enumerate((-.20,1.06)):
        for j, y in enumerate((-.37,.37)):
            box(stage, f'Bench/Leg{i}{j}', (x,y,.42), (.055,.055,.84), slate)
    box(stage,'Floor',(.43,0,-.025),(2.4,1.6,.05),(.30,.30,.31))
    for name, pos in BASES.items():
        box(stage,name+'Riser',(pos[0],pos[1],.9375),(.16,.16,.095),steel)
        arm = UsdGeom.Xform.Define(stage, '/World/' + name)
        arm.GetPrim().GetReferences().AddReference(os.path.relpath(MODEL, path.parent))
        arm.GetPrim().GetVariantSets().GetVariantSet('Physics').SetVariantSelection('physics')
        arm.AddTranslateOp().Set(Gf.Vec3d(*pos))
        # 显式世界锚点；避免场景实例移动后，旧的零位世界约束将基座拉回原点。
        joint = next(UsdPhysics.FixedJoint(p) for p in Usd.PrimRange(arm.GetPrim()) if p.GetName()=='root_joint')
        joint.GetBody0Rel().SetTargets([]); joint.CreateLocalPos0Attr().Set(Gf.Vec3f(*pos))
        joint.CreateLocalRot0Attr().Set(Gf.Quatf(1))
    for name, center, span, h in [('Tray', RAW, .15, .013), ('Fixture', GOAL, .070, .003)]:
        x,y,_ = center
        box(stage,name+'/Seat',(x,y,.895),(span+.020,span+.020,.010),steel,mat)
        for i, sign in enumerate((-1,1)):
            offset = sign*(span/2+.003)
            box(stage,f'{name}/SideX{i}',(x+offset,y,.900+h/2),(.006,span+.012,h),brass)
            box(stage,f'{name}/SideY{i}',(x,y+offset,.900+h/2),(span,.006,h),brass)
    raw=box(stage,'Billet',RAW,SIZE,(.60,.63,.67),mat)
    UsdPhysics.RigidBodyAPI.Apply(raw); UsdPhysics.MassAPI.Apply(raw).CreateMassAttr(.5)
    # L2/L3 所需对象先纳入同一轻载工位，后续按顺序启用。
    finished = box(stage, 'Finished', (.58, .18, .920), SIZE, (.33, .62, .78), mat)
    UsdPhysics.RigidBodyAPI.Apply(finished)
    UsdPhysics.MassAPI.Apply(finished).CreateMassAttr(.5)
    box(stage, 'PartsBin/Floor', (.73, .18, .895), (.30, .20, .010), steel, mat)
    for i, sign in enumerate((-1, 1)):
        box(stage, f'PartsBin/SideX{i}', (.73 + sign * .153, .18, .945),
            (.006, .212, .10), brass)
        box(stage, f'PartsBin/SideY{i}', (.73, .18 + sign * .103, .945),
            (.30, .006, .10), brass)
    bottle = cylinder(
        stage, 'GlassBottle', (.67, -.20, .960), .020, .120,
        (.55, .84, .92), mat,
    )
    UsdPhysics.RigidBodyAPI.Apply(bottle)
    UsdPhysics.MassAPI.Apply(bottle).CreateMassAttr(.2)
    for name,eye,target,up in [('Overview',(1.28,-1.40,1.65),(.41,0,.93),(0,0,1)),
                               ('Side',(-.27,-.74,1.20),(.27,-.08,.94),(0,0,1)),
                               ('Top',(.30,-.08,1.70),(.30,-.08,.90),(0,1,0))]:
        cam=UsdGeom.Camera.Define(stage,'/World/Cameras/'+name)
        cam.CreateFocalLengthAttr(22); cam.CreateClippingRangeAttr((.01,30))
        cam.AddTransformOp().Set(Gf.Matrix4d().SetLookAt(Gf.Vec3d(*eye),Gf.Vec3d(*target),Gf.Vec3d(*up)).GetInverse())
    UsdLux.DomeLight.Define(stage,'/World/Fill').CreateIntensityAttr(650)
    key=UsdLux.DistantLight.Define(stage,'/World/Key'); key.CreateIntensityAttr(1700)
    key.AddRotateXYZOp().Set((-40,25,0)); stage.GetRootLayer().Save()


def check(path: Path) -> None:
    stage=Usd.Stage.Open(str(path)); layers, assets, missing=UsdUtils.ComputeAllDependencies(str(path))
    if missing: raise ValueError(f'存在未解析依赖：{missing}')
    for name in BASES:
        root=stage.GetPrimAtPath('/World/'+name)
        joints=[p for p in Usd.PrimRange(root) if p.IsA(UsdPhysics.RevoluteJoint) or p.IsA(UsdPhysics.PrismaticJoint)]
        assert len(joints)==8 and sum(p.HasAPI(UsdPhysics.ArticulationRootAPI) for p in Usd.PrimRange(root))==1
        for j,lo,hi in [('joint7',0,.035),('joint8',-.035,0)]:
            prim=next(p for p in joints if p.GetName()==j)
            assert abs(prim.GetAttribute('physics:lowerLimit').Get()-lo)<1e-7 and abs(prim.GetAttribute('physics:upperLimit').Get()-hi)<1e-7
    raw=stage.GetPrimAtPath('/World/Billet'); assert raw.HasAPI(UsdPhysics.RigidBodyAPI) and raw.HasAPI(UsdPhysics.CollisionAPI)
    assert UsdPhysics.MassAPI(raw).GetMassAttr().Get()==.5
    cache=UsdGeom.BBoxCache(0,['default']); bounds=lambda p: cache.ComputeWorldBound(stage.GetPrimAtPath('/World/'+p)).ComputeAlignedRange()
    size=bounds('Billet').GetSize(); assert max(abs(a-b) for a,b in zip(size,SIZE))<1e-7
    for station in ['Tray','Fixture']:
        assert abs(bounds(station+'/Seat').GetMax()[2]-.9)<1e-7
    cams=[p.GetName() for p in stage.Traverse() if p.IsA(UsdGeom.Camera)]; assert len(cams)==3
    print(
        f'STATIC_OK arms={len(BASES)} dof_each=8 cameras={cams} '
        'billet_mm=60x60x40 mass_kg=0.5 bottle_diameter_mm=40 '
        f'seat_z_m=0.900 layers={len(layers)} unresolved=0'
    )



def build_cube40(path: Path, config: dict) -> None:
    """现有 builder 的桌面40mm profile；只允许已冻结配置。"""
    from loading_acceptance import validate_cube_config
    errors = validate_cube_config(config)
    if errors:
        raise ValueError('CUBE40_CONFIG_BLOCKED: ' + ', '.join(errors))
    path.parent.mkdir(parents=True, exist_ok=True)
    stage = Usd.Stage.CreateNew(str(path))
    stage.SetDefaultPrim(UsdGeom.Xform.Define(stage, '/World').GetPrim())
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    scene = UsdPhysics.Scene.Define(stage, '/World/PhysicsScene')
    scene.CreateGravityDirectionAttr((0,0,-1))
    scene.CreateGravityMagnitudeAttr(9.81)
    mat = UsdShade.Material.Define(stage, '/World/CubeMaterial')
    physics = UsdPhysics.MaterialAPI.Apply(mat.GetPrim())
    physics.CreateStaticFrictionAttr(config['static_friction'])
    physics.CreateDynamicFrictionAttr(config['dynamic_friction'])
    physics.CreateRestitutionAttr(config['restitution'])
    # 顶面z=0，与原桌面演示一致；支撑尺寸为显式工程输入。
    box(stage,'Table',(0,0,-.025),(2,2,.05),(.3,.3,.3),mat)
    arm = UsdGeom.Xform.Define(stage,'/World/Loader')
    arm.GetPrim().GetReferences().AddReference(os.path.relpath(MODEL,path.parent))
    arm.GetPrim().GetVariantSets().GetVariantSet('Physics').SetVariantSelection('physics')
    arm.AddTranslateOp().Set(Gf.Vec3d(*config['base_m']))
    joint = next(UsdPhysics.FixedJoint(p) for p in Usd.PrimRange(arm.GetPrim()) if p.GetName()=='root_joint')
    joint.GetBody0Rel().SetTargets([])
    joint.CreateLocalPos0Attr().Set(Gf.Vec3f(*config['base_m']))
    joint.CreateLocalRot0Attr().Set(Gf.Quatf(1))
    obj = box(stage,'Cube40',config['raw_m'],config['object_size_m'],(.6,.6,.6),mat)
    UsdPhysics.RigidBodyAPI.Apply(obj).CreateKinematicEnabledAttr(False)
    UsdPhysics.MassAPI.Apply(obj).CreateMassAttr(config['mass_kg'])
    stage.GetRootLayer().Save()


def check_cube40(path: Path, config: dict) -> None:
    stage = Usd.Stage.Open(str(path))
    _, _, missing = UsdUtils.ComputeAllDependencies(str(path))
    assert not missing, missing
    obj = stage.GetPrimAtPath('/World/Cube40')
    assert obj.HasAPI(UsdPhysics.CollisionAPI) and obj.HasAPI(UsdPhysics.RigidBodyAPI)
    assert not UsdPhysics.RigidBodyAPI(obj).GetKinematicEnabledAttr().Get()
    assert abs(UsdPhysics.MassAPI(obj).GetMassAttr().Get()-config['mass_kg']) < 1e-6
    size = UsdGeom.BBoxCache(0,['default']).ComputeWorldBound(obj).ComputeAlignedRange().GetSize()
    assert max(abs(v-.04) for v in size) < 1e-7
    arm = stage.GetPrimAtPath('/World/Loader')
    joints = [p for p in Usd.PrimRange(arm) if p.IsA(UsdPhysics.RevoluteJoint) or p.IsA(UsdPhysics.PrismaticJoint)]
    assert len(joints) == 8
    for name, lo, hi in [('joint7',0,.035),('joint8',-.035,0)]:
        joint = next(p for p in joints if p.GetName()==name)
        assert abs(joint.GetAttribute('physics:lowerLimit').Get()-lo)<1e-7
        assert abs(joint.GetAttribute('physics:upperLimit').Get()-hi)<1e-7
    table = stage.GetPrimAtPath('/World/Table')
    top = UsdGeom.BBoxCache(0,['default']).ComputeWorldBound(table).ComputeAlignedRange().GetMax()[2]
    assert abs(top)<1e-7
    print('CUBE40_STATIC_OK_NOT_PHYSICAL_SUCCESS')

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument('--output',type=Path,default=DEFAULT); parser.add_argument('--check',action='store_true'); parser.add_argument('--profile',choices=['light_load','cube40'],default='light_load')
    args=parser.parse_args(); target=args.output.resolve()
    if args.profile == 'cube40':
        from loading_acceptance import read_cube_config
        config = read_cube_config(HERE.parent/'configs/n03_cube40.json')
        if target == DEFAULT.resolve():
            raise ValueError('cube40 requires explicit separate --output; preserve L1')
        if not args.check: build_cube40(target, config)
        check_cube40(target, config)
    else:
        if not args.check: build(target)
        check(target)
