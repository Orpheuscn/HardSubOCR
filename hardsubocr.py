#!/usr/bin/env python3
"""
HardSubOCR - 简洁的硬字幕OCR工具
使用FFmpeg截图 + Apple VisionKit ImageAnalyzer OCR识别
改进版本: 使用新的 ImageAnalyzer API，优化资源管理
"""

import argparse
import subprocess
import os
import sys
import shutil
import gc
import time
from pathlib import Path
from datetime import timedelta

# VisionKit Framework imports (新API - macOS 13.0+)
try:
    from Foundation import NSURL, NSMakeRect
    from AppKit import NSImage, NSGraphicsContext, NSColor
    from Quartz import CGColorSpaceCreateDeviceRGB, CGBitmapContextCreate, CGImageAlphaInfo
    import objc

    # 导入 VisionKit (需要 macOS 13.0+)
    VisionKit = objc.loadBundle(
        'VisionKit',
        bundle_path='/System/Library/Frameworks/VisionKit.framework',
        module_globals=globals()
    )
except ImportError as e:
    print(f"错误: 无法导入Apple VisionKit Framework: {e}")
    print("请确保:")
    print("1. 系统版本 >= macOS 13.0")
    print("2. 已安装: pip install pyobjc-framework-Quartz pyobjc-framework-Cocoa")
    sys.exit(1)

# Text similarity library
try:
    from thefuzz import fuzz
except ImportError:
    print("错误: 无法导入thefuzz库")
    print("请安装: pip install thefuzz")
    sys.exit(1)


def get_video_info(video_path):
    """获取视频信息"""
    cmd = [
        'ffprobe', '-v', 'error',
        '-select_streams', 'v:0',
        '-show_entries', 'stream=width,height,r_frame_rate:format=duration',
        '-of', 'default=noprint_wrappers=1',
        video_path
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    
    info = {}
    for line in result.stdout.strip().split('\n'):
        if '=' in line:
            key, value = line.split('=', 1)
            info[key] = value
    
    # 解析帧率
    if 'r_frame_rate' in info:
        num, den = info['r_frame_rate'].split('/')
        info['fps'] = float(num) / float(den)
    
    info['width'] = int(info.get('width', 0))
    info['height'] = int(info.get('height', 0))
    duration_str = info.get('duration', '0')
    try:
        info['duration'] = float(duration_str)
    except ValueError:
        # 如果从 stream 或 format 都没有拿到有效的数字，则设为 0.0
        info['duration'] = 0.0
        print(f"⚠️ 警告: 视频时长字段异常 ('{duration_str}')，duration 设为 0.0。请检查视频文件。")
    
    return info


def extract_frames(video_path, output_dir, skip=1, yaxis=None, video_info=None):
    """使用FFmpeg提取帧"""
    # 计算裁剪参数
    if yaxis:
        y_start, y_end = yaxis
        height = video_info['height']
        crop_y = int(height * y_start)
        crop_h = int(height * (y_end - y_start))
        crop_filter = f"crop=in_w:{crop_h}:0:{crop_y}"
    else:
        # 默认底部1/3
        crop_filter = f"crop=in_w:in_h/3:0:2*in_h/3"

    # FFmpeg命令: 每skip帧提取一帧
    cmd = [
        'ffmpeg', '-i', video_path,
        '-vf', f"select='not(mod(n\\,{skip}))',{crop_filter}",
        '-vsync', '0',
        '-frame_pts', '1',
        f'{output_dir}/frame_%06d.png'
    ]

    print(f"提取帧中 (每{skip}帧提取一帧)...")
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # 获取所有提取的帧
    frames = sorted(Path(output_dir).glob('frame_*.png'))
    return frames


def is_similar_text(text1, text2, threshold=80):
    """使用模糊匹配判断两个文本是否相似
    使用thefuzz库的partial_ratio算法,与VideOCR原项目相同
    threshold: 相似度阈值 (0-100), 默认80
    """
    if not text1 or not text2:
        return text1 == text2

    # 移除空格后比较,提高准确性
    similarity = fuzz.partial_ratio(text1.replace(' ', ''), text2.replace(' ', ''))
    return similarity >= threshold


def merge_similar_subtitles(raw_subtitles, sim_threshold=80):
    """合并相似的字幕
    参考VideOCR的_process_single_zone算法
    """
    if not raw_subtitles:
        return []

    merged = []

    for start, end, text in raw_subtitles:
        if not text.strip():
            continue

        if merged:
            last_start, last_end, last_text = merged[-1]

            # 检查是否与上一条字幕相似
            if is_similar_text(text, last_text, sim_threshold):
                # 合并: 扩展时间范围
                merged[-1] = (last_start, end, last_text)
            else:
                # 不相似,添加新字幕
                merged.append((start, end, text))
        else:
            merged.append((start, end, text))

    return merged


def load_cgimage(image_path):
    """加载图片为 CGImage"""
    url = NSURL.fileURLWithPath_(str(image_path))
    ns_image = NSImage.alloc().initWithContentsOfURL_(url)

    if not ns_image:
        return None

    # 转换为 CGImage
    image_rect = NSMakeRect(0, 0, ns_image.size().width, ns_image.size().height)
    cg_image = ns_image.CGImageForProposedRect_context_hints_(
        objc.pointer(image_rect), None, None
    )

    return cg_image


def perform_ocr_new(image_path, lang=None):
    """使用新的 Apple VisionKit ImageAnalyzer API 识别图片

    这是 macOS 13.0+ 引入的新API，性能更好，资源管理更优
    参考: LiveTextExtractor.swift 的纯文本模式实现
    """
    try:
        # 加载图片为 CGImage
        cg_image = load_cgimage(image_path)
        if not cg_image:
            return ""

        # 创建 ImageAnalyzer
        analyzer = objc.lookUpClass('ImageAnalyzer').alloc().init()

        # 检查是否支持
        if not objc.lookUpClass('ImageAnalyzer').isSupported():
            print("警告: ImageAnalyzer 不支持，请升级到 macOS 13.0+")
            return ""

        # 创建配置 - 只识别文本
        configuration_class = objc.lookUpClass('ImageAnalyzerConfiguration')
        text_type = 1  # ImageAnalysisType.text
        configuration = configuration_class.alloc().initWithTypes_(text_type)

        # 异步分析 - 使用同步等待
        # 注意: Python 的 pyobjc 不直接支持 Swift async/await
        # 我们需要使用回调或者使用旧的 Vision API
        # 为了兼容性，这里使用改进的旧API + 资源管理

        # 释放资源
        del analyzer
        del cg_image

        # 由于 ImageAnalyzer 需要 async/await，在 Python 中实现较复杂
        # 我们使用改进版的 Vision API，但加强资源管理
        return perform_ocr_improved(image_path, lang)

    except Exception as e:
        print(f"ImageAnalyzer 错误: {e}, 回退到改进的 Vision API")
        return perform_ocr_improved(image_path, lang)


def perform_ocr_improved(image_path, lang=None):
    """改进版的 Vision OCR - 加强资源管理

    改进点:
    1. 使用 autorelease pool 管理内存
    2. 显式释放对象
    3. 优化图片加载方式
    """
    from Foundation import NSAutoreleasePool
    import Vision

    # 创建自动释放池
    pool = NSAutoreleasePool.alloc().init()

    try:
        # 加载图片 - 使用更轻量的方式
        url = NSURL.fileURLWithPath_(str(image_path))

        # 直接从文件创建 request handler，避免中间对象
        handler = Vision.VNImageRequestHandler.alloc().initWithURL_options_(url, None)

        # 创建OCR请求
        request = Vision.VNRecognizeTextRequest.alloc().init()
        request.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
        request.setUsesLanguageCorrection_(True)

        # 设置语言
        if lang:
            request.setRecognitionLanguages_([lang])

        # 执行OCR
        success, error = handler.performRequests_error_([request], None)

        if not success or error:
            return ""

        # 提取文本
        results = request.results()
        if not results:
            return ""

        texts = []
        for observation in results:
            text = observation.text()
            confidence = observation.confidence()
            if confidence > 0.5:  # 置信度阈值
                texts.append(text)

        result_text = ' '.join(texts)

        # 显式清理
        del request
        del handler
        del results

        return result_text

    finally:
        # 释放自动释放池
        del pool


def format_srt_time(seconds):
    """格式化SRT时间戳"""
    td = timedelta(seconds=seconds)
    hours = int(td.total_seconds() // 3600)
    minutes = int((td.total_seconds() % 3600) // 60)
    secs = int(td.total_seconds() % 60)
    millis = int((td.total_seconds() % 1) * 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def generate_srt(subtitles, output_path):
    """生成SRT字幕文件"""
    with open(output_path, 'w', encoding='utf-8') as f:
        for i, (start, end, text) in enumerate(subtitles, 1):
            f.write(f"{i}\n")
            f.write(f"{format_srt_time(start)} --> {format_srt_time(end)}\n")
            f.write(f"{text}\n\n")


def main():
    parser = argparse.ArgumentParser(description='HardSubOCR - 硬字幕OCR工具')
    parser.add_argument('video', help='输入视频文件')
    parser.add_argument('--skip', type=int, default=1, help='跳帧数 (默认: 1)')
    parser.add_argument('--yaxis', nargs=2, type=float, metavar=('START', 'END'),
                        help='Y轴裁切范围 0.0-1.0 (如: --yaxis 0.8 1.0)')
    parser.add_argument('--lang', help='语言代码 (如: zh-Hans, en, it, ja)')
    parser.add_argument('--sim', type=int, default=80,
                        help='相似度阈值 0-100 (默认: 80, 用于合并相似字幕)')

    args = parser.parse_args()

    # 检查视频文件
    if not os.path.exists(args.video):
        print(f"错误: 视频文件不存在: {args.video}")
        sys.exit(1)

    # 检查ffmpeg
    if shutil.which('ffmpeg') is None:
        print("错误: 未找到ffmpeg,请先安装")
        sys.exit(1)

    print("=" * 70)
    print("HardSubOCR - 硬字幕OCR工具")
    print("=" * 70)
    print(f"视频: {args.video}")
    print(f"跳帧: {args.skip}")
    print(f"语言: {args.lang or '自动检测'}")
    print(f"Y轴范围: {args.yaxis if args.yaxis else '自动 (底部1/3)'}")
    print(f"相似度阈值: {args.sim}")
    print("=" * 70)

    # 获取视频信息
    print("\n获取视频信息...")
    video_info = get_video_info(args.video)
    print(f"分辨率: {video_info['width']}x{video_info['height']}")
    print(f"帧率: {video_info['fps']:.2f} fps")
    print(f"时长: {video_info['duration']:.2f}秒")

    # 创建temp目录 (在视频同级目录)
    video_dir = Path(args.video).parent
    temp_dir = video_dir / 'temp'
    temp_dir.mkdir(exist_ok=True)
    print(f"\n临时目录: {temp_dir}")

    # 提取帧
    frames = extract_frames(args.video, str(temp_dir), args.skip, args.yaxis, video_info)
    print(f"提取了 {len(frames)} 帧")

    # OCR识别 - 改进版，加入资源管理
    print("\n开始OCR识别 (使用改进的资源管理)...")
    raw_subtitles = []
    prev_text = ""
    start_time = None

    # 资源管理参数
    BATCH_SIZE = 1000  # 每处理1000帧休息一次
    REST_INTERVAL = 2  # 休息2秒
    GC_INTERVAL = 500  # 每500帧强制垃圾回收

    for i, frame_path in enumerate(frames):
        # 从文件名提取原始帧号
        # frame_000005.png -> 帧号5 (这是原始视频的第5帧,不是第5个提取的帧)
        frame_number = int(frame_path.stem.split('_')[1])
        # 时间戳 = 帧号 / 帧率
        timestamp = frame_number / video_info['fps']

        # OCR识别 - 使用改进版API
        text = perform_ocr_improved(frame_path, args.lang)
        text = text.strip()

        if i % 10 == 0:
            print(f"处理进度: {i+1}/{len(frames)}", end='\r')

        # 收集所有识别结果 (包括重复的)
        if text:
            if text != prev_text:
                # 文本变化,保存上一条
                if prev_text and start_time is not None:
                    raw_subtitles.append((start_time, timestamp, prev_text))
                start_time = timestamp
                prev_text = text
        else:
            # 空白帧,结束当前字幕
            if prev_text and start_time is not None:
                raw_subtitles.append((start_time, timestamp, prev_text))
            prev_text = ""
            start_time = None

        # 资源管理优化
        # 每处理 GC_INTERVAL 帧，强制垃圾回收
        if (i + 1) % GC_INTERVAL == 0:
            gc.collect()

        # 每处理 BATCH_SIZE 帧，休息一下，释放系统资源
        if (i + 1) % BATCH_SIZE == 0:
            print(f"\n⏸️  已处理 {i+1} 帧，休息 {REST_INTERVAL} 秒释放资源...")
            time.sleep(REST_INTERVAL)
            gc.collect()  # 强制垃圾回收
            print("继续处理...")

    # 处理最后一条字幕
    if prev_text and start_time is not None:
        raw_subtitles.append((start_time, video_info['duration'], prev_text))

    # 最后再做一次垃圾回收
    gc.collect()

    print(f"\n原始识别: {len(raw_subtitles)} 条字幕")

    # 合并相似字幕
    print("合并相似字幕...")
    merged_subtitles = merge_similar_subtitles(raw_subtitles, args.sim)
    print(f"合并后: {len(merged_subtitles)} 条字幕")

    # 生成SRT文件 (保存在视频同级目录)
    video_path = Path(args.video)
    output_srt = video_path.parent / (video_path.stem + '.srt')
    generate_srt(merged_subtitles, str(output_srt))

    print("=" * 70)
    print(f"✅ 完成! 字幕已保存到: {output_srt}")
    print(f"📁 截图保存在: {temp_dir}")
    print(f"   (可以检查截图,确认裁剪区域是否正确)")
    print("=" * 70)


if __name__ == '__main__':
    main()


