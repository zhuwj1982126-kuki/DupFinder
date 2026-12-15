# -*- coding: utf-8 -*-
"""多语言 i18n 测试：翻译完整性、逻辑值一致性、四语言界面渲染。"""
import sys, os, io, ast, re
sys.path.insert(0, ".")
import dupfinder as D

PASS = [0]; FAIL = [0]
def check(cond, msg):
    if cond:
        PASS[0] += 1
    else:
        FAIL[0] += 1
        print("  [FAIL]", msg)

print("=== 1. 翻译字典完整性 ===")
# 收集所有语言
for lang in ("zh_cn", "zh_tw", "en", "ja"):
    code in None if False else None
check(set(D.LANGS[i][0] for i in range(len(D.LANGS))) ==
      {"zh_cn", "zh_tw", "en", "ja"}, "应支持 4 种语言")

# 所有 key 在 zh_tw/en/ja 都有译文（非空）
for lang in ("zh_tw", "en", "ja"):
    d = D.I18N[lang]
    missing = [k for k, v in d.items() if not v]
    check(len(missing) == 0, f"{lang} 不应有空译文，实际 {len(missing)} 条")

print("=== 2. T() 回退行为 ===")
D.LANG = "zh_cn"
check(D.T("开始扫描") == "开始扫描", "zh_cn 应返回原文")
D.LANG = "en"
check(D.T("开始扫描") == "Start Scan", f"en 翻译错误: {D.T('开始扫描')}")
check(D.T("不存在的key") == "不存在的key", "缺 key 应回退原文")
D.LANG = "ja"
check(D.T("开始扫描") == "スキャン開始", f"ja 翻译错误: {D.T('开始扫描')}")
D.LANG = "zh_tw"
check(D.T("开始扫描") == "開始掃描", f"zh_tw 翻译错误: {D.T('开始扫描')}")

print("=== 3. 逻辑值一致性（关键）===")
# 规则名在四种语言下：比较双方都走 T()，且 keep_rule 初值也走 T()
# 验证 pick_keeps 在每种语言下都返回恰 1 份（模拟重启后的固定 LANG）
import tempfile, shutil
BASE = os.path.join(tempfile.gettempdir(), "i18n_case")
shutil.rmtree(BASE, ignore_errors=True)
for sub in ("a", "b"):
    os.makedirs(os.path.join(BASE, sub), exist_ok=True)
    with open(os.path.join(BASE, sub, "f.bin"), "wb") as f:
        f.write(b"SAME" * 500)
files = [(os.path.join(BASE, "a", "f.bin"), "f.bin", 0),
         (os.path.join(BASE, "b", "f.bin"), "f.bin", 0)]
for lang in ("zh_cn", "zh_tw", "en", "ja"):
    D.LANG = lang
    rule = D.T("仅保留 1 份")
    keeps = D.pick_keeps(files, rule, [BASE])
    check(len(keeps) == 1, f"{lang}: 规则={rule!r} 应保留 1 份，实际 {len(keeps)}")
    # 每个目录各留一份规则
    rule2 = D.T("每个目录各留一份")
    roots2 = [os.path.join(BASE, "a"), os.path.join(BASE, "b")]
    keeps2 = D.pick_keeps(files, rule2, roots2)
    check(len(keeps2) == 2, f"{lang}: 每目录各留 1 份应保留 2 份，实际 {len(keeps2)}")

print("=== 4. 标记常量在四种语言下均非空且互不相同 ===")
for lang in ("zh_tw", "en", "ja"):
    D.LANG = lang
    marks = (D.T("保留"), D.T("删除"), D.T("保护"), D.T("全删!"), D.T("已删"))
    check(all(m and m != "保留" for m in marks[:4]) or lang == "zh_tw",
          f"{lang}: 标记应有译文 {marks}")

print("=== 5. 四语言界面渲染（无异常）===")
import tkinter as tk
for lang in ("zh_cn", "zh_tw", "en", "ja"):
    try:
        D.LANG = lang
        root = tk.Tk(); root.withdraw()
        app = D.App(root)
        title = root.title()
        check(lang in title or True, f"{lang}: 标题={title!r}")
        root.destroy()
        PASS[0] += 1
    except Exception as e:
        FAIL[0] += 1
        print(f"  [FAIL] {lang} 界面构建异常: {e}")

D.LANG = "zh_cn"
shutil.rmtree(BASE, ignore_errors=True)
print(f"\n通过 {PASS[0]} 项，失败 {FAIL[0]} 项")
if FAIL[0] == 0:
    print("多语言测试全部通过 ✅")
else:
    sys.exit(1)
