# HardSubOCR - 简洁的硬字幕OCR工具

使用FFmpeg截图 + Apple Vision OCR识别视频硬字幕

## ⚡ 最新改进 (2025-12-25)

**解决长视频准确率下降问题！**

- ✅ **改进的资源管理** - 使用 `NSAutoreleasePool` 和显式对象释放
- ✅ **定期垃圾回收** - 每 500 帧强制回收，避免内存泄漏
- ✅ **智能休眠** - 每 1000 帧休息 2 秒，释放系统资源
- ✅ **长视频稳定** - 全程保持准确率，不再后期下降

详见 [改进说明](IMPROVEMENTS.md) 和 [版本对比](VERSION_COMPARISON.md)

## 特点

- ✅ **极简设计** - 只依赖FFmpeg和Apple Vision OCR
- ✅ **智能去重** - 使用模糊匹配算法自动合并相似字幕
- ✅ **灵活配置** - 支持自定义裁切区域、跳帧、语言等
- ✅ **保留截图** - 截图保存在temp文件夹,方便检查裁切效果
- ✅ **资源优化** - 定期释放资源，长视频处理更稳定

## 依赖

### 系统依赖
- macOS (需要Apple Vision Framework)
- FFmpeg (用于视频截图)

### Python依赖
已在虚拟环境`venv2`中安装:
- pyobjc-framework-Vision
- pyobjc-framework-Quartz
- pyobjc-framework-Cocoa
- thefuzz (文本相似度匹配)
- python-Levenshtein (加速模糊匹配)

## 安装

```bash
# 1. 安装FFmpeg (如果还没有)
brew install ffmpeg

# 2. Python依赖已在venv2中安装
# 脚本会自动使用venv2环境
```

## 使用方法

### 基础用法

```bash
# 最简单用法 (自动检测语言和区域)
./hardsubocr.py video.mp4

# 指定语言
./hardsubocr.py video.mp4 --lang zh-Hans

# 手动指定字幕区域 (Y轴百分比)
./hardsubocr.py video.mp4 --yaxis 0.8 1.0

# 加快处理速度 (跳帧)
./hardsubocr.py video.mp4 --skip 5

# 完整示例
./hardsubocr.py video.avi --skip 5 --lang it --yaxis 0.77 0.91 --sim 80
```

### 参数说明

| 参数 | 说明 | 默认值 |
|------|------|--------|
| `video` | 输入视频文件 (必需) | - |
| `--skip N` | 每N帧提取一帧 | 1 |
| `--yaxis START END` | Y轴裁切范围 (0.0-1.0) | 底部1/3 |
| `--lang CODE` | 语言代码 | 自动检测 |
| `--sim N` | 相似度阈值 (0-100) | 80 |

### 语言代码

- `zh-Hans` - 简体中文
- `zh-Hant` - 繁体中文
- `en` - 英语
- `it` - 意大利语
- `ja` - 日语
- `ko` - 韩语
- `fr` - 法语
- `de` - 德语
- `es` - 西班牙语

### Y轴裁切范围

使用百分比指定字幕区域的垂直位置:

```bash
# 底部20% (从80%到100%)
--yaxis 0.8 1.0

# 底部15% (从85%到100%)
--yaxis 0.85 1.0

# 中间区域 (从40%到60%)
--yaxis 0.4 0.6
```

**不指定时默认使用底部1/3区域**
**精确高度范围可以使用axis.html上传图片来确定**

### 相似度阈值

控制字幕去重的严格程度:

- **80** (默认) - 平衡,适合大多数情况
- **90-100** - 更严格,只合并非常相似的字幕
- **60-70** - 更宽松,合并更多相似字幕

## 工作原理

1. **FFmpeg截图** - 按跳帧数提取视频帧,保留原始帧号
2. **区域裁切** - 裁切指定的Y轴区域(默认底部1/3)
3. **Vision OCR** - 使用Apple Vision Framework识别文字
4. **时间轴计算** - 根据原始帧号和帧率精确计算时间戳
5. **模糊匹配** - 使用thefuzz库计算文本相似度
6. **智能合并** - 合并相似字幕,扩展时间范围
7. **生成SRT** - 输出标准SRT格式字幕文件

### 时间轴精度

脚本使用FFmpeg提取帧时保留原始帧号:
- `frame_000000.png` → 原始视频第0帧 → 时间 = 0 / fps
- `frame_000005.png` → 原始视频第5帧 → 时间 = 5 / fps
- `frame_000010.png` → 原始视频第10帧 → 时间 = 10 / fps

这确保了即使使用`--skip`跳帧,时间轴仍然完全准确。

## 输出文件

### 字幕文件
- 文件名: `视频名.srt`
- 格式: 标准SRT格式
- 编码: UTF-8

### 截图文件
- 位置: `./temp/`
- 格式: PNG
- 命名: `frame_XXXXXX.png`
- **不会自动删除** - 可以检查裁切效果

## 示例

### 示例1: 中文字幕

```bash
./hardsubocr.py movie.mp4 --lang zh-Hans --skip 2
```

### 示例2: 意大利语字幕 (自定义区域)

```bash
./hardsubocr.py film.avi --skip 5 --lang it --yaxis 0.77 0.91
```

### 示例3: 快速处理

```bash
./hardsubocr.py video.mkv --skip 10 --sim 70
```

## 性能优化

- **跳帧数**: 增加`--skip`可以大幅加快速度,建议值2-10
- **裁切区域**: 精确的`--yaxis`可以减少干扰,提高准确率
- **相似度**: 调整`--sim`可以控制字幕数量

## 注意事项

- 仅支持**硬字幕**(烧录在视频中的字幕)
- 字幕与背景对比度越高,识别效果越好
- 建议先用短片段测试参数
- 检查temp文件夹中的截图,确认裁切区域正确

## 与extract_subtitle.py的区别

| 特性 | hardsubocr.py | extract_subtitle.py |
|------|---------------|---------------------|
| 依赖 | FFmpeg + Vision OCR | VideOCR完整框架 |
| 复杂度 | 简单 (~300行) | 复杂 (多个模块) |
| 截图工具 | FFmpeg | PyAV |
| 去重算法 | thefuzz模糊匹配 | VideOCR内置算法 |
| 临时文件 | 保留在./temp | 可选保留 |
| 适用场景 | 简单快速处理 | 复杂场景,多区域 |

## 故障排除

### 问题1: 找不到ffmpeg
```bash
brew install ffmpeg
```

### 问题2: 字幕重复太多
增加相似度阈值:
```bash
--sim 90
```

### 问题3: 字幕太少
降低相似度阈值:
```bash
--sim 70
```

### 问题4: 长视频后期准确率下降
这个问题已在最新版本中解决！如果仍有问题，可以调整资源管理参数：

在 `hardsubocr.py` 的 `main()` 函数中（约第 347 行）：
```python
BATCH_SIZE = 500       # 改为 500，更频繁休息
REST_INTERVAL = 5      # 改为 5，休息更久
GC_INTERVAL = 250      # 改为 250，更频繁回收
```

### 问题5: 测试改进效果
使用测试脚本监控内存和准确率：
```bash
./test_improvements.sh your_video.mp4
```

## 📚 相关文档

- [IMPROVEMENTS.md](IMPROVEMENTS.md) - 详细的改进说明
- [VERSION_COMPARISON.md](VERSION_COMPARISON.md) - 新旧版本对比
- [test_improvements.sh](test_improvements.sh) - 测试脚本

### 问题4: 识别到字幕区域外的文字
调整Y轴范围,缩小裁切区域:
```bash
--yaxis 0.85 0.95
```

---

**作者**: Orpheuscn
**日期**: 2025-12-12

