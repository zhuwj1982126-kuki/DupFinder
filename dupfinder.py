# -*- coding: utf-8 -*-
"""
DupFinder - 本地重复文件查找与清理工具
判重三级漏斗：文件大小 -> 文件名 -> 内容哈希(MD5)

纯标准库实现，无需安装任何依赖。
"""

import os
import sys
import stat
import csv
import time
import ctypes
import hashlib
import threading
import queue
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, font as tkfont
from collections import defaultdict

APP_NAME = "DupFinder"
APP_VER = "1.4"

# 勾选列的显示文字（用文字代替 ☑/☐，避免小字号下无法分辨）
KEEP_MARK = "保留"
DEL_MARK = "删除"
PROTECT_MARK = "保护"      # 程序文件专用：不参与任何批量删除
ALL_MARK = "全删!"

# 程序文件保护：这些扩展名默认整类豁免删除。
# 背景：v1.3 全盘去重时，多个 ComfyUI 环境中内容相同的 CUDA DLL 会被
# 「内容相同」模式归为一组、只保留一份，导致其余环境无法启动。
# 这些文件即使内容重复，也是各程序目录独立部署所需，不能当冗余清理。
# 如确需删除某个受保护文件，可在结果列表中逐个手动勾选。
PROTECTED_EXTS = {".dll", ".pyd", ".exe", ".sys", ".ocx", ".cpl", ".drv", ".node", ".so"}

# ---------------------------------------------------------------- 系统目录过滤

SYS_DIR_NAMES = {
    "$recycle.bin",
    "system volume information",
    "windows",
    "recovery",
    "perflogs",
    "config.msi",
}

SYS_FULL_PREFIXES = (
    r"c:\windows",
    r"c:\$recycle.bin",
    r"c:\system volume information",
    r"c:\recovery",
    r"c:\perflogs",
    r"c:\programdata\microsoft\windows",
    r"c:\programdata\package cache",
    r"c:\program files\windowsapps",
)


def is_sys_path(path):
    p = path.lower().rstrip("\\")
    for pre in SYS_FULL_PREFIXES:
        if p == pre or p.startswith(pre + "\\"):
            return True
    parts = p.split("\\")
    for seg in parts[1:]:
        if seg in SYS_DIR_NAMES:
            return True
    return False


def list_drives():
    try:
        return sorted(os.listdrives())
    except Exception:
        import string
        return [f"{c}:\\" for c in string.ascii_uppercase if os.path.exists(f"{c}:\\")]


# ---------------------------------------------------------------- 哈希

def quick_hash(path, chunk=65536):
    """首尾各 64KB 的快速指纹，用于在算全量 MD5 前再篩一轮。"""
    try:
        size = os.path.getsize(path)
        h = hashlib.blake2b(digest_size=16)
        with open(path, "rb") as f:
            h.update(f.read(chunk))
            if size > chunk * 2:
                f.seek(-chunk, os.SEEK_END)
                h.update(f.read(chunk))
        return h.hexdigest()
    except OSError:
        return None


def full_hashes(path, cancel_event=None):
    """一次读盘同时算出 MD5 与 SHA-256，用于双重核验。返回 (md5, sha256)。"""
    h1 = hashlib.md5()
    h2 = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    return None, None
                buf = f.read(1024 * 1024)
                if not buf:
                    break
                h1.update(buf)
                h2.update(buf)
        return h1.hexdigest(), h2.hexdigest()
    except OSError:
        return None, None


# ---------------------------------------------------------------- 回收站

class SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [
        ("hwnd", ctypes.c_void_p),
        ("wFunc", ctypes.c_uint),
        ("pFrom", ctypes.c_wchar_p),
        ("pTo", ctypes.c_wchar_p),
        ("fFlags", ctypes.c_uint16),
        ("fAnyOperationsAborted", ctypes.c_int),
        ("hNameMappings", ctypes.c_void_p),
        ("lpszProgressTitle", ctypes.c_wchar_p),
    ]


FO_DELETE = 3
FOF_SILENT = 0x0004
FOF_NOCONFIRMATION = 0x0010
FOF_ALLOWUNDO = 0x0040
FOF_NOERRORUI = 0x0400


def move_to_recycle_bin(paths, batch=100):
    """移入回收站（可用 '还原' 找回）。返回失败路径列表。"""
    failed = []
    for i in range(0, len(paths), batch):
        chunk = paths[i:i + batch]
        p_from = "\0".join(chunk) + "\0\0"
        op = SHFILEOPSTRUCTW(
            None, FO_DELETE, p_from, None,
            FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI,
            False, None, None,
        )
        res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        if res != 0 or op.fAnyOperationsAborted:
            # 逐个重试，定位具体失败的文件
            for one in chunk:
                p1 = one + "\0\0"
                op1 = SHFILEOPSTRUCTW(
                    None, FO_DELETE, p1, None,
                    FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI,
                    False, None, None,
                )
                r1 = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op1))
                if r1 != 0 or op1.fAnyOperationsAborted:
                    failed.append(one)
    return failed


# ---------------------------------------------------------------- 扫描引擎

class ScanEngine(threading.Thread):
    def __init__(self, roots, mode, verify, min_size, skip_sys,
                 keep_rule, out_q, cancel_event):
        super().__init__(daemon=True)
        self.roots = roots
        self.mode = mode            # 'name_size' | 'content'
        self.verify = verify
        self.min_size = min_size
        self.skip_sys = skip_sys
        self.keep_rule = keep_rule
        self.q = out_q
        self.cancel = cancel_event

    # -- 工具
    def emit(self, kind, **kw):
        kw["kind"] = kind
        self.q.put(kw)

    # -- 主流程
    def run(self):
        try:
            self._run()
        except Exception as exc:  # noqa: BLE001
            import traceback
            tb = traceback.format_exc()
            _log(tb)  # 便于从控制台/日志定位
            self.emit("error", msg=f"{type(exc).__name__}: {exc}")
        finally:
            self.emit("done")

    def _run(self):
        t0 = time.time()
        by_size = defaultdict(list)
        scanned = 0
        total_bytes = 0
        errors = 0

        for root in self.roots:
            if self.cancel.is_set():
                break
            for dirpath, dirnames, filenames in os.walk(root, onerror=lambda e: None):
                if self.cancel.is_set():
                    break
                if self.skip_sys:
                    dirnames[:] = [d for d in dirnames if not is_sys_path(os.path.join(dirpath, d))]
                    if is_sys_path(dirpath):
                        dirnames[:] = []
                        continue
                for fn in filenames:
                    full = os.path.join(dirpath, fn)
                    try:
                        st = os.stat(full)
                    except OSError:
                        errors += 1
                        continue
                    if not stat.S_ISREG(st.st_mode):
                        continue
                    size = st.st_size
                    if size < self.min_size:
                        continue
                    bucket = by_size[size]
                    if len(bucket) < 8000:
                        bucket.append((full, fn, st.st_mtime))
                    scanned += 1
                    total_bytes += size
                    if scanned % 400 == 0:
                        self.emit("progress", scanned=scanned, msg=f"正在遍历… 已发现 {scanned} 个文件")

        self.emit("progress", scanned=scanned, msg="遍历完成，正在筛选候选…")

        # 第一级：只保留大小重复的桶
        cand = [v for v in by_size.values() if len(v) >= 2]
        del by_size

        # 第二级：按文件名分组
        groups = []
        if self.mode == "name_size":
            for bucket in cand:
                by_name = defaultdict(list)
                for item in bucket:
                    by_name[item[1].lower()].append(item)
                for v in by_name.values():
                    if len(v) >= 2:
                        groups.append(v)
        else:
            groups = cand
        del cand

        total_g = len(groups)
        self.emit("progress", msg=f"候选组 {total_g}，开始核验…", cand=total_g)

        found = 0
        dup_files = 0
        wasted = 0

        for idx, g in enumerate(groups, 1):
            if self.cancel.is_set():
                break
            if idx % 20 == 0 or idx == total_g:
                self.emit("progress", msg=f"核验中 {idx}/{total_g} 组", idx=idx, total=total_g)

            if self.verify:
                for sub, md5, sha in self._verify_group(g):
                    if self.cancel.is_set():
                        break
                    keeps = self._pick_keeps(sub)
                    found += 1
                    dup_files += max(0, len(sub) - len(keeps))
                    size = self._safe_size(keeps[0]) if keeps else 0
                    wasted += size * max(0, len(sub) - len(keeps))
                    self.emit("group", files=sub, md5=md5, sha256=sha, keeps=keeps)
            else:
                keeps = self._pick_keeps(g)
                found += 1
                size = self._safe_size(g[0])
                dup_files += max(0, len(g) - len(keeps))
                wasted += size * max(0, len(g) - len(keeps))
                self.emit("group", files=g, md5=None, sha256=None, keeps=keeps)

        self.emit(
            "stats",
            elapsed=time.time() - t0,
            scanned=scanned,
            total_bytes=total_bytes,
            errors=errors,
            groups=found,
            dup_files=dup_files,
            wasted=wasted,
        )

    def _safe_size(self, item):
        """item 可为路径字符串或 (path, name, mtime) 元组。"""
        try:
            if isinstance(item, tuple):
                item = item[0]
            return os.path.getsize(item)
        except OSError:
            return 0

    def _verify_group(self, items):
        """返回 [(子组, md5, sha256), ...]，子组内文件逐字节相同（MD5+SHA-256 双重确认）。"""
        by_quick = defaultdict(list)
        for it in items:
            if self.cancel.is_set():
                return
            q = quick_hash(it[0])
            if q is not None:
                by_quick[q].append(it)
        for v in by_quick.values():
            if len(v) < 2:
                continue
            # 一次性读取同时得到 MD5 与 SHA-256，两者都相同才判为重复
            by_hash = defaultdict(list)
            for it in v:
                if self.cancel.is_set():
                    return
                md5, sha = full_hashes(it[0], self.cancel)
                if md5 is not None and sha is not None:
                    by_hash[(md5, sha)].append(it)
            for (md5, sha), sub in by_hash.items():
                if len(sub) >= 2:
                    yield sub, md5, sha

    def _pick_one(self, items, rule):
        try:
            if rule == "最新修改":
                return max(items, key=lambda x: x[2])
            if rule == "最早修改":
                return min(items, key=lambda x: x[2])
            if rule == "路径最深":
                return max(items, key=lambda x: (x[0].count(os.sep), x[0]))
            if rule == "文件名最长":
                return max(items, key=lambda x: len(x[1]))
            return min(items, key=lambda x: (len(x[0]), x[0]))  # 路径最短
        except ValueError:
            return items[0]

    def _match_root(self, path):
        """返回该文件所属的扫描根目录（最长前缀匹配）。"""
        p = path.lower()
        best, best_len = None, -1
        for r in self.roots:
            rp = r.lower().rstrip("\\")
            if p == rp or p.startswith(rp + "\\"):
                if len(rp) > best_len:
                    best, best_len = r, len(rp)
        if best is not None:
            return best
        return os.path.splitdrive(path)[0]

    def _pick_keeps(self, items):
        """返回本组应保留的路径字符串列表。
        「每个目录各留一份」：同一个文件被扫描进多个程序目录（如多个
        ComfyUI 环境）时，每个目录各自保留一份——内容一样不等于哪一处
        都可以缺，否则其他环境会因缺文件而无法启动。
        """
        if self.keep_rule == "每个目录各留一份":
            by_root = defaultdict(list)
            for it in items:
                by_root[self._match_root(it[0])].append(it)
            if len(by_root) > 1:
                return [self._pick_one(g, "路径最短")[0] for g in by_root.values()]
            return [self._pick_one(items, "路径最短")[0]]
        return [self._pick_one(items, self.keep_rule)[0]]


# ---------------------------------------------------------------- 界面

class App:
    def __init__(self, root):
        self.root = root
        self.scan_thread = None
        self.cancel_event = threading.Event()
        self.q = queue.Queue()
        self.item_state = {}      # item_id -> bool(是否待删除)
        self.item_meta = {}       # item_id -> (group_idx, file_idx)
        self.groups = []          # [{'parent':iid, 'children':[iid], 'files':[(path,name,mtime)], 'md5':.., 'sha256':.., 'keep':path}]
        self.scanning = False
        self._content_warned = False
        self.file_ext = {}        # item_id -> 扩展名（小写，如 ".jpg"；无扩展名为 "(无)"）
        self.ext_vars = {}        # ext -> tk.StringVar（"1"/"0"/"part" 三态显示）
        self.ext_applied = {}     # ext -> bool（该扩展名当前是否整类标记删除）
        self._ext_rows = {}       # ext -> 信息 Label 引用
        self._build_ui()
        self._on_mode_change()

    # ---------- 布局
    def _build_ui(self):
        self.root.title(f"{APP_NAME} {APP_VER} — 重复文件查找器")
        self.root.geometry("1280x780")
        self.root.minsize(1000, 620)

        self._init_style()

        outer = ttk.Frame(self.root, padding=(12, 10, 12, 8))
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(1, weight=1)
        outer.rowconfigure(0, weight=1)

        left = ttk.Frame(outer, width=340)
        left.grid(row=0, column=0, sticky="nsw", padx=(0, 12))
        left.pack_propagate(False)
        self._build_left(left)

        right = ttk.Frame(outer)
        right.grid(row=0, column=1, sticky="nsew")
        self._build_right(right)

        # 底部状态栏
        bar = ttk.Frame(self.root, padding=(12, 0, 12, 8))
        bar.pack(fill="x", side="bottom")
        self.pb = ttk.Progressbar(bar, mode="indeterminate", length=180)
        self.pb.pack(side="left", padx=(0, 10))
        self.status = ttk.Label(bar, text="就绪。请添加要扫描的目录。")
        self.status.pack(side="left")

    def _init_style(self):
        ui = "Microsoft YaHei UI"
        available = set(tkfont.families())
        if ui not in available:
            ui = "Segoe UI" if "Segoe UI" in available else "TkDefaultFont"
        self.ui_font = ui
        style = ttk.Style()
        try:
            style.theme_use("vista")
        except tk.TclError:
            pass
        style.configure(".", font=(ui, 10))
        style.configure("Treeview", font=(ui, 9), rowheight=23)
        style.configure("Treeview.Heading", font=(ui, 9, "bold"))
        style.configure("Title.TLabel", font=(ui, 11, "bold"))
        style.configure("Hint.TLabel", foreground="#777777", font=(ui, 9))
        style.configure("Stat.TLabel", foreground="#1a5fb4", font=(ui, 9, "bold"))
        style.configure("Danger.TButton", font=(ui, 9, "bold"))

    def _build_left(self, parent):
        # 目录
        box = ttk.LabelFrame(parent, text=" 扫描位置 ", padding=8)
        box.pack(fill="x")
        lf = ttk.Frame(box)
        lf.pack(fill="x")
        self.dirs = tk.Listbox(lf, height=5, font=(self.ui_font, 9),
                               activestyle="none", exportselection=False,
                               selectmode="extended", relief="solid", bd=1,
                               highlightthickness=0)
        sb = ttk.Scrollbar(lf, orient="vertical", command=self.dirs.yview)
        self.dirs.configure(yscrollcommand=sb.set)
        self.dirs.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        bf = ttk.Frame(box)
        bf.pack(fill="x", pady=(7, 0))
        ttk.Button(bf, text="添加文件夹", width=11, command=self.add_folder).pack(side="left")
        ttk.Button(bf, text="添加磁盘", width=10, command=self.add_drive).pack(side="left", padx=5)
        ttk.Button(bf, text="移除", width=7, command=self.remove_dir).pack(side="left")

        # 选项
        opt = ttk.LabelFrame(parent, text=" 扫描选项 ", padding=8)
        opt.pack(fill="x", pady=(10, 0))

        self.mode = tk.StringVar(value="content")
        ttk.Radiobutton(opt, text="内容相同（推荐）—— 忽略文件名，可找出改名副本",
                        variable=self.mode, value="content",
                        command=self._on_mode_change).pack(anchor="w")
        ttk.Radiobutton(opt, text="仅同名 + 同大小 —— 文件名也必须一致，扫描更快",
                        variable=self.mode, value="name_size",
                        command=self._on_mode_change).pack(anchor="w", pady=(2, 6))

        self.verify = tk.BooleanVar(value=True)
        self.cb_verify = ttk.Checkbutton(
            opt, text="哈希核验：MD5 + SHA-256 双重校验", variable=self.verify)
        self.cb_verify.pack(anchor="w")

        self.skip_sys = tk.BooleanVar(value=True)
        ttk.Checkbutton(opt, text="跳过 Windows 系统目录", variable=self.skip_sys).pack(anchor="w", pady=(2, 6))

        row = ttk.Frame(opt)
        row.pack(fill="x", pady=(2, 4))
        ttk.Label(row, text="最小文件大小").pack(side="left")
        self.min_kb = tk.StringVar(value="1")
        ttk.Spinbox(row, from_=0, to=1024 * 512, increment=64, width=7,
                    textvariable=self.min_kb).pack(side="left", padx=6)
        ttk.Label(row, text="KB").pack(side="left")

        row2 = ttk.Frame(opt)
        row2.pack(fill="x", pady=(2, 0))
        ttk.Label(row2, text="每组保留").pack(side="left")
        self.keep_rule = ttk.Combobox(
            row2, width=16, state="readonly",
            values=["每个目录各留一份", "路径最短", "最新修改", "最早修改",
                    "路径最深", "文件名最长"])
        self.keep_rule.current(0)
        self.keep_rule.pack(side="left", padx=6)

        self.allow_wipe = tk.BooleanVar(value=False)
        ttk.Checkbutton(parent, text="允许整组删空（默认关闭：每组至少留 1 份）",
                        variable=self.allow_wipe).pack(anchor="w", pady=(8, 0))

        # 按扩展名批量操作
        ext_box = ttk.LabelFrame(parent, text=" 按扩展名批量操作 ", padding=6)
        ext_box.pack(fill="x", pady=(8, 0))
        self._ext_canvas = tk.Canvas(ext_box, height=150, highlightthickness=0)
        self._ext_vsb = ttk.Scrollbar(ext_box, orient="vertical",
                                      command=self._ext_canvas.yview)
        self._ext_inner = ttk.Frame(self._ext_canvas)
        self._ext_win = self._ext_canvas.create_window(
            (0, 0), window=self._ext_inner, anchor="nw")
        self._ext_inner.bind(
            "<Configure>",
            lambda e: self._ext_canvas.configure(scrollregion=self._ext_canvas.bbox("all")))
        self._ext_canvas.bind(
            "<Configure>",
            lambda e: self._ext_canvas.itemconfigure(self._ext_win, width=e.width))
        self._ext_canvas.configure(yscrollcommand=self._ext_vsb.set)
        self._ext_canvas.pack(side="left", fill="both", expand=True)
        self._ext_vsb.pack(side="right", fill="y")
        ttk.Label(self._ext_inner, style="Hint.TLabel",
                  text="扫描完成后，此处会列出扫到的\n全部文件扩展名，勾选即整类删除，\n取消勾选即整类保留。",
                  justify="left").pack(anchor="w")

        ttk.Label(parent, style="Hint.TLabel",
                  text="判重：大小 → 首尾指纹 → MD5+SHA-256。\n"
                       "默认「每个目录各留一份」：扫描多个程序目录（如多个 "
                       "ComfyUI 环境）时，各自保留一份，不会删到只剩一处。\n"
                       ".dll/.exe 等程序文件受保护，不参与批量删除。\n"
                       "删除走回收站；但超出回收站容量的大文件会被 Windows "
                       "直接永久删除，删除前请看清列表。",
                  justify="left", wraplength=320).pack(anchor="w", pady=(8, 0))

        # 操作按钮
        act = ttk.Frame(parent)
        act.pack(fill="x", pady=(14, 0))
        self.btn_scan = ttk.Button(act, text="开始扫描", command=self.start_scan)
        self.btn_scan.pack(fill="x")
        self.btn_stop = ttk.Button(act, text="停止", command=self.stop_scan, state="disabled")
        self.btn_stop.pack(fill="x", pady=(6, 0))

        act2 = ttk.Frame(parent)
        act2.pack(fill="x", pady=(14, 0))
        ttk.Button(act2, text="全部选中", command=lambda: self.bulk(True)).pack(side="left", expand=True, fill="x")
        ttk.Button(act2, text="全部取消", command=lambda: self.bulk(False)).pack(side="left", expand=True, fill="x", padx=(6, 0))
        ttk.Button(act2, text="恢复默认", command=self.reset_marks).pack(side="left", expand=True, fill="x", padx=(6, 0))

        act3 = ttk.Frame(parent)
        act3.pack(fill="x", pady=(6, 0))
        ttk.Button(act3, text="导出 CSV 报告", command=self.export_csv).pack(side="left", expand=True, fill="x")
        self.btn_del = ttk.Button(act3, text="删除到回收站", style="Danger.TButton",
                                  command=self.delete_selected)
        self.btn_del.pack(side="left", expand=True, fill="x", padx=(6, 0))

    def _build_right(self, parent):
        # 顶部统计条
        self.stat_lbl = ttk.Label(parent, style="Stat.TLabel", text="尚未扫描")
        self.stat_lbl.pack(anchor="w", pady=(0, 6))

        wrap = ttk.Frame(parent)
        wrap.pack(fill="both", expand=True)

        cols = ("chk", "path", "size", "mtime", "md5", "sha")
        self.tree = ttk.Treeview(wrap, columns=cols, show="tree headings",
                                 selectmode="extended")
        self.tree.heading("#0", text="重复组 / 文件名")
        self.tree.heading("chk", text="操作")
        self.tree.heading("path", text="所在目录")
        self.tree.heading("size", text="大小")
        self.tree.heading("mtime", text="修改时间")
        self.tree.heading("md5", text="MD5")
        self.tree.heading("sha", text="SHA-256")

        self.tree.column("#0", width=270, minwidth=160)
        self.tree.column("chk", width=62, minwidth=62, stretch=False, anchor="center")
        self.tree.column("path", width=330, minwidth=140)
        self.tree.column("size", width=85, minwidth=68, stretch=False, anchor="e")
        self.tree.column("mtime", width=126, minwidth=106, stretch=False)
        self.tree.column("md5", width=118, minwidth=80, stretch=False)
        self.tree.column("sha", width=132, minwidth=80, stretch=False)

        vsb = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(wrap, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        wrap.columnconfigure(0, weight=1)
        wrap.rowconfigure(0, weight=1)

        self.tree.tag_configure("group", background="#eef3fb", font=(self.ui_font, 9, "bold"))
        self.tree.tag_configure("keep", foreground="#1a7f37")
        self.tree.tag_configure("dup", foreground="#b3261e")
        self.tree.tag_configure("prot", foreground="#8a6d00")
        self.tree.tag_configure("warn", background="#fff4e5")

        self.tree.bind("<Button-1>", self.on_tree_click)
        self.tree.bind("<space>", self.on_space)

    # ---------- 目录操作
    def add_folder(self):
        d = filedialog.askdirectory(title="选择要扫描的文件夹")
        if d:
            self._add_dir(os.path.normpath(d))

    def add_drive(self):
        win = tk.Toplevel(self.root)
        win.title("选择磁盘")
        win.transient(self.root)
        win.grab_set()
        win.resizable(False, False)
        ttk.Label(win, text="选择要扫描的磁盘：", padding=(12, 10, 12, 4)).pack(anchor="w")
        fr = ttk.Frame(win, padding=(12, 0, 12, 12))
        fr.pack(fill="both")
        for i, d in enumerate(list_drives()):
            ttk.Button(fr, text=f"  {d}  ", width=12,
                       command=lambda x=d: (self._add_dir(x), win.destroy())
                       ).grid(row=i // 3, column=i % 3, padx=4, pady=4)

    def _add_dir(self, d):
        items = list(self.dirs.get(0, "end"))
        if d in items:
            return
        for exist in items:
            if d.startswith(exist.rstrip("\\") + "\\"):
                return
        self.dirs.insert("end", d)

    def remove_dir(self):
        for i in reversed(self.dirs.curselection()):
            self.dirs.delete(i)

    def _on_mode_change(self):
        if self.mode.get() == "content":
            self.verify.set(True)
            self.cb_verify.state(["disabled"])
        else:
            self.cb_verify.state(["!disabled"])

    # ---------- 扫描
    def start_scan(self):
        if self.scanning:
            return
        roots = list(self.dirs.get(0, "end"))
        if not roots:
            messagebox.showinfo(APP_NAME, "请先添加至少一个扫描目录。")
            return
        try:
            min_kb = max(0, float(self.min_kb.get() or 0))
        except ValueError:
            min_kb = 1
        if self.mode.get() == "content" and not self._content_warned:
            self._content_warned = True
            if not messagebox.askokcancel(
                    APP_NAME,
                    "当前是「内容相同」模式：\n\n"
                    "· 会找出文件名不同、但大小与内容一致的副本（即被改过名的文件）\n"
                    "· 判重依据：文件大小 → 首尾指纹 → MD5 + SHA-256 双重校验\n"
                    "· 因为不限文件名，候选文件会比「仅同名同大小」多，扫描稍慢\n\n"
                    "此提示只显示一次。是否开始？"):
                return

        self.tree.delete(*self.tree.get_children())
        self.groups.clear()
        self.item_state.clear()
        self.item_meta.clear()
        self.file_ext.clear()
        self._clear_ext_panel()
        self.cancel_event.clear()
        self.scanning = True
        self.btn_scan.configure(state="disabled", text="扫描中…")
        self.btn_stop.configure(state="normal")
        self.pb.start(12)
        self.status.configure(text="准备中…")

        self.q = queue.Queue()
        eng = ScanEngine(
            roots=roots,
            mode=self.mode.get(),
            verify=self.verify.get(),
            min_size=int(min_kb * 1024),
            skip_sys=self.skip_sys.get(),
            keep_rule=self.keep_rule.get(),
            out_q=self.q,
            cancel_event=self.cancel_event,
        )
        self.scan_thread = eng
        eng.start()
        self.root.after(60, self._drain)

    def stop_scan(self):
        if self.scanning:
            self.cancel_event.set()
            self.status.configure(text="正在停止…")

    def _drain(self):
        n = 0
        finished = False
        try:
            while n < 200:
                msg = self.q.get_nowait()
                kind = msg["kind"]
                if kind == "progress":
                    txt = msg.get("msg", "")
                    if "scanned" in msg:
                        txt = f"{txt}  ·  {human_size(msg.get('total_bytes', 0))}"
                    self.status.configure(text=txt)
                elif kind == "group":
                    self._add_group(msg)
                elif kind == "stats":
                    self._show_stats(msg)
                elif kind == "error":
                    messagebox.showerror(APP_NAME, f"扫描出错：\n{msg.get('msg')}")
                elif kind == "done":
                    finished = True
                n += 1
        except queue.Empty:
            pass

        if finished:
            self.scanning = False
            self.pb.stop()
            self.btn_scan.configure(state="normal", text="开始扫描")
            self.btn_stop.configure(state="disabled")
            self._build_ext_panel()
            if self.cancel_event.is_set():
                self.status.configure(text="已停止。" + self.status.cget("text"))
            else:
                self.status.configure(text=f"扫描完成。{self.stat_lbl.cget('text')}")
        else:
            self.root.after(60, self._drain)

    def _add_group(self, msg):
        files = msg["files"]
        md5 = msg.get("md5")
        sha = msg.get("sha256")
        keeps = msg.get("keeps") or []
        keep_set = set(keeps)
        size = self._size_of(files[0][0])
        gi = len(self.groups)

        label = f"组 {gi + 1}  ·  {len(files)} 个文件  ·  {human_size(size)}"
        if len(keeps) > 1:
            label += f"  ·  保留 {len(keeps)} 份（每个目录一份）"
        if md5:
            label += f"  ·  MD5 {md5[:8]}…"
        parent = self.tree.insert(
            "", "end", text=label,
            values=("", "", human_size(size), "", md5 or "", sha or ""),
            open=False, tags=("group",))
        children = []
        for fi, (path, name, mtime) in enumerate(files):
            is_keep = (path in keep_set)
            ext = os.path.splitext(name)[1].lower() or "(无)"
            if is_keep:
                chk, tag, state = KEEP_MARK, "keep", False
            elif ext in PROTECTED_EXTS:
                chk, tag, state = PROTECT_MARK, "prot", False
            else:
                chk, tag, state = DEL_MARK, "dup", True
            cid = self.tree.insert(
                parent, "end", text=name,
                values=(chk, os.path.dirname(path), human_size(size),
                        fmt_time(mtime), md5[:16] + "…" if md5 else "",
                        sha[:16] + "…" if sha else ""),
                tags=(tag,))
            children.append((cid, path))
            self.item_state[cid] = state
            self.item_meta[cid] = (gi, fi)
            self.file_ext[cid] = ext
        self.item_state[parent] = True
        self.item_meta[parent] = (gi, -1)
        self.groups.append({
            "parent": parent, "children": children, "files": files,
            "md5": md5, "sha256": sha, "keeps": keeps,
            "user_keeps": set(keep_set),
            "keep": keeps[0] if keeps else None, "size": size,
        })
        self._refresh_group_head(gi)

    def _size_of(self, path):
        try:
            return os.path.getsize(path)
        except OSError:
            return 0

    def _refresh_group_head(self, gi):
        g = self.groups[gi]
        checked = sum(1 for cid, _ in g["children"] if self.item_state.get(cid))
        total = len(g["children"])
        if checked == total and total > 0:
            state = ALL_MARK          # 整组都被勾选，一份都不会留
        elif checked:
            state = f"删 {checked}"
        else:
            state = "—"
        self.tree.set(g["parent"], "chk", state)
        free = g["size"] * checked
        base = f"组 {gi + 1}  ·  {total} 个文件  ·  {human_size(g['size'])}"
        if free:
            base += f"  ·  可释放 {human_size(free)}"
        self.tree.item(g["parent"], text=base)

    def _show_stats(self, s):
        self.stat_lbl.configure(
            text=(f"重复组 {s['groups']}  ·  冗余文件 {s['dup_files']} 个  ·  "
                  f"可释放 {human_size(s['wasted'])}  ·  共扫描 {s['scanned']} 个文件"
                  f"（{human_size(s['total_bytes'])}），耗时 {s['elapsed']:.1f}s"))
        self._update_counter()

    def _update_counter(self):
        n = sum(1 for iid, v in self.item_state.items()
                if v and self.item_meta.get(iid, (0, -1))[1] >= 0)
        total = sum(g["size"] for g in self.groups
                    for cid, _ in g["children"] if self.item_state.get(cid))
        self.btn_del.configure(text=f"删除到回收站 ({n})")
        self.status.configure(
            text=f"已勾选 {n} 个文件，预计释放 {human_size(total)}。删除走回收站，可随时还原。")

    # ---------- 按扩展名批量操作
    def _clear_ext_panel(self):
        for wdg in self._ext_inner.winfo_children():
            wdg.destroy()
        self.ext_vars.clear()
        self.ext_applied.clear()
        self._ext_rows.clear()
        ttk.Label(self._ext_inner, style="Hint.TLabel",
                  text="扫描完成后，此处会列出扫到的\n全部文件扩展名，勾选即整类删除，\n取消勾选即整类保留。",
                  justify="left").pack(anchor="w")

    def _ext_stats(self):
        """ext -> [checked, total, wasted]。统计不含每组保留份。"""
        stats = defaultdict(lambda: [0, 0, 0])
        for gi, g in enumerate(self.groups):
            keeps = g.get("keeps", ())
            for cid, path in g["children"]:
                if path in keeps:
                    continue
                ext = self.file_ext.get(cid, "(无)")
                st = stats[ext]
                st[1] += 1
                if self.item_state.get(cid):
                    st[0] += 1
                    st[2] += g["size"]
        return stats

    def _build_ext_panel(self):
        """扫描结束后按扩展名生成批量勾选列表（按可释放空间降序）。"""
        if not self.groups:
            self._clear_ext_panel()
            return
        stats = self._ext_stats()
        for wdg in self._ext_inner.winfo_children():
            wdg.destroy()
        self.ext_vars.clear()
        self.ext_applied.clear()
        self._ext_rows.clear()

        for ext, (checked, total, wasted) in sorted(
                stats.items(), key=lambda kv: (-kv[1][2], -kv[1][1], kv[0])):
            is_prot = ext in PROTECTED_EXTS
            var = tk.StringVar(value="0" if is_prot
                               else ("1" if checked == total
                                     else ("0" if checked == 0 else "part")))
            self.ext_vars[ext] = var
            self.ext_applied[ext] = False if is_prot else (checked == total and total > 0)
            fr = ttk.Frame(self._ext_inner)
            fr.pack(fill="x", pady=1)
            cb = ttk.Checkbutton(fr, text=ext + ("（程序文件）" if is_prot else ""),
                                 variable=var, width=16,
                                 command=lambda e=ext: self._on_ext_toggle(e))
            if is_prot:
                cb.state(["disabled"])     # 程序文件：整类豁免，禁止批量勾删
            cb.pack(side="left")
            info = ttk.Label(fr, style="Hint.TLabel",
                             text=("受保护 · 不参与删除" if is_prot
                                   else f"删 {checked}/{total} 份  {human_size(wasted)}"))
            info.pack(side="right")
            self._ext_rows[ext] = info

    def _on_ext_toggle(self, ext):
        """勾选/取消某扩展名。
        勾选：该类冗余文件全部标记删除（每组保留份仍显示「保留」，
              由安全锁保证每组至少留一份）。
        取消：该扩展名的所有文件（含保留份）全部取消删除标记，
              即「这一类文件一个都不删」。
        """
        target = not self.ext_applied.get(ext, False)
        if ext in PROTECTED_EXTS:
            # 程序文件整类豁免：批量面板不允许触发
            return
        changed = 0
        for gi, g in enumerate(self.groups):
            keeps = g.get("keeps", ())
            for cid, path in g["children"]:
                if self.file_ext.get(cid) != ext:
                    continue
                if target and path in keeps:
                    # 保留份不标记删除，维持「保留」显示
                    self.item_state[cid] = False
                    mark = KEEP_MARK
                else:
                    self.item_state[cid] = target
                    mark = DEL_MARK if target else KEEP_MARK
                    uk = g.setdefault("user_keeps", set())
                    if target:
                        uk.discard(path)
                    else:
                        uk.add(path)
                try:
                    self.tree.set(cid, "chk", mark)
                except tk.TclError:
                    pass
                changed += 1
        for gi in range(len(self.groups)):
            self._refresh_group_head(gi)
        self._update_counter()
        self._refresh_ext_panel()
        self.status.configure(
            text=f"已将 {changed} 个 {ext} 文件标记为「{'删除' if target else '保留'}」"
                 f"（{'每组保留份由安全锁保护' if target else '该扩展名全部文件都不会删除'}）。")

    def _refresh_ext_panel(self):
        """按当前勾选状态刷新扩展名面板的三态与统计文字。"""
        if not self.ext_vars:
            return
        stats = self._ext_stats()
        for ext, var in self.ext_vars.items():
            if ext in PROTECTED_EXTS:
                continue               # 受保护类：固定未勾选，不随批量操作变化
            checked, total, wasted = stats.get(ext, (0, 0, 0))
            self.ext_applied[ext] = (checked == total and total > 0)
            var.set("1" if (total > 0 and checked == total)
                    else ("0" if checked == 0 else "part"))
            info = self._ext_rows.get(ext)
            if info:
                info.configure(text=f"删 {checked}/{total} 份  {human_size(wasted)}")

    # ---------- 勾选交互
    def on_tree_click(self, ev):
        region = self.tree.identify_region(ev.x, ev.y)
        if region == "cell":
            col = self.tree.identify_column(ev.x)
            if col == "#1":
                iid = self.tree.identify_row(ev.y)
                if iid:
                    self.toggle(iid)
                    return "break"
        return None

    def on_space(self, _ev):
        for iid in self.tree.selection():
            self.toggle(iid)

    def toggle(self, iid):
        gi, fi = self.item_meta.get(iid, (-1, -1))
        if gi < 0:
            return
        if fi == -1:
            g = self.groups[gi]
            target = not all(self.item_state.get(c) for c, _ in g["children"])
            for cid, _ in g["children"]:
                self.item_state[cid] = target
                self.tree.set(cid, "chk", DEL_MARK if target else KEEP_MARK)
        else:
            new = not self.item_state.get(iid, False)
            self.item_state[iid] = new
            self.tree.set(iid, "chk", DEL_MARK if new else KEEP_MARK)
            # 记录用户手动改动的保留意图：安全锁据此保护手动保留份
            uk = self.groups[gi].setdefault("user_keeps", set())
            path = self.groups[gi]["children"][fi][1]
            if new:
                uk.discard(path)
            else:
                uk.add(path)
        self._refresh_group_head(gi)
        self._update_counter()
        self._refresh_ext_panel()

    def bulk(self, value):
        for g in self.groups:
            for cid, _ in g["children"]:
                if self.file_ext.get(cid) in PROTECTED_EXTS:
                    # 程序文件不受「全部选中」影响，恒为保护状态
                    self.item_state[cid] = False
                    self.tree.set(cid, "chk", PROTECT_MARK)
                    continue
                self.item_state[cid] = value
                self.tree.set(cid, "chk", DEL_MARK if value else KEEP_MARK)
            # 批量操作重置手动保留意图：全删→回到默认保留份；全留→记录全部
            g["user_keeps"] = set(g.get("keeps", ())) if value \
                else {p for _, p in g["children"]}
        for gi in range(len(self.groups)):
            self._refresh_group_head(gi)
        self._update_counter()
        self._refresh_ext_panel()

    def reset_marks(self):
        for gi, g in enumerate(self.groups):
            keeps = g.get("keeps", ())
            g["user_keeps"] = set(keeps)
            for cid, path in g["children"]:
                keep = (path in keeps)
                if not keep and self.file_ext.get(cid) in PROTECTED_EXTS:
                    self.item_state[cid] = False
                    self.tree.set(cid, "chk", PROTECT_MARK)
                else:
                    self.item_state[cid] = not keep
                    self.tree.set(cid, "chk", KEEP_MARK if keep else DEL_MARK)
            self._refresh_group_head(gi)
        self._update_counter()
        self._refresh_ext_panel()

    # ---------- 删除
    def delete_selected(self):
        targets = []
        for iid, v in self.item_state.items():
            gi, fi = self.item_meta.get(iid, (-1, -1))
            if v and fi >= 0:
                targets.append((iid, self.groups[gi]["children"][fi][1]))
        if not targets:
            messagebox.showinfo(APP_NAME, "没有勾选任何文件。")
            return

        total = 0
        for _, p in targets:
            try:
                total += os.path.getsize(p)
            except OSError:
                pass

        # 检查是否会把某个组整个删空
        wiped = []
        auto_ids = []
        if not self.allow_wipe.get():
            kept_paths = set()
            for gi, g in enumerate(self.groups):
                if g["children"] and all(self.item_state.get(c) for c, _ in g["children"]):
                    saved = set(g.get("keeps", ())) | set(g.get("user_keeps", ()))
                    if saved:
                        kept_paths.update(saved)
                        wiped.append(gi + 1)
            auto_saved = 0
            if kept_paths:
                before = len(targets)
                auto_ids = [iid for (iid, p) in targets if p in kept_paths]
                targets = [(iid, p) for (iid, p) in targets if p not in kept_paths]
                auto_saved = before - len(targets)
        else:
            auto_saved = 0
            for gi, g in enumerate(self.groups):
                if g["children"] and all(self.item_state.get(c) for c, _ in g["children"]):
                    wiped.append(gi + 1)

        if not targets:
            messagebox.showinfo(
                APP_NAME,
                f"选中的 {auto_saved} 个文件都属于「整组被全选」的情况，"
                f"已按安全设置全部保留。\n\n如需真的删空整组，请勾选左侧的"
                f"「允许整组删空」。")
            return

        total = 0
        for _, p in targets:
            try:
                total += os.path.getsize(p)
            except OSError:
                pass

        msg = f"即将把 {len(targets)} 个文件移入回收站，预计释放 {human_size(total)}。\n\n" \
              f"文件不会被永久删除，可在回收站的「还原」中找回。"
        if auto_saved:
            msg += f"\n\n安全保护：有 {auto_saved} 个文件因所在组被整组勾选，" \
                   f"已自动保留未删除（涉及 {len(wiped)} 个组）。"
        if wiped and self.allow_wipe.get():
            msg += "\n\n⚠ 危险：以下组的所有副本都被勾选，删除后该组将一份不剩：\n" \
                   + "、".join(f"组 {i}" for i in wiped[:15]) \
                   + ("…" if len(wiped) > 15 else "")

        if not messagebox.askyesno(APP_NAME, msg + "\n\n确认继续？", icon="warning"):
            return

        self.pb.start(12)
        self.root.update_idletasks()
        failed = move_to_recycle_bin([p for _, p in targets])
        self.pb.stop()

        ok_count = len(targets) - len(failed)
        failed_set = set(failed)
        removed = 0
        for iid, p in targets:
            if p in failed_set:
                continue
            self.item_state[iid] = False
            try:
                self.tree.item(iid, values=("已删",) + tuple(self.tree.item(iid, "values"))[1:],
                               tags=("warn",))
            except tk.TclError:
                pass
            removed += 1

        # 被安全保护自动保留的文件，界面上同步改回「保留」
        for iid in auto_ids:
            self.item_state[iid] = False
            try:
                self.tree.set(iid, "chk", KEEP_MARK)
                self.tree.item(iid, tags=("keep",))
            except tk.TclError:
                pass

        for gi in range(len(self.groups)):
            self._refresh_group_head(gi)
        self._update_counter()

        tail = f"，{len(failed)} 个失败" if failed else ""
        saved_tip = f"，另自动保留 {len(auto_ids)} 份" if auto_ids else ""
        self._refresh_ext_panel()
        self.status.configure(text=f"已将 {removed} 个文件移入回收站{tail}{saved_tip}。")
        if failed:
            preview = "\n".join(failed[:8])
            messagebox.showwarning(
                APP_NAME,
                f"{len(failed)} 个文件无法移入回收站（可能被占用或权限不足）：\n\n{preview}"
                + ("\n…" if len(failed) > 8 else ""))

    # ---------- 导出
    def export_csv(self):
        if not self.groups:
            messagebox.showinfo(APP_NAME, "还没有扫描结果可导出。")
            return
        path = filedialog.asksaveasfilename(
            title="保存扫描报告", defaultextension=".csv",
            initialfile=f"dupfinder_{time.strftime('%Y%m%d_%H%M%S')}.csv",
            filetypes=[("CSV 文件", "*.csv")])
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(["组号", "文件名", "完整路径", "大小(字节)", "修改时间",
                            "MD5", "SHA-256", "建议保留", "当前标记"])
                for gi, g in enumerate(self.groups):
                    for cid, (full, name, mtime) in zip(g["children"], g["files"]):
                        w.writerow([
                            gi + 1, name, full, g["size"],
                            fmt_time(mtime), g["md5"] or "", g.get("sha256") or "",
                            "是" if full in g.get("keeps", ()) else "",
                            "待删除" if self.item_state.get(cid) else "",
                        ])
            self.status.configure(text=f"报告已导出：{path}")
            if messagebox.askyesno(APP_NAME, "报告已导出，是否打开所在文件夹？"):
                os.startfile(os.path.dirname(path))
        except OSError as exc:
            messagebox.showerror(APP_NAME, f"导出失败：{exc}")


# ---------------------------------------------------------------- 辅助

def _log(msg):
    """windowed 打包模式下 sys.stderr/stdout 可能为 None，写日志要容错。"""
    stream = sys.stderr or sys.stdout
    if stream is None:
        return
    try:
        print(msg, file=stream)
    except Exception:
        pass


def human_size(n):
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def fmt_time(ts):
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))
    except (ValueError, OSError):
        return ""


def main():
    if sys.platform != "win32":
        _log("本工具针对 Windows 设计。")
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
