# -*- coding: utf-8 -*-
"""扩展名批量操作面板专项测试（v1.3 新功能）。"""
import os, sys, time, shutil, tempfile, tkinter as tk
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dupfinder as D

BASE = os.path.join(tempfile.gettempdir(), "dupfinder_ext_case")
shutil.rmtree(BASE, ignore_errors=True)


def w(rel, data):
    p = os.path.join(BASE, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "wb").write(data)


JPG = os.urandom(8000)      # 3 份 -> 2 份冗余
TXT = os.urandom(3000)      # 2 份 -> 1 份冗余
PDF = os.urandom(1500)      # 2 份 -> 1 份冗余

w("a/a1.jpg", JPG); w("b/a2.jpg", JPG); w("c/a3.jpg", JPG)
w("a/b1.txt", TXT); w("b/b2.txt", TXT)
w("a/c1.pdf", PDF); w("b/c2.pdf", PDF)

root = tk.Tk()
app = D.App(root)
app.dirs.insert("end", BASE)
app.min_mode.set("custom"); app.min_mb_custom.set("0")     # 文件较小，调低阈值让 pdf(1.5KB) 也入选

app.start_scan()
t = time.time()
while app.scanning and time.time() - t < 40:
    root.update(); time.sleep(0.02)
root.update()

ok = True
def check(cond, msg):
    global ok
    print(("  [PASS] " if cond else "  [FAIL] ") + msg)
    if not cond:
        ok = False

print("扩展名面板条目:", sorted(app.ext_vars.keys()))
check(set(app.ext_vars.keys()) == {".jpg", ".pdf", ".txt"},
      f"面板应列出 3 种扩展名，实际 {sorted(app.ext_vars.keys())}")
check(all(v.get() == "1" for v in app.ext_vars.values()),
      "扫描完成后所有扩展名默认应为勾选（全类标记删除）")

# 每种扩展名的冗余份数：jpg 2 / pdf 1 / txt 1
def dup_states(ext):
    out = []
    for gi, g in enumerate(app.groups):
        for cid, path in g["children"]:
            if path == g["keep"]:
                continue
            if app.file_ext.get(cid) == ext:
                out.append(app.item_state.get(cid))
    return out

check(dup_states(".jpg") == [True, True], f".jpg 应有 2 份冗余且全部标记删除，实际 {dup_states('.jpg')}")
check(dup_states(".pdf") == [True], f".pdf 应有 1 份冗余，实际 {dup_states('.pdf')}")

# ---- 取消勾选 .txt：整类保留 ----
app._on_ext_toggle(".txt")
check(app.ext_vars[".txt"].get() == "0", "取消后 .txt 复选框应为未勾选")
check(dup_states(".txt") == [False], f".txt 冗余文件应全部改为保留，实际 {dup_states('.txt')}")
check(dup_states(".jpg") == [True, True], "取消 .txt 不应影响 .jpg")
check(dup_states(".pdf") == [True], "取消 .txt 不应影响 .pdf")

# ---- 每组保留份永远不受影响 ----
keep_states = []
for gi, g in enumerate(app.groups):
    for cid, path in g["children"]:
        if path == g["keep"]:
            keep_states.append((app.file_ext.get(cid), app.item_state.get(cid), app.tree.set(cid, "chk")))
check(all(st is False and mk == D.KEEP_MARK for _, st, mk in keep_states),
      f"所有组的保留份应保持「保留」且不被勾选，实际 {keep_states}")

# ---- 重新勾选 .txt：整类标记删除 ----
app._on_ext_toggle(".txt")
check(app.ext_vars[".txt"].get() == "1", "重新勾选后 .txt 应为勾选")
check(dup_states(".txt") == [True], ".txt 冗余文件应重新标记删除")

# ---- 半选态：手动取消 .jpg 组内一个冗余文件 ----
jpg_cids = [cid for gi, g in enumerate(app.groups)
            for cid, path in g["children"]
            if path != g["keep"] and app.file_ext.get(cid) == ".jpg"]
app.toggle(jpg_cids[0])
check(app.ext_vars[".jpg"].get() == "part", "手动取消一个后 .jpg 应显示半选态")
check(app.ext_applied[".jpg"] is False, "半选状态下 applied 应为 False（点击即整类勾选）")

# ---- 半选态点击：应整类勾选 ----
app._on_ext_toggle(".jpg")
check(dup_states(".jpg") == [True, True], "半选态点击后 .jpg 应整类标记删除")
check(app.ext_vars[".jpg"].get() == "1", "整类勾选后 .jpg 应恢复全勾")

# ---- 与删除流程联动：取消 .pdf 后删除，pdf 一份不删 ----
app._on_ext_toggle(".pdf")          # 取消 pdf
D.messagebox.askyesno = lambda *a, **k: True
D.messagebox.showinfo = lambda *a, **k: None
D.messagebox.showwarning = lambda *a, **k: None
app.bulk(True)                       # 全部选中
app._on_ext_toggle(".pdf")          # 再取消 pdf（覆盖 bulk 的影响）
app.delete_selected()
root.update()

def exists(rel):
    return os.path.exists(os.path.join(BASE, rel.replace("/", os.sep)))

pdf_left = sum(1 for n in ("a/c1.pdf", "b/c2.pdf") if exists(n))
check(pdf_left == 2, f"取消勾选的 .pdf 应一份都不删，实际剩 {pdf_left} 份")
jpg_left = sum(1 for n in ("a/a1.jpg", "b/a2.jpg", "c/a3.jpg") if exists(n))
check(jpg_left == 1, f".jpg 按默认每组留 1 份，应剩 1 份，实际剩 {jpg_left}")
txt_left = sum(1 for n in ("a/b1.txt", "b/b2.txt") if exists(n))
check(txt_left == 1, f".txt 冗余删除后应剩保留的 1 份，实际剩 {txt_left}")

# ---- 面板在删除后同步刷新（v1.6：冗余份清零的扩展名整行移除）----
check(app._ext_frames.get(".jpg") is None and app._ext_rows.get(".jpg") is None,
      "删除后 .jpg 冗余份清零，面板行应被整行移除")
check(app._ext_rows.get(".txt") is None,
      "删除后 .txt 冗余份清零，面板行应被移除")
check(app._ext_frames.get(".pdf") is not None,
      ".pdf 冗余份仍在（未删除），面板行应保留")
st_pdf = app._ext_stats().get(".pdf", (0, 0, 0))
check(st_pdf[1] >= 1, f".pdf 应仍有待处理文件，实际 {st_pdf[1]}")
check("删除" in app.ext_sum_lbl.cget("text")
      or "已选" in app.ext_sum_lbl.cget("text")
      or "未选择" in app.ext_sum_lbl.cget("text"),
      f"共享信息区应有状态文字，实际「{app.ext_sum_lbl.cget('text')}」")

root.update()
root.after(200, root.destroy)
root.update()

print("\n" + ("扩展名面板测试全部通过 ✅" if ok else "扩展名面板测试存在失败 ❌"))
shutil.rmtree(BASE, ignore_errors=True)
sys.exit(0 if ok else 1)
