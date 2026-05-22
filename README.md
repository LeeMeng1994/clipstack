# ClipStack - 剪贴板历史管理器

一个简洁实用的 Windows 剪贴板历史管理工具，单文件运行，无需安装。

## 功能特性

- **自动记录** - 实时监控剪贴板变化，自动保存文本、图片、文件路径
- **历史搜索** - 支持关键词快速搜索剪贴板历史
- **置顶功能** - 重要内容可以置顶，方便快速访问
- **多选删除** - 支持 Ctrl/Shift 多选批量删除
- **系统托盘** - 最小化到托盘，不占用任务栏
- **开机启动** - 可选开机自启动
- **单实例** - 自动检测已有实例，唤起已有窗口
- **数据持久化** - 历史记录自动保存，重启不丢失

## 使用方法

### 方式一：直接运行源码

```bash
pip install pyperclip Pillow pystray
python clipboard_manager_v2.py
```

### 方式二：运行可执行文件

直接双击 `dist/ClipStack.exe` 即可运行，无需安装 Python 环境。

## 界面操作

- **双击条目** - 复制到剪贴板
- **Ctrl + 点击** - 多选
- **Shift + 点击** - 连选
- **搜索框** - 实时过滤历史记录
- **置顶按钮** - 将常用内容固定在顶部

## 数据存储

历史记录保存在 `~/.clipstack/history.json`

## 依赖

- Python 3.8+
- tkinter (Python 标准库)
- pyperclip
- Pillow (可选，用于托盘图标)
- pystray (可选，用于系统托盘)

## 构建可执行文件

```bash
pyinstaller ClipStack.spec
```

## License

MIT
