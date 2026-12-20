<p align="center"><img src="bg.svg" width="84" alt="fastRead"></p>
<h1 align="center">fastRead for Zotero</h1>
<p align="center"><a href="README.md">English</a> · <a href="README_CN.md">简体中文</a></p>
<p align="center">
  <a href="https://github.com/huachuanchuan/ZoteroFastRead/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/huachuanchuan/ZoteroFastRead?label=Release&color=3355cc"></a>
  <img alt="Windows x64" src="https://img.shields.io/badge/Windows-x64-1575bc">
  <a href="LICENSE"><img alt="AGPL-3.0-only" src="https://img.shields.io/badge/License-AGPL--3.0--only-23836b"></a>
</p>

在 Zotero 里对照阅读外文论文。想核对某句话时，点击译文就能定位到原文。需要打印或单独保存时，可以生成一份保留原排版的译文 PDF。

**[下载 Windows x64 完整版](https://github.com/huachuanchuan/ZoteroFastRead/releases/download/v0.5.7/fastRead-0.5.7-Windows-Full.xpi)** · [查看全部下载与校验值](https://github.com/huachuanchuan/ZoteroFastRead/releases/tag/v0.5.7)

![在 Zotero 中对照阅读原文、译文、带编号的公式和可选中数据的表格](readme-assets/paragraph-reading.png)

## 选择阅读方式

| | 原版排版 | 段落对照 |
|---|---|---|
| 适合场景 | 保留页面结构，打印或单独阅读译文 PDF | 阅读双栏论文，调整字号，逐段核对原文 |
| 输出 | 在原文件旁生成译文 PDF | 在本地保存段落和对应位置，直接在阅读器中查看 |
| 阅读操作 | 左右分栏显示两份 PDF，双向同步滚动 | 点击译文定位原文，也可以只看原文或译文 |
| 图表与公式 | 由 BabelDOC 处理页面排版 | 图片和独立公式保留原图。规则表格可以选中数据，也能切换回原表 |

段落对照会对没有文字层的扫描页进行本地 OCR，当前提供英语和简体中文识别数据。遇到复杂表格、特殊符号或多栏布局时，建议对照原文确认。

## 安装两个版本中的一个

两个版本功能相同，共用一个插件 ID。**大多数用户推荐直接安装 Full 完整版。** 本次实测环境为 Windows x64 和 Zotero 10.0.11。

| 版本 | 下载 | 安装准备 |
|---|---|---|
| Full 完整版 | [下载 Full XPI](https://github.com/huachuanchuan/ZoteroFastRead/releases/download/v0.5.7/fastRead-0.5.7-Windows-Full.xpi) | 已内置 Python、BabelDOC 0.8.2 和 OCR 数据，无需单独安装 Python。 |
| Lite 轻量版 | [下载 Lite XPI](https://github.com/huachuanchuan/ZoteroFastRead/releases/download/v0.5.7/fastRead-0.5.7-Windows-Lite.xpi) 和 [setup-lite.cmd](https://github.com/huachuanchuan/ZoteroFastRead/releases/download/v0.5.7/setup-lite.cmd) | 需要 64 位 CPython 3.12。关闭 Zotero，双击运行安装脚本，看到“fastRead Lite is ready”后再安装插件。 |

Lite 的安装脚本会把锁定版本的依赖和 OCR 数据下载到独立目录 `%LOCALAPPDATA%\fastread\lite-312`。轻量版的 XPI 较小，依赖仍会占用磁盘空间。如果找不到 Python，请将环境变量 `FASTREAD_PYTHON` 设为 Python 3.12 的 `python.exe` 完整路径后重新运行脚本。

1. 在 Zotero 中打开 **工具 → 插件**，点击齿轮菜单，选择 **从文件安装插件**，选中 XPI 后重启 Zotero。
2. 选中一份 PDF，在右侧打开 **fastRead → 设置**。填写服务地址、模型名称和 API 密钥，测试连接。
3. 在 **翻译** 中选择模式、语言和模型。点击 **开始翻译** 处理当前文献，或通过 **批量选择** 勾选多篇 PDF。
4. 在 **任务** 中查看进度或取消任务。在 **历史** 中重新打开已有译文。

![在 fastRead 侧栏选择原版排版或段落对照](readme-assets/translation-modes.png)

以上截图来自 Zotero 实测，使用自制论文样本和本地模拟翻译服务。

## 常见问题

**需要自己提供 API 密钥吗？** 两版都需要配置翻译服务。后端在本地运行，待翻译文本会发送给所选服务商。翻译前请了解服务商的收费规则和数据政策，尤其是涉及未公开文献时。首次使用原版排版可能还需下载模型、字体和分词资源。

**译文存在哪里？** 原版排版会在原 PDF 旁生成译文 PDF。段落译文和历史记录保存在 Zotero 配置目录下的 `fastread` 文件夹。建议先从历史打开已有译文，切换模型或配置后重新翻译可能再次产生费用。

**后台服务何时退出？** 在 Windows 上，fastRead 启动的本地后端空闲 60 秒后会自动退出并清理临时程序。新任务会自动重启后端。已保存的译文和阅读历史仍可打开。

**怎样升级或切换版本？** 使用 0.4.3 或 0.5.6 测试版的用户，请手动覆盖安装一次正式版。Full 和 Lite 各自使用独立的更新地址。切换版本时直接覆盖安装另一个 XPI 即可，切换到 Lite 前请先运行环境安装脚本。

**翻译失败怎么办？** 检查模型连接、首次资源下载和 PDF 本地可用性。Lite 用户还需确认环境脚本已成功执行。如仍有问题，请在 [Issues](https://github.com/huachuanchuan/ZoteroFastRead/issues) 中提供 Zotero 版本、插件版本和复现步骤。请隐去密钥和私人文献内容。

## 开发与致谢

Windows 构建步骤见 [BUILDING.md](BUILDING.md)。本次未验证其他平台和 Zotero 版本，集成测试使用本地模拟翻译服务。

感谢 [BabelDOC](https://github.com/funstory-ai/BabelDOC)、[PyMuPDF](https://github.com/pymupdf/PyMuPDF) 和 [Tesseract OCR 识别数据](https://github.com/tesseract-ocr/tessdata_fast)。段落对照阅读的设计灵感来自 [NeoRead](https://github.com/cynicalight/NeoRead)。

[GNU AGPL v3.0 开源协议](LICENSE)
