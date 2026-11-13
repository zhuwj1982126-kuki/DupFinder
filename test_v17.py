# -*- coding: utf-8 -*-
"""v1.7 测试：扩展名预筛、大小区间双滑块、每组仅保留 1 份。"""
import os
import sys
import shutil
import tempfile
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dupfinder as D  # noqa: E402

ok = True


def check(cond, msg):
    global ok
    print(("  [PASS] " if cond else "  [FAIL] ") + msg)
    if not cond:
        ok = False


print("== 1. 扩展名过滤解析 ==")
r1 = D.normalize_ext_filter(".MKV, mp4；.ts")
check(r1 == [".mkv", ".mp4", ".ts"], f"混合分隔符/大小写应规范化，实际 {r1}")
check(D.normalize_ext_filter("") == [], "空输入应为空列表")
check(D.match_ext_filter("a.MKV", [".mkv"]), "大小写不敏感匹配")
check(D.match_ext_filter("a.tar.gz", [".tar.gz"]), "多点后缀匹配")
check(not D.match_ext_filter("a.jpg", [".mkv"]), "不匹配应返回 False")

print("== 2. ScanEngine 扩展名预筛 ==")
tmp = tempfile.mkdtemp(prefix="df17_")
try:
    for i in range(3):
        with open(os.path.join(tmp, f"f{i}.txt"), "wb") as f:
            f.write(b"x" * 2048)
    for i in range(2):
        with open(os.path.join(tmp, f"v{i}.mkv"), "wb") as f:
            f.write(b"y" * 4096)
    q = D.queue.Queue()
    eng = D.ScanEngine(roots=[tmp], mode="content", verify=True,
                       min_size=1024, skip_sys=False, keep_rule="仅保留 1 份",
                       out_q=q, cancel_event=D.threading.Event(),
                       max_size=D.SIZE_SCAN_MAX, ext_filter=[".mkv"])
    eng.start()
    eng.join(30)
    groups, stats = [], None
    while not q.empty():
        m = q.get()
        if m["kind"] == "group":
            groups.append(m)
        elif m["kind"] == "stats":
            stats = m
    names = [os.path.basename(p) for g in groups for (p, n, t) in g["files"]]
    check(len(groups) == 1, f"应只找到 1 个 .mkv 重复组，实际 {len(groups)}")
    check(all(n.endswith(".mkv") for n in names), f".txt 应被预筛跳过，实际 {names}")
    check(stats is not None and stats["scanned"] == 2,
          f"扫描计数应只含 2 个 mkv，实际 {stats and stats['scanned']}")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("== 3. 每组仅保留 1 份 ==")
items = [("C:/a/x.jpg", "x.jpg", 1.0), ("D:/b/x.jpg", "x.jpg", 2.0),
         ("E:/c/x.jpg", "x.jpg", 3.0)]
keeps = D.pick_keeps(items, "仅保留 1 份", ["C:/a", "D:/b", "E:/c"])
check(len(keeps) == 1, f"3 个相同文件应只保留 1 份，实际 {keeps}")

print("== 4. 大小区间双滑块 ==")
root = tk.Tk()
app = D.App(root)
root.update()
app.sz_lo, app.sz_hi = 0, 100
app._draw_size_slider()
check(app.sz_lo == 0 and app.sz_hi == 100, "默认区间应为 1KB~100MB")


class _Ev:
    def __init__(self, x):
        self.x = x


app._drag_which = "lo"
app._size_drag(_Ev(9999))
check(app.sz_lo <= app.sz_hi - D.SIZE_STEP_MB,
      f"左把手不可越过右把手，实际 lo={app.sz_lo} hi={app.sz_hi}")
app._drag_which = "hi"
app._size_drag(_Ev(-50))
check(app.sz_hi >= app.sz_lo + D.SIZE_STEP_MB,
      f"右把手不可越过左把手，实际 lo={app.sz_lo} hi={app.sz_hi}")
check("扫描区间" in app.size_range_lbl.cget("text"),
      f"区间文字应更新，实际「{app.size_range_lbl.cget('text')}」")
app.ext_filter_var.set(".mkv,.ts")
check(app.keep_rule.get() == "仅保留 1 份", "保留规则应固定为仅保留 1 份")
root.destroy()

print("== 5. 文件定位（安全模式，不执行文件） ==")
ok2, tip = D.reveal_in_explorer("Z:/__df_no_such_dir__/none.txt")
check(not ok2 and "不存在" in tip, f"不存在的文件应返回失败提示，实际「{tip}」")
root2 = tk.Tk()
app2 = D.App(root2)
root2.update()
check(app2._path_of_iid("no-such-iid") is None, "未知行不应返回路径")
check(app2._ctx_path is None, "未触发右键时不应有目标路径")
check(isinstance(app2._ctx_menu, tk.Menu), "右键菜单应已创建")
labels = [app2._ctx_menu.entrycget(i, "label")
          for i in range(app2._ctx_menu.index("end") + 1)
          if app2._ctx_menu.type(i) == "command"]
joined = " ".join(labels)
check("运行" not in joined.replace("不运行", ""),
      f"菜单不应提供运行/打开文件的入口，实际 {labels}")
root2.destroy()

print("\n全部通过 OK" if ok else "\n存在失败 FAILED")
sys.exit(0 if ok else 1)
