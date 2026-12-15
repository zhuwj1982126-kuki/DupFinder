# -*- coding: utf-8 -*-
"""v1.9 修复回归：语言切换重启 / 窗口置前 / CSV 原子写入 / 陈旧 MEI 清理。"""
import sys, os, csv, tempfile
sys.path.insert(0, ".")
import dupfinder as D

PASS = [0]; FAIL = [0]
def check(cond, msg):
    if cond:
        PASS[0] += 1
    else:
        FAIL[0] += 1
        print("  [FAIL]", msg)

print("=== 1. 重启环境清理 ===")
os.environ["_PYI_APPLICATION_HOME_DIR"] = r"C:\Temp\_MEI_old"
os.environ["_PYI_PARENT_PROCESS_LEVEL"] = "2"
os.environ["_MEIPASS2"] = r"C:\Temp\_MEI_old"
os.environ["DUPFINDER_KEEP"] = "yes"
env = D._clean_restart_env()
check("_PYI_APPLICATION_HOME_DIR" not in env, "应剔除 _PYI_APPLICATION_HOME_DIR")
check("_PYI_PARENT_PROCESS_LEVEL" not in env, "应剔除 _PYI_PARENT_PROCESS_LEVEL")
check("_MEIPASS2" not in env, "应剔除 _MEIPASS2")
check(env.get("DUPFINDER_KEEP") == "yes", "应保留正常环境变量")
check("PATH" in env, "应保留 PATH")
for k in ("_PYI_APPLICATION_HOME_DIR", "_PYI_PARENT_PROCESS_LEVEL", "_MEIPASS2"):
    os.environ.pop(k, None)

print("=== 2. _write_csv 原子写入（有记录 -> 生成完整 CSV）===")
class Dummy:
    pass
d = Dummy()
d.groups = [{
    "children": ["c1", "c2"],
    "files": [("/tmp/a.bin", "a.bin", 0), ("/tmp/b.bin", "b.bin", 0)],
    "size": 1024, "md5": "aa", "sha256": "bb", "keeps": ("/tmp/a.bin",),
}]
d.item_state = {"c1": False, "c2": True}
D.LANG = "zh_cn"
tmpdir = tempfile.mkdtemp(prefix="v19fix_")
out = os.path.join(tmpdir, "report.csv")
ret = D.App._write_csv(d, out)
check(ret is True, "有记录应返回 True")
check(os.path.exists(out), "应生成 CSV 文件")
with open(out, encoding="utf-8-sig") as f:
    rows = list(csv.reader(f))
check(len(rows) == 3, f"应有表头+2行，实际 {len(rows)}")
check(rows[1][1] == "a.bin" and rows[2][1] == "b.bin", "文件名应写入")
check(not os.path.exists(out + ".tmp"), "临时文件应被清理")

print("=== 3. _write_csv 空结果（不生成 0 字节空洞报告）===")
d2 = Dummy()
d2.groups = []
d2.item_state = {}
out2 = os.path.join(tmpdir, "empty.csv")
ret2 = D.App._write_csv(d2, out2)
check(ret2 is False, "无记录应返回 False")
check(not os.path.exists(out2), "不应生成空 CSV")

print("=== 4. 置前/重启函数存在且可调用（源码级）===")
check(callable(D._bring_window_to_front), "应有 _bring_window_to_front")
check(callable(D._request_restart), "应有 _request_restart")
check(callable(D._cleanup_stale_mei), "应有 _cleanup_stale_mei")

import shutil
shutil.rmtree(tmpdir, ignore_errors=True)
print(f"\n通过 {PASS[0]} 项，失败 {FAIL[0]} 项")
if FAIL[0] == 0:
    print("v1.9 修复回归全部通过 ✅")
else:
    sys.exit(1)
