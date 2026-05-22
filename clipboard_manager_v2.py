#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ClipStack - 剪贴板历史管理器
单文件运行，无需安装，支持文本/图片/文件路径
"""

import sys
import os
import json
import time
import threading
import hashlib
from pathlib import Path
from datetime import datetime

try:
    import tkinter as tk
    from tkinter import ttk, scrolledtext, messagebox
except ImportError:
    print("错误: 需要 tkinter (Python 标准库)")
    sys.exit(1)

try:
    import pyperclip
except ImportError:
    print("=" * 50)
    print("首次运行，需要安装依赖: pyperclip")
    print("请运行: pip install pyperclip")
    print("=" * 50)
    sys.exit(1)

try:
    from PIL import Image, ImageTk
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False

# 尝试导入 pystray 用于系统托盘
try:
    import pystray
    PYSTRAY_AVAILABLE = True
except ImportError:
    PYSTRAY_AVAILABLE = False

# 配置
APP_NAME = "ClipStack"
MAX_HISTORY = 200
POLL_INTERVAL = 0.5
DATA_DIR = Path.home() / ".clipstack"
DATA_FILE = DATA_DIR / "history.json"

# 开机启动配置
STARTUP_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_NAME_KEY = "ClipStack"

# 全局变量用于单实例
g_app = None


def ensure_data_dir():
    """确保数据目录存在"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def add_to_startup():
    """添加到开机启动"""
    try:
        import winreg
        script_path = os.path.abspath(sys.argv[0])
        python_path = sys.executable
        pythonw = python_path.replace("python.exe", "pythonw.exe")
        if not os.path.exists(pythonw):
            pythonw = python_path
        
        command = f'"{pythonw}" "{script_path}"'
        
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, STARTUP_KEY, 0, winreg.KEY_WRITE)
        winreg.SetValueEx(key, APP_NAME_KEY, 0, winreg.REG_SZ, command)
        winreg.CloseKey(key)
        return True
    except Exception as e:
        print(f"添加到开机启动失败: {e}")
        return False


def remove_from_startup():
    """从开机启动移除"""
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, STARTUP_KEY, 0, winreg.KEY_WRITE)
        try:
            winreg.DeleteValue(key, APP_NAME_KEY)
        except FileNotFoundError:
            pass
        winreg.CloseKey(key)
        return True
    except Exception as e:
        print(f"从开机启动移除失败: {e}")
        return False


def is_in_startup():
    """检查是否在开机启动中"""
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, STARTUP_KEY, 0, winreg.KEY_READ)
        try:
            winreg.QueryValueEx(key, APP_NAME_KEY)
            winreg.CloseKey(key)
            return True
        except FileNotFoundError:
            winreg.CloseKey(key)
            return False
    except Exception:
        return False


class ClipboardItem:
    """剪贴板条目"""
    
    def __init__(self, content, item_type="text", timestamp=None):
        self.id = hashlib.md5(f"{content}{time.time()}".encode()).hexdigest()[:8]
        self.content = content
        self.type = item_type
        self.timestamp = timestamp or time.time()
        self.pinned = False
    
    @property
    def preview(self):
        """获取预览文本"""
        if self.type == "text":
            text = self.content.replace("\n", " ")
            return text[:80] + "..." if len(text) > 80 else text
        elif self.type == "image":
            return "[图片]"
        elif self.type == "files":
            files = self.content.split("\n")
            if len(files) == 1:
                return f"[文件] {Path(files[0]).name}"
            return f"[文件] {len(files)} 个文件"
        return "[未知]"
    
    @property
    def time_str(self):
        """格式化时间"""
        dt = datetime.fromtimestamp(self.timestamp)
        return dt.strftime("%H:%M:%S")
    
    def to_dict(self):
        return {
            "id": self.id,
            "content": self.content,
            "type": self.type,
            "timestamp": self.timestamp,
            "pinned": self.pinned
        }
    
    @classmethod
    def from_dict(cls, data):
        item = cls(data["content"], data["type"], data["timestamp"])
        item.id = data["id"]
        item.pinned = data.get("pinned", False)
        return item


class ClipboardMonitor:
    """剪贴板监控器"""
    
    def __init__(self, callback):
        self.callback = callback
        self.last_content = None
        self.running = False
        self.thread = None
    
    def start(self):
        """启动监控"""
        self.running = True
        self.thread = threading.Thread(target=self._monitor, daemon=True)
        self.thread.start()
    
    def stop(self):
        """停止监控"""
        self.running = False
    
    def _monitor(self):
        """监控循环"""
        while self.running:
            try:
                content = pyperclip.paste()
                
                if content and content != self.last_content:
                    self.last_content = content
                    
                    item_type = "text"
                    if os.path.exists(content):
                        item_type = "files"
                    elif content.startswith("data:image"):
                        item_type = "image"
                    
                    if self.callback:
                        self.callback(ClipboardItem(content, item_type))
                
                time.sleep(POLL_INTERVAL)
            except Exception as e:
                print(f"监控错误: {e}")
                time.sleep(POLL_INTERVAL)


class ClipStackApp:
    """主应用"""
    
    def __init__(self):
        global g_app
        g_app = self
        
        self.root = tk.Tk()
        self.root.title(APP_NAME)
        self.root.geometry("700x550")
        self.root.minsize(500, 350)
        
        # 数据
        self.history = []
        self.filtered_history = []
        self.selected_item = None
        self.tree = None
        self.detail_text = None
        self.status_var = None
        self.search_var = None
        
        # 加载历史
        self.load_history()
        
        # 构建UI
        self.build_ui()
        
        # 启动监控
        self.monitor = ClipboardMonitor(self.on_clipboard_change)
        self.monitor.start()
        
        # 绑定快捷键
        self.bind_shortcuts()
        
        # 窗口关闭处理
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        
        # 最小化到托盘
        self.root.bind("<Unmap>", self.on_minimize)
        
        # 初始化托盘图标
        self.tray_icon = None
        self.setup_tray_icon()
    
    def build_ui(self):
        """构建UI"""
        # 主框架
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.grid(row=0, column=0, sticky="nsew")
        
        # 配置网格权重
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        main_frame.columnconfigure(0, weight=1)
        main_frame.rowconfigure(1, weight=1)
        
        # 搜索框
        search_frame = ttk.Frame(main_frame)
        search_frame.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        search_frame.columnconfigure(0, weight=1)
        
        self.search_var = tk.StringVar()
        self.search_var.trace("w", self.on_search)
        
        search_entry = ttk.Entry(search_frame, textvariable=self.search_var)
        search_entry.grid(row=0, column=0, sticky="ew")
        search_entry.insert(0, "搜索剪贴板历史...")
        search_entry.bind("<FocusIn>", lambda e: self.on_search_focus_in(e, search_entry))
        search_entry.bind("<FocusOut>", lambda e: self.on_search_focus_out(e, search_entry))
        
        # 列表和详情分割
        paned = ttk.PanedWindow(main_frame, orient=tk.HORIZONTAL)
        paned.grid(row=1, column=0, sticky="nsew")
        
        # 左侧列表
        list_frame = ttk.Frame(paned)
        paned.add(list_frame, weight=1)
        
        list_frame.columnconfigure(0, weight=1)
        list_frame.rowconfigure(0, weight=1)
        
        # Treeview
        columns = ("time", "preview")
        self.tree = ttk.Treeview(list_frame, columns=columns, show="headings", selectmode="extended")
        self.tree.heading("time", text="时间")
        self.tree.heading("preview", text="内容预览")
        self.tree.column("time", width=80, minwidth=60)
        self.tree.column("preview", width=400, minwidth=200)
        
        # 滚动条
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        
        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        
        # 绑定事件
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        self.tree.bind("<Double-1>", self.on_double_click)
        
        # 右侧详情
        detail_frame = ttk.Frame(paned)
        paned.add(detail_frame, weight=1)
        
        detail_frame.columnconfigure(0, weight=1)
        detail_frame.rowconfigure(0, weight=1)
        
        self.detail_text = scrolledtext.ScrolledText(detail_frame, wrap=tk.WORD, state=tk.DISABLED)
        self.detail_text.grid(row=0, column=0, sticky="nsew")
        
        # 按钮区域
        btn_frame = ttk.Frame(main_frame)
        btn_frame.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        
        ttk.Button(btn_frame, text="复制", command=self.copy_selected).pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(btn_frame, text="删除选中", command=self.delete_selected_items).pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(btn_frame, text="置顶/取消置顶", command=self.pin_selected).pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(btn_frame, text="清空全部", command=self.clear_history).pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(btn_frame, text="开机启动", command=self.toggle_startup).pack(side=tk.LEFT, padx=(0, 5))
        
        # 状态栏
        self.status_var = tk.StringVar(value="就绪")
        status_bar = ttk.Label(main_frame, textvariable=self.status_var, relief=tk.SUNKEN)
        status_bar.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        
        # 刷新列表
        self.refresh_list()
    
    def on_search_focus_in(self, event, entry):
        """搜索框获得焦点"""
        if entry.get() == "搜索剪贴板历史...":
            entry.delete(0, tk.END)
    
    def on_search_focus_out(self, event, entry):
        """搜索框失去焦点"""
        if not entry.get():
            entry.insert(0, "搜索剪贴板历史...")
    
    def on_search(self, *args):
        """搜索"""
        query = self.search_var.get().strip()
        
        if not query or query == "搜索剪贴板历史...":
            self.filtered_history = []
            self.refresh_list()
            return
        
        self.filtered_history = [
            item for item in self.history
            if query in item.content or query in item.preview
        ]
        self.refresh_list()
    
    def refresh_list(self):
        """刷新列表"""
        if self.tree is None:
            return
        
        # 清空
        for item in self.tree.get_children():
            self.tree.delete(item)
        
        # 显示过滤后的列表或全部
        query = self.search_var.get().strip()
        display_list = self.filtered_history if (query and query != "搜索剪贴板历史...") else self.history
        
        # 置顶项在前，然后按时间倒序
        sorted_list = sorted(display_list, key=lambda x: (not x.pinned, -x.timestamp))
        
        for item in sorted_list:
            tags = ()
            if item.pinned:
                tags = ("pinned",)
            
            node = self.tree.insert("", tk.END, values=(item.time_str, item.preview), tags=tags)
            self.tree.item(node, tags=(item.id,))
        
        # 设置置顶样式
        self.tree.tag_configure("pinned", background="#fff3cd", font=("Microsoft YaHei", 9, "bold"))
        
        self.status_var.set(f"共 {len(self.history)} 条记录" + (f" | 过滤后 {len(self.filtered_history)} 条" if self.filtered_history else ""))
    
    def on_clipboard_change(self, item):
        """剪贴板变化回调"""
        self.root.after(0, lambda: self._add_item(item))
    
    def _add_item(self, item):
        """添加条目（线程安全）"""
        # 检查是否已存在相同内容
        for existing in self.history:
            if existing.content == item.content:
                existing.timestamp = item.timestamp
                self.refresh_list()
                self.save_history()
                return
        
        # 添加到历史
        self.history.insert(0, item)
        
        # 限制数量
        if len(self.history) > MAX_HISTORY:
            unpinned = [i for i, item in enumerate(self.history) if not item.pinned]
            if unpinned and len(self.history) > MAX_HISTORY:
                to_remove = unpinned[-(len(self.history) - MAX_HISTORY):]
                for idx in sorted(to_remove, reverse=True):
                    del self.history[idx]
        
        # 刷新
        self.refresh_list()
        self.save_history()
        
        # 更新状态
        self.status_var.set(f"新内容已捕获: {item.preview[:40]}...")
        self.root.after(3000, lambda: self.status_var.set(f"共 {len(self.history)} 条记录"))
    
    def on_select(self, event):
        """选择条目"""
        selection = self.tree.selection()
        if not selection:
            return
        
        try:
            item_id = self.tree.item(selection[0], "tags")[0]
            
            for item in self.history:
                if item.id == item_id:
                    self.selected_item = item
                    self.show_detail(item)
                    break
        except (IndexError, KeyError):
            pass
    
    def show_detail(self, item):
        """显示详情"""
        if self.detail_text is None:
            return
        
        self.detail_text.config(state=tk.NORMAL)
        self.detail_text.delete(1.0, tk.END)
        
        info = f"【类型】 {item.type}\n"
        info += f"【时间】 {datetime.fromtimestamp(item.timestamp).strftime('%Y-%m-%d %H:%M:%S')}\n"
        info += f"【置顶】 {'是' if item.pinned else '否'}\n"
        info += "-" * 30 + "\n\n"
        info += item.content
        
        self.detail_text.insert(1.0, info)
        self.detail_text.config(state=tk.DISABLED)
    
    def on_double_click(self, event):
        """双击复制"""
        self.copy_selected()
    
    def copy_selected(self):
        """复制选中项到剪贴板"""
        if not self.selected_item:
            messagebox.showwarning("提示", "请先选择一条记录")
            return
        
        try:
            pyperclip.copy(self.selected_item.content)
            self.status_var.set(f"已复制: {self.selected_item.preview[:40]}...")
            self.root.after(2000, lambda: self.status_var.set(f"共 {len(self.history)} 条记录"))
        except Exception as e:
            messagebox.showerror("错误", f"复制失败: {e}")
    
    def delete_selected_items(self):
        """删除多个选中项"""
        selection = self.tree.selection()
        if not selection:
            messagebox.showwarning("提示", "请先选择要删除的记录\n提示: 按住 Ctrl 点击可多选，Shift 可连选")
            return
        
        ids_to_delete = []
        for item_id in selection:
            try:
                cid = self.tree.item(item_id, "tags")[0]
                ids_to_delete.append(cid)
            except (IndexError, KeyError):
                continue
        
        if not ids_to_delete:
            return
        
        if messagebox.askyesno("确认", f"确定删除选中的 {len(ids_to_delete)} 条记录?"):
            self.history = [item for item in self.history if item.id not in ids_to_delete]
            self.selected_item = None
            if self.detail_text:
                self.detail_text.config(state=tk.NORMAL)
                self.detail_text.delete(1.0, tk.END)
                self.detail_text.config(state=tk.DISABLED)
            self.refresh_list()
            self.save_history()
            self.status_var.set(f"已删除 {len(ids_to_delete)} 条记录")
    
    def pin_selected(self):
        """置顶/取消置顶"""
        if not self.selected_item:
            messagebox.showwarning("提示", "请先选择一条记录")
            return
        
        self.selected_item.pinned = not self.selected_item.pinned
        self.refresh_list()
        self.save_history()
        
        status = "已置顶" if self.selected_item.pinned else "已取消置顶"
        self.status_var.set(status)
    
    def clear_history(self):
        """清空历史"""
        if not self.history:
            messagebox.showinfo("提示", "历史记录为空")
            return
        
        total = len(self.history)
        pinned = sum(1 for item in self.history if item.pinned)
        unpinned = total - pinned
        
        msg = f"确定要删除所有历史记录吗?\n\n"
        msg += f"总计: {total} 条\n"
        msg += f"置顶: {pinned} 条\n"
        msg += f"未置顶: {unpinned} 条\n\n"
        msg += "此操作不可恢复!"
        
        if messagebox.askyesno("确认全部删除", msg):
            self.history.clear()
            self.filtered_history.clear()
            self.selected_item = None
            if self.detail_text:
                self.detail_text.config(state=tk.NORMAL)
                self.detail_text.delete(1.0, tk.END)
                self.detail_text.config(state=tk.DISABLED)
            self.refresh_list()
            self.save_history()
            self.status_var.set("历史记录已清空")
            messagebox.showinfo("完成", f"已删除 {total} 条记录")
    
    def toggle_startup(self):
        """切换开机启动状态"""
        if is_in_startup():
            if remove_from_startup():
                messagebox.showinfo("完成", "已取消开机启动")
            else:
                messagebox.showerror("错误", "取消开机启动失败")
        else:
            if add_to_startup():
                messagebox.showinfo("完成", "已添加到开机启动")
            else:
                messagebox.showerror("错误", "添加开机启动失败")
    
    def bind_shortcuts(self):
        """绑定快捷键"""
        self.root.bind("<Control-c>", lambda e: self.copy_selected())
        self.root.bind("<Delete>", lambda e: self.delete_selected_items())
        self.root.bind("<Control-f>", lambda e: self.focus_search())
    
    def focus_search(self):
        """聚焦搜索框"""
        for widget in self.root.winfo_children():
            for child in widget.winfo_children():
                if isinstance(child, ttk.Entry):
                    child.focus_set()
                    child.select_range(0, tk.END)
                    return
    
    def on_minimize(self, event=None):
        """最小化到托盘"""
        if self.root.state() == 'iconic':
            self.root.withdraw()
    
    def show_window(self):
        """显示窗口"""
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        self.root.state('normal')
    
    def create_tray_icon_image(self):
        """创建托盘图标图像"""
        try:
            from PIL import Image, ImageDraw
            width = 64
            height = 64
            image = Image.new('RGBA', (width, height), (0, 0, 0, 0))
            dc = ImageDraw.Draw(image)
            dc.rounded_rectangle([4, 4, width-4, height-4], radius=8, fill=(0, 120, 215, 255))
            dc.text((width//2-14, height//2-14), "CS", fill=(255, 255, 255, 255))
            return image
        except Exception:
            return None
    
    def setup_tray_icon(self):
        """设置系统托盘图标"""
        if not PYSTRAY_AVAILABLE:
            return
        
        try:
            icon_image = self.create_tray_icon_image()
            if not icon_image:
                return
            
            menu = pystray.Menu(
                pystray.MenuItem("显示窗口", self.show_window_from_tray),
                pystray.MenuItem("开机启动", self.toggle_startup_from_tray),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("退出", self.exit_from_tray)
            )
            
            self.tray_icon = pystray.Icon("ClipStack", icon_image, "ClipStack 剪贴板历史", menu)
            
            tray_thread = threading.Thread(target=self.tray_icon.run, daemon=True)
            tray_thread.start()
            
        except Exception as e:
            print(f"创建托盘图标失败: {e}")
    
    def show_window_from_tray(self):
        """从托盘显示窗口"""
        self.root.after(0, self.show_window)
    
    def toggle_startup_from_tray(self):
        """从托盘切换开机启动"""
        self.root.after(0, self.toggle_startup)
    
    def exit_from_tray(self):
        """从托盘退出"""
        self.root.after(0, self.on_close)
    
    def load_history(self):
        """加载历史"""
        ensure_data_dir()
        
        if DATA_FILE.exists():
            try:
                with open(DATA_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    self.history = [ClipboardItem.from_dict(item) for item in data]
            except Exception as e:
                print(f"加载历史失败: {e}")
    
    def save_history(self):
        """保存历史"""
        ensure_data_dir()
        
        try:
            with open(DATA_FILE, "w", encoding="utf-8") as f:
                json.dump([item.to_dict() for item in self.history], f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"保存历史失败: {e}")
    
    def on_close(self):
        """关闭窗口"""
        self.running = False
        self.monitor.stop()
        self.save_history()
        self.root.destroy()
    
    def run(self):
        """运行应用"""
        self.running = True
        self.root.mainloop()


def check_single_instance():
    """检查是否已有实例在运行"""
    import ctypes
    from ctypes import wintypes
    
    kernel32 = ctypes.windll.kernel32
    mutex_name = "ClipStack_SingleInstance_Mutex"
    
    mutex = kernel32.CreateMutexW(None, False, mutex_name)
    last_error = kernel32.GetLastError()
    
    if last_error == 183:  # ERROR_ALREADY_EXISTS
        print("ClipStack 已在运行")
        
        user32 = ctypes.windll.user32
        
        def enum_windows_callback(hwnd, extra):
            if user32.IsWindowVisible(hwnd):
                length = user32.GetWindowTextLengthW(hwnd)
                if length > 0:
                    buffer = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buffer, length + 1)
                    if buffer.value == APP_NAME:
                        user32.ShowWindow(hwnd, 1)
                        user32.SetForegroundWindow(hwnd)
                        return False
            return True
        
        EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user32.EnumWindows(EnumWindowsProc(enum_windows_callback), 0)
        
        kernel32.CloseHandle(mutex)
        return False
    
    return True


def main():
    """主入口"""
    if not check_single_instance():
        sys.exit(0)
    
    app = ClipStackApp()
    app.run()


if __name__ == "__main__":
    main()
