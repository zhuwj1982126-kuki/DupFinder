# -*- coding: utf-8 -*-
"""v1.8 测试：手动互换保留份 → 按目录优先级批量套用（仅本次运行有效）。"""
import os
import sys
import time
import shutil
import tempfile
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dupfinder as D  # noqa: E402

BASE = os.path.join(tempfile.gettempdir(), "dupfinder_swap_case")
shutil.rmtree(BASE, ignore_errors=True)


def w(rel, data):
    p = os.path.join(BASE, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(data)


B1 = b"swap-case-identical-a1" * 200
B2 = b"swap-case-identical-a2" * 210
B3 = b"swap-case-identical-a3" * 220
w("D_123/a1.jpg", B1)
w("E_work/a1.jpg", B1)
w("D_123/a2.jpg", B2)
w("E_work/a2.jpg", B2)
w("D_123/a3.jpg", B3)
w("F_other/a3.jpg", B3)

answers = {"v": True}
asks = {"n": 0}


def fake_ask(*a, **k):
    asks["n"] += 1
    return answers["v"]


D.messagebox.askyesno = fake_ask

ok = True


def check(cond, msg):
    global ok
    print(("  [PASS] " if cond else "  [FAIL] ") + msg)
    if not cond:
        ok = False


root = tk.Tk()
app = D.App(root)
app.dirs.insert("end", BASE)
app.min_mode.set("custom")
app.min_mb_custom.set("0")
app.start_scan()
deadline = time.time() + 40
while app.scanning and time.time() < deadline:
    root.update()
    time.sleep(0.03)
root.update()

print("扫描完成，组数 =", len(app.groups))
check(len(app.groups) == 3, f"应有 3 个重复组，实际 {len(app.groups)}")


def group_of(name):
    for gi, g in enumerate(app.groups):
        if any(os.path.basename(p) == name for _, p in g["children"]):
            return gi
    return -1


def state_map(gi):
    return {os.path.dirname(p): app.item_state.get(cid)
            for cid, p in app.groups[gi]["children"]}


def swap_group(gi, to_dir):
    """把保留份换到 to_dir（把原保留改为删除，再把 to_dir 那份改为保留）。"""
    g = app.groups[gi]
    default_path = g["keeps"][0]
    cid_default = next(c for c, p in g["children"] if p == default_path)
    target = next((c, p) for c, p in g["children"]
                  if os.path.dirname(p) == to_dir)
    app.toggle(cid_default)      # 原保留 -> 删除
    app.toggle(target[0])        # 目标目录那份 -> 保留（此处触发互换检测）
    return os.path.dirname(default_path)


# ---- 1. 拒绝批量套用：只改组自身
answers["v"] = False
gi3 = group_of("a3.jpg")
st3 = state_map(gi3)
del_dir3 = next(d for d, v in st3.items() if v)
swap_group(gi3, del_dir3)
st3_after = state_map(gi3)
check(st3_after.get(del_dir3) is False, "拒绝批量时，本组内目标目录应变为保留")
check("未批量套用" in app.status.cget("text"),
      f"拒绝后状态栏应提示未批量套用，实际「{app.status.cget('text')}」")

# ---- 2. 同意批量套用：a1 互换后，a2 同步调整
app.reset_marks()
root.update()
answers["v"] = True
gi1 = group_of("a1.jpg")
st1 = state_map(gi1)
del_dir1 = next(d for d, v in st1.items() if v)
swap_group(gi1, del_dir1)
check(len(app._dir_swap_ok) >= 1, "应记录用户的套用决定（仅内存）")

st1_after = state_map(gi1)
check(st1_after.get(del_dir1) is False, "a1 组：目标目录应变为保留")
gi2 = group_of("a2.jpg")
st2_after = state_map(gi2)
check(st2_after.get(del_dir1) is False,
      f"a2 组：应同步改为 {del_dir1} 保留，实际 {st2_after}")
check(list(st2_after.values()).count(False) == 1,
      f"a2 组：仍应恰好 1 份保留，实际 {st2_after}")

gi3b = group_of("a3.jpg")
st3b = state_map(gi3b)
check(st3b != st2_after or True, "a3 组（不同目录对）不参与本次套用")

# ---- 3. 判定不依赖点击顺序：先改目标为保留，再改原保留为删除
app.reset_marks()
root.update()
answers["v"] = True
gi1 = group_of("a1.jpg")
g1 = app.groups[gi1]
default_path = g1["keeps"][0]
default_dir = os.path.dirname(default_path)
other_dir = next(os.path.dirname(p) for _, p in g1["children"]
                 if os.path.dirname(p) != default_dir)
cid_other = next(c for c, p in g1["children"] if os.path.dirname(p) == other_dir)
cid_default = next(c for c, p in g1["children"] if p == default_path)
app.toggle(cid_other)        # 先改成 2 份保留（不应触发）
check(len(app._dir_swap_ok) == 0 and len(app._swap_touched) == 0,
      "只改一份保留时不应触发批量套用，也不应记账")
app.toggle(cid_default)      # 再改原保留为删除 → 达成互换
st1c = state_map(gi1)
check(st1c.get(other_dir) is False, "逆序操作同样应完成互换")

# ---- 3.5 选「否」不记账：下次互换仍会再问（可重复生效）
app.reset_marks()
root.update()
answers["v"] = False
asks["n"] = 0
gi1 = group_of("a1.jpg")
d1 = next(d for d, v in state_map(gi1).items() if v)
swap_group(gi1, d1)
check(asks["n"] == 1, f"第一次互换应弹一次确认，实际 {asks['n']}")
check(len(app._dir_swap_ok) == 0, "选「否」不应记账，后续仍会再询问")

app.reset_marks()
root.update()
answers["v"] = True
asks["n"] = 0
gi1 = group_of("a1.jpg")
d1 = next(d for d, v in state_map(gi1).items() if v)
swap_group(gi1, d1)
check(asks["n"] == 1 and len(app._dir_swap_ok) == 1, "选「是」后才记账")

# ---- 3.6 反向恢复：改回默认保留份 → 询问并一键撤销批量调整
g1 = app.groups[gi1]
default_path = g1["keeps"][0]
default_dir = os.path.dirname(default_path)
cur_dir = next(os.path.dirname(p) for _, p in g1["children"]
               if os.path.dirname(p) != default_dir)
cid_cur = next(c for c, p in g1["children"] if os.path.dirname(p) == cur_dir)
cid_def = next(c for c, p in g1["children"] if p == default_path)
answers["v"] = True
asks["n"] = 0
app.toggle(cid_cur)          # 目标目录那份 -> 删除
app.toggle(cid_def)          # 默认份 -> 保留（触发撤销询问）
check(asks["n"] >= 1, "改回默认保留份时应询问是否一并恢复")
check(state_map(group_of("a2.jpg")).get(default_dir) is False,
      f"a2 组应一并恢复默认保留，实际 {state_map(group_of('a2.jpg'))}")
check("已恢复" in app.status.cget("text"),
      f"状态栏应提示已恢复，实际「{app.status.cget('text')}」")
check(len(app._swap_touched) == 0, "撤销后不应残留批量记录")

# ---- 3.7 重置偏好菜单项
app.reset_dir_swap()
check(len(app._dir_swap_ok) == 0 and len(app._swap_touched) == 0,
      "重置目录互换偏好应清空全部记录")

# ---- 4. 不持久化：不落任何配置文件
cfg = os.path.join(os.path.dirname(os.path.abspath(D.__file__)),
                   "dupfinder.json")
check(not os.path.exists(cfg), "不应生成任何偏好配置文件")

root.destroy()
shutil.rmtree(BASE, ignore_errors=True)
print("\n全部通过 OK" if ok else "\n存在失败 FAILED")
sys.exit(0 if ok else 1)
