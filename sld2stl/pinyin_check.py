import os
import csv
import shutil
from pathlib import Path
from pypinyin import lazy_pinyin, Style
import re

def load_mapping(csv_file):
    mapping = {}
    with open(csv_file, 'r', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        for row in reader:
            dir_name = row['dir_name'].strip()
            original_name = row['original_name'].strip()
            new_name = row['new_name'].strip()
            try:
                mass_kg = float(row['mass_kg'])
            except (ValueError, KeyError):
                mass_kg = 0.0
            mapping[original_name] = (dir_name, new_name, mass_kg)
    return mapping

def process_single_csv(csv_file, base_dir):

    name_mapping = load_mapping(csv_file)
    
    # 按dir_name分组
    dir_groups = {}
    for original_name, (dir_name, new_name, mass) in name_mapping.items():
        if dir_name not in dir_groups:
            dir_groups[dir_name] = []
        dir_groups[dir_name].append((original_name, new_name, mass))
    
    all_processed_data = {}
    total_success = 0
    updated_rows = []
    
    # 为每个dir_name单独处理
    for dir_name, items in dir_groups.items():
        new_dir_pinyin = dir_name
        target_dir = Path(base_dir) / new_dir_pinyin
        target_dir.mkdir(parents=True, exist_ok=True)
        
        processed_data = []
        
        for original_name, new_name, mass in items:
            orig_path = os.path.join(base_dir, dir_name, original_name + ".STL")

            if not Path(orig_path).exists():
                print(f"\033[31m文件 {orig_path} 不存在\033[0m")
                
                # 一般来讲，如果文件不存在，应该是装配体只有一个件的情况，导出的名称就是这个组件的名称
                # 检查dir_name文件夹中是否只有一个STL文件
                source_dir = Path(base_dir) / dir_name
                if source_dir.exists():
                    stl_files = list(source_dir.glob("*.[sS][tT][lL]"))
                    if len(stl_files) == 1:
                        # 只有一个STL文件，将其复制为original_name.STL
                        single_stl = stl_files[0]
                        new_orig_path = source_dir / (original_name + ".STL")
                        try:
                            shutil.copy2(single_stl, new_orig_path)
                            print(f"\033[33m检测到文件夹中只有一个STL文件 {single_stl.name}，已复制为 {original_name}.STL\033[0m")
                            orig_path = str(new_orig_path)  # 更新路径以继续后续处理
                        except Exception as e:
                            print(f"\033[31m复制文件失败：{str(e)}\033[0m")
                            continue
            
            dest_path = os.path.join(target_dir,  new_name + ".STL")
            
            try:
                shutil.copy2(orig_path, dest_path)
                print(f"\033[32m已复制：{orig_path} -> {dest_path}\033[0m")
                processed_data.append((new_name, mass))
                total_success += 1
                
                # 添加到更新列表
                updated_rows.append({
                    "dir_name": dir_name,
                    "new_dir_name": new_dir_pinyin,
                    "original_name": original_name,
                    "new_name": new_name,
                    "mass_kg": f"{mass:.4f}"
                })
            except Exception as e:
                print(f"\033[31m处理 {orig_path} 失败 - {str(e)}\033[0m")
                continue
        
        all_processed_data[dir_name] = (new_dir_pinyin, processed_data)
    
    # 更新CSV文件，添加dir_pinyin列
    if updated_rows:
        with open(csv_file, 'w', newline='', encoding='utf-8-sig') as f:
            writer = csv.DictWriter(f, fieldnames=["dir_name", "new_dir_name", "original_name", "new_name", "mass_kg"])
            writer.writeheader()
            writer.writerows(updated_rows)
        print(f"\033[36m已更新CSV文件：{csv_file}\033[0m")
    
    return len(name_mapping), total_success

def chinese_to_pinyin(name):
    parts = re.split(r'([\u4e00-\u9fff]+)', name)
    pinyin_parts = []
    for part in parts:
        if not part:
            continue
        if re.search(r'[\u4e00-\u9fff]', part):
            pinyin = '_'.join(lazy_pinyin(part, style=Style.NORMAL))
            pinyin_parts.append(pinyin)
        else:
            cleaned = re.sub(r'[^a-zA-Z0-9]', '_', part).lower()
            pinyin_parts.append(cleaned)
    return '_'.join(filter(None, pinyin_parts))

def process_files(csv_file):
    results = []
    with open(csv_file, 'r', encoding='utf-8') as f:
        reader = csv.reader(f)
        name_check = set()
        index_label = 0
        for i, row in enumerate(reader):
            if len(row) < 3: 
                continue
            if i>0:
                dir_name = row[0].strip()
                original_name = row[1].strip()
                if dir_name in name_check:
                    index_label += 1
                    new_name = dir_name + "_NEW_" + f"_{index_label}"
                else:   
                    index_label = 0
                    name_check.add(dir_name)
                    new_name = dir_name + "_NEW_" + f"_{index_label}"
                new_name_pinyin = chinese_to_pinyin(new_name)
                mass = float(row[2])

                results.append({
                    "dir_name": dir_name,
                    "original_name": original_name, 
                    "new_name": new_name_pinyin,
                    "mass_kg": f"{mass:.4f}"
                })


    return results

if __name__ == "__main__":

    # Csv中的name行转化为拼音并重新编码  
    # for dir in target_dir:
    CSV_FILE = str(Path(__file__).parent.parent / "sld2stl" / "Place_location_output_stl" / "Place_location_output_stl_MassList.csv")
    CSV_FILE = str(CSV_FILE)
    output_data = process_files(CSV_FILE)

    base_name = os.path.splitext(CSV_FILE)[0]
    geom_data_filename = base_name + "_new.csv"
    with open(os.path.join(geom_data_filename), 'w', newline='', encoding='utf-8-sig') as f:
        writer = csv.DictWriter(f, fieldnames=["dir_name", "original_name", "new_name", "mass_kg"])
        writer.writeheader()
        writer.writerows(output_data)
        print(f"处理完成！结果已保存至：{os.path.abspath(geom_data_filename)}")

    # stl名称转化为拼音 
    csv_dir = Path(__file__).parent.parent / "sld2stl" / "Place_location_output_stl"
    csv_files = list(csv_dir.glob("*_new.csv"))
    
    if not csv_files:
        print("\033[33m未找到符合规则的CSV文件（命名格式：xxx_new.csv）\033[0m")
        exit(1)
    
    total_files = total_success = total_failed = 0
    
    print(f"\n{'='*40}")
    print(f"开始处理......")

    for csv_file in csv_files:
        try:
            total, success = process_single_csv(csv_file, csv_dir)
            failed = total - success
            total_files += total
            total_success += success
            total_failed += failed
            
            print(f"\n处理完成：{csv_file.name}")
            print(f"成功处理：{success}/{total}")
            print(f"输出文件：{csv_file.name}")
        except Exception as e:
            print(f"处理 {csv_file} 时发生严重错误：{str(e)}")
    
    print(f"{'='*40}\n")
    
    print("\n全局操作统计：")
    print(f"总处理文件数：{len(csv_files)}")
    print(f"总条目数：{total_files}")
    print(f"总成功数：{total_success}")
    print(f"总失败数：{total_failed}")