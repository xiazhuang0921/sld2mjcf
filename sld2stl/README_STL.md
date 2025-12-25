# SolidWorks to STL 导出工具

将 SolidWorks 装配体导出为 STL 文件的自动化工具。

## 功能特性

- ✅ 遍历装配体一级子装配体
- ✅ 每个子装配体导出到独立文件夹
- ✅ 单位：米（Meter）
- ✅ 分辨率：精细（Fine）
- ✅ 支持自定义坐标系导出
- ✅ 零件单独保存为 STL 文件
- ✅ 自动生成零件质量 CSV 文件

## 依赖要求

### 软件要求
- SolidWorks（已安装并激活）
- Python 3.8+

### Python 依赖
```bash
pip install pywin32
```

## 文件说明

```
sld2stl/
├── export_to_stl.py      # 主导出模块
├── example_usage.py      # 使用示例
├── README_STL.md         # 本文档
└── sld_model/            # SolidWorks 模型文件夹
```

## 快速开始

### 方法1: 使用示例脚本

1. 编辑 `example_usage.py` 中的路径：
```python
assembly_path = "你的装配体文件路径.SLDASM"
```

2. 运行脚本：
```bash
python example_usage.py
```

### 方法2: 在代码中使用

```python
from export_to_stl import SolidWorksSTLExporter

# 创建导出器
exporter = SolidWorksSTLExporter()

# 导出装配体
exporter.export_assembly_to_stl(
    assembly_path="path/to/assembly.SLDASM",
    output_base_folder="path/to/output"
)
```

## 导出配置

### 单位设置
- 输出单位：**米（Meter）**
- 质量单位：**千克（kg）**

### 分辨率设置
- 使用 SolidWorks **精细（Fine）** 标准
- 对应 `swSTLQuality_Fine = 2`

### 坐标系设置
- 自动查找与子装配体**同名的坐标系**
- 如果未找到，使用默认坐标系
- 如需使用特定坐标系，请在 SolidWorks 中创建同名坐标系特征

### 输出结构
```
output_stl/
├── 子装配体1/
│   ├── 零件1.stl
│   ├── 零件2.stl
│   └── ...
├── 子装配体2/
│   ├── 零件3.stl
│   └── ...
└── parts_mass.csv  # 零件质量清单
```

### CSV 文件格式
```csv
零件名称,质量(kg)
link1,2.345678
link2,3.456789
...
```

## 使用场景

### 场景1: 导出机器人装配体
```python
from export_to_stl import SolidWorksSTLExporter

exporter = SolidWorksSTLExporter()
exporter.export_assembly_to_stl(
    assembly_path=r"C:\Models\robot_28KG.SLDASM",
    output_base_folder=r"C:\Output\robot_stl"
)
```

### 场景2: 批量导出多个装配体
```python
from export_to_stl import SolidWorksSTLExporter

assemblies = [
    "robot_28KG.SLDASM",
    "gripper.SLDASM",
    "base.SLDASM"
]

exporter = SolidWorksSTLExporter()
for assembly in assemblies:
    exporter.export_assembly_to_stl(
        assembly_path=f"C:\\Models\\{assembly}",
        output_base_folder=f"C:\\Output\\{assembly.replace('.SLDASM', '')}"
    )
```

## 坐标系设置指南

### 在 SolidWorks 中创建坐标系

1. 打开装配体
2. 插入 → 参考几何体 → 坐标系
3. 命名坐标系为**子装配体名称**（例如：`base01`）
4. 定义坐标系原点和方向
5. 保存装配体

### 坐标系命名规则
- 坐标系名称**必须**与子装配体名称**完全一致**
- 例如：子装配体名为 `base01`，则坐标系名为 `base01`

## 常见问题

### Q: 提示"无法连接到 SolidWorks"
**A:** 确保：
1. SolidWorks 已安装且激活
2. 已安装 `pywin32`：`pip install pywin32`
3. 使用管理员权限运行 Python

### Q: 未找到子装配体
**A:** 检查：
1. 打开的文件是装配体（.SLDASM）而非零件（.SLDPRT）
2. 装配体包含一级子装配体（不是零件）

### Q: 未找到坐标系
**A:** 
- 程序会使用默认坐标系继续导出
- 如需使用特定坐标系，请在 SolidWorks 中创建同名坐标系

### Q: STL 文件过大
**A:** 可以调整分辨率设置：
- 在 `_export_single_stl` 方法中修改 `export_data.SetQuality()`
- `0` = 粗糙, `1` = 中等, `2` = 精细

### Q: 质量信息不准确
**A:** 确保：
1. SolidWorks 模型已正确设置材料
2. 零件质量属性已更新
3. 装配体已重建

## 技术说明


### SolidWorks API 常量
- `swDocASSEMBLY = 2`：装配体类型
- `swDocPART = 1`：零件类型


## 支持

如有问题，请提交 Issue 或联系开发者。
