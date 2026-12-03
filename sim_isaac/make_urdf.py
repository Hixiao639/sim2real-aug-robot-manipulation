"""从 PiPER-X 原始 URDF 生成可用的 Isaac Sim 版本，修补三处资产缺陷。

缺陷与依据：
  1. Link7 质量/惯量为 0 —— PhysX 会给出无效刚体，静默退化。
  2. Link8 网格引用了 J8.dae（268×93.5×42.1 mm），不是手指件；
     正确应为 J7.dae（56×76.5×24.5 mm），需要用实测平移对齐到指根。
  3. joint7/joint8 限位 ±0.05 合计 100 mm，超规格；规格为 0–70 mm。

另外把 package:// 相对路径改成绝对路径（Isaac 的 URDFImporter 更稳）。

用法: python sim_isaac/make_urdf.py
"""
import os
import xml.etree.ElementTree as ET

SRC_DIR = "/home/qzong/isaac_test/piper_isaac_sim-master/piper_x_description"
SRC = os.path.join(SRC_DIR, "urdf", "piper_x_description.urdf")
MESH_DIR = os.path.join(SRC_DIR, "meshes", "dae")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "piper_x.urdf")

LINK7_MASS = 0.0264822021416248
LINK7_INERTIA = 1.4210192754512e-05
# 用 J7 网格替代 J8 时，指根对齐所需的平移（由两指包围盒重合实测得出，
# J7.obj 与 J7.dae 坐标一致，中心均为 (0, -33.28, -12.25) mm）
LINK8_MESH_ORIGIN = (0.005693928, 0.066954596, 0.000000562)
STROKE = 0.035  # 单指行程，总开口 70 mm


def main():
    tree = ET.parse(SRC)
    root = tree.getroot()

    # --- 网格路径改为绝对路径 ---
    n_mesh = 0
    for mesh in root.iter("mesh"):
        fn = mesh.get("filename", "")
        base = fn.rsplit("/", 1)[-1]
        mesh.set("filename", os.path.join(MESH_DIR, base))
        n_mesh += 1

    # --- Link7 补惯量 ---
    for link in root.findall("link"):
        if link.get("name") != "Link7":
            continue
        inertial = link.find("inertial")
        if inertial is None:
            inertial = ET.SubElement(link, "inertial")
        if inertial.find("origin") is None:
            o = ET.SubElement(inertial, "origin")
            o.set("xyz", "0 0 0")
            o.set("rpy", "0 0 0")
        mass = inertial.find("mass")
        if mass is None:
            mass = ET.SubElement(inertial, "mass")
        mass.set("value", repr(LINK7_MASS))
        inertia = inertial.find("inertia")
        if inertia is None:
            inertia = ET.SubElement(inertial, "inertia")
        for k in ("ixx", "iyy", "izz"):
            inertia.set(k, "%.14E" % LINK7_INERTIA)
        for k in ("ixy", "ixz", "iyz"):
            inertia.set(k, "0")
        print("Link7: mass=%.6f ixx=iyy=izz=%.3e" % (LINK7_MASS, LINK7_INERTIA))

    # --- Link8 换回 J7 网格并对齐 ---
    for link in root.findall("link"):
        if link.get("name") != "Link8":
            continue
        for tag in ("visual", "collision"):
            node = link.find(tag)
            if node is None:
                continue
            mesh = node.find("geometry/mesh")
            if mesh is None:
                continue
            mesh.set("filename", os.path.join(MESH_DIR, "J7.dae"))
            origin = node.find("origin")
            if origin is None:
                origin = ET.Element("origin")
                node.insert(0, origin)
            origin.set("xyz", "%.9f %.9f %.9f" % LINK8_MESH_ORIGIN)
            origin.set("rpy", "0 0 0")
        print("Link8: 网格 -> J7.dae, origin=%s" % (LINK8_MESH_ORIGIN,))

    # --- 夹爪限位改到规格行程 ---
    for joint in root.findall("joint"):
        name = joint.get("name")
        limit = joint.find("limit")
        if name == "joint7":
            limit.set("lower", "0")
            limit.set("upper", repr(STROKE))
            print("joint7 limit -> [0, %.3f]" % STROKE)
        elif name == "joint8":
            limit.set("lower", repr(-STROKE))
            limit.set("upper", "0")
            print("joint8 limit -> [%.3f, 0]" % -STROKE)

    tree.write(OUT, encoding="utf-8", xml_declaration=True)
    print("网格替换 %d 处 -> %s" % (n_mesh, OUT))


if __name__ == "__main__":
    main()
