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
import subprocess
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, font as tkfont
from collections import defaultdict

APP_NAME = "DupFinder"
APP_VER = "1.8.1"

# ---- 小文件扫描区间（v1.7）：1KB ~ 100MB，滑块每 5MB 一档
SIZE_SCAN_MIN = 1024                  # 1 KB
SIZE_SCAN_MAX = 100 * 1024 * 1024     # 100 MB
SIZE_STEP_MB = 5                      # 滑块步进（MB）

# 预筛跳过时的进度刷新节流（毫秒）。
# 注意：跳过判定依据是「精确的大小区间 + 扩展名白名单比对」，不是计时猜测，
# 因此该值只影响状态栏刷新频率，不会造成任何文件遗漏。
SKIP_UI_THROTTLE_MS = 100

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

# 扩展名着色（样式一：整行淡彩底色）。低饱和柔和色，按出现顺序循环使用；
# 左侧扩展名面板的色块与列表行使用相同颜色。
EXT_PALETTE = [
    "#E6F1FB",   # 淡蓝
    "#EAF3DE",   # 淡绿
    "#FAEEDA",   # 淡橙
    "#FBEAF0",   # 淡粉
    "#EEEDFE",   # 淡紫
    "#E1F5EE",   # 淡青
    "#FAECE7",   # 淡珊瑚
    "#F1EFE8",   # 淡灰
]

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


def normalize_ext_filter(text):
    """把用户输入（如 ".mkv, mp4；.TS"）规范成 [".mkv", ".mp4", ".ts"]。"""
    import re as _re
    out, seen = [], set()
    for raw in _re.split(r"[,;，；\s]+", text or ""):
        p = raw.strip().lower()
        if not p:
            continue
        if not p.startswith("."):
            p = "." + p
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


def match_ext_filter(name, exts):
    """文件名是否命中扩展名白名单（大小写不敏感，支持 .tar.gz 这类多点后缀）。"""
    low = name.lower()
    return any(low.endswith(e) for e in exts)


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


def _exists(path):
    """os.path.exists 的安全封装。"""
    try:
        return os.path.exists(path)
    except OSError:
        return False


def _win_long(path):
    r"""超长路径加 \\?\ 前缀（os 层函数专用，SHFileOperation 不支持）。"""
    if len(path) < 248 or path.startswith("\\\\?\\"):
        return path
    if path.startswith("\\\\"):                     # UNC 路径
        return "\\\\?\\UNC\\" + path[2:]
    return "\\\\?\\" + path


def _reason_of(exc):
    """把 OSError 翻译成用户能看懂的原因。"""
    code = getattr(exc, "winerror", None)
    table = {
        32: "文件正被其他程序占用",
        5: "权限不足",
        2: "文件不存在（可能已被删除）",
        3: "路径不存在",
        206: "文件名或路径过长",
        1392: "文件或目录损坏，无法读取",
    }
    if code in table:
        return table[code]
    return str(exc)


LAST_DELETE_ERRORS = {}     # path -> 人类可读的失败原因（delete_permanently 填充）


def _shell_delete(paths, undo, batch):
    """SHFileOperation 批量删除。undo=True 走回收站。返回（可能）失败的路径。"""
    failed = []
    flags = FOF_SILENT | FOF_NOCONFIRMATION | FOF_NOERRORUI | (FOF_ALLOWUNDO if undo else 0)
    for i in range(0, len(paths), batch):
        chunk = paths[i:i + batch]
        p_from = "\0".join(chunk) + "\0\0"
        op = SHFILEOPSTRUCTW(
            None, FO_DELETE, p_from, None, flags, False, None, None,
        )
        res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        if res != 0 or op.fAnyOperationsAborted:
            # 逐个重试定位；注意：批次被中止时，前面一部分文件可能已被
            # Windows 静默永久删除（回收站满时的默认行为），必须用
            # exists 复核，否则会把"实际已删除"误报为失败。
            for one in chunk:
                if not _exists(one):
                    continue
                p1 = one + "\0\0"
                op1 = SHFILEOPSTRUCTW(
                    None, FO_DELETE, p1, None, flags, False, None, None,
                )
                r1 = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op1))
                if (r1 != 0 or op1.fAnyOperationsAborted) and _exists(one):
                    failed.append(one)
    return failed


def move_to_recycle_bin(paths, batch=100):
    """移入回收站（可用 '还原' 找回）。返回失败路径列表。"""
    return _shell_delete(paths, True, batch)


def delete_permanently(paths, batch=50):
    """永久删除（仅在用户明确二次确认后调用，不可还原）。返回失败路径列表。

    shell 删除失败的文件会用 os.remove（带超长路径前缀）逐个兜底，
    仍失败的写入 LAST_DELETE_ERRORS[path] = 原因，供界面展示。
    """
    LAST_DELETE_ERRORS.clear()
    failed = []
    for one in _shell_delete(paths, False, batch):
        if not _exists(one):
            continue                    # 实际已删除
        try:
            os.remove(_win_long(one))
        except OSError as e:
            failed.append(one)
            LAST_DELETE_ERRORS[one] = _reason_of(e)
    return failed


# ---------------------------------------------------------------- 扫描引擎

KEEP_RULES = ["仅保留 1 份", "每个目录各留一份", "路径最短", "最新修改",
              "最早修改", "路径最深", "文件名最长"]


def reveal_in_explorer(path):
    """在资源管理器中打开文件所在目录并选中该文件。

    安全设计：本函数只调用 explorer 的 /select 定位，**绝不执行文件本身**。
    .exe/.bat/.scr/.msi 等可执行文件同样只定位、不运行，避免误双击触发
    病毒或恶意脚本。返回 (是否成功, 提示文字)。
    """
    p = os.path.abspath(path)
    if not os.path.exists(p):
        return False, "文件已不存在（可能已被删除或移动）"
    if len(p) > 255:
        # 资源管理器的 /select 不支持超长路径，退化为打开所在目录
        try:
            subprocess.Popen(f'explorer "{os.path.dirname(p)}"')
            return True, "路径过长，已打开所在目录（未能自动选中该文件）"
        except OSError as exc:
            return False, f"打开目录失败：{exc}"
    try:
        subprocess.Popen(f'explorer /select,"{p}"')
        return True, "已在资源管理器中定位该文件（未执行文件本身）"
    except OSError as exc:
        return False, f"打开失败：{exc}"


def pick_one(items, rule):
    """按规则从组内挑出 1 份保留文件，item 为 (path, name, mtime) 元组。"""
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


def match_root(path, roots):
    """返回该文件所属的扫描根目录（最长前缀匹配）。"""
    p = path.lower()
    best, best_len = None, -1
    for r in roots:
        rp = r.lower().rstrip("\\")
        if p == rp or p.startswith(rp + "\\"):
            if len(rp) > best_len:
                best, best_len = r, len(rp)
    if best is not None:
        return best
    return os.path.splitdrive(path)[0]


def pick_keeps(items, rule, roots):
    """返回本组应保留的路径字符串列表。
    「仅保留 1 份」：一组内容完全相同（MD5 + SHA-256 一致）的文件，
    无论分布在几个目录，全盘只保留 1 份，其余全部标记删除——适合
    电影/下载目录这类"副本毫无价值"的去重场景。
    「每个目录各留一份」：同一个文件被扫描进多个程序目录（如多个
    ComfyUI 环境）时，每个目录各自保留一份——内容一样不等于哪一处
    都可以缺，否则其他环境会因缺文件而无法启动。
    """
    if rule == "仅保留 1 份":
        return [pick_one(items, "路径最短")[0]]
    if rule == "每个目录各留一份":
        by_root = defaultdict(list)
        for it in items:
            by_root[match_root(it[0], roots)].append(it)
        if len(by_root) > 1:
            return [pick_one(g, "路径最短")[0] for g in by_root.values()]
        return [pick_one(items, "路径最短")[0]]
    return [pick_one(items, rule)[0]]


class ScanEngine(threading.Thread):
    def __init__(self, roots, mode, verify, min_size, skip_sys,
                 keep_rule, out_q, cancel_event, max_size=None, ext_filter=None):
        super().__init__(daemon=True)
        self.roots = roots
        self.mode = mode            # 'name_size' | 'content'
        self.verify = verify
        self.min_size = min_size
        self.max_size = max_size    # None = 不设上限
        self.ext_filter = ext_filter or []   # 扩展名白名单，空 = 全部类型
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
        skipped_ext = 0
        last_skip_emit = 0.0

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
                    # 扩展名白名单预筛：不匹配的文件立即跳过，不做 stat、不进哈希。
                    # 判定是精确的字符串比对（含 .tar.gz 这类多点后缀），不会漏文件。
                    if self.ext_filter and not match_ext_filter(fn, self.ext_filter):
                        skipped_ext += 1
                        now = time.time()
                        if now - last_skip_emit >= SKIP_UI_THROTTLE_MS / 1000.0:
                            last_skip_emit = now
                            self.emit("progress", scanned=scanned,
                                      msg=f"正在遍历… 已发现 {scanned} 个文件"
                                          f"（扩展名不匹配跳过 {skipped_ext} 个）")
                        continue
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
                    if self.max_size is not None and size > self.max_size:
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
        return pick_one(items, rule)

    def _match_root(self, path):
        return match_root(path, self.roots)

    def _pick_keeps(self, items):
        """返回本组应保留的路径字符串列表（详见模块级 pick_keeps）。"""
        return pick_keeps(items, self.keep_rule, self.roots)


# ---------------------------------------------------------------- 界面

class CollapsibleSection(ttk.Frame):
    """可折叠分区：标题按钮 + 内容体，点击标题展开/收起。"""

    def __init__(self, master, title, opened=True, **kw):
        super().__init__(master, **kw)
        self._title = title
        self._open = opened
        self.header = ttk.Button(self, text=f"▾  {title}", style="Toolbutton",
                                 command=self.toggle)
        self.header.pack(fill="x")
        self.body = ttk.Frame(self, padding=(4, 5))
        if opened:
            self.body.pack(fill="x")

    @property
    def opened(self):
        return self._open

    def toggle(self):
        self._open = not self._open
        if self._open:
            self.header.configure(text=f"▾  {self._title}")
            self.body.pack(fill="x")
        else:
            self.header.configure(text=f"▸  {self._title}")
            self.body.pack_forget()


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
        self._ext_frames = {}     # ext -> 整行 Frame 引用（清理用）
        self.ext_color = {}       # ext -> 着色 tag 名（同扩展名同色）
        self.scan_roots = []      # 最近一次扫描的根目录（供规则重算使用）
        self._dir_swap_ok = {}    # (from_dir, to_dir) -> 已确认批量套用（仅记「是」，仅本次运行）
        self._swap_touched = {}   # gi -> (from_dir, to_dir) 被批量调整过的组，用于反向恢复
        self._build_ui()
        self._on_mode_change()
        self._on_min_mode()

    # ---------- 布局
    def _build_ui(self):
        self.root.title(f"{APP_NAME} {APP_VER} — 重复文件查找器")
        self.root.geometry("1180x720")
        self.root.minsize(820, 520)

        self._init_style()
        self._build_menubar()

        outer = ttk.Frame(self.root, padding=(10, 8, 10, 6))
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(1, weight=1)
        outer.rowconfigure(0, weight=1)

        left = ttk.Frame(outer, width=360)
        left.grid(row=0, column=0, sticky="nsw", padx=(0, 10))
        left.pack_propagate(False)
        self._build_left(left)

        right = ttk.Frame(outer)
        right.grid(row=0, column=1, sticky="nsew")
        self._build_right(right)

        # 底部固定操作条：窗口再小也始终可见可点击
        actbar = ttk.Frame(self.root, padding=(10, 4, 10, 2))
        actbar.pack(fill="x", side="bottom")
        self.btn_scan = ttk.Button(actbar, text="开始扫描", command=self.start_scan)
        self.btn_scan.pack(side="left")
        self.btn_stop = ttk.Button(actbar, text="停止", command=self.stop_scan, state="disabled")
        self.btn_stop.pack(side="left", padx=(6, 14))
        ttk.Button(actbar, text="全部选中", command=lambda: self.bulk(True)).pack(side="left")
        ttk.Button(actbar, text="全部取消", command=lambda: self.bulk(False)).pack(side="left", padx=(6, 0))
        ttk.Button(actbar, text="恢复默认", command=self.reset_marks).pack(side="left", padx=(6, 0))
        ttk.Button(actbar, text="导出 CSV", command=self.export_csv).pack(side="left", padx=(14, 0))
        self.btn_del = ttk.Button(actbar, text="删除到回收站", style="Danger.TButton",
                                  command=self.delete_selected)
        self.btn_del.pack(side="left", padx=(6, 0))
        self.counter_lbl = ttk.Label(actbar, style="Hint.TLabel", text="尚未扫描")
        self.counter_lbl.pack(side="right")

        # 底部状态栏
        bar = ttk.Frame(self.root, padding=(10, 2, 10, 8))
        bar.pack(fill="x", side="bottom")
        self.pb = ttk.Progressbar(bar, mode="indeterminate", length=150)
        self.pb.pack(side="left", padx=(0, 10))
        self.status = ttk.Label(bar, text="就绪。请添加要扫描的目录。")
        self.status.pack(side="left")

    def _build_menubar(self):
        mb = tk.Menu(self.root)
        m_file = tk.Menu(mb, tearoff=0)
        m_file.add_command(label="添加文件夹…", command=self.add_folder, accelerator="Ctrl+O")
        m_file.add_command(label="添加磁盘…", command=self.add_drive)
        m_file.add_command(label="移除所选目录", command=self.remove_dir)
        m_file.add_separator()
        m_file.add_command(label="导出 CSV 报告…", command=self.export_csv, accelerator="Ctrl+E")
        m_file.add_separator()
        m_file.add_command(label="退出", command=self.root.destroy)
        mb.add_cascade(label="文件", menu=m_file)

        m_act = tk.Menu(mb, tearoff=0)
        m_act.add_command(label="开始扫描", command=self.start_scan, accelerator="F5")
        m_act.add_command(label="停止扫描", command=self.stop_scan)
        m_act.add_separator()
        m_act.add_command(label="全部选中", command=lambda: self.bulk(True))
        m_act.add_command(label="全部取消", command=lambda: self.bulk(False))
        m_act.add_command(label="恢复默认标记", command=self.reset_marks)
        m_act.add_command(label="重置目录互换偏好", command=self.reset_dir_swap)
        m_act.add_separator()
        m_act.add_command(label="删除到回收站", command=self.delete_selected)
        mb.add_cascade(label="操作", menu=m_act)

        m_view = tk.Menu(mb, tearoff=0)
        m_view.add_command(label="展开全部分区", command=lambda: self._toggle_sections(True))
        m_view.add_command(label="折叠全部分区", command=lambda: self._toggle_sections(False))
        mb.add_cascade(label="视图", menu=m_view)

        m_help = tk.Menu(mb, tearoff=0)
        m_help.add_command(label="使用说明", command=self._show_help)
        m_help.add_command(label="关于", command=lambda: messagebox.showinfo(
            APP_NAME,
            f"{APP_NAME} {APP_VER}\n\n"
            "本地重复文件查找与清理工具，纯标准库实现。\n"
            "判重：大小 → 首尾指纹 → MD5 + SHA-256。\n"
            "删除走回收站；超大文件（超出回收站容量上限）\n"
            "无法入回收站时会明确询问是否永久删除。"))
        mb.add_cascade(label="帮助", menu=m_help)

        self.root.config(menu=mb)
        self.root.bind("<F5>", lambda e: self.start_scan())
        self.root.bind("<Control-o>", lambda e: self.add_folder())
        self.root.bind("<Control-e>", lambda e: self.export_csv())

    def _show_help(self):
        messagebox.showinfo(
            APP_NAME,
            "基本流程：\n"
            "1. 左侧「扫描位置」添加要查重的目录或磁盘\n"
            "2. 「扫描选项」按需调整（默认内容相同模式 + 小文件 1KB~100MB）\n"
            "3. 底部「开始扫描」，完成后在右侧列表勾选要删除的副本\n"
            "4. 底部「删除」执行；未勾选的文件不会做任何操作\n\n"
            "扫描前设定扫描对象（v1.7）：\n"
            "· 「只扫描这些扩展名」：填入 .mkv,.mp4 等（留空=全部类型），\n"
            "  不匹配的文件在预筛阶段直接跳过，不读内容、不计哈希\n"
            "· 「扫描文件大小范围」：\n"
            "  - 小文件模式：双滑块设定区间，默认 1KB~100MB，每 5MB 一档；\n"
            "    两个圆点不能互相穿过，鲜绿线段即本次实际扫描的大小范围\n"
            "  - 自定义 ≥ XX MB：只扫不小于该值的大文件\n\n"
            "查看文件位置（安全模式，不执行文件）：\n"
            "· 双击任意文件行 = 打开所在文件夹并选中该文件\n"
            "· 右键 = 打开所在文件夹并选中 / 复制完整路径 / 复制文件名\n"
            "· 程序不会运行任何文件（.exe/.bat/.scr 同样只定位），\n"
            "  也不会调用播放器打开文件\n\n"
            "保留份互换（批量调整，v1.8）：\n"
            "· 默认每组按「路径最短」保留 1 份，其余标删除\n"
            "· 想把保留份换到另一个目录：把那组里要留的改为「保留」、\n"
            "  原保留份改为「删除」，两个方向谁先点都可以\n"
            "· 检测到这种成对互换后，会提示是否把「B 目录优先于 A 目录」\n"
            "  批量套用到其它同时含这两个目录的组（3 份以上的组同样适用）\n"
            "· 只匹配这两个目录下的直接文件，不含子目录；\n"
            "  只含其中一个目录的组不动，避免整组被删空\n"
            "· 偏好只在本次运行有效，关闭软件即失效，下次扫描重新判定\n"
            "· 可重复执行：选「否」不记账，下次互换仍会再问；再换一次\n"
            "  仍照常生效。想把批量结果全部撤回，把某组的保留份改回\n"
            "  默认那份即可（会问是否连带恢复其它组），或点\n"
            "  「操作 → 恢复默认标记」/「操作 → 重置目录互换偏好」\n\n"
            "判重与保留：\n"
            "· 判重：大小 → 首尾指纹 → MD5 + SHA-256 双重校验\n"
            "· 每组保留固定为「仅保留 1 份」：同组内容相同（文件名、MD5、\n"
            "  SHA-256 全一致）的文件只留 1 个，其余全部标记删除\n"
            "· 需要多留时，在结果列表里手动把该行改回「保留」\n\n"
            "扩展名面板（共享信息区）：\n"
            "· 扫描完成后自动勾选全部扩展名，勾选即整类标记删除\n"
            "· 下方蓝色信息区显示所选扩展名的 删除数/总数 与可释放容量\n"
            "· 勾选 1 类显示该类明细；勾选多类（如 .MKV + .TS）显示合计\n"
            "· 每行只显示扩展名，扩展名再多也不会挤占显示空间，可滚动查看\n\n"
            "安全机制：\n"
            "· .dll/.exe 等程序文件默认受保护，不参与批量删除\n"
            "· 整组被全选时会自动保住保留份（安全锁）\n"
            "· 「删除方式」可选回收站（可还原）或直接删除（不可还原）；\n"
            "  超大文件放不进回收站时会明确询问，失败原因会写明\n\n"
            "小技巧：\n"
            "· 同扩展名的行用相同淡彩底色标记，左侧面板色块与其对应\n"
            "· 扫描完成后会自动在程序目录生成当天的 CSV 备份")

    def _on_del_mode(self):
        direct = self.del_mode.get() == "direct"
        n = sum(1 for iid, v in self.item_state.items()
                if v and self.item_meta.get(iid, (0, -1))[1] >= 0)
        self.btn_del.configure(text=f"{'永久删除' if direct else '删除到回收站'} ({n})")
        self.counter_lbl.configure(
            text=f"已勾选 {n} 个文件 · "
                 + ("直接删除，不可还原" if direct else "删除走回收站可还原"))

    def _toggle_sections(self, opened):
        for sec in getattr(self, "_sections", {}).values():
            if sec.opened != opened:
                sec.toggle()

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
        self._sections = {}

        # 左面板整体可滚动：窗口变矮时不会把下方控件挤掉
        _canvas = tk.Canvas(parent, highlightthickness=0)
        _vsb = ttk.Scrollbar(parent, orient="vertical", command=_canvas.yview)
        _canvas.configure(yscrollcommand=_vsb.set)
        _canvas.pack(side="left", fill="both", expand=True)
        _vsb.pack(side="right", fill="y")
        body = ttk.Frame(_canvas)
        _win = _canvas.create_window((0, 0), window=body, anchor="nw")
        body.bind("<Configure>",
                  lambda e: _canvas.configure(scrollregion=_canvas.bbox("all")))
        _canvas.bind("<Configure>",
                     lambda e: _canvas.itemconfigure(_win, width=e.width))
        _canvas.bind("<Enter>", lambda e: _canvas.bind_all(
            "<MouseWheel>",
            lambda ev: _canvas.yview_scroll(int(-ev.delta / 120), "units")))
        _canvas.bind("<Leave>", lambda e: _canvas.unbind_all("<MouseWheel>"))
        self._left_canvas = _canvas

        # 分区 1：扫描位置
        sec1 = CollapsibleSection(body, "扫描位置", opened=True)
        sec1.pack(fill="x")
        self._sections["dirs"] = sec1
        box = sec1.body
        lf = ttk.Frame(box)
        lf.pack(fill="x")
        self.dirs = tk.Listbox(lf, height=4, font=(self.ui_font, 9),
                               activestyle="none", exportselection=False,
                               selectmode="extended", relief="solid", bd=1,
                               highlightthickness=0)
        sb = ttk.Scrollbar(lf, orient="vertical", command=self.dirs.yview)
        self.dirs.configure(yscrollcommand=sb.set)
        self.dirs.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        bf = ttk.Frame(box)
        bf.pack(fill="x", pady=(6, 0))
        ttk.Button(bf, text="添加文件夹", width=11, command=self.add_folder).pack(side="left")
        ttk.Button(bf, text="添加磁盘", width=10, command=self.add_drive).pack(side="left", padx=5)
        ttk.Button(bf, text="移除", width=7, command=self.remove_dir).pack(side="left")

        # 分区 2：扫描选项
        sec2 = CollapsibleSection(body, "扫描选项", opened=True)
        sec2.pack(fill="x", pady=(6, 0))
        self._sections["opts"] = sec2
        opt = sec2.body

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

        # 扫描前限定扩展名（扫描对象设定）：不匹配的文件在预筛阶段直接跳过
        ttk.Label(opt, text="只扫描这些扩展名（可选）").pack(anchor="w")
        row_ef = ttk.Frame(opt)
        row_ef.pack(fill="x", pady=(2, 0))
        self.ext_filter_var = tk.StringVar(value="")
        ttk.Entry(row_ef, textvariable=self.ext_filter_var).pack(
            side="left", fill="x", expand=True)
        ttk.Label(opt, style="Hint.TLabel", justify="left", wraplength=340,
                  text="留空=全部类型；逗号分隔，如 .mkv,.mp4（不匹配的直接跳过）"
                  ).pack(anchor="w", pady=(1, 6))

        # 扫描文件大小范围：小文件 1KB~100MB（双滑块设定区间）/ 自定义下限
        ttk.Label(opt, text="扫描文件大小范围").pack(anchor="w")
        self.min_mode = tk.StringVar(value="fixed")
        self.min_mb_custom = tk.StringVar(value="100")
        self.sz_lo = 0        # 滑块左端（MB；0 代表 1KB）
        self.sz_hi = 100      # 滑块右端（MB）
        self._drag_which = None
        row_m1 = ttk.Frame(opt)
        row_m1.pack(fill="x", pady=(2, 0))
        ttk.Radiobutton(row_m1, text="小文件 1KB ~ 100MB（推荐）",
                        variable=self.min_mode, value="fixed",
                        command=self._on_min_mode).pack(side="left")
        self.size_canvas = tk.Canvas(opt, height=30, highlightthickness=0,
                                     bg="#F7F7F5", cursor="hand2")
        self.size_canvas.pack(fill="x", pady=(2, 0))
        self.size_canvas.bind("<Configure>", lambda e: self._draw_size_slider())
        self.size_canvas.bind("<Button-1>", self._size_drag_start)
        self.size_canvas.bind("<B1-Motion>", self._size_drag)
        self.size_canvas.bind("<Enter>", lambda e: self._size_hint(True))
        self.size_canvas.bind("<Leave>", lambda e: self._size_hint(False))
        self.size_range_lbl = ttk.Label(opt, style="Hint.TLabel", text="")
        self.size_range_lbl.pack(anchor="w")
        row_m2 = ttk.Frame(opt)
        row_m2.pack(fill="x", pady=(2, 4))
        ttk.Radiobutton(row_m2, text="自定义 ≥", variable=self.min_mode, value="custom",
                        command=self._on_min_mode).pack(side="left")
        self.min_mb_spin = ttk.Spinbox(row_m2, from_=0, to=1024 * 1024, increment=10,
                                       width=7, textvariable=self.min_mb_custom)
        self.min_mb_spin.pack(side="left", padx=6)
        ttk.Label(row_m2, text="MB（只扫不小于该值的大文件）").pack(side="left")

        # 每组保留：固定「仅保留 1 份」（同 MD5+SHA-256 的文件全盘只留 1 个）
        row2 = ttk.Frame(opt)
        row2.pack(fill="x", pady=(2, 0))
        ttk.Label(row2, text="每组保留：仅保留 1 份").pack(side="left")
        ttk.Label(opt, style="Hint.TLabel", justify="left", wraplength=340,
                  text="内容完全相同（MD5+SHA-256）只留 1 个；需多留请在列表手动改「保留」"
                  ).pack(anchor="w")
        self.keep_rule = tk.StringVar(value="仅保留 1 份")
        self._last_rule = "仅保留 1 份"

        # 删除方式：回收站（可还原）/ 直接删除（跳过回收站）
        ttk.Label(opt, text="删除方式").pack(anchor="w", pady=(6, 0))
        self.del_mode = tk.StringVar(value="recycle")
        ttk.Radiobutton(opt, text="回收站（可还原，默认）", variable=self.del_mode,
                        value="recycle", command=self._on_del_mode).pack(anchor="w")
        ttk.Radiobutton(opt, text="直接删除（不可还原，跳过回收站）", variable=self.del_mode,
                        value="direct", command=self._on_del_mode).pack(anchor="w")

        self.allow_wipe = tk.BooleanVar(value=False)
        ttk.Checkbutton(opt, text="允许整组删空（默认关闭：每组至少留 1 份）",
                        variable=self.allow_wipe).pack(anchor="w", pady=(8, 0))

        # 分区 3：按扩展名批量操作
        sec3 = CollapsibleSection(body, "按扩展名批量操作", opened=True)
        sec3.pack(fill="x", pady=(6, 0))
        self._sections["ext"] = sec3
        ext_box = sec3.body
        wrap = ttk.Frame(ext_box)
        wrap.pack(fill="both", expand=True)
        self._ext_canvas = tk.Canvas(wrap, height=130, highlightthickness=0)
        self._ext_vsb = ttk.Scrollbar(wrap, orient="vertical",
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

        # 共享信息区：勾选 1 类显示该项明细，勾选多类显示合计
        self.ext_sum_lbl = tk.Label(
            ext_box, anchor="w", justify="left", bg="#E6F1FB", fg="#1F2937",
            padx=8, pady=5, font=(self.ui_font, 9), wraplength=320,
            text="共享信息区：扫描完成后显示所选扩展名的\n文件数与占用容量")
        self.ext_sum_lbl.pack(fill="x", pady=(4, 0))

        # 提示文字已移至「帮助 → 使用说明」，左面板保持精简

    def _on_min_mode(self):
        custom = self.min_mode.get() == "custom"
        if custom:
            self.min_mb_spin.state(["!disabled"])
            self.size_canvas.configure(bg="#EFEFEF")
        else:
            self.min_mb_spin.state(["disabled"])
            self.size_canvas.configure(bg="#F7F7F5")
        self._draw_size_slider()

    # ---------- 大小区间双滑块（左/右把手不可互相穿越）
    SLIDER_PAD = 14

    def _size_x_of(self, v):
        w = self.size_canvas.winfo_width() or 300
        span = max(1, w - 2 * self.SLIDER_PAD)
        return self.SLIDER_PAD + span * (v / 100.0)

    def _size_v_of(self, x):
        w = self.size_canvas.winfo_width() or 300
        span = max(1, w - 2 * self.SLIDER_PAD)
        v = (x - self.SLIDER_PAD) * 100.0 / span
        v = round(v / SIZE_STEP_MB) * SIZE_STEP_MB
        return max(0, min(100, int(v)))

    @staticmethod
    def _size_fmt(v):
        return "1 KB" if v <= 0 else f"{int(v)} MB"

    def _draw_size_slider(self):
        """画轨道 + 鲜绿选中区间 + 两个把手。区间即本次将被扫描的大小范围。"""
        c = self.size_canvas
        c.delete("all")
        w = c.winfo_width() or 300
        h = c.winfo_height() or 30
        mid = h // 2
        x0, x1 = self._size_x_of(self.sz_lo), self._size_x_of(self.sz_hi)
        c.create_line(self.SLIDER_PAD, mid, w - self.SLIDER_PAD, mid,
                      fill="#C8C8C8", width=4, capstyle="round")
        if x1 - x0 > 1:
            c.create_line(x0, mid, x1, mid, fill="#22C55E", width=7, capstyle="round")
        for x in (x0, x1):
            c.create_oval(x - 7, mid - 7, x + 7, mid + 7,
                          fill="#FFFFFF", outline="#185FA5", width=2)
        self._size_update_label()

    def _size_update_label(self):
        if self.min_mode.get() == "custom":
            self.size_range_lbl.configure(
                text="当前为「自定义下限」模式，滑块不生效")
            return
        self.size_range_lbl.configure(
            text=f"本次扫描区间：{self._size_fmt(self.sz_lo)} ~ "
                 f"{self._size_fmt(self.sz_hi)}（每 {SIZE_STEP_MB} MB 一档）")

    def _size_hint(self, on):
        """悬停提示：说明鲜绿线段就是本次扫描的大小区间。"""
        if self.min_mode.get() == "custom":
            return
        if on:
            self.size_range_lbl.configure(
                text=f"绿色线段即扫描范围：{self._size_fmt(self.sz_lo)} ~ "
                     f"{self._size_fmt(self.sz_hi)}，区间外的文件一律跳过")
        else:
            self._size_update_label()

    def _size_drag_start(self, ev):
        dlo = abs(ev.x - self._size_x_of(self.sz_lo))
        dhi = abs(ev.x - self._size_x_of(self.sz_hi))
        self._drag_which = "lo" if dlo <= dhi else "hi"

    def _size_drag(self, ev):
        if self.min_mode.get() == "custom":
            return
        v = self._size_v_of(ev.x)
        if self._drag_which == "lo":
            # 左把手不得越过右把手（至少保留 1 档间隔）
            self.sz_lo = max(0, min(v, self.sz_hi - SIZE_STEP_MB))
        else:
            # 右把手不得越过左把手
            self.sz_hi = min(100, max(v, self.sz_lo + SIZE_STEP_MB))
        self._draw_size_slider()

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
        for i, color in enumerate(EXT_PALETTE):
            self.tree.tag_configure(f"ecolor{i}", background=color)

        self.tree.bind("<Button-1>", self.on_tree_click)
        self.tree.bind("<space>", self.on_space)
        self.tree.bind("<Double-1>", self.on_tree_dblclick)
        self.tree.bind("<Button-3>", self.on_tree_right)

        # 右键菜单：只提供定位与复制，绝不提供“打开/运行文件”
        self._ctx_path = None
        self._ctx_menu = tk.Menu(self.root, tearoff=0)
        self._ctx_menu.add_command(
            label="安全模式：不运行文件，仅定位", state="disabled")
        self._ctx_menu.add_separator()
        self._ctx_menu.add_command(
            label="打开所在文件夹并选中该文件", command=self._ctx_reveal)
        self._ctx_menu.add_separator()
        self._ctx_menu.add_command(label="复制完整路径", command=self._ctx_copy_path)
        self._ctx_menu.add_command(label="复制文件名", command=self._ctx_copy_name)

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

    # ---------- 每组保留规则：扫描后可实时切换重算
    def _on_keep_rule_change(self, event=None):
        if not self.groups:
            self._last_rule = self.keep_rule.get()
            return
        # 检测是否存在手动改动（user_keeps 与扫描时的 keeps 不同）
        manual = any(g.get("user_keeps", set()) != set(g.get("keeps", ()))
                     for g in self.groups)
        if manual and not messagebox.askokcancel(
                APP_NAME,
                "变更「每组保留」规则将按新规则重算全部组的保留/删除标记，\n"
                "你手动改过的标记会被覆盖。\n\n继续并重算？"):
            self.keep_rule.set(self._last_rule)   # 取消：恢复原选项显示
            return
        self._last_rule = self.keep_rule.get()
        self._apply_keep_rule()
        self.status.configure(
            text=f"已按「{self._last_rule}」重算全部组的保留/删除标记（无需重新扫描）。")

    def _apply_keep_rule(self):
        """对已扫描结果按当前规则重算 keeps 并重新标记（纯内存操作）。"""
        rule = self.keep_rule.get()
        roots = self.scan_roots or []
        for gi, g in enumerate(self.groups):
            if not g["children"]:
                continue                  # 已清空的组跳过
            keeps = pick_keeps(g["files"], rule, roots)
            g["keeps"] = keeps
            g["keep"] = keeps[0] if keeps else None
            g["user_keeps"] = set(keeps)
            keep_set = set(keeps)
            for cid, path in g["children"]:
                ext = self.file_ext.get(cid, "")
                if path in keep_set:
                    state, mark, tag = False, KEEP_MARK, "keep"
                elif ext in PROTECTED_EXTS:
                    state, mark, tag = False, PROTECT_MARK, "prot"
                else:
                    state, mark, tag = True, DEL_MARK, "dup"
                self.item_state[cid] = state
                self.tree.set(cid, "chk", mark)
                try:
                    self.tree.item(cid, tags=(tag, self._ext_tag_of(ext)))
                except tk.TclError:
                    pass
            self._refresh_group_head(gi)
        self._update_counter()
        self._refresh_ext_panel()

    # ---------- 扫描
    def start_scan(self):
        if self.scanning:
            return
        roots = list(self.dirs.get(0, "end"))
        if not roots:
            messagebox.showinfo(APP_NAME, "请先添加至少一个扫描目录。")
            return
        if self.min_mode.get() == "custom":
            try:
                min_mb = max(0, float(self.min_mb_custom.get() or 0))
            except ValueError:
                min_mb = 0
            min_size = int(min_mb * 1024 * 1024)
            max_size = None            # 自定义只设下限，不设上限
        else:
            # 小文件模式：按双滑块设定的区间（默认 1KB ~ 100MB）
            lo, hi = self.sz_lo, self.sz_hi
            min_size = SIZE_SCAN_MIN if lo <= 0 else int(lo * 1024 * 1024)
            max_size = SIZE_SCAN_MAX if hi >= 100 else int(hi * 1024 * 1024)
        ext_filter = normalize_ext_filter(self.ext_filter_var.get())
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
        self.ext_color.clear()
        self.scan_roots = list(roots)
        self._dir_swap_ok.clear()      # 每次扫描重新确认目录偏好（不做持久化）
        self._swap_touched.clear()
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
            min_size=min_size,
            max_size=max_size,
            skip_sys=self.skip_sys.get(),
            keep_rule=self.keep_rule.get(),
            out_q=self.q,
            ext_filter=ext_filter,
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
            backup = self._auto_backup_csv()
            if self.cancel_event.is_set():
                self.status.configure(text="已停止。" + self.status.cget("text"))
            else:
                done = f"扫描完成。{self.stat_lbl.cget('text')}"
                if backup:
                    done += f"  ·  已自动备份：{os.path.basename(backup)}"
                self.status.configure(text=done)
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
                tags=(tag, self._ext_tag_of(ext)))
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

    def _prune_deleted(self):
        """删除完成后清理列表：移除「已删」行；组内只剩保留份时整组移除。"""
        for gi, g in enumerate(self.groups):
            if not self.tree.exists(g["parent"]):
                continue
            alive = []
            for cid, path in g["children"]:
                if (not self.tree.exists(cid)
                        or self.tree.set(cid, "chk") == "已删"
                        or not _exists(path)):
                    if self.tree.exists(cid):
                        self.tree.delete(cid)
                    self.item_state.pop(cid, None)
                    self.item_meta.pop(cid, None)
                    self.file_ext.pop(cid, None)
                else:
                    alive.append((cid, path))
            if len(alive) != len(g["children"]):
                g["children"] = alive
                alive_paths = {p for _, p in alive}
                g["files"] = [f for f in g["files"] if f[0] in alive_paths]
                for fi, (cid, _p) in enumerate(alive):   # 重编索引
                    self.item_meta[cid] = (gi, fi)
            if alive and all(p in set(g.get("keeps", ())) for _, p in alive):
                # 只剩保留份 → 该组已完成使命，整组从列表移除
                if self.tree.exists(g["parent"]):
                    self.tree.delete(g["parent"])
                self.item_state.pop(g["parent"], None)
                self.item_meta.pop(g["parent"], None)
                g["children"] = []
                g["files"] = []

    def _refresh_group_head(self, gi):
        g = self.groups[gi]
        if not g["children"] or not self.tree.exists(g["parent"]):
            return                       # 已清空的组不再刷新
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
        if len(g.get("keeps", ())) > 1:
            base += f"  ·  保留 {len(g['keeps'])} 份（每个目录一份）"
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
        direct = (self.del_mode.get() == "direct")
        self.btn_del.configure(
            text=f"{'永久删除' if direct else '删除到回收站'} ({n})")
        self.counter_lbl.configure(
            text=f"已勾选 {n} 个文件 · 预计释放 {human_size(total)} · "
                 + ("直接删除，不可还原" if direct else "删除走回收站可还原"))
        self.status.configure(
            text=f"已勾选 {n} 个文件，预计释放 {human_size(total)}。"
                 + ("直接删除不可还原，请确认列表无误。"
                    if direct else "删除走回收站，可随时还原。"))

    # ---------- 按扩展名批量操作
    def _ext_tag_of(self, ext):
        """返回该扩展名的着色 tag；首次遇到时分配下一个颜色。"""
        tag = self.ext_color.get(ext)
        if tag is None:
            idx = len(self.ext_color) % len(EXT_PALETTE)
            tag = f"ecolor{idx}"
            self.ext_color[ext] = tag
        return tag

    def _ext_color_of(self, ext):
        tag = self._ext_tag_of(ext)
        idx = int(tag.replace("ecolor", ""))
        return EXT_PALETTE[idx]

    def _clear_ext_panel(self):
        for wdg in self._ext_inner.winfo_children():
            wdg.destroy()
        self.ext_vars.clear()
        self.ext_applied.clear()
        self._ext_rows.clear()
        self._ext_frames.clear()
        ttk.Label(self._ext_inner, style="Hint.TLabel",
                  text="扫描完成后，此处会列出扫到的\n全部文件扩展名，勾选即整类删除，\n取消勾选即整类保留。",
                  justify="left").pack(anchor="w")
        self._update_ext_summary()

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
        self._ext_frames.clear()

        self._ext_inner.columnconfigure(0, weight=1)
        self._ext_inner.columnconfigure(1, weight=1)

        for idx, (ext, (checked, total, wasted)) in enumerate(sorted(
                stats.items(), key=lambda kv: (-kv[1][2], -kv[1][1], kv[0]))):
            is_prot = ext in PROTECTED_EXTS
            var = tk.StringVar(value="0" if is_prot
                               else ("1" if checked == total
                                     else ("0" if checked == 0 else "part")))
            self.ext_vars[ext] = var
            self.ext_applied[ext] = False if is_prot else (checked == total and total > 0)
            fr = ttk.Frame(self._ext_inner)
            # 两列网格：每行不再显示数量/容量，信息统一在下方共享信息区
            fr.grid(row=idx // 2, column=idx % 2, sticky="w", pady=1, padx=(0, 4))
            self._ext_frames[ext] = fr
            tk.Label(fr, width=2, bg=self._ext_color_of(ext),
                     relief="flat", highlightthickness=0).pack(side="left", padx=(0, 3))
            cb = ttk.Checkbutton(fr, text=ext + ("（程序文件）" if is_prot else ""),
                                 variable=var,
                                 command=lambda e=ext: self._on_ext_toggle(e))
            if is_prot:
                cb.state(["disabled"])     # 程序文件：整类豁免，禁止批量勾删
            cb.pack(side="left")
        self._update_ext_summary()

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
        # 冗余份已全部删除的扩展名：整行从面板移除（列表已无该类信息）
        for ext in [e for e, f in self._ext_frames.items()
                    if stats.get(e, (0, 0, 0))[1] == 0]:
            fr = self._ext_frames.pop(ext, None)
            if fr is not None:
                fr.destroy()
            self.ext_vars.pop(ext, None)
            self.ext_applied.pop(ext, None)
            self._ext_rows.pop(ext, None)
        for ext, var in self.ext_vars.items():
            if ext in PROTECTED_EXTS:
                continue               # 受保护类：固定未勾选，不随批量操作变化
            checked, total, wasted = stats.get(ext, (0, 0, 0))
            self.ext_applied[ext] = (checked == total and total > 0)
            var.set("1" if (total > 0 and checked == total)
                    else ("0" if checked == 0 else "part"))
        self._update_ext_summary()

    def _update_ext_summary(self):
        """共享信息区：勾选 1 类显示该类明细，勾选多类显示合计。"""
        if not hasattr(self, "ext_sum_lbl"):
            return
        if not self.ext_vars:
            self.ext_sum_lbl.configure(
                text="共享信息区：扫描完成后显示所选扩展名的\n文件数与占用容量")
            return
        stats = self._ext_stats()
        sel = [e for e, v in self.ext_vars.items()
               if v.get() != "0" and e not in PROTECTED_EXTS]
        if not sel:
            self.ext_sum_lbl.configure(
                text="未选择扩展名 —— 勾选上方任一扩展名即可整类标记删除")
            return
        total_n = sum(stats.get(e, (0, 0, 0))[1] for e in sel)
        del_n = sum(stats.get(e, (0, 0, 0))[0] for e in sel)
        cap = sum(stats.get(e, (0, 0, 0))[2] for e in sel)
        if len(sel) == 1:
            self.ext_sum_lbl.configure(
                text=f"{sel[0]}  ·  删除 {del_n}/{total_n} 个文件"
                     f"  ·  可释放 {human_size(cap)}")
        else:
            head = "、".join(sel[:3]) + ("…" if len(sel) > 3 else "")
            self.ext_sum_lbl.configure(
                text=f"已选 {len(sel)} 类：{head}\n"
                     f"删除 {del_n}/{total_n} 个文件  ·  可释放 {human_size(cap)}")

    # ---------- 文件定位（只定位不执行）
    def _path_of_iid(self, iid):
        gi, fi = self.item_meta.get(iid, (-1, -1))
        if gi < 0 or fi < 0:
            return None
        try:
            return self.groups[gi]["children"][fi][1]
        except (IndexError, KeyError):
            return None

    def on_tree_dblclick(self, ev):
        """双击：打开所在文件夹并选中该文件（不执行文件）。"""
        if self.tree.identify_region(ev.x, ev.y) != "cell":
            return None
        if self.tree.identify_column(ev.x) == "#1":
            return None                    # 勾选列保持只切换标记
        iid = self.tree.identify_row(ev.y)
        path = self._path_of_iid(iid)
        if not path:
            return None                    # 组标题行：不动作，保留默认展开行为
        ok, tip = reveal_in_explorer(path)
        self.status.configure(text=tip)
        return "break"

    def on_tree_right(self, ev):
        iid = self.tree.identify_row(ev.y)
        if not iid or iid not in self.item_meta:
            return None
        path = self._path_of_iid(iid)
        if not path:
            return None                    # 组标题行不弹菜单
        self.tree.selection_set(iid)
        self.tree.focus(iid)
        self._ctx_path = path
        try:
            self._ctx_menu.tk_popup(ev.x_root, ev.y_root)
        finally:
            self._ctx_menu.grab_release()
        return "break"

    def _ctx_reveal(self):
        if self._ctx_path:
            ok, tip = reveal_in_explorer(self._ctx_path)
            self.status.configure(text=tip)

    def _ctx_copy_path(self):
        if self._ctx_path:
            self.root.clipboard_clear()
            self.root.clipboard_append(self._ctx_path)
            self.status.configure(text=f"已复制完整路径：{self._ctx_path}")

    def _ctx_copy_name(self):
        if self._ctx_path:
            name = os.path.basename(self._ctx_path)
            self.root.clipboard_clear()
            self.root.clipboard_append(name)
            self.status.configure(text=f"已复制文件名：{name}")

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
        swap_msg = None
        if fi == -1:
            g = self.groups[gi]
            target = not all(self.item_state.get(c) for c, _ in g["children"])
            for cid, _ in g["children"]:
                if self.file_ext.get(cid) in PROTECTED_EXTS:
                    continue          # 程序文件不受组级开关影响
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
            # 单文件改动后检测成对互换（不依赖先点哪一边）
            swap_msg = self._maybe_dir_swap(gi)
        self._refresh_group_head(gi)
        self._update_counter()
        self._refresh_ext_panel()
        if swap_msg:
            # 放在最后：避免被 _update_counter 的提示覆盖
            self.status.configure(text=swap_msg)

    # ---------- 目录优先级的批量互换（仅本次运行有效，不写配置）
    def _maybe_dir_swap(self, gi):
        """检测一次「保留份被换到另一个目录」的成对互换。

        判定不依赖点击顺序：改组当前恰好只有 1 个保留、该保留不是扫描时的
        默认保留份、而默认保留份已被标为删除，即视为一次互换。
        3 个以上副本的组同样适用（只关心在哪两个目录之间互换）。
        """
        g = self.groups[gi]
        keeps = g.get("keeps") or ()
        if not keeps or not g["children"]:
            return
        default_keep = keeps[0]
        cur_keep, free_keep = None, 0
        for cid, path in g["children"]:
            if self.file_ext.get(cid) in PROTECTED_EXTS:
                continue
            if not self.item_state.get(cid):
                free_keep += 1
                cur_keep = path
        if free_keep != 1 or not cur_keep:
            return
        if cur_keep == default_keep:
            # 保留份已回到默认份：若本组此前被批量调整过，询问是否一并撤销
            return self._maybe_undo_dir_swap(gi)
        default_cid = next((c for c, p in g["children"] if p == default_keep), None)
        if default_cid is None or not self.item_state.get(default_cid):
            return                       # 默认保留份没有被改成删除，不算互换
        from_dir = os.path.dirname(default_keep)
        to_dir = os.path.dirname(cur_keep)
        if not from_dir or not to_dir or from_dir.lower() == to_dir.lower():
            return None
        return self._apply_dir_swap(from_dir, to_dir)

    def _apply_dir_swap(self, from_dir, to_dir):
        """把「to_dir 优先于 from_dir」套用到所有同时含这两个目录的组。

        只处理这两个目录的直接子文件（不含子目录）；只有一个目录的组不动，
        避免整组被删空；其它目录的副本继续标记删除，保持每组 1 份。
        """
        hit = []
        for gi, g in enumerate(self.groups):
            if not g["children"]:
                continue
            dirs = {os.path.dirname(p) for _, p in g["children"]}
            if from_dir in dirs and to_dir in dirs:
                hit.append(gi)
        if not hit:
            return f"已记录：{to_dir} 优先于 {from_dir}（暂无其它同结构组）"
        key = (from_dir.lower(), to_dir.lower())
        confirmed = bool(self._dir_swap_ok.get(key))
        if not confirmed:
            ans = messagebox.askyesno(
                APP_NAME,
                "检测到保留 / 删除互换：\n\n"
                f"  原保留目录：{from_dir}\n"
                f"  改为保留目录：{to_dir}\n\n"
                f"是否把「{to_dir} 优先于 {from_dir}」批量套用到\n"
                f"其它 {len(hit)} 个同时含这两个目录的组？\n\n"
                "· 只影响这两个目录下的文件，不含子目录\n"
                "· 每组仍只保留 1 份，其它目录的副本继续标删除\n"
                "· 选「否」不记账，下次互换仍会再次询问\n"
                "· 仅本次运行有效；随时可用\n"
                "  「操作 → 重置目录互换偏好」清空重来")
            if not ans:
                return ("本次只调整了这一组（未批量套用；"
                        "下次互换会再次询问）")
            self._dir_swap_ok[key] = True
        done = 0
        for gi in hit:
            g = self.groups[gi]
            to_items = [(c, p) for c, p in g["children"]
                        if os.path.dirname(p) == to_dir]
            keep_cid, keep_path = min(to_items, key=lambda cp: (len(cp[1]), cp[1]))
            for cid, p in g["children"]:
                if self.file_ext.get(cid) in PROTECTED_EXTS:
                    continue
                want_del = (cid != keep_cid)
                self.item_state[cid] = want_del
                self.tree.set(cid, "chk", DEL_MARK if want_del else KEEP_MARK)
            g["user_keeps"] = {keep_path}
            self._refresh_group_head(gi)
            self._swap_touched[gi] = (from_dir, to_dir)   # 供反向恢复
            done += 1
        self._update_counter()
        self._refresh_ext_panel()
        tail = "，沿用本次运行已确认的偏好" if confirmed else ""
        return (f"已按「{to_dir} 优先于 {from_dir}」批量调整 {done} 个组{tail}"
                f"（可重复执行；操作 → 重置目录互换偏好 可清空重来）")

    # ---------- 反向恢复（把互换做回默认份，支持反复来回）
    def _maybe_undo_dir_swap(self, gi):
        pair = self._swap_touched.get(gi)
        if not pair:
            return None
        from_dir, to_dir = pair
        others = [g2 for g2, p in self._swap_touched.items()
                  if p == pair and g2 != gi]
        if not others:
            return self._undo_dir_swap(gi)
        ans = messagebox.askyesno(
            APP_NAME,
            "检测到已恢复默认保留份：\n\n"
            f"  该组当前保留：{self.groups[gi].get('keeps', ('',))[0]}\n\n"
            f"这一组此前按「{to_dir} 优先于 {from_dir}」批量调整过。\n"
            f"是否把同样调整过的其它 {len(others)} 个组也一并恢复？\n\n"
            "· 恢复 = 回到扫描时的默认保留份（路径最短）\n"
            "· 只影响这些组，其它手动标记保持不变")
        if not ans:
            self._swap_touched.pop(gi, None)
            return "本次只恢复了这一组（其它组保持当前标记）"
        return self._undo_dir_swap(gi)

    def _undo_dir_swap(self, gi):
        pair = self._swap_touched.get(gi)
        if not pair:
            return None
        from_dir, to_dir = pair
        targets = [g2 for g2, p in self._swap_touched.items() if p == pair]
        done = 0
        for g2 in targets:
            g = self.groups[g2]
            keeps = g.get("keeps") or ()
            if not keeps:
                continue
            default_keep = keeps[0]
            for cid, p in g["children"]:
                if self.file_ext.get(cid) in PROTECTED_EXTS:
                    self.item_state[cid] = False
                    self.tree.set(cid, "chk", PROTECT_MARK)
                    continue
                want_del = (p != default_keep)
                self.item_state[cid] = want_del
                self.tree.set(cid, "chk", DEL_MARK if want_del else KEEP_MARK)
            g["user_keeps"] = {default_keep}
            self._refresh_group_head(g2)
            self._swap_touched.pop(g2, None)
            done += 1
        self._dir_swap_ok.pop((from_dir.lower(), to_dir.lower()), None)
        self._update_counter()
        self._refresh_ext_panel()
        return (f"已恢复 {done} 个组为默认保留份"
                f"（撤销「{to_dir} 优先于 {from_dir}」）")

    def reset_dir_swap(self):
        """清空本次运行累积的目录互换偏好与批量记录，不改动当前标记。"""
        n = len(self._dir_swap_ok) + len(self._swap_touched)
        self._dir_swap_ok.clear()
        self._swap_touched.clear()
        self.status.configure(
            text=(f"已清空 {n} 条目录互换偏好，下次互换会重新询问" if n
                  else "当前没有目录互换偏好（本就每次都会询问）"))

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
        # 恢复默认标记 = 同时放弃本次运行的目录互换偏好，之后可重新询问
        self._dir_swap_ok.clear()
        self._swap_touched.clear()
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

        direct = (self.del_mode.get() == "direct")
        if direct:
            msg = f"⚠ 将永久删除 {len(targets)} 个文件，预计释放 {human_size(total)}。\n\n" \
                  f"不经过回收站，删除后无法还原！请确认列表无误。"
        else:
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
        if direct:
            failed = delete_permanently([p for _, p in targets])
            permanent = len(targets) - len(failed)
        else:
            failed = move_to_recycle_bin([p for _, p in targets])
        self.pb.stop()

        ok_count = len(targets) - len(failed)
        failed_set = set(failed)
        removed = 0
        permanent = len(targets) - len(failed) if direct else 0
        for iid, p in targets:
            if p in failed_set:
                continue
            self.item_state[iid] = False
            try:
                extag = self._ext_tag_of(self.file_ext.get(iid, ""))
                self.tree.item(iid, values=("已删",) + tuple(self.tree.item(iid, "values"))[1:],
                               tags=("warn", extag))
            except tk.TclError:
                pass
            removed += 1

        # 回收站失败 → 说明真实原因，提供「永久删除（二次确认）/ 跳过」
        if failed and not direct:
            biggest = max(os.path.getsize(p) for p in failed
                          if os.path.exists(p)) if any(os.path.exists(p) for p in failed) else 0
            if messagebox.askyesno(
                    APP_NAME,
                    f"{len(failed)} 个文件无法移入回收站。\n\n"
                    f"最常见原因：文件体积超过回收站容量上限（回收站默认约为磁盘\n"
                    f"空间的 5%~10%，数十 GB 的大文件经常放不下；本次最大 "
                    f"{human_size(biggest)}）。\n也可能是文件被占用、权限不足或路径过长。\n\n"
                    f"—— 是（Yes）：永久删除这些文件，不可还原！\n"
                    f"—— 否（No）：跳过，保留这些文件（默认推荐）",
                    icon="warning"):
                failed2 = delete_permanently(failed)
                permanent = len(failed) - len(failed2)
                perm_set = set(failed) - set(failed2)
                failed = failed2
                for iid, p in targets:
                    if p in perm_set:
                        self.item_state[iid] = False
                        try:
                            extag = self._ext_tag_of(self.file_ext.get(iid, ""))
                            self.tree.item(
                                iid,
                                values=("已删",) + tuple(self.tree.item(iid, "values"))[1:],
                                tags=("warn", extag))
                        except tk.TclError:
                            pass
                        removed += 1

        # 被安全保护自动保留的文件，界面上同步改回「保留」
        for iid in auto_ids:
            self.item_state[iid] = False
            try:
                extag = self._ext_tag_of(self.file_ext.get(iid, ""))
                self.tree.set(iid, "chk", KEEP_MARK)
                self.tree.item(iid, tags=("keep", extag))
            except tk.TclError:
                pass

        # 清理列表：已删行移除；组内只剩保留份时整组移除
        self._prune_deleted()

        for gi in range(len(self.groups)):
            self._refresh_group_head(gi)
        self._update_counter()

        tail = f"，{len(failed)} 个失败" if failed else ""
        perm_tip = f"，永久删除 {permanent} 个" if permanent else ""
        saved_tip = f"，另自动保留 {len(auto_ids)} 份" if auto_ids else ""
        self._refresh_ext_panel()
        if removed:
            if direct:
                self.status.configure(
                    text=f"已永久删除 {removed} 个文件{tail}{saved_tip}（不可还原）。")
            else:
                self.status.configure(
                    text=f"已删除 {removed} 个文件（回收站 {removed - permanent} 个{perm_tip}）{tail}{saved_tip}。")
        else:
            self.status.configure(text="没有文件被删除。")
        if failed:
            reasons = [f"{os.path.basename(p)} — {LAST_DELETE_ERRORS.get(p, '原因未知')}"
                       for p in failed[:8]]
            hint = ""
            if any("权限不足" in LAST_DELETE_ERRORS.get(p, "") for p in failed):
                hint = ("\n\n提示：出现「权限不足」通常是文件所在目录的 NTFS 权限\n"
                        "或文件所有者不属于当前账户。可关闭本程序后，\n"
                        "右键 DupFinder.exe →「以管理员身份运行」再重试。")
            messagebox.showwarning(
                APP_NAME,
                f"{len(failed)} 个文件删除失败，真实原因如下：\n\n" + "\n".join(reasons)
                + ("\n…" if len(failed) > 8 else "") + hint)

    # ---------- 导出
    def _write_csv(self, path):
        """把当前扫描结果写入 CSV（供手动导出与自动备份共用）。"""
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

    def _app_dir(self):
        """程序所在目录（exe 或源码）。"""
        if getattr(sys, "frozen", False):
            return os.path.dirname(sys.executable)
        return os.path.dirname(os.path.abspath(__file__))

    def _auto_backup_csv(self):
        """扫描完成后自动在程序目录生成当天日期的备份 CSV。"""
        if not self.groups:
            return None
        path = os.path.join(
            self._app_dir(),
            f"DupFinder-重复文件扫描结果_{time.strftime('%Y-%m-%d')}.csv")
        try:
            self._write_csv(path)
            return path
        except OSError as exc:
            _log(f"auto backup csv failed: {exc}")
            return None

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
            self._write_csv(path)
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
