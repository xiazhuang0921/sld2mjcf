"""SolidWorks Assembly to STL Exporter"""

import os
import csv
import win32com.client
from typing import List, Dict
import re
from pathlib import Path

class SolidWorksSTLExporterV2:
    
    def __init__(self):
        try:
            self.sw_app = win32com.client.Dispatch("SldWorks.Application")
            self.sw_app.Visible = True
            print("成功连接到 SolidWorks")
            
            self.exported_parts_mass = []
            
            self.coord_sys_transforms = []
            
            self.top_assembly_doc = None
            
            self.coord_sys_mapping = {}
            
            self.use_component_coordinate = True
            
        except Exception as e:
            raise RuntimeError(f"无法连接到 SolidWorks: {e}")
    
    def _setup_stl_options(self, CoordinateSystem = "--默认--"):
        """设置 STL 导出选项"""
        try:
            self.sw_app.SetUserPreferenceToggle(
                69,
                True
            )

            self.sw_app.SetUserPreferenceIntegerValue(
                211,
                2
            )
            
            self.sw_app.SetUserPreferenceIntegerValue(
                3,
                2
            )

            self.sw_app.SetUserPreferenceToggle(
                70,
                True
            )
            
            self.sw_app.SetUserPreferenceToggle(
                71,
                True
            )

            self.sw_app.SetUserPreferenceToggle(
                72,
                False
            )

            self.sw_app.SetUserPreferenceStringValue(
                134,
                CoordinateSystem
            )
            print("STL 导出选项已配置: 单位=米, 质量=精细, 格式=二进制, 分别导出组件, 不转换到正坐标系")
        except Exception as e:
            print(f"设置 STL 选项警告: {e}")
    
    def export_assembly_to_stl(self, assembly_path: str, output_base_folder: str, 
                               use_component_coordinate: bool = True):
        """
        导出装配体为 STL
        
        Args:
            assembly_path: 装配体文件路径
            output_base_folder: 输出基础文件夹
            coord_sys_mapping: 组件名称到坐标系名称的映射字典（可选）
                              例如: {"base00": "coordinate_base", "link1": "coordinate_link1"}
                              如果未指定，默认使用组件名称作为坐标系名称
            use_component_coordinate: 坐标系使用开关（默认True）
                                    True: 使用子装配体名称对应的坐标系
                                    False: 所有部件都使用顶层（0级）坐标系
        """
        if not os.path.exists(assembly_path):
            raise FileNotFoundError(f"装配体文件不存在: {assembly_path}")
        
        self.use_component_coordinate = use_component_coordinate
        
        print(f"正在打开装配体...")
        model = self.sw_app.OpenDoc(assembly_path, 2)
        
        if model is None:
            model = self.sw_app.ActiveDoc
            if model is None:
                raise RuntimeError("无法打开装配体")
        
        print(f"成功打开装配体: {os.path.basename(assembly_path)}")
        
        os.makedirs(output_base_folder, exist_ok=True)
        
        config_mgr = model.ConfigurationManager
        active_config = config_mgr.ActiveConfiguration
        
        try:
            root_comp = active_config.GetRootComponent3(True)
        except TypeError:
            root_comp = active_config.GetRootComponent3        
        
        if root_comp is None:
            raise RuntimeError("无法获取根组件")
        
        self.top_assembly_doc = model
        
        all_parts_info = {}
        self._process_components(root_comp, output_base_folder, all_parts_info, level=0, parent_assembly_name=None)
        
        self._cleanup_stl_folders(output_base_folder)
        
        self._export_parts_csv(self.exported_parts_mass, output_base_folder)
        
        if self.coord_sys_transforms:
            self._export_coordinate_systems_csv(self.coord_sys_transforms, output_base_folder)
        
        print(f"\n导出完成！输出文件夹: {output_base_folder}")
    
    def _process_components(self, component, output_folder: str, parts_info: Dict, level: int = 0, parent_assembly_name: str = None):
        """
        递归处理组件
        
        Args:
            component: 组件对象
            output_folder: 输出文件夹
            parts_info: 零件信息字典
            level: 层级（0=顶层）
            parent_assembly_name: 父级一级装配体名称（用于确定坐标系）
        """
        try:
            try:
                children = component.GetChildren
                if callable(children):
                    children = children()
            except Exception as e:
                print(f"获取子组件失败: {e}")
                return
            
            if children is None:
                print("children 为 None")
                return
            
            if not isinstance(children, (list, tuple)):
                children = [children]
            
            print(f"找到 {len(children)} 个子组件 (level={level})")
            
            for i, child in enumerate(children):
                if child is None:
                    continue
                
                try:
                    comp_name_val = child.Name2
                    if callable(comp_name_val):
                        comp_name_val = comp_name_val()
                    comp_name = str(comp_name_val).split('/')[0]  # 组件名（去掉路径部分）
                    comp_name = re.sub(r'-\d+$', '', comp_name)
                    
                    model_doc = None  
                    if model_doc is None:
                        try:
                            model_doc = child.GetModelDoc2
                            if not hasattr(model_doc, 'GetType'):
                                model_doc = None
                        except:
                            pass
                    
                    if model_doc is None:
                        print(f"  组件 {comp_name_val} 的文档为 None")
                        continue

                    sub_folder = os.path.join(output_folder, comp_name)
                    os.makedirs(sub_folder, exist_ok=True)
                    stl_filename = f"{comp_name}.STL"
                    stl_path = os.path.join(sub_folder, stl_filename)

                    coord_sys_for_export = comp_name if self.use_component_coordinate else "--默认--"

                    if comp_name not in parts_info:
                        if self._export_part_stl(model_doc, stl_path, comp_name, coord_sys_for_export):
                            print(f"  导出组件: {comp_name} ")
                            self._get_mass(child, model_doc)

                except Exception as e:
                    print(f"  处理组件 #{i} 时出错: {e}")
                    import traceback
                    traceback.print_exc()
                    continue
        
        except Exception as e:
            print(f"处理组件失败: {e}")
            import traceback
            traceback.print_exc()
    
    def _export_part_stl(self, model_doc, stl_path: str, comp_name: str = "", assembly_coord_sys: str = "--默认--") -> bool:
        """
        导出零件为 STL
        
        Args:
            model_doc: 零件文档
            stl_path: STL 文件路径
            comp_name: 组件名称（用于日志）
            assembly_coord_sys: 所属一级装配体名称（用于确定坐标系），--默认-- 表示使用顶层坐标系
        
        Returns:
            是否成功
        """
        if os.path.exists(stl_path):
            return True
        
        try:
            part_path = model_doc.GetPathName
            if callable(part_path):
                part_path = part_path()
                
            if part_path and part_path != "":
                print(f"    打开零件文件: {os.path.basename(part_path)}") 
                
                part_doc = self.sw_app.OpenDoc(part_path, 2)
                if part_doc is None:
                    part_doc = self.sw_app.OpenDoc(part_path, 1)
                    print(f"\n处理一级组件: {comp_name} (类型: '零件')")
                else:
                    print(f"\n处理一级组件: {comp_name} (类型: '装配体')")

                if part_doc:
                    
                    coord_sys_name = comp_name
                    self._setup_stl_options(coord_sys_name)

                    if self.use_component_coordinate:
                        transform_matrix = self._get_coordinate_system_transform(coord_sys_name)
                        if transform_matrix:
                            self.coord_sys_transforms.append({
                                'coord_sys_name': coord_sys_name,
                                'matrix': transform_matrix
                            })

                    success = part_doc.SaveAs(stl_path)
                    
                    return success
        except Exception as e:
            print(f"    无法通过文件路径导出 ({comp_name}): {e}")
    
    def _get_coordinate_system_transform(self, coord_sys_name: str) -> list:
        """
        获取坐标系的位姿变换矩阵（4x4）
        
        Args:
            coord_sys_name: 坐标系名称
        
        Returns:
            16个元素的列表，表示4x4变换矩阵（行主序）
            如果获取失败返回None
        """
        if not self.top_assembly_doc:
            print(f"警告: 顶层装配体文档未设置，无法获取坐标系 {coord_sys_name}")
            return None
        
        try:
            feat_mgr = self.top_assembly_doc.FeatureManager
            
            coord_sys_feat = self.top_assembly_doc.FeatureByName(coord_sys_name)
            
            if coord_sys_feat is None:
                print(f"警告: 未找到坐标系 '{coord_sys_name}'")
                return None
            
            coord_sys_data = coord_sys_feat.GetDefinition
            
            if coord_sys_data is None:
                print(f"警告: 无法获取坐标系 '{coord_sys_name}' 的数据")
                return None
            
            transform = coord_sys_data.Transform
            
            if transform is None:
                print(f"警告: 坐标系 '{coord_sys_name}' 的变换矩阵为空")
                return None
            
            array_data = transform.ArrayData
            
            if array_data is None or len(array_data) < 16:
                print(f"警告: 坐标系 '{coord_sys_name}' 的矩阵数据无效")
                return None
            
            return list(array_data[:16])
            
        except Exception as e:
            print(f"获取坐标系 '{coord_sys_name}' 变换矩阵时出错: {e}")
            import traceback
            traceback.print_exc()
            return None
    
    def _get_mass(self, component,  model_doc):
        """
        获取组件中所有零件的质量（千克）
        
        Args:
            component: 组件
            doc_type：组件类型
        Returns:
            质量（千克）
        """
        doc_type = model_doc.GetType

        if doc_type == 1:

            mass_prop = model_doc.Extension.CreateMassProperty2
            mass_prop.IncludeHiddenBodiesOrComponents = True
            mass_prop.ShowWeldBeadMass = False

            mass = mass_prop.Mass
            comp_name_val = component.Name2
            comp_name = str(comp_name_val).split('/')[0]  # 组件名（去掉路径部分）
            comp_name = re.sub(r'-\d+$', '', comp_name)
            comp_name_val_ = str(comp_name_val).replace('/', ' ')
            mass_name = comp_name + ' - ' + comp_name_val_

            self.exported_parts_mass.append({
                "dir_name": comp_name,
                "original_name": mass_name,
                "mass_kg": mass
                })
            
        elif doc_type == 2:

            try:
                children = component.GetChildren
                if callable(children):
                    children = children()
            except Exception as e:
                print(f"获取子组件失败: {e}")
                return
            
            if not isinstance(children, (list, tuple)):
                children = [children]
            
            for i, child in enumerate(children):
                if child is None:
                    continue
                
                comp_name_val = child.Name2
                
                child_model_doc = None  
                child_model_doc = child.GetModelDoc2

                self._get_mass(child, child_model_doc)      
        else:
            print(f"未知组件类型: {doc_type}")
    
    def _export_coordinate_systems_csv(self, coord_sys_info: list, output_folder: str):
        """
        导出坐标系位姿矩阵到 CSV
        
        Args:
            coord_sys_info: 坐标系信息列表 [{coord_sys_name, matrix}]
            output_folder: 输出文件夹
        """
        foldername = os.path.basename(output_folder)
        csv_path = os.path.join(output_folder, foldername + "_CoordinateSystems.csv")
        
        try:
            with open(csv_path, 'w', newline='', encoding='utf-8-sig') as f:
                writer = csv.writer(f)
                writer.writerow(['coord_sys_name', 
                               'R11', 'R12', 'R13', 
                               'R21', 'R22', 'R23', 
                               'R31', 'R32', 'R33', 
                               'Tx', 'Ty', 'Tz',
                               'Scaling', 'Null1', 'Null2', 'Null3'])
                
                for info in coord_sys_info:
                    coord_name = info['coord_sys_name']
                    matrix = info['matrix']
                    
                    row = [coord_name] + [f"{val:.10f}" for val in matrix]
                    writer.writerow(row)
            
            print(f"\n坐标系位姿矩阵已保存到: {csv_path}")
            print(f"总计 {len(coord_sys_info)} 个坐标系")
        
        except Exception as e:
            print(f"保存坐标系 CSV 文件失败: {e}")
    
    def _export_parts_csv(self, parts_info, output_folder: str):
        """
        导出零件信息到 CSV
        
        Args:
            parts_info: 零件信息字典 {名称: 质量}
            output_folder: 输出文件夹
        """
        foldername = os.path.basename(output_folder)
        csv_path = os.path.join(output_folder, foldername + "_MassList.csv")

        checked_parts = []
        
        try:
            with open(csv_path, 'w', newline='', encoding='utf-8-sig') as f:
                writer = csv.writer(f)
                writer.writerow(['dir_name', 'original_name', 'Mass_kg'])
                
                for part in parts_info:
                    part_dirname = part['dir_name']
                    part_name = part['original_name']
                    part_mass = part['mass_kg']
                    checked_parts.append(part_mass)
                    writer.writerow([part_dirname, part_name, f"{part_mass:.6f}"])
            
            print(f"\n零件质量信息已保存到: {csv_path}")
            print(f"总计 {len(parts_info)} 个零件")
            
            non_zero = sum(1 for mass in checked_parts if mass != 0.0)
            if non_zero == 0:
                print("\n⚠️  注意: 所有零件质量为0，可能原因：")
                print("   1. SolidWorks模型未设置材料属性")
                print("   2. 需要在SolidWorks中为每个零件分配材料")
                print("   3. 分配材料后，重新运行此脚本即可获取准确质量")
        
        except Exception as e:
            print(f"保存 CSV 文件失败: {e}")
    
    def _cleanup_stl_folders(self, output_base_folder: str):
        """
        清理 STL 文件夹，移除不属于该文件夹的 STL 文件
        
        Args:
            output_base_folder: 输出基础文件夹
        """
        print("\n清理 STL 文件夹...")
        
        try:
            for folder_name in os.listdir(output_base_folder):
                folder_path = os.path.join(output_base_folder, folder_name)
                
                if not os.path.isdir(folder_path):
                    continue
                
                removed_count = 0
                kept_count = 0
                
                for file_name in os.listdir(folder_path):
                    if not file_name.upper().endswith('.STL'):  # 排除不是stl文件的
                        continue
                    
                    file_path = os.path.join(folder_path, file_name)
                    
                    should_keep = False
                    
                    name_without_ext = file_name[:-4]
                    
                    parts = name_without_ext.split(' - ')
                    
                    if len(parts) >= 2:
                        first_part = parts[0].strip()
                        second_part = parts[1].strip()
                        
                        if first_part == folder_name and second_part.startswith(folder_name):
                            should_keep = True
                    elif file_name == f"{folder_name}.STL":
                        should_keep = True
                    
                    if should_keep:
                        kept_count += 1
                    else:
                        try:
                            os.remove(file_path)
                            removed_count += 1
                        except Exception as e:
                            print(f"  删除文件失败 {file_name}: {e}")
                
                if removed_count > 0:
                    print(f"  {folder_name}: 保留 {kept_count} 个文件, 删除 {removed_count} 个文件")
        
        except Exception as e:
            print(f"清理文件夹失败: {e}")
    
def main():
    """主函数"""
    exporter = SolidWorksSTLExporterV2()

    use_component_coordinate = True
    
    assembly_path = Path(__file__).parent.parent / "sld_input" / "Place_location" / "Place_location.SLDASM"
    output_folder = Path(__file__).parent.parent / "sld2stl" / "Place_location_output_stl"

    exporter.export_assembly_to_stl(str(assembly_path), str(output_folder), 
                                   use_component_coordinate=use_component_coordinate)
 
if __name__ == "__main__":
    main()
