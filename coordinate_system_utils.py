"""坐标系处理工具函数"""

import csv
import logging
from pathlib import Path
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass
import tkinter as tk
from tkinter import ttk, messagebox

import numpy as np


@dataclass
class CoordinateSystemInfo:
    name: str
    matrix: np.ndarray
    parent: Optional[str] = None
    relative_matrix: Optional[np.ndarray] = None
    joint_type: str = "null"
    joint_params: Dict[str, any] = None
    
    def __post_init__(self):
        if self.joint_params is None:
            self.joint_params = self._get_default_joint_params()
    
    def _get_default_joint_params(self) -> Dict[str, any]:
        """获取默认关节参数"""
        if self.joint_type == "hinge":
            return {"axis": "0 0 1", "range": "-3.14 3.14"}
        elif self.joint_type == "slide":
            return {"axis": "0 0 1", "range": "-0.1 0.1"}
        elif self.joint_type == "ball":
            return {}
        elif self.joint_type == "free":
            return {}
        else:
            return {}

def read_coordinate_systems_csv(csv_path: Path) -> Dict[str, CoordinateSystemInfo]:
    """
    读取坐标系 CSV 文件
    
    Returns:
        {坐标系名称: CoordinateSystemInfo}
    """
    coord_systems = {}
    
    with open(csv_path, 'r', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        for row in reader:
            name = row['coord_sys_name']
            
            matrix = np.eye(4)
            
            matrix[0, 0] = float(row['R11'])  # a
            matrix[1, 0] = float(row['R12'])  # d
            matrix[2, 0] = float(row['R13'])  # g
            
            matrix[0, 1] = float(row['R21'])  # b
            matrix[1, 1] = float(row['R22'])  # e
            matrix[2, 1] = float(row['R23'])  # h
            
            matrix[0, 2] = float(row['R31'])  # c
            matrix[1, 2] = float(row['R32'])  # f
            matrix[2, 2] = float(row['R33'])  # i
            
            matrix[0, 3] = float(row['Tx'])  # j (X)
            matrix[1, 3] = float(row['Ty'])  # k (Y)
            matrix[2, 3] = float(row['Tz'])  # l (Z)
            
            coord_systems[name] = CoordinateSystemInfo(name=name, matrix=matrix)
    
    logging.info(f"读取到 {len(coord_systems)} 个坐标系")
    return coord_systems

def matrix_to_pos_quat(matrix: np.ndarray) -> Tuple[List[float], List[float]]:
    """
    将4x4变换矩阵转换为位置和四元数
    
    Args:
        matrix: 4x4变换矩阵
    
    Returns:
        (位置[x,y,z], 四元数[w,x,y,z])
    """
    pos = matrix[:3, 3].tolist()
    
    R = matrix[:3, :3]
    
    trace = np.trace(R)
    
    if trace > 0:
        s = 0.5 / np.sqrt(trace + 1.0)
        w = 0.25 / s
        x = (R[2, 1] - R[1, 2]) * s
        y = (R[0, 2] - R[2, 0]) * s
        z = (R[1, 0] - R[0, 1]) * s
    elif R[0, 0] > R[1, 1] and R[0, 0] > R[2, 2]:
        s = 2.0 * np.sqrt(1.0 + R[0, 0] - R[1, 1] - R[2, 2])
        w = (R[2, 1] - R[1, 2]) / s
        x = 0.25 * s
        y = (R[0, 1] + R[1, 0]) / s
        z = (R[0, 2] + R[2, 0]) / s
    elif R[1, 1] > R[2, 2]:
        s = 2.0 * np.sqrt(1.0 + R[1, 1] - R[0, 0] - R[2, 2])
        w = (R[0, 2] - R[2, 0]) / s
        x = (R[0, 1] + R[1, 0]) / s
        y = 0.25 * s
        z = (R[1, 2] + R[2, 1]) / s
    else:
        s = 2.0 * np.sqrt(1.0 + R[2, 2] - R[0, 0] - R[1, 1])
        w = (R[1, 0] - R[0, 1]) / s
        x = (R[0, 2] + R[2, 0]) / s
        y = (R[1, 2] + R[2, 1]) / s
        z = 0.25 * s
    
    quat = [w, x, y, z]
    return pos, quat

def compute_relative_transforms(coord_systems: Dict[str, CoordinateSystemInfo],
                                hierarchy: Dict[str, str]) -> None:
    """
    计算相对变换矩阵
    
    Args:
        coord_systems: 坐标系字典
        hierarchy: 层级关系 {子组件名: 父组件名}
    """
    root_names = [name for name in coord_systems.keys() if name not in hierarchy]
    
    if not root_names:
        logging.warning("未找到根节点，使用第一个坐标系作为根节点")
        root_names = [list(coord_systems.keys())[0]]
    
    for root_name in root_names:
        coord_systems[root_name].relative_matrix = np.eye(4)
        coord_systems[root_name].parent = None
        logging.info(f"根节点: {root_name}")
    
    def compute_children(parent_name: str):
        parent_coord = coord_systems[parent_name]
        parent_inv = np.linalg.inv(parent_coord.matrix)
        
        children = [name for name, p in hierarchy.items() if p == parent_name]
        
        for child_name in children:
            if child_name in coord_systems:
                child_coord = coord_systems[child_name]
                child_coord.relative_matrix = parent_inv @ child_coord.matrix
                child_coord.parent = parent_name
                logging.info(f"  {child_name} -> 父节点: {parent_name}")
                
                compute_children(child_name)
    
    for root_name in root_names:
        compute_children(root_name)

def show_hierarchy_dialog(component_names: List[str]) -> Tuple[Dict[str, str], Dict[str, Tuple[str, Dict[str, any]]]]:
    """
    显示GUI对话框，让用户选择组件的层级关系和关节类型
    
    Returns:
        (层级关系字典 {子组件名: 父组件名}, 关节信息字典 {组件名: (关节类型, 关节参数)})
    """
    hierarchy = {}
    joint_info = {}
    
    root = tk.Tk()
    root.title("设置组件层级关系和关节类型")
    root.geometry("800x600")
    
    instruction = tk.Label(
        root,
        text="请为每个组件选择其父组件和关节类型\n" +
             "根组件选择'无父组件'\n" +
             "串联关系：选择上一个组件\n" +
             "并联关系：选择同一个父组件\n" +
             "关节类型：free(自由), ball(球形), slide(滑动), hinge(铰链), null(无关节)",
        pady=10,
        justify=tk.LEFT,
        font=('Arial', 9)
    )
    instruction.pack()
    
    canvas = tk.Canvas(root)
    scrollbar = ttk.Scrollbar(root, orient="vertical", command=canvas.yview)
    scrollable_frame = ttk.Frame(canvas)
    
    scrollable_frame.bind(
        "<Configure>",
        lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
    )
    
    canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
    canvas.configure(yscrollcommand=scrollbar.set)
    
    combos = {}
    joint_combos = {}
    
    joint_types = ["null", "hinge", "slide", "ball", "free"]
    
    for i, comp_name in enumerate(component_names):
        frame = ttk.Frame(scrollable_frame)
        frame.pack(fill="x", padx=10, pady=5)
        
        label = ttk.Label(frame, text=f"{comp_name}:", width=20)
        label.pack(side="left")
        
        parent_label = ttk.Label(frame, text="父组件:", width=6)
        parent_label.pack(side="left")
        parent_options = ["无父组件"] + [n for n in component_names if n != comp_name]
        combo = ttk.Combobox(frame, values=parent_options, state="readonly", width=18)
        combo.current(0)  # 默认选择"无父组件"
        combo.pack(side="left", padx=5)
        combos[comp_name] = combo
        
        joint_label = ttk.Label(frame, text="关节:", width=4)
        joint_label.pack(side="left")
        joint_combo = ttk.Combobox(frame, values=joint_types, state="readonly", width=10)
        joint_combo.current(0)  # 默认选择"null"
        joint_combo.pack(side="left", padx=5)
        joint_combos[comp_name] = joint_combo
    
    canvas.pack(side="left", fill="both", expand=True, padx=5, pady=5)
    scrollbar.pack(side="right", fill="y")
    
    confirmed = [False]
    
    def get_default_joint_params(joint_type: str) -> Dict[str, any]:
        """获取默认关节参数"""
        if joint_type == "hinge":
            return {"axis": "0 0 1", "range": "-3.14 3.14"}
        elif joint_type == "slide":
            return {"axis": "0 0 1", "range": "-1 1"}
        elif joint_type == "ball":
            return {}
        elif joint_type == "free":
            return {}
        else:
            return {}
    
    def on_confirm():
        for comp_name, combo in combos.items():
            parent = combo.get()
            if parent != "无父组件":
                hierarchy[comp_name] = parent
            
            joint_type = joint_combos[comp_name].get()
            joint_params = get_default_joint_params(joint_type)
            joint_info[comp_name] = (joint_type, joint_params)
        
        def has_cycle(node, visited, rec_stack):
            visited.add(node)
            rec_stack.add(node)
            
            if node in hierarchy:
                parent = hierarchy[node]
                if parent not in visited:
                    if has_cycle(parent, visited, rec_stack):
                        return True
                elif parent in rec_stack:
                    return True
            
            rec_stack.remove(node)
            return False
        
        for comp in component_names:
            if has_cycle(comp, set(), set()):
                messagebox.showerror("错误", "检测到循环依赖！请重新设置。")
                return
        
        confirmed[0] = True
        root.destroy()
    
    btn_frame = ttk.Frame(root)
    btn_frame.pack(pady=10)
    
    confirm_btn = ttk.Button(btn_frame, text="确认", command=on_confirm)
    confirm_btn.pack(side="left", padx=5)
    
    cancel_btn = ttk.Button(btn_frame, text="取消", command=root.destroy)
    cancel_btn.pack(side="left", padx=5)
    
    root.mainloop()
    
    if not confirmed[0]:
        raise RuntimeError("用户取消操作")
    
    return hierarchy, joint_info
