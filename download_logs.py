#!/usr/bin/env python3
"""
下载多吉云CDN日志到本地logs目录
支持滚动下载最近N天的日志，或下载指定日期的日志

日志文件结构按日期划分（YYYYMMDDD）：
    logs/
    ├── 20251201/
    │   ├── 2025120116-www.yyyzyyyz.cn-mainland
    │   ├── 2025120117-www.yyyzyyyz.cn-mainland
    │   └── ...
    ├── 20251202/
    │   ├── 2025120200-www.yyyzyyyz.cn-mainland
    │   └── ...
    └── ...

使用示例:
    # 滚动下载最近7天日志（默认）
    uv run python download_logs.py

    # 滚动下载最近14天日志
    uv run python download_logs.py 14

    # 下载指定日期的日志
    uv run python download_logs.py --date 2025-12-01

    # 下载指定日期前后3天的日志（共7天）
    uv run python download_logs.py 7 --date 2025-12-01

滚动更新模式:
    - 自动下载最近的N天日志
    - 自动删除超过N天的旧日志（整个日期目录）
    - 适合定时任务每天执行

指定日期模式:
    - 下载指定日期的所有日志文件
    - 不进行旧日志清理
    - 适合补下载历史日志
"""

import argparse
import requests
import gzip
import shutil
from pathlib import Path
from datetime import datetime, timedelta
from dogeapi.api import dogecloud_api

# 创建logs目录
LOGS_DIR = Path(__file__).parent / "logs"
LOGS_DIR.mkdir(exist_ok=True)

# 默认配置
DEFAULT_DAYS = 7  # 默认下载最近7天

def get_dogecloud_domain_id(domain_name="www.yyyzyyyz.cn"):
    """获取域名ID"""
    api = dogecloud_api('/cdn/domain/list.json')
    if api['code'] == 200:
        for domain in api['data']['domains']:
            if domain['name'] == domain_name:
                print(f"✓ 找到域名: {domain_name}, ID: {domain['id']}")
                return domain['id']
    print(f"✗ 未找到域名: {domain_name}")
    return None

def get_log_path_for_file(filename):
    """根据日志文件名获取完整的文件路径（按日期划分目录）"""
    # filename格式: YYYYMMDDHH-域名-mainland
    try:
        dt_str = filename.split('-')[0]
        # 取前8位作为日期: YYYYMMDD
        date_str = dt_str[:8]
        # 创建日期子目录
        date_dir = LOGS_DIR / date_str
        date_dir.mkdir(exist_ok=True)
        # 返回完整路径
        return date_dir / filename
    except:
        # 如果解析失败，返回根目录
        return LOGS_DIR / filename


def download_file(url, file_path):
    """下载并解压单个文件"""
    try:
        # 下载文件
        response = requests.get(url, stream=True, timeout=30)
        response.raise_for_status()

        # 写入临时gz文件
        gz_path = file_path.with_suffix('.gz')
        with open(gz_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)

        # 解压文件（移除.gz扩展名）
        txt_path = file_path
        with gzip.open(gz_path, 'rb') as f_in:
            with open(txt_path, 'wb') as f_out:
                shutil.copyfileobj(f_in, f_out)

        # 删除gz文件
        gz_path.unlink()

        # 获取解压后文件大小
        file_size = txt_path.stat().st_size
        return True, file_size

    except Exception as e:
        return False, str(e)

def get_target_dates(days=DEFAULT_DAYS):
    """获取需要下载的日志日期列表（最近N天）"""
    today = datetime.now()
    dates = []

    for i in range(days):
        date = today - timedelta(days=i)
        dates.append(date)

    # 按日期升序排列（从最早到最新）
    dates.reverse()
    return dates


def get_date_from_log_filename(filename):
    """从多吉云日志文件名中提取日期"""
    # filename格式: YYYYMMDDHH-域名-mainland
    try:
        dt_str = filename.split('-')[0]
        # 取前8位作为日期: YYYYMMDD
        date_str = dt_str[:8]
        return datetime.strptime(date_str, '%Y%m%d')
    except:
        return None


def cleanup_old_logs(retain_days=DEFAULT_DAYS):
    """清理超过指定天数的旧日志文件"""
    print(f"\n🧹 清理超过 {retain_days} 天的旧日志...")

    if not LOGS_DIR.exists():
        return

    cutoff_date = datetime.now() - timedelta(days=retain_days)
    deleted_count = 0
    total_freed_space = 0

    # 遍历logs目录下的所有日期子目录
    for date_dir in LOGS_DIR.iterdir():
        if not date_dir.is_dir():
            continue

        # 检查目录名是否为日期格式 (YYYYMMDD)
        try:
            dir_date = datetime.strptime(date_dir.name, '%Y%m%d').date()
        except:
            # 跳过不符合日期格式的目录
            continue

        # 如果目录日期早于截止日期，删除整个目录
        if dir_date < cutoff_date.date():
            dir_size = 0
            # 计算目录总大小
            for file in date_dir.rglob('*'):
                if file.is_file():
                    dir_size += file.stat().st_size

            try:
                # 删除整个目录及其所有内容
                import shutil as shutils
                shutils.rmtree(date_dir)
                deleted_count += 1
                total_freed_space += dir_size
                print(f"  ✓ 已删除目录: {date_dir.name}")
            except Exception as e:
                print(f"  ✗ 删除失败 {date_dir.name}: {e}")

    if deleted_count > 0:
        freed_mb = total_freed_space / 1024 / 1024
        print(f"\n  总计删除 {deleted_count} 个目录，释放 {freed_mb:.2f} MB 空间")
    else:
        print(f"  没有需要清理的旧日志")


def is_log_file_needed(log_name, target_dates):
    """判断该日志文件是否需要下载（是否在目标日期范围内）"""
    file_date = get_date_from_log_filename(log_name)
    if not file_date:
        return False

    # 检查文件日期是否在目标日期列表中
    for target_date in target_dates:
        if file_date.date() == target_date.date():
            return True

    return False


def download_domain_logs(domain_id, days=DEFAULT_DAYS, date=None):
    """下载域名日志（滚动更新模式或指定日期）"""

    # 获取需要下载的目标日期
    target_dates = get_target_dates(days)

    print(f"\n{'='*80}")

    if date:
        # 下载指定日期的日志
        print(f"📥 下载指定日期的日志: {date}")
        dates_to_download = [datetime.strptime(date, '%Y-%m-%d')]
    else:
        # 下载最近N天的日志（滚动更新）
        print(f"📥 开始下载最近 {days} 天的日志...")
        print(f"时间范围: {target_dates[0].strftime('%Y-%m-%d')} 至 {target_dates[-1].strftime('%Y-%m-%d')}")
        dates_to_download = target_dates

    print(f"{'='*80}")

    # 循环调用API获取每天的日志列表
    all_log_list = []
    api_call_count = 0

    for target_date in dates_to_download:
        date_str = target_date.strftime('%Y-%m-%d')
        api_url = f'/cdn/log/list.json?id={domain_id}&date={date_str}'

        api = dogecloud_api(api_url)
        api_call_count += 1

        if api['code'] != 200:
            print(f"✗ 获取 {date_str} 日志列表失败: {api['msg']}")
            if 'msg' in api and '没有权限' in api['msg']:
                print("💡 提示: 请确保日期格式为 YYYY-MM-DD 或 YYYY/MM/DD")
            continue

        day_logs = api['data']['log_list']
        print(f"  📅 {date_str}: 发现 {len(day_logs)} 个日志文件")
        all_log_list.extend(day_logs)

    print(f"\n✓ API共调用 {api_call_count} 次，发现 {len(all_log_list)} 个日志文件")

    # 筛选出需要的日志文件（按日期范围过滤）
    needed_logs = []
    for log in all_log_list:
        if is_log_file_needed(log['name'], target_dates):
            needed_logs.append(log)

    # 去重（同一天同小时的日志可能重复）
    seen_names = set()
    unique_logs = []
    for log in needed_logs:
        if log['name'] not in seen_names:
            seen_names.add(log['name'])
            unique_logs.append(log)

    needed_logs = unique_logs

    if not needed_logs:
        print("\n⚠️  未找到需要下载的日志文件（可能已下载或不在时间范围内）")
        return

    print(f"\n需要下载 {len(needed_logs)} 个日志文件\n")

    success_count = 0
    fail_count = 0
    skipped_count = 0

    for i, log in enumerate(needed_logs, 1):
        txt_name = log['name']  # 最终txt文件名
        txt_path = get_log_path_for_file(txt_name)

        # 跳过已存在的文件
        if txt_path.exists():
            print(f"[{i}/{len(needed_logs)}] ⏭️  已存在: {txt_name}")
            skipped_count += 1
            continue

        print(f"[{i}/{len(needed_logs)}] 📥 下载中: {txt_name} ({log['size']} bytes)")

        success, result = download_file(log['url'], txt_path)

        if success:
            print(f"  ✓ 下载并解压成功: {result} bytes")
            success_count += 1
        else:
            print(f"  ✗ 处理失败: {result}")
            fail_count += 1

    print("\n" + "="*80)
    print("📊 下载完成:")
    print(f"  成功: {success_count}")
    print(f"  跳过: {skipped_count}")
    print(f"  失败: {fail_count}")
    print(f"  文件保存在: {LOGS_DIR.absolute()} 及其日期子目录中")
    print("  ✨ 所有文件已自动解压并删除 .gz 格式")
    print("="*80)

def main():
    """主函数"""
    # 使用argparse解析命令行参数
    parser = argparse.ArgumentParser(
        description='多吉云CDN日志下载工具 - 支持滚动下载或指定日期下载'
    )
    parser.add_argument(
        'days',
        type=int,
        nargs='?',
        default=DEFAULT_DAYS,
        help=f'下载最近N天的日志 (默认: {DEFAULT_DAYS}天)'
    )
    parser.add_argument(
        '--date',
        type=str,
        help='下载指定日期的日志 (格式: YYYY-MM-DD 或 YYYY/MM/DD)'
    )

    args = parser.parse_args()
    days = args.days
    date = args.date

    # 验证天数范围
    if days <= 0 or days > 30:
        print("⚠️  天数必须在 1-30 之间，使用默认值 7")
        days = DEFAULT_DAYS

    # 显示配置信息
    if date:
        print(f"📅 指定日期: {date}")
        print(f"{'='*80}")

    # 获取域名ID
    domain_id = get_dogecloud_domain_id()
    if not domain_id:
        return

    # 下载日志
    download_domain_logs(domain_id, days, date)

    # 清理旧日志（仅在滚动更新模式下执行）
    if not date:
        cleanup_old_logs(days)

    # 列出已下载的文件（按日期分组显示）
    print("\n📁 当前日志文件（按日期分组）:")
    if not LOGS_DIR.exists():
        print("  暂无日志文件")
    else:
        # 获取所有日期子目录
        date_dirs = sorted([d for d in LOGS_DIR.iterdir() if d.is_dir() and d.name.isdigit() and len(d.name) == 8], key=lambda x: x.name, reverse=True)

        if not date_dirs:
            print("  暂无日志文件")
        else:
            for date_dir in date_dirs:
                # 显示日期目录
                dir_size = sum(f.stat().st_size for f in date_dir.rglob('*') if f.is_file())
                dir_size_mb = dir_size / 1024 / 1024
                date_obj = datetime.strptime(date_dir.name, '%Y%m%d')
                print(f"  📂 {date_dir.name}/ ({date_obj.strftime('%Y-%m-%d')}, {dir_size_mb:.2f} MB)")

                # 显示该日期下的所有日志文件
                log_files = sorted(date_dir.glob('*-www.yyyzyyyz.cn-mainland'))
                for file_path in log_files:
                    size_mb = file_path.stat().st_size / 1024 / 1024
                    hour = file_path.name.split('-')[0][-2:]  # 提取小时
                    print(f"    ├─ {hour}:00 ── {file_path.name} ({size_mb:.2f} MB)")


    print(f"\n✅ 全部完成！")
    print(f"{'='*80}")

if __name__ == "__main__":
    main()
