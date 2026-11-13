# -*- coding: utf-8 -*-
"""v1.4 专项测试：跨目录保留 + 程序文件保护。

背景（2026-11-06 事故）：v1.3 对整盘去重时，四个 ComfyUI 环境中内容相同的
CUDA DLL 被归为一组只保留一份，其余全部进回收站且因超出容量被永久清除，
导致三个环境无法启动。本测试锁定两条新行为：
  1. 默认「每个目录各留一份」：跨扫描目录的相同文件各自保留；
  2. .dll 等程序文件默认整类豁免删除，不受批量勾选影响。
"""
import os, sys, time, shutil, tempfile, tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dupfinder as D

BASE = os.path.join(tempfile.gettempdir(), "dupfinder_protect_case")
shutil.rmtree(BASE, ignore_errors=True)

ROOT1 = os.path.join(BASE, "env1")
ROOT2 = os.path.join(BASE, "env2")


def w(rel, data):
    p = os.path.join(BASE, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(data)


DLL = os.urandom(6000)          # 两个环境各一份 .dll，内容相同；env1 再多一份冗余
MDL = os.urandom(9000)          # 两个环境各一份 .safetensors，内容相同
MDL2 = os.urandom(4000)         # env1 内部自身重复的模型（同 root 组）

w("env1/lib/torch_cuda.dll", DLL)
w("env2/lib/torch_cuda.dll", DLL)
w("env1/lib/torch_cuda_copy.dll", DLL)    # env1 内部的 dll 冗余份（保护逻辑的目标场景）
w("env1/models/m.safetensors", MDL)
w("env2/models/m.safetensors", MDL)
w("env1/models/a.safetensors", MDL2)
w("env1/models/b.safetensors", MDL2)      # env1 内部冗余，应留 1 删 1

root = tk.Tk()
root.withdraw()
app = D.App(root)
app.dirs.insert("end", ROOT1)
app.dirs.insert("end", ROOT2)
app.min_mode.set("custom"); app.min_mb_custom.set("0")
app.keep_rule.set("每个目录各留一份")   # 本测试专测跨目录保留，显式指定规则

D.messagebox.askokcancel = lambda *a, **k: True
D.messagebox.askyesno = lambda *a, **k: True
D.messagebox.showinfo = lambda *a, **k: None
D.messagebox.showwarning = lambda *a, **k: None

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


def rel(p):
    return os.path.relpath(p, BASE).replace("\\", "/")


def group_with(substr):
    for g in app.groups:
        if any(substr in f[0] for f in g["files"]):
            return g
    return None

print("扩展名面板条目:", sorted(app.ext_vars.keys()))
check(set(app.ext_vars.keys()) == {".dll", ".safetensors"},
      f"面板应列出 2 种扩展名，实际 {sorted(app.ext_vars.keys())}")

# ---- 1. 跨目录保留：每组每个 root 各留一份 ----
g_dll = group_with("torch_cuda.dll")
g_mdl = group_with("m.safetensors")
check(g_dll is not None and g_mdl is not None, "dll 与跨目录模型应各自成组")
check(len(g_dll["keeps"]) == 2, f"dll 组应保留 2 份（每目录一份），实际 {len(g_dll['keeps'])}")
check(len(g_mdl["keeps"]) == 2, f"跨目录模型组应保留 2 份，实际 {len(g_mdl['keeps'])}")
check({rel(k).split("/")[0] for k in g_dll["keeps"]} == {"env1", "env2"},
      f"保留份应分布在 env1 与 env2，实际 {g_dll['keeps']}")

# ---- 2. 程序文件保护：冗余份显示「保护」且不被标记删除 ----
def dll_states():
    out = {"keeps": [], "redundant": []}
    for g in app.groups:
        keeps = g.get("keeps", ())
        for cid, p in g["children"]:
            if p.endswith(".dll"):
                key = "keeps" if p in keeps else "redundant"
                out[key].append((app.item_state.get(cid), app.tree.set(cid, "chk")))
    return out

ds = dll_states()
check(len(ds["redundant"]) == 1 and
      all(st is False and mk == D.PROTECT_MARK for st, mk in ds["redundant"]),
      f".dll 冗余份应显示「{D.PROTECT_MARK}」且不被标记删除，实际 {ds['redundant']}")
check(all(st is False and mk == D.KEEP_MARK for st, mk in ds["keeps"]),
      f".dll 各目录保留份应显示「{D.KEEP_MARK}」，实际 {ds['keeps']}")

# ---- 3. 同 root 冗余模型：留 1 删 1 ----
g_dup = group_with("a.safetensors")
dup_marked = [app.item_state.get(cid) for cid, p in g_dup["children"]
              if p not in g_dup["keeps"]]
check(len(g_dup["children"]) == 2 and dup_marked == [True],
      f"env1 内部重复模型应留 1 删 1，实际 {dup_marked}")

# ---- 4. 扩展名面板：.dll 受保护 ----
check(app.ext_vars[".dll"].get() == "0", ".dll 面板应为未勾选")
check(app.ext_applied[".dll"] is False, ".dll 的 applied 应为 False")
fr = app._ext_frames.get(".dll")
txt = ""
if fr is not None:
    for w in fr.winfo_children():
        try:
            t = w.cget("text")
        except Exception:
            t = ""
        if t:
            txt = t
check(fr is not None and "程序文件" in txt,
      f".dll 面板应标注「程序文件」并禁止整类删除，实际「{txt}」")
before = [st for st, _ in dll_states()["redundant"]]
app._on_ext_toggle(".dll")      # 防御：即使被调用也不应产生效果
check([st for st, _ in dll_states()["redundant"]] == before, "对 .dll 整类操作应被忽略")

# ---- 5. bulk(True) 不影响受保护文件 ----
app.bulk(True)
ds = dll_states()
check(all(st is False and mk == D.PROTECT_MARK for st, mk in ds["redundant"]),
      "「全部选中」后 .dll 冗余份仍应保持保护状态")
dup_marked2 = [app.item_state.get(cid) for cid, p in g_dup["children"]
               if p not in g_dup["keeps"]]
check(dup_marked2 == [True], "「全部选中」后同 root 冗余模型仍被标记删除")

# ---- 6. 删除流程：dll 全部幸存，跨目录模型一份不删 ----
app.delete_selected()
root.update()

def exists(relp):
    return os.path.exists(os.path.join(BASE, relp.replace("/", os.sep)))

check(all(exists(r) for r in ("env1/lib/torch_cuda.dll",
                              "env2/lib/torch_cuda.dll",
                              "env1/lib/torch_cuda_copy.dll")),
      "删除后三个 .dll 都必须幸存（含受保护的冗余份）")
check(exists("env1/models/m.safetensors") and exists("env2/models/m.safetensors"),
      "跨目录模型（各目录保留份）应一份不删")
a_left = sum(1 for r in ("env1/models/a.safetensors", "env1/models/b.safetensors") if exists(r))
check(a_left == 1, f"env1 内部重复模型应剩 1 份，实际 {a_left}")

root.update()
root.after(200, root.destroy)
root.update()

print("\n" + ("v1.4 保护逻辑测试全部通过 ✅" if ok else "v1.4 保护逻辑测试存在失败 ❌"))
shutil.rmtree(BASE, ignore_errors=True)
sys.exit(0 if ok else 1)
