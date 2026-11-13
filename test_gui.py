# -*- coding: utf-8 -*-
"""GUI 层冒烟测试：模拟真实操作流程，校验树渲染 / 勾选 / 安全锁 / 导出 / 删除。

v1.2 起默认模式为「内容相同」（忽略文件名），因此改名的 other.jpg
应当与 photo.jpg 归入同一重复组。
"""
import os, sys, time, shutil, tempfile, tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dupfinder as D

BASE = os.path.join(tempfile.gettempdir(), "dupfinder_gui_case")
shutil.rmtree(BASE, ignore_errors=True)


def w(rel, data):
    p = os.path.join(BASE, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "wb").write(data)


BODY = b"real duplicate content" * 400
for i in range(5):
    w(f"dir{i}/photo.jpg", BODY)          # 5 份同名同内容
w("dir0/other.jpg", BODY)                 # 改名副本，内容相同
for i in range(3):
    w(f"sub{i}/notes.txt", b"n" * 3000)
w("sub0/readme.txt", b"r" * 3000)         # 同大小不同内容，不应与 notes 同组

root = tk.Tk()
app = D.App(root)
app.dirs.insert("end", BASE)
app.min_mode.set("custom"); app.min_mb_custom.set("0")

print("默认模式 =", app.mode.get(), " 哈希核验 =", app.verify.get())

app.start_scan()
deadline = time.time() + 40
while app.scanning and time.time() < deadline:
    root.update()
    time.sleep(0.03)
root.update()

rows = app.tree.get_children()
print(f"扫描完成，重复组数 = {len(rows)}")
for r in rows:
    print("  ", app.tree.item(r, "text"))
    for c in app.tree.get_children(r):
        v = app.tree.item(c, "values")
        print("      ", app.tree.item(c, "text"), "|", v[0], "|", v[4], "|", v[5])

ok = True
def check(cond, msg):
    global ok
    print(("  [PASS] " if cond else "  [FAIL] ") + msg)
    if not cond:
        ok = False

check(app.mode.get() == "content", f"默认应为「内容相同」模式，实际 {app.mode.get()}")
check(len(rows) == 2, f"应渲染 2 个重复组，实际 {len(rows)}")

# 定位包含 photo.jpg 的组（不依赖行顺序）
photo_parent = None
for r in rows:
    names = [app.tree.item(c, "text") for c in app.tree.get_children(r)]
    if "photo.jpg" in names:
        photo_parent = r
check(photo_parent is not None, "应存在包含 photo.jpg 的分组")

g1 = app.tree.get_children(photo_parent) if photo_parent else []
check(len(g1) == 6, f"photo 组应含 6 个文件（5 份 photo.jpg + 改名的 other.jpg），实际 {len(g1)}")
if g1:
    names = [app.tree.item(c, "text") for c in g1]
    check("other.jpg" in names, "改名的 other.jpg 应被归入同一组（这正是本次新增的能力）")
    kept = [c for c in g1 if app.item_state.get(c) is False]
    check(len(kept) == 1, f"默认每组应只保留 1 份，实际保留 {len(kept)} 份")
    marks = [app.tree.set(c, "chk") for c in g1]
    check(marks.count(D.KEEP_MARK) == 1 and marks.count(D.DEL_MARK) == 5,
          f"应恰好 1 个「保留」+ 5 个「删除」，实际 {marks}")
    sha_vals = [app.tree.item(c, "values")[5] for c in g1]
    check(len(set(sha_vals)) == 1 and sha_vals[0].endswith("…"), "同组各行的 SHA-256 应一致")
    check(app.allow_wipe.get() is False, "「允许整组删空」默认应为关闭")

# notes 组不应包含内容不同的 readme.txt
for r in rows:
    names = [app.tree.item(c, "text") for c in app.tree.get_children(r)]
    if "notes.txt" in names:
        check("readme.txt" not in names,
              "同大小但内容不同的 readme.txt 不应与 notes.txt 同组")

# 点父节点切换整组
before = sum(1 for c in app.tree.get_children(photo_parent) if app.item_state.get(c))
app.toggle(photo_parent)
after = sum(1 for c in app.tree.get_children(photo_parent) if app.item_state.get(c))
check(before != after, f"点击组标题应能整组切换勾选（{before} -> {after}）")
app.toggle(photo_parent)

# 恢复默认
app.reset_marks()
kept2 = [c for c in app.tree.get_children(photo_parent) if app.item_state.get(c) is False]
check(len(kept2) == 1, f"恢复默认后应回到每组保留 1 份，实际保留 {len(kept2)}")

# 导出 CSV
csv_path = os.path.join(BASE, "report.csv")
orig_save = D.filedialog.asksaveasfilename
D.filedialog.asksaveasfilename = lambda **kw: csv_path
D.messagebox.askyesno = lambda *a, **k: False
app.export_csv()
D.filedialog.asksaveasfilename = orig_save
check(os.path.exists(csv_path), "CSV 报告应成功导出")
if os.path.exists(csv_path):
    lines = open(csv_path, encoding="utf-8-sig").read().strip().split("\n")
    header = lines[0].split(",")
    print("   CSV 表头:", header)
    check("SHA-256" in header, "CSV 应包含 SHA-256 列")
    check(len(lines) == 1 + 6 + 3, f"CSV 应有 10 行（6+3 条数据 + 表头），实际 {len(lines)}")

# 安全锁：即使整组全选（含保留份），删除时也必须每组留 1 份
D.messagebox.askyesno = lambda *a, **k: True
D.messagebox.showwarning = lambda *a, **k: None
D.messagebox.showinfo = lambda *a, **k: None
app.bulk(True)
app.delete_selected()
root.update()

remain = sum(1 for i in range(5) if os.path.exists(os.path.join(BASE, f"dir{i}", "photo.jpg")))
if os.path.exists(os.path.join(BASE, "dir0", "other.jpg")):
    remain += 1
check(remain == 1, f"整组全选删除后 photo 组应恰好剩 1 份（安全锁），实际 {remain}")
notes_left = sum(1 for i in range(3) if os.path.exists(os.path.join(BASE, f"sub{i}", "notes.txt")))
check(notes_left == 1, f"整组全选删除后 notes 组应恰好剩 1 份（安全锁），实际 {notes_left}")
# v1.6：删除完成后列表自动清理——只剩保留份的组整组移除
check(not app.tree.exists(photo_parent),
      "photo 组删除后只剩保留份，整组应从列表移除")
live_groups = [g for g in app.groups if g["children"]]
check(len(live_groups) == 0, f"所有冗余份已删完的组都应被清理，剩余组数 {len(live_groups)}")

root.update()
root.after(200, root.destroy)
root.update()

print("\n" + ("GUI 冒烟测试全部通过 ✅" if ok else "GUI 冒烟测试存在失败 ❌"))
shutil.rmtree(BASE, ignore_errors=True)
sys.exit(0 if ok else 1)
