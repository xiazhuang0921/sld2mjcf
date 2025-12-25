"""SolidWorks 到 MuJoCo MJCF 完整流程脚本"""

import os
import sys
import shutil
import logging
from pathlib import Path
from typing import List, Optional
from termcolor import cprint
import traceback

from sld2stl.export_to_stl import SolidWorksSTLExporterV2
from sld2stl.pinyin_check import process_files, process_single_csv
import convex_decompose_and_build_xml as convex_module

class FullPipeline:
    """完整流程管理器"""
    
    def __init__(self, 
                 assembly_path: str,
                 scene_name: str = "robot_scene",
                 use_component_coordinate: bool = True,
                 enable_decompose: bool = True,
                 component_decompose_filter: Optional[List[str]] = None,
                 cleanup_intermediate: bool = True,
                 coacd_config: Optional[convex_module.CoacdArgs] = None):
        self.assembly_path = Path(assembly_path)
        self.scene_name = scene_name
        self.use_component_coordinate = use_component_coordinate
        self.enable_decompose = enable_decompose
        self.component_decompose_filter = component_decompose_filter
        self.cleanup_intermediate = cleanup_intermediate
        
        self.coacd_config = coacd_config or convex_module.CoacdArgs(
            threshold=0.05,
            mcts_iterations=50,
            mcts_max_depth=3,
            resolution=2000
        )
        self.project_root = Path(__file__).parent
        self.sld_input_dir = self.project_root / "sld_input" / scene_name
        self.stl_output_dir = self.project_root / "sld2stl" / f"{scene_name}_output_stl"
        self.mjcf_output_dir = self.project_root / "mjcf_output" / scene_name
        self.mass_csv_original = self.stl_output_dir / f"{scene_name}_output_stl_MassList.csv"
        self.mass_csv_new = self.stl_output_dir / f"{scene_name}_output_stl_MassList_new.csv"
        self.coord_csv = self.stl_output_dir / f"{scene_name}_output_stl_CoordinateSystems.csv"
        self._setup_logging()
    
    def _setup_logging(self):
        log_format = '%(asctime)s - %(levelname)s - %(message)s'
        file_handler = logging.FileHandler(
            self.project_root / 'pipeline.log', 
            encoding='utf-8',
            mode='a'
        )
        file_handler.setLevel(logging.INFO)
        file_handler.setFormatter(logging.Formatter(log_format))
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.INFO)
        console_handler.setFormatter(logging.Formatter(log_format))
        root_logger = logging.getLogger()
        root_logger.setLevel(logging.INFO)
        root_logger.addHandler(file_handler)
        root_logger.addHandler(console_handler)
        for handler in root_logger.handlers:
            if isinstance(handler, logging.FileHandler):
                handler.flush()
    
    def print_banner(self, message: str, color: str = "cyan"):
        banner = "=" * 80
        cprint(f"\n{banner}", color)
        cprint(f"  {message}", color, attrs=["bold"])
        cprint(f"{banner}\n", color)
    
    def step1_export_stl(self):
        self.print_banner("步骤 1/4: 从 SolidWorks 导出 STL 文件")
        try:
            if not self.assembly_path.exists():
                raise FileNotFoundError(f"装配体文件不存在: {self.assembly_path}")
            
            cprint(f"装配体文件: {self.assembly_path}", "yellow")
            cprint(f"输出目录: {self.stl_output_dir}", "yellow")
            exporter = SolidWorksSTLExporterV2()
            exporter.export_assembly_to_stl(
                str(self.assembly_path),
                str(self.stl_output_dir),
                use_component_coordinate=self.use_component_coordinate
            )
            if not self.mass_csv_original.exists():
                raise FileNotFoundError(f"质量CSV文件未生成: {self.mass_csv_original}")
            
            cprint("✓ STL 导出成功", "green", attrs=["bold"])
            return True
            
        except Exception as e:
            cprint(f"✗ STL 导出失败: {e}", "red", attrs=["bold"])
            logging.error(f"STL 导出失败: {e}")
            traceback.print_exc()
            return False
    
    def step2_convert_to_pinyin(self):
        self.print_banner("步骤 2/4: 转换中文名称为拼音")
        try:
            cprint(f"处理文件: {self.mass_csv_original}", "yellow")
            cprint("→ 生成拼音映射...", "cyan")
            output_data = process_files(str(self.mass_csv_original))
            import csv
            with open(self.mass_csv_new, 'w', newline='', encoding='utf-8-sig') as f:
                writer = csv.DictWriter(f, fieldnames=["dir_name", "original_name", "new_name", "mass_kg"])
                writer.writeheader()
                writer.writerows(output_data)
            
            cprint(f"✓ 拼音映射文件已生成: {self.mass_csv_new}", "green")
            cprint("→ 重命名 STL 文件...", "cyan")
            total, success = process_single_csv(self.mass_csv_new, self.stl_output_dir)
            
            cprint(f"✓ 文件重命名完成: 成功 {success}/{total}", "green", attrs=["bold"])
            return True
            
        except Exception as e:
            cprint(f"✗ 拼音转换失败: {e}", "red", attrs=["bold"])
            logging.error(f"拼音转换失败: {e}")
            traceback.print_exc()
            return False
    
    def step3_convex_decompose_and_build_xml(self):
        self.print_banner("步骤 3/4: 凸分解并生成 MJCF XML")
        try:
            cprint(f"STL 目录: {self.stl_output_dir}", "yellow")
            cprint(f"输出目录: {self.mjcf_output_dir}", "yellow")
            self.mjcf_output_dir.mkdir(parents=True, exist_ok=True)
            cprint("→ 读取质量信息...", "cyan")
            mass_dict = convex_module.read_mass_csv(self.mass_csv_new)
            coord_systems = None
            if self.coord_csv.exists():
                cprint("→ 读取坐标系信息...", "cyan")
                coord_systems = convex_module.read_coordinate_systems_csv(self.coord_csv)
                cprint("请在弹出窗口中设置组件层级关系和关节类型...", "yellow")
                hierarchy, joint_info = convex_module.show_hierarchy_dialog(list(coord_systems.keys()))
                cprint("→ 计算相对位姿...", "cyan")
                convex_module.compute_relative_transforms(coord_systems, hierarchy)
            else:
                joint_info = {}
            cprint("→ 扫描组件和零件...", "cyan")
            decompose_filter = self.component_decompose_filter if self.enable_decompose else []
            components = convex_module.get_component_parts(self.stl_output_dir, mass_dict, decompose_filter)
            cprint(f"发现 {len(components)} 个组件", "green")
            if coord_systems:
                for component in components:
                    if component.name in coord_systems:
                        coord_info = coord_systems[component.name]
                        component.parent = coord_info.parent
                        
                        if coord_info.relative_matrix is not None:
                            pos, quat = convex_module.matrix_to_pos_quat(coord_info.relative_matrix)
                            component.pos = pos
                            component.quat = quat
                    if component.name in joint_info:
                        joint_type, joint_params = joint_info[component.name]
                        component.joint_type = joint_type
                        component.joint_params = joint_params
            cprint("→ 为每个组件创建 XML 文件...", "cyan")
            for component in components:
                component_xml_path = self.mjcf_output_dir / f"{component.name}.xml"
                convex_module.create_xml_for_component(
                    component,
                    component_xml_path,
                    coacd_args=self.coacd_config
                )
            cprint("→ 创建顶层装配体 XML...", "cyan")
            top_xml_path = self.mjcf_output_dir / f"{self.scene_name}.xml"
            convex_module.create_top_level_xml(components, top_xml_path, self.scene_name, coord_systems)
            
            cprint("✓ MJCF XML 生成成功", "green", attrs=["bold"])
            return True
            
        except Exception as e:
            cprint(f"✗ MJCF 生成失败: {e}", "red", attrs=["bold"])
            logging.error(f"MJCF 生成失败: {e}")
            traceback.print_exc()
            return False
    
    def step4_cleanup_intermediate_files(self):
        self.print_banner("步骤 4/4: 清理中间文件")
        
        if not self.cleanup_intermediate:
            cprint("跳过清理中间文件（根据配置）", "yellow")
            return True
        
        try:
            if self.stl_output_dir.exists():
                cprint(f"→ 删除整个 STL 输出文件夹: {self.stl_output_dir}", "cyan")
                shutil.rmtree(self.stl_output_dir)
                cprint(f"✓ 已删除: {self.stl_output_dir.name}", "green")
            else:
                cprint(f"→ STL 输出文件夹不存在，无需清理", "yellow")
            
            cprint(f"✓ 清理完成", "green", attrs=["bold"])
            return True
            
        except Exception as e:
            cprint(f"✗ 清理失败: {e}", "red", attrs=["bold"])
            logging.error(f"清理失败: {e}")
            traceback.print_exc()
            return False
    
    def run(self):
        self.print_banner("SolidWorks 到 MuJoCo MJCF 完整流程", "magenta")
        
        cprint(f"场景名称: {self.scene_name}", "cyan")
        cprint(f"装配体文件: {self.assembly_path}", "cyan")
        cprint(f"凸分解: {'启用' if self.enable_decompose else '禁用'}", "cyan")
        if self.enable_decompose and self.component_decompose_filter:
            cprint(f"凸分解过滤器: {self.component_decompose_filter}", "cyan")
        cprint(f"清理中间文件: {'是' if self.cleanup_intermediate else '否'}", "cyan")
        
        start_time = Path(__file__).parent / "pipeline.log"
        
        try:
            if not self.step1_export_stl():
                raise RuntimeError("步骤1失败: STL 导出")
            if not self.step2_convert_to_pinyin():
                raise RuntimeError("步骤2失败: 拼音转换")
            if not self.step3_convex_decompose_and_build_xml():
                raise RuntimeError("步骤3失败: MJCF 生成")
            if not self.step4_cleanup_intermediate_files():
                raise RuntimeError("步骤4失败: 清理文件")
            self.print_banner("✓ 流程执行成功！", "green")
            cprint(f"输出目录: {self.mjcf_output_dir.absolute()}", "green")
            cprint(f"日志文件: {start_time.absolute()}", "green")
            
            return True
            
        except Exception as e:
            self.print_banner("✗ 流程执行失败", "red")
            cprint(f"错误: {e}", "red")
            logging.error(f"流程失败: {e}")
            traceback.print_exc()
            return False

def main():
    """主函数"""
    
    SCENE_NAME = "robot_scene"
    
    ASSEMBLY_PATH = Path(__file__).parent / "sld_input" / SCENE_NAME / f"{SCENE_NAME}.SLDASM"
    
    USE_COMPONENT_COORDINATE = True
    
    ENABLE_DECOMPOSE = True
    
    COMPONENT_DECOMPOSE_FILTER = [r".*gripper.*"]  # 只对包含"gripper"的组件进行凸分解
    
    CLEANUP_INTERMEDIATE = True
    
    COACD_CONFIG = convex_module.CoacdArgs(
        threshold=0.05,
        preprocess_mode='auto',  # 流型预处理模式 ("on", "off", "auto")，默认="auto"
        preprocess_resolution=50,
        mcts_iterations=100,
        mcts_max_depth=3,
        mcts_nodes=20,
        resolution=2000,
        pca=False,
        seed=43
    )
      
    pipeline = FullPipeline(
        assembly_path=str(ASSEMBLY_PATH),
        scene_name=SCENE_NAME,
        use_component_coordinate=USE_COMPONENT_COORDINATE,
        enable_decompose=ENABLE_DECOMPOSE,
        component_decompose_filter=COMPONENT_DECOMPOSE_FILTER,
        cleanup_intermediate=CLEANUP_INTERMEDIATE,
        coacd_config=COACD_CONFIG
    )
    
    success = pipeline.run()
    sys.exit(0 if success else 1)

if __name__ == "__main__":
    main()
