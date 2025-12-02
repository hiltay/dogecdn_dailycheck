#!/usr/bin/env python3
"""
CDN日志分析器 - 生成简洁矩阵CSV和精简TXT报告
"""

from pathlib import Path
from collections import defaultdict, Counter
from datetime import datetime
import re
import argparse

def parse_log_line(line: str) -> dict:
    """解析单行日志"""
    line = line.strip()
    if not line:
        return None

    pattern = r'(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+"([^"]*)"\s+"([^"]*)"\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)$'
    match = re.match(pattern, line)
    if not match or len(match.groups()) != 16:
        return None

    try:
        groups = match.groups()
        return {
            'ip': groups[1],
            'timestamp': groups[0],
            'path': groups[3],
            'status_code': groups[7],
            'user_agent': groups[10],
            'response_bytes': int(groups[4]) if groups[4].isdigit() else 0
        }
    except:
        return None

def analyze_logs(top_n=10, min_traffic=None):
    """
    分析日志并生成CSV和TXT报告

    Args:
        top_n: 显示前N个高频请求IP
        min_traffic: 最小流量阈值(MB),只显示流量大于等于该值的IP
    """
    logs_dir = Path('logs')
    if not logs_dir.exists():
        print("✗ logs目录不存在")
        return

    log_files = sorted(logs_dir.rglob('*-www.yyyzyyyz.cn-mainland'))
    if not log_files:
        print("✗ 未找到日志文件")
        return

    # 统计IP数据
    ip_stats = defaultdict(lambda: {
        'requests': 0,
        'total_bytes': 0,
        'timestamps': [],
        'dates': set(),
        'user_agents': set(),
        'paths': set(),
        'status_codes': Counter()
    })

    total_lines = 0
    total_bytes = 0
    all_timestamps = []

    print(f"\n{'='*80}")
    print(f"📊 CDN日志分析")
    print(f"📂 日志文件: {len(log_files)} 个")
    print(f"{'='*80}")

    # 读取日志文件
    print(f"\n📖 正在读取日志...")
    for i, log_file in enumerate(log_files, 1):
        if i % 10 == 0 or i == len(log_files):
            print(f"  {i}/{len(log_files)}", end='\r')

        with open(log_file, 'r', encoding='utf-8') as f:
            for line in f:
                parsed = parse_log_line(line)
                if parsed:
                    total_lines += 1
                    ip = parsed['ip']
                    stats = ip_stats[ip]

                    stats['requests'] += 1
                    stats['total_bytes'] += parsed['response_bytes']
                    stats['timestamps'].append(parsed['timestamp'])
                    stats['dates'].add(parsed['timestamp'][:8])
                    stats['user_agents'].add(parsed['user_agent'])
                    stats['paths'].add(parsed['path'])
                    stats['status_codes'][parsed['status_code']] += 1

                    all_timestamps.append(parsed['timestamp'])
                    total_bytes += parsed['response_bytes']

    print(f"\n✓ 读取完成: {total_lines:,} 条记录, {total_bytes/1024/1024:.2f} MB")

    # 计算整体时间区间
    report_start = min(all_timestamps) if all_timestamps else ''
    report_end = max(all_timestamps) if all_timestamps else ''

    # 准备CSV数据
    print(f"\n💾 正在生成CSV...")
    csv_data = []

    for ip, stats in ip_stats.items():
        # 基础数据（不包含衍生信息）
        csv_data.append(
            [
                ip,
                stats['requests'],
                round(stats['total_bytes'] / 1024 / 1024, 2),  # MB
                ','.join(sorted(stats['dates'])),  # 日期列表
                min(stats['timestamps']) if stats['timestamps'] else '',
                max(stats['timestamps']) if stats['timestamps'] else '',
                len(stats['user_agents']),
                len(stats['paths']),
                stats['status_codes'].get('404', 0),
                stats['status_codes'].get('500', 0) + stats['status_codes'].get('502', 0) + stats['status_codes'].get('503', 0)
            ]
        )

    # 生成CSV
    csv_file = 'ip_stats.csv'
    with open(csv_file, 'w', encoding='utf-8') as f:
        # 写入表头
        f.write('ip,requests,traffic_mb,dates,first_seen,last_seen,user_agent_count,path_count,status_404_count,status_5xx_count\n')
        # 写入数据
        for row in csv_data:
            f.write(','.join(str(x) for x in row) + '\n')

    print(f"✓ CSV已生成: {csv_file} ({Path(csv_file).stat().st_size} bytes)")

    # 生成TXT报告
    print(f"\n📝 正在生成TXT报告...")
    lines = []
    lines.append('='*80)
    lines.append('CDN日志分析报告')
    lines.append('='*80)
    lines.append(f"\n报告时间区间:")
    lines.append(f"  开始时间: {report_start}")
    lines.append(f"  结束时间: {report_end}")
    lines.append(f"\n统计摘要:")
    lines.append(f"  日志文件数: {len(log_files)}")
    lines.append(f"  总请求数: {total_lines:,}")
    lines.append(f"  总流量: {total_bytes/1024/1024:.2f} MB")
    lines.append(f"  独立IP数: {len(ip_stats):,}")

    # 按请求次数排序
    sorted_by_requests = sorted(csv_data, key=lambda x: x[1], reverse=True)

    # 如果设置了最小流量阈值，过滤数据
    if min_traffic is not None:
        filtered_data = [row for row in csv_data if row[2] >= min_traffic]
        sorted_by_requests = sorted(filtered_data, key=lambda x: x[1], reverse=True)
        sorted_by_traffic = sorted(filtered_data, key=lambda x: x[2], reverse=True)
        lines.append(f"\n⚠️  已启用流量过滤: 仅显示流量 ≥ {min_traffic} MB 的IP")
    else:
        sorted_by_traffic = sorted(csv_data, key=lambda x: x[2], reverse=True)

    lines.append(f"\n高频请求IP Top {top_n}:")
    lines.append(f"{'排名':<4} {'IP地址':<15} {'请求':<6} {'流量':<8} {'UA':<3} {'路径':<4} {'404':<4}")
    lines.append('-'*50)

    for rank, row in enumerate(sorted_by_requests[:top_n], 1):
        ip, requests, traffic_mb, dates, first_seen, last_seen, ua_count, path_count, status_404, status_5xx = row
        lines.append(f"{rank:<4} {ip:<15} {requests:<6} {traffic_mb:<8.1f} {ua_count:<3} {path_count:<4} {status_404:<4}")

    # 按流量排序
    lines.append(f"\n大流量IP Top {top_n}:")
    lines.append(f"{'排名':<4} {'IP地址':<15} {'流量':<8} {'请求':<6} {'平均/MB':<8}")
    lines.append('-'*50)

    for rank, row in enumerate(sorted_by_traffic[:top_n], 1):
        ip, requests, traffic_mb, dates, first_seen, last_seen, ua_count, path_count, status_404, status_5xx = row
        avg_per_req = traffic_mb / requests if requests > 0 else 0
        lines.append(f"{rank:<4} {ip:<15} {traffic_mb:<8.1f} {requests:<6} {avg_per_req:<8.3f}")

    # 安全警告（如果有）
    suspicious_ips = []
    for row in sorted_by_requests[:50]:
        ip, requests, traffic_mb, dates, first_seen, last_seen, ua_count, path_count, status_404, status_5xx = row
        if status_404 > requests * 0.5:
            suspicious_ips.append(f"  - {ip}: 404占比 {status_404}/{requests}")

    if suspicious_ips:
        lines.append(f"\n⚠️  可疑IP (404过多):")
        lines.extend(suspicious_ips[:10])

    # 统计IP类型（简单识别）
    bot_count = sum(1 for row in sorted_by_requests if len(row[3].split(',')) > 3 and row[6] <= 2)
    lines.append(f"\n简单分类:")
    lines.append(f"  总数: {len(ip_stats):,}")
    lines.append(f"  高频(≥100): {len([r for r in sorted_by_requests if r[1] >= 100])}")
    lines.append(f"  大流量(≥10MB): {len([r for r in sorted_by_traffic if r[2] >= 10])}")
    lines.append(f"  工具类(可能): {bot_count}")

    # 便于复制的IP地址列表（两种排序的并集，去重）
    lines.append(f"\n{'='*80}")
    lines.append(f"便于复制的IP列表（并集，去重，按请求次数排序）:")
    lines.append(f"{'='*80}")

    # 获取两种排序方式的并集（去重）
    unique_ips = []
    seen = set()

    # 优先按请求次数排序的顺序，如果不在已见集合中就添加
    for row in sorted_by_requests:
        ip = row[0]
        if ip not in seen:
            seen.add(ip)
            unique_ips.append(ip)

    # 再遍历按流量排序的列表，添加未出现的IP
    for row in sorted_by_traffic:
        ip = row[0]
        if ip not in seen:
            seen.add(ip)
            unique_ips.append(ip)

    # 显示并集的IP列表
    lines.append(f"\n并集IP列表({len(unique_ips)}个):")
    for ip in unique_ips:
        lines.append(ip)

    lines.append(f"\n{'='*80}\n")

    # 写入TXT
    txt_file = 'analysis_summary.txt'
    with open(txt_file, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))

    print(f"✓ TXT报告已生成: {txt_file}")

    # 显示TXT内容
    print(f"\n{'='*80}")
    print(f"报告摘要:")
    print(f"{'='*80}")
    print('\n'.join(lines[1:12]))  # 显示前12行

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='CDN日志分析器')
    parser.add_argument(
        '--top-n',
        type=int,
        default=10,
        help='显示前N个高频请求IP (默认: 10)'
    )
    parser.add_argument(
        '--min-traffic',
        type=float,
        help='只显示流量大于等于该值(MB)的IP'
    )

    args = parser.parse_args()
    analyze_logs(top_n=args.top_n, min_traffic=args.min_traffic)
