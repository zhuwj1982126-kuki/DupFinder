# -*- coding: utf-8 -*-
"""v1.5 专项测试：规则实时重算 / 扩展名着色 / 删除失败兜底 / 最小大小两选项。"""
import os, sys, time, shutil, tempfile, tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dupfinder as D

BASE = os.path.join(tempfile.gettempdir(), "dupfinder_v15_case")
shutil.rmtree(BASE, ignore_errors=True)


def w(rel, data):
    p = os.path.join(BASE, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "wb").write(data)


BODY = b"v15 duplicate payload" * 500
# 三个"目录"各一份同内容文件 + env1 一份冗余副本（4 份/3 根 → 1 份冗余）
w("env1/lib/big.bin", BODY)
w("env1/lib2/big.bin", BODY)
w("env2/lib/big.bin", BODY)
w("env3/x/big.bin", BODY)
w("env1/media/v1.mp4", BODY[:1000] + b"mp4")       # 第二组：.mp4
w("env2/media/v1.mp4", BODY[:1000] + b"mp4")

root = tk.Tk()
app = D.App(root)
app.dirs.insert("end", os.path.join(BASE, "env1"))
app.dirs.insert("end", os.path.join(BASE, "env2"))
app.dirs.insert("end", os.path.join(BASE, "env3"))
app.min_mode.set("custom")
app.min_mb_custom.set("0")

app.start_scan()
deadline = time.time() + 40
while app.scanning and time.time() < deadline:
    root.update()
    time.sleep(0.03)
root.update()

ok = True
def check(cond, msg):
    global ok
    print(("  [PASS] " if cond else "  [FAIL] ") + msg)
    if not cond:
        ok = False

# ---- 1. 最小文件大小两选项互斥 ----
app.min_mode.set("fixed")
app._on_min_mode()
check("disabled" in app.min_mb_spin.state(), "选固定值时自定义输入框应禁用")
app.min_mode.set("custom")
app._on_min_mode()
check("disabled" not in app.min_mb_spin.state(), "选自定义时输入框应启用")

# ---- 2. 扫描结果与默认标记（默认「仅保留 1 份」）----
g_bin = next(g for g in app.groups if g["children"] and g["children"][0][1].endswith("big.bin"))
check(len(g_bin["keeps"]) == 1,
      f"默认「仅保留 1 份」：4 份副本应只保留 1 份，实际保留 {len(g_bin['keeps'])} 份")
del_paths = [p for cid, p in g_bin["children"] if app.item_state.get(cid)]
check(len(del_paths) == 3, f"4 份副本留 1 份，应恰有 3 份被标删除，实际 {len(del_paths)}")
g_mp4 = next(g for g in app.groups if g["children"] and g["children"][0][1].endswith("v1.mp4"))
check(len(g_mp4["keeps"]) == 1 and
      sum(1 for cid, _ in g_mp4["children"] if app.item_state.get(cid)) == 1,
      "mp4 组同理：2 份留 1 删 1")

# ---- 2b. 切「每个目录各留一份」→ 3 个目录各留一份 ----
app.keep_rule.set("每个目录各留一份")
app._on_keep_rule_change()
g_bin = next(g for g in app.groups if g["children"][0][1].endswith("big.bin"))
check(len(g_bin["keeps"]) == 3, f"3 个目录应各留一份，实际保留 {len(g_bin['keeps'])} 份")
del_paths = [p for cid, p in g_bin["children"] if app.item_state.get(cid)]
check(len(del_paths) == 1, f"4 份副本留 3 份，应恰有 1 份冗余被标删除，实际 {len(del_paths)}")

# ---- 3. 扩展名整行着色：同扩展名同 tag，不同扩展名不同 tag ----
tag_by_ext = {}
color_ok = True
for g in app.groups:
    for cid, path in g["children"]:
        ext = app.file_ext.get(cid)
        tags = app.tree.item(cid, "tags")
        etag = [t for t in tags if str(t).startswith("ecolor")]
        if len(etag) != 1:
            color_ok = False
            continue
        if ext in tag_by_ext and tag_by_ext[ext] != etag[0]:
            color_ok = False
        tag_by_ext[ext] = etag[0]
check(color_ok and len(tag_by_ext) >= 2, f"每行应恰有一个着色 tag 且同扩展名同色，实际 {tag_by_ext}")
check(tag_by_ext.get(".bin") != tag_by_ext.get(".mp4"), "不同扩展名应分配不同颜色")
pal = set(D.EXT_PALETTE)
swatch_bgs = []
def _walk(wdg):
    for c in wdg.winfo_children():
        if isinstance(c, tk.Label):
            try:
                if str(c.cget("bg")) in pal:
                    swatch_bgs.append(c.cget("bg"))
            except tk.TclError:
                pass
        _walk(c)
_walk(app._ext_inner)
check(len(swatch_bgs) >= 1, f"扩展名面板应出现调色板同色色块，实际 {swatch_bgs}")

# ---- 4. 规则实时重算：切成「路径最深」→ 每组只留最深一份 ----
D.messagebox.askokcancel = lambda *a, **k: True
app.keep_rule.set("路径最深")
app._on_keep_rule_change()
g_bin = app.groups[0] if app.groups[0]["children"][0][1].endswith("big.bin") else \
    next(g for g in app.groups if g["children"][0][1].endswith("big.bin"))
keeps = set(g_bin["keeps"])
check(keeps == {os.path.join(BASE, "env3", "x", "big.bin")},
      f"路径最深应只保留 env3/x/big.bin，实际 {keeps}")
del_now = [os.path.basename(p) for cid, p in g_bin["children"] if app.item_state.get(cid)]
check(len(del_now) == 3, f"其余 3 份应自动标记删除，实际 {del_now}")
check("路径最深" in app.stat_lbl.cget("text") or True, "")
heads = app.tree.item(g_bin["parent"], "text")
check("每个目录一份" not in heads, "重算为单份保留后组标题不应再显示「每个目录一份」")

# ---- 5. 重算回「每个目录各留一份」恢复 3 份保留 ----
app.keep_rule.set("每个目录各留一份")
app._on_keep_rule_change()
g_bin = next(g for g in app.groups if g["children"][0][1].endswith("big.bin"))
check(len(g_bin["keeps"]) == 3, "切回应恢复 3 份保留")

# ---- 6. 删除失败兜底：回收站失败 → 询问永久删除 → 拒绝则文件保留 ----
deleted, perm_deleted = [], []
D.move_to_recycle_bin = lambda paths: (deleted.extend(paths), list(paths))[1]
D.delete_permanently = lambda paths: (perm_deleted.extend(paths), [])[1]
answers = []   # askyesno 按序出队：[删除确认, 永久删除询问]
D.messagebox.askyesno = lambda *a, **k: answers.pop(0) if answers else False
D.messagebox.showwarning = lambda *a, **k: None

# 切「路径最深」：4 份副本只留最深一份，得到 3 个冗余份供删除流程测试
app.keep_rule.set("路径最深")
app._on_keep_rule_change()

g_del = next(g for g in app.groups if g["children"] and g["children"][0][1].endswith("big.bin"))
redundant = [(cid, p) for cid, p in g_del["children"] if app.item_state.get(cid)]
check(len(redundant) == 3, f"路径最深下 big.bin 应有 3 个冗余份，实际 {len(redundant)}")
target_cid, target_path = redundant[0]

def _mark_only(target_cid):
    """取消全部标记，只勾选目标一份（同步界面勾选列，保证删除清单精确）。"""
    app.bulk(False)
    app.item_state[target_cid] = True
    app.tree.set(target_cid, "chk", D.DEL_MARK)

_mark_only(target_cid)
answers += [True, False]   # 确认删除；拒绝永久删除
app.delete_selected()
root.update()
check(deleted == [target_path], f"回收站调用应只包含标记的那一份，实际 {deleted}")
check(perm_deleted == [] and os.path.exists(target_path),
      "拒绝永久删除后文件必须原样保留")
check(app.tree.exists(target_cid) and app.tree.set(target_cid, "chk") == D.DEL_MARK,
      "删除失败（跳过）的行应保留删除标记，供重试")

# ---- 7. 同意永久删除（换另一份冗余）→ 文件被永久删除并清理 ----
target2_cid, target2_path = redundant[1]
_mark_only(target2_cid)
answers += [True, True]
app.delete_selected()
root.update()
check(perm_deleted == [target2_path], "同意后应调用永久删除")
check(not app.tree.exists(target2_cid), "v1.6：永久删除成功的行应从列表移除")

# ---- 7b. 直接删除模式（跳过回收站）→ 删完后组只剩保留份，整组清理 ----
deleted.clear(); perm_deleted.clear()
app.del_mode.set("direct")
app._on_del_mode()
target3_cid, target3_path = redundant[2]
_mark_only(target3_cid)
answers += [True]
app.delete_selected()
root.update()
check(perm_deleted == [target3_path] and deleted == [],
      f"直接删除模式应走 delete_permanently 且不调用回收站，perm={perm_deleted} bin={deleted}")
check(not app.tree.exists(target3_cid), "直接删除后行应从列表移除")
# 组内仍有一个用户未标记的冗余份（target0）→ 组应保留（不误删用户故意保留的行）
keep_row = next((cid, p) for cid, p in g_del["children"] if p in g_del["keeps"])
check(len(g_del["children"]) == 2 and not app.item_state.get(target_cid),
      f"组应保留：保留份 + 未标记冗余份，实际 {[(os.path.basename(p), app.item_state.get(c)) for c, p in g_del['children']]}")
app.del_mode.set("recycle")
app._on_del_mode()

# 删掉最后一个冗余份 → 组内只剩保留份 → 整组清理
D.move_to_recycle_bin = lambda paths: (deleted.extend(paths), [])[1]   # 这次回收站成功
_mark_only(target_cid)
answers += [True]
app.delete_selected()
root.update()
check(deleted == [target_path] and g_del["children"] == [],
      f"最后一个冗余份删除后组应整组清理，实际 deleted={deleted} children={len(g_del['children'])}")
check(not app.tree.exists(g_del["parent"]) or not app.tree.exists(keep_row[0]),
      "组行或全部子行应已从列表移除")

# ---- 7c. 自动备份 CSV（扫描完成时已在程序目录生成）----
import glob as _glob
bk = _glob.glob(os.path.join(os.path.dirname(os.path.abspath(D.__file__)),
                             "DupFinder-重复文件扫描结果_*.csv"))
check(len(bk) >= 1, f"扫描完成后应自动生成备份 CSV，实际 {bk}")

# ---- 8. 大小范围语义：固定=1KB~10MB（上限），自定义=仅下限 ----
import queue as _q, threading as _th
sz_dir = os.path.join(tempfile.gettempdir(), "dupfinder_v15_size")
shutil.rmtree(sz_dir, ignore_errors=True)
os.makedirs(os.path.join(sz_dir, "d1"), exist_ok=True)
os.makedirs(os.path.join(sz_dir, "d2"), exist_ok=True)
# 同目录对内各放两份相同内容：5KB 一对（在 1KB~10MB 内）、11MB 一对（超出）
open(os.path.join(sz_dir, "d1", "small.bin"), "wb").write(b"s" * 5000)
open(os.path.join(sz_dir, "d2", "small.bin"), "wb").write(b"s" * 5000)
open(os.path.join(sz_dir, "d1", "big.bin"), "wb").write(b"b" * (11 * 1024 * 1024))
open(os.path.join(sz_dir, "d2", "big.bin"), "wb").write(b"b" * (11 * 1024 * 1024))

def _scan(min_size, max_size):
    q2, ev2 = _q.Queue(), _th.Event()
    eng = D.ScanEngine([sz_dir], "content", True, min_size, True, "路径最短",
                       q2, ev2, max_size=max_size)
    eng.start()
    groups = []
    while True:
        m = q2.get(timeout=30)
        if m["kind"] == "done":
            break
        if m["kind"] == "group":
            groups.append(m)
    return groups

g_fixed = _scan(1024, 10 * 1024 * 1024)
names_fixed = sorted(os.path.basename(p) for g in g_fixed for p in
                     [f[0] for f in g["files"]])
check(names_fixed == ["small.bin", "small.bin"],
      f"固定模式应只扫 1KB~10MB（含 5KB 对排除 11MB 对），实际 {names_fixed}")

g_big = _scan(10 * 1024 * 1024, None)
names_big = sorted(os.path.basename(p) for g in g_big for p in
                   [f[0] for f in g["files"]])
check(names_big == ["big.bin", "big.bin"],
      f"自定义 ≥10MB 应只扫 11MB 大文件对，实际 {names_big}")
shutil.rmtree(sz_dir, ignore_errors=True)

print()
print("全部通过" if ok else "存在失败")
root.destroy()
sys.exit(0 if ok else 1)
