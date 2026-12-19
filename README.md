# 布置工坊 · UI Layout Studio

一个面向游戏界面参考稿的本地 Windows 桌面编辑器：用可编辑的原生模块搭出布局，直接改文字、尺寸、颜色、对齐与响应约束，导出 PNG / SVG 或交给 AI 继续修改。程序不调用在线 AI、不上传工程。

当前版本：**v1.4.1**

## 从这里开始

- [完整使用说明、功能与截图](UI界面编辑器/README.md)
- [可编辑示例工程](UI界面编辑器/示例)
- [布局 JSON 格式](UI界面编辑器规则或文档/布局文件格式.md)
- [开发文档](UI界面编辑器规则或文档/开发文档.md)
- [AI 使用说明](UI界面编辑器规则或文档/AI使用说明.md)

## 本地运行

需要 Windows 与 Python 3.12（开发环境 PySide6 + Pillow）：

```powershell
cd UI界面编辑器
python -m pip install -r requirements.txt
python 布置工坊.py
```

运行自动化测试：

```powershell
python -m unittest discover -s 测试 -p "test_*.py" -v
```

也可以直接使用 GitHub Releases 中附带的 Windows 便携版 ZIP：解压后进入 `布置工坊/`，双击 `布置工坊.exe`。

## 仓库包含什么

- `UI界面编辑器/app/`：编辑器源码
- `UI界面编辑器/资源/`：主题与图标资源
- `UI界面编辑器/示例/`：六份示例工程与预览
- `UI界面编辑器/测试/`：自动化测试与用例
- `UI界面编辑器/工具/`：示例/截图/打包等工具脚本
- `UI界面编辑器规则或文档/`：布局格式、AI 说明、开发与验证文档

为保护隐私并保持仓库轻量，`用户数据/`、构建输出 `发布/` 与缓存不会提交到 Git；可执行文件以 Releases 附件提供。

## 许可

本项目自有源码与文档采用 [MIT License](LICENSE)。第三方依赖（Python、Qt/PySide6、Pillow、PyInstaller 等）分别遵循各自许可证；示例中的产品名称与商标仅作说明用途。
