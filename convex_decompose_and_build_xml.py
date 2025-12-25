"""凸分解和XML文件生成脚本"""

import os
import csv
import hashlib
import logging
import re
import shutil
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, field, asdict
from copy import deepcopy
import tkinter as tk
from tkinter import ttk, messagebox

import numpy as np
import trimesh
import coacd
from lxml import etree
from termcolor import cprint

from coordinate_system_utils import (
    CoordinateSystemInfo,
    read_coordinate_systems_csv,
    matrix_to_pos_quat,
    compute_relative_transforms,
    show_hierarchy_dialog
)

@dataclass(frozen=True)
class CoacdArgs:
    preprocess_resolution: int = 50
    """预处理分辨率 (20~100)，默认 = 50"""
    threshold: float = 0.05
    """凹度阈值 (0.01~1)，默认 = 0.05"""
    preprocess_mode: str = 'auto'
    """流型预处理模式 ("on", "off", "auto")，默认 = "auto" """
    max_convex_hull: int = -1
    """最大凸包数量，-1 表示无限制"""
    mcts_iterations: int = 100
    """MCTS 搜索迭代次数 (60~2000)，默认 = 100"""
    mcts_max_depth: int = 3
    """MCTS 最大搜索深度 (2~7)，默认 = 3"""
    mcts_nodes: int = 20
    """MCTS 最大子节点数 (10~40)，默认 = 20"""
    resolution: int = 2000
    """Hausdorff 距离计算的采样分辨率 (1e3~1e4)，默认 = 2000"""
    pca: bool = False
    """是否启用 PCA 预处理，默认 = False"""
    seed: int = 0
    """随机种子，默认 = 0"""

@dataclass
class ComponentInfo:
    """组件信息"""
    name: str
    parts: List[Dict[str, any]] = field(default_factory=list)
    parent: Optional[str] = None
    pos: List[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    quat: List[float] = field(default_factory=lambda: [1.0, 0.0, 0.0, 0.0])
    joint_type: str = "null"  # 关节类型: free, ball, slide, hinge, null
    joint_params: Dict[str, any] = field(default_factory=dict)
    need_decompose: bool = False

def read_mass_csv(csv_path: Path) -> Dict[str, float]:
    """
    读取质量 CSV 文件
    返回: {零件路径: 质量(kg)}
    """
    mass_dict = {}
    with open(csv_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            part_name = row['new_name']
            mass = float(row['mass_kg'])
            mass_dict[part_name] = mass
    
    logging.info(f"读取到 {len(mass_dict)} 个零件的质量信息")
    return mass_dict

def get_component_parts(stl_dir: Path, mass_dict: Dict[str, float], decompose_filter: Optional[List[str]] = None) -> List[ComponentInfo]:
    """
    获取所有组件及其零件信息
    
    Args:
        stl_dir: STL 输出目录（例如 material_rack_output_stl）
        mass_dict: 质量字典
        decompose_filter: 组件级凸分解过滤器（正则表达式列表）
    
    Returns:
        组件信息列表
    """
    components = []
    
    for component_dir in sorted(stl_dir.iterdir()):
        if not component_dir.is_dir():
            continue
        
        component_name = component_dir.name
        component_info = ComponentInfo(name=component_name)
        
        if decompose_filter is None:
            component_info.need_decompose = True
        elif decompose_filter == []:
            component_info.need_decompose = False
        else:
            component_info.need_decompose = any(
                re.search(pattern, component_name) for pattern in decompose_filter
            )
        
        for stl_file in sorted(component_dir.glob("*.STL")):
            if "_new_" not in stl_file.name:
                continue
            stl_name = stl_file.stem
                        
            mass = mass_dict.get(stl_name, 0.0)
            
            component_info.parts.append({
                'name': stl_name,
                'stl_path': stl_file,
                'mass': mass
            })
        
        if component_info.parts:
            components.append(component_info)
            logging.info(f"组件 '{component_name}' 包含 {len(component_info.parts)} 个零件")
    
    return components

def decompose_stl_convex(stl_path: Path, output_dir: Path, coacd_args: CoacdArgs) -> Tuple[bool, List[Path]]:
    """
    对 STL 文件执行凸分解
    
    Args:
        stl_path: STL 文件路径
        output_dir: 输出目录
        coacd_args: CoACD 参数
    
    Returns:
        (是否成功, 凸分解后的 OBJ 文件列表)
    """
    try:
        cprint(f"凸分解: {stl_path.name}", "yellow")
        
        mesh = trimesh.load(stl_path, force="mesh")
        mesh_coacd = coacd.Mesh(mesh.vertices, mesh.faces)
        
        parts = coacd.run_coacd(mesh=mesh_coacd, **asdict(coacd_args))
        
        collision_files = []
        for i, (vs, fs) in enumerate(parts):
            mesh_part = trimesh.Trimesh(vs, fs)
            collision_file = output_dir / f"{stl_path.stem}_collision_{i}.obj"
            mesh_part.export(collision_file.as_posix())
            collision_files.append(collision_file)
        
        cprint(f"  成功分解为 {len(collision_files)} 个凸包", "green")
        return True, collision_files
    
    except Exception as e:
        cprint(f"  凸分解失败: {e}", "red")
        return False, []

def create_xml_for_component(component: ComponentInfo, 
                             output_xml_path: Path,
                             coacd_args: CoacdArgs = CoacdArgs()) -> None:
    """
    为单个组件创建 XML 文件
    
    Args:
        component: 组件信息（包含 need_decompose 标记）
        output_xml_path: 输出 XML 文件路径
        coacd_args: CoACD 参数
    """
    logging.info(f"为组件 '{component.name}' 创建 XML 文件 (凸分解: {component.need_decompose})")
    
    work_dir = output_xml_path.parent / component.name
    work_dir.mkdir(parents=True, exist_ok=True)
    
    root = etree.Element("mujoco")
    root.attrib["model"] = component.name
    
    compiler = etree.SubElement(root, "compiler")
    compiler.attrib["angle"] = "radian"
    
    default_elem = etree.SubElement(root, "default")
    
    visual_default = etree.SubElement(default_elem, "default")
    visual_default.attrib["class"] = "visual"
    etree.SubElement(visual_default, "geom", group="2", type="mesh", contype="0", conaffinity="0")
    
    collision_default = etree.SubElement(default_elem, "default")
    collision_default.attrib["class"] = "collision"
    etree.SubElement(collision_default, "geom", group="3", type="mesh", density="0")
    
    asset_elem = etree.SubElement(root, "asset")
    
    etree.SubElement(asset_elem, "material", name="default", 
                    specular="0.5", shininess="0.5", rgba="0.8 0.8 0.8 1.0")
    
    worldbody = etree.SubElement(root, "worldbody")
    component_body = etree.SubElement(worldbody, "body", name=component.name, pos="0 0 0")
    
    for part in component.parts:
        stl_path = part['stl_path']
        part_name = part['name']
        mass = part['mass']
        
        need_decompose = component.need_decompose
        
        part_work_dir = work_dir / part_name
        try:
            part_work_dir.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            logging.error(f"无法创建目录 {part_work_dir}: {e}")
            import hashlib
            short_name = f"part_{hashlib.md5(part_name.encode()).hexdigest()[:8]}"
            part_work_dir = work_dir / short_name
            part_work_dir.mkdir(parents=True, exist_ok=True)
            logging.warning(f"使用简化名称: {short_name}")
        
        mesh = trimesh.load(stl_path, force="mesh")
        obj_file = part_work_dir / f"{part_name}.obj"
        
        obj_file.parent.mkdir(parents=True, exist_ok=True)
        
        if need_decompose:
            mesh.export(obj_file.as_posix(), include_texture=False, header=None)
            
            mesh_rel_path = f"{component.name}/{part_name}/{part_name}.obj"
            etree.SubElement(asset_elem, "mesh", name=part_name, file=mesh_rel_path)
        else:
            stl_dest = part_work_dir / f"{part_name}.STL"
            import shutil
            shutil.copy2(stl_path, stl_dest)
            
            mesh_rel_path = f"{component.name}/{part_name}/{part_name}.STL"
            etree.SubElement(asset_elem, "mesh", name=part_name, file=mesh_rel_path)
        
        part_body = etree.SubElement(component_body, "body", name=part_name)
        
        visual_geom = etree.SubElement(part_body, "geom")
        visual_geom.attrib["class"] = "visual"
        visual_geom.attrib["mesh"] = part_name
        if mass > 0:
            visual_geom.attrib["mass"] =  f"{mass:.6f}"
        visual_geom.attrib["material"] = "default"
        
        if need_decompose:
            decomp_success, collision_files = decompose_stl_convex(stl_path, part_work_dir, coacd_args)
            
            if decomp_success and collision_files:
                bright_colors = [
                    "1.0 0.0 0.0 0.6",    # 红色
                    "0.0 1.0 0.0 0.6",    # 绿色
                    "0.0 0.0 1.0 0.6",    # 蓝色
                    "1.0 1.0 0.0 0.6",    # 黄色
                    "1.0 0.0 1.0 0.6",    # 品红
                    "0.0 1.0 1.0 0.6",    # 青色
                    "1.0 0.5 0.0 0.6",    # 橙色
                    "0.5 0.0 1.0 0.6",    # 紫色
                    "0.0 1.0 0.5 0.6",    # 青绿色
                    "1.0 0.0 0.5 0.6",    # 玫红色
                ]
                
                for i, collision_file in enumerate(collision_files):
                    collision_rel_path = f"{component.name}/{part_name}/{collision_file.name}"
                    etree.SubElement(asset_elem, "mesh", name=collision_file.stem, file=collision_rel_path)
                    
                    collision_geom = etree.SubElement(part_body, "geom")
                    collision_geom.attrib["class"] = "collision"
                    collision_geom.attrib["mesh"] = collision_file.stem
                    collision_geom.attrib["rgba"] = bright_colors[i % len(bright_colors)]
            else:
                collision_geom = etree.SubElement(part_body, "geom")
                collision_geom.attrib["class"] = "collision"
                collision_geom.attrib["mesh"] = part_name
        else:
            collision_geom = etree.SubElement(part_body, "geom")
            collision_geom.attrib["class"] = "collision"
            collision_geom.attrib["mesh"] = part_name
    
    tree = etree.ElementTree(root)
    tree.write(
        output_xml_path.as_posix(),
        pretty_print=True,
        xml_declaration=True,
        encoding="utf-8"
    )
    
    cprint(f"已保存 XML 文件: {output_xml_path}", "green")

def create_top_level_xml(components: List[ComponentInfo], 
                         output_xml_path: Path,
                         scene_name: str = "robot_scene",
                         coord_systems: Optional[Dict[str, CoordinateSystemInfo]] = None) -> None:
    """
    创建顶层装配体 XML 文件，直接合并所有组件内容（不使用include）
    
    Args:
        components: 组件信息列表
        output_xml_path: 输出 XML 文件路径
        scene_name: 场景名称
        coord_systems: 坐标系信息（包含相对位姿）
    """
    logging.info("创建顶层装配体 XML 文件（合并所有组件）")
    
    root = etree.Element("mujoco")
    root.attrib["model"] = scene_name
    
    compiler = etree.SubElement(root, "compiler")
    compiler.attrib["angle"] = "radian"
    
    default_elem = etree.SubElement(root, "default")
    
    visual_default = etree.SubElement(default_elem, "default")
    visual_default.attrib["class"] = "visual"
    etree.SubElement(visual_default, "geom", group="2", type="mesh", contype="0", conaffinity="0")
    
    collision_default = etree.SubElement(default_elem, "default")
    collision_default.attrib["class"] = "collision"
    etree.SubElement(collision_default, "geom", group="3", type="mesh", density="0")
    
    asset_elem = etree.SubElement(root, "asset")
    
    etree.SubElement(asset_elem, "material", name="default", 
                    specular="0.5", shininess="0.5", rgba="0.8 0.8 0.8 1.0")
    
    for component in components:
        component_xml_path = output_xml_path.parent / f"{component.name}.xml"
        if component_xml_path.exists():
            try:
                component_tree = etree.parse(component_xml_path.as_posix())
                component_root = component_tree.getroot()
                
                component_assets = component_root.find("asset")
                if component_assets is not None:
                    for mesh in component_assets.findall("mesh"):
                        asset_elem.append(mesh)
                    for material in component_assets.findall("material"):
                        if material.get("name") != "default":
                            asset_elem.append(material)
            except Exception as e:
                logging.warning(f"无法读取组件 {component.name} 的XML: {e}")
    
    worldbody = etree.SubElement(root, "worldbody")
    
    light = etree.SubElement(worldbody, "light")
    light.attrib.update({"directional": "true", "pos": "0 0 3", "dir": "0 0 -1"})
    
    body_map = {"worldbody": worldbody}
    
    root_components = [c for c in components if c.parent is None]
    if not root_components:
        logging.warning("未找到根组件，使用第一个组件作为根")
        root_components = [components[0]]
    
    def add_component_body(component: ComponentInfo, parent_body):
        """递归添加组件body"""
        component_xml_path = output_xml_path.parent / f"{component.name}.xml"
        if not component_xml_path.exists():
            logging.warning(f"组件XML不存在: {component_xml_path}")
            return
        
        try:
            component_tree = etree.parse(component_xml_path.as_posix())
            component_root = component_tree.getroot()
            component_worldbody = component_root.find("worldbody")
            
            if component_worldbody is not None:
                component_body = component_worldbody.find("body")
                if component_body is not None:
                    new_body = etree.SubElement(parent_body, "body")
                    new_body.attrib["name"] = f"{component.name}_link"
                    
                    pos_str = f"{component.pos[0]:.6f} {component.pos[1]:.6f} {component.pos[2]:.6f}"
                    new_body.attrib["pos"] = pos_str
                    
                    quat_str = f"{component.quat[0]:.6f} {component.quat[1]:.6f} {component.quat[2]:.6f} {component.quat[3]:.6f}"
                    new_body.attrib["quat"] = quat_str
                    
                    logging.info(f"添加组件 {component.name}: pos={pos_str}, quat={quat_str}")
                    
                    if component.joint_type and component.joint_type != "null":
                        joint = etree.SubElement(new_body, "joint")
                        joint.attrib["name"] = f"{component.name}_joint"
                        joint.attrib["type"] = component.joint_type
                        
                        for param_name, param_value in component.joint_params.items():
                            joint.attrib[param_name] = str(param_value)
                    
                    for child in component_body:
                        child_copy = deepcopy(child)
                        new_body.append(child_copy)
                    
                    body_map[component.name] = new_body
                    
                    child_components = [c for c in components if c.parent == component.name]
                    for child_comp in child_components:
                        add_component_body(child_comp, new_body)
                        
        except Exception as e:
            logging.warning(f"无法合并组件 {component.name}: {e}")
    
    for root_comp in root_components:
        add_component_body(root_comp, worldbody)
    
    tree = etree.ElementTree(root)
    
    etree.indent(root, space="  ")
    
    tree.write(
        output_xml_path.as_posix(),
        pretty_print=True,
        xml_declaration=True,
        encoding="utf-8"
    )
    
    cprint(f"已保存顶层 XML 文件: {output_xml_path}", "green")
    cprint(f"提示: 请根据实际机器人结构调整body位置和关节定义", "yellow")

def main():
    """主处理流程"""
    
    STL_OUTPUT_DIR = Path(r"sld2stl/robot_Scene_output_stl")  # STL 输出目录
    MASS_CSV_PATH = STL_OUTPUT_DIR / "robot_Scene_output_stl_MassList_new.csv"  # 质量 CSV 文件
    COORD_CSV_PATH = STL_OUTPUT_DIR / "robot_Scene_output_stl_CoordinateSystems.csv"  # 坐标系 CSV 文件
    
    XML_OUTPUT_DIR = Path(r"mjcf_output/robot_scene")  # XML 输出目录
    XML_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    
    SCENE_NAME = "robot_scene"
    
    ENABLE_DECOMPOSE = True
    coacd_config = CoacdArgs(
        threshold=0.5,
        mcts_iterations=50,
        mcts_max_depth=3,
        resolution=2000
    )
    
    COMPONENT_DECOMPOSE_FILTER = None
    
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s'
    )
    
    cprint("\n" + "="*60, "cyan")
    cprint("  STL 凸分解和 MJCF XML 生成工具", "cyan", attrs=["bold"])
    cprint("="*60 + "\n", "cyan")
    
    cprint("[1/5] 读取质量信息", "cyan", attrs=["bold"])
    mass_dict = read_mass_csv(MASS_CSV_PATH)
    
    coord_systems = None
    joint_info = {}
    if COORD_CSV_PATH.exists():
        cprint("\n[2/5] 读取坐标系信息", "cyan", attrs=["bold"])
        coord_systems = read_coordinate_systems_csv(COORD_CSV_PATH)
        
        cprint("请在弹出窗口中设置组件层级关系和关节类型...", "yellow")
        hierarchy, joint_info = show_hierarchy_dialog(list(coord_systems.keys()))
        
        cprint("计算相对位姿...", "cyan")
        compute_relative_transforms(coord_systems, hierarchy)
    else:
        cprint("\n[2/5] 未找到坐标系CSV文件，跳过坐标系处理", "yellow")
    
    cprint("\n[3/5] 扫描组件和零件", "cyan", attrs=["bold"])
    components = get_component_parts(STL_OUTPUT_DIR, mass_dict, COMPONENT_DECOMPOSE_FILTER if ENABLE_DECOMPOSE else [])
    cprint(f"发现 {len(components)} 个组件", "green")
    
    if coord_systems:
        for component in components:
            if component.name in coord_systems:
                coord_info = coord_systems[component.name]
                component.parent = coord_info.parent
                
                if coord_info.relative_matrix is not None:
                    pos, quat = matrix_to_pos_quat(coord_info.relative_matrix)
                    component.pos = pos
                    component.quat = quat
            
            if component.name in joint_info:
                joint_type, joint_params = joint_info[component.name]
                component.joint_type = joint_type
                component.joint_params = joint_params
                cprint(f"  {component.name}: parent={component.parent}, pos={pos}", "green")
    
    cprint("\n[4/5] 为每个组件创建 XML 文件", "cyan", attrs=["bold"])
    for component in components:
        component_xml_path = XML_OUTPUT_DIR / f"{component.name}.xml"
        create_xml_for_component(
            component,
            component_xml_path,
            coacd_args=coacd_config
        )
    
    cprint("\n[5/5] 创建顶层装配体 XML", "cyan", attrs=["bold"])
    top_xml_path = XML_OUTPUT_DIR / f"{SCENE_NAME}.xml"
    create_top_level_xml(components, top_xml_path, SCENE_NAME, coord_systems)
    
    cprint("\n" + "="*60, "green")
    cprint("  处理完成！", "green", attrs=["bold"])
    cprint(f"  输出目录: {XML_OUTPUT_DIR.absolute()}", "green")
    cprint("="*60 + "\n", "green")

if __name__ == "__main__":
    main()
