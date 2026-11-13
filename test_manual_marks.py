# -*- coding: utf-8 -*-
"""手动改标记专项测试：删除是否严格按用户最终勾选执行，未勾选的不动。

场景（用户原话）：一组 2 个重复文件，默认「1 保留、2 删除」，
手动把 1 改成删除、2 改成保留 → 应当只删 1，2 原样保留。
"""
import os, sys, time, shutil, tempfile, tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dupfinder as D

BASE = os.path.join(tempfile.gettempdir(), "dupfinder_manual_case")
shutil.rmtree(BASE, ignore_errors=True)


def w(rel, data):
    p = os.path.join(BASE, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "wb").write(data)


BODY = b"identical content for duplicate test" * 300
w("a/report.pdf", BODY)   # 同内容两份，默认规则留路径最短的 a/
w("b/report.pdf", BODY)
w("c/unique.txt", b"unique file, never in any group")  # 非重复文件，不应被碰

root = tk.Tk()
app = D.App(root)
app.dirs.insert("end", BASE)
app.min_mode.set("custom"); app.min_mb_custom.set("0")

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

# 拦截删除调用，不真删
deleted = []
D.move_to_recycle_bin = lambda paths: (deleted.extend(paths), [])[1]
prompts = []
D.messagebox.askyesno = lambda *a, **k: (prompts.append(a[1]), True)[1]
D.messagebox.showinfo = lambda *a, **k: prompts.append("(info)")

# ---- 找到 report.pdf 组的两个子节点 ----
g = next(g for g in app.groups if g["children"] and g["children"][0][1].endswith("report.pdf"))
(a_cid, a_path), (b_cid, b_path) = g["children"]
a_is_default_keep = a_path in g["keeps"]
print(f"组内: {a_path} (默认{'保留' if a_is_default_keep else '删除'}) / "
      f"{b_path} (默认{'保留' if b_path in g['keeps'] else '删除'})")

# ---- 步骤 1：手动对调标记 ----
app.toggle(a_cid)   # 默认保留 → 手动改为删除
app.toggle(b_cid)   # 默认删除 → 手动改为保留
check(app.item_state[a_cid] is True,  "手动点击后 1 应变为「删除」")
check(app.item_state[b_cid] is False, "手动点击后 2 应变为「保留」")

# ---- 步骤 2：执行删除 ----
app.delete_selected()
root.update()

del_prompts = [p for p in prompts if "批量套用" not in str(p)]
swap_prompts = [p for p in prompts if "批量套用" in str(p)]
check(len(del_prompts) == 1, f"应弹出一次删除确认框，实际 {len(del_prompts)} 次")
check(len(swap_prompts) <= 1, f"互换提示最多一次，实际 {len(swap_prompts)} 次")
check(deleted == [a_path], f"实际删除清单应只有手动标记的 1（{a_path}），实际 {deleted}")
check(os.path.exists(b_path), "手动改为保留的 2 必须原样存在")
check(os.path.exists(os.path.join(BASE, "c", "unique.txt")),
      "未参与任何重复组的文件必须原样存在")
check(not app.tree.exists(a_cid),
      "v1.6：已删文件行应从列表中移除（组内只剩保留份时整组清理）")

# ---- 步骤 3：整组全标删除（安全锁，默认不允许删空）----
g2 = app.groups[0]
for cid, _ in g2["children"]:
    app.item_state[cid] = True
    app.tree.set(cid, "chk", D.DEL_MARK)
deleted.clear()
app.delete_selected()
root.update()
check(all(os.path.exists(p) for _, p in g2["children"]) and not deleted,
      "整组全标删除时默认安全锁应保住默认保留份 + 手动保留份（允许整组删空未勾选）")

# ---- 步骤 4：显式勾选「允许整组删空」后，严格按实际标记执行 ----
app.allow_wipe.set(True)
deleted.clear()
expected = sorted(p for _, p in g2["children"])   # 删除前捕获（删除后组会被清理）
app.delete_selected()
root.update()
check(sorted(deleted) == expected,
      f"勾选允许整组删空后应按实际标记全删，实际 {deleted}")

print()
print("全部通过" if ok else "存在失败")
root.destroy()
sys.exit(0 if ok else 1)
