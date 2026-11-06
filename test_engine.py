# -*- coding: utf-8 -*-
"""对扫描引擎做自动化验证，不启动 GUI。"""
import os, sys, shutil, threading, queue, time, hashlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dupfinder as D

BASE = os.path.join(os.environ.get("TEMP", "."), "duptest_case")
shutil.rmtree(BASE, ignore_errors=True)

def w(rel, data):
    p = os.path.join(BASE, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(data)
    return p

PAY = b"X" * 5000
PAY2 = b"Y" * 5000          # 同大小不同内容
TXT = b"hello dup" * 800    # 8800

# 1. 同名同大小同内容（3 份）→ 应报 1 组
w("a/report.pdf", PAY)
w("b/report.pdf", PAY)
w("c/deep/report.pdf", PAY)

# 2. 同名同大小不同内容 → 不应报
w("a/photo.jpg", b"AAAA" * 1000)
w("b/photo.jpg", b"BBBB" * 1000)

# 3. 不同名同大小同内容 → name_size 不报，content 模式报
w("a/vacation.jpg", TXT)
w("b/IMG_2043.jpg", TXT)

# 4. 大小都不同的普通文件 → 不应报
w("a/uniq1.txt", b"1")
w("a/uniq2.txt", b"22")
w("a/uniq3.txt", b"333")

# 5. 小于阈值的重复文件 → 应被最小大小过滤掉
w("a/tiny.log", b"z")
w("b/tiny.log", b"z")

def run(mode, verify, keep_rule="路径最短", min_kb=1):
    q = queue.Queue()
    ev = threading.Event()
    eng = D.ScanEngine([BASE], mode, verify, min_kb * 1024, True, keep_rule, q, ev)
    eng.start()
    groups = []
    stats = None
    while True:
        try:
            m = q.get(timeout=15)
        except queue.Empty:
            break
        if m["kind"] == "group":
            groups.append(m)
        elif m["kind"] == "stats":
            stats = m
        elif m["kind"] == "done":
            break
    return groups, stats

import os.path as _op
def rel(p):
    return _op.relpath(p, BASE).replace("\\", "/") if _op.splitdrive(p)[0].lower()==_op.splitdrive(BASE)[0].lower() else p

def names(g):
    return sorted(rel(f[0]) for f in g["files"])

print("=" * 72)

cases = [
    ("name_size + MD5", "name_size", True),
    ("name_size 无核验", "name_size", False),
    ("content  + MD5", "content", True),
]

all_ok = True
for label, mode, verify in cases:
    t = time.time()
    groups, stats = run(mode, verify)
    print(f"\n### {label}   组数={len(groups)}  耗时={time.time()-t:.2f}s")
    for g in groups:
        print(f"   [{' | '.join(names(g))}]  md5={(g['md5'] or 'None')[:8]} sha={(g.get('sha256') or 'None')[:8]}  keeps={[rel(k) for k in g['keeps']]}")

print("\n" + "=" * 72)
print("断言检查")

g1, st1 = run("name_size", True)
ok = True

def check(cond, msg):
    global ok
    print(("  [PASS] " if cond else "  [FAIL] ") + msg)
    if not cond:
        ok = False

check(len(g1) == 1, f"同名同大小同内容应报 1 组，实际 {len(g1)} 组")
if g1:
    check(len(g1[0]["files"]) == 3, f"该组应含 3 个文件，实际 {len(g1[0]['files'])}")
    check(g1[0]["md5"] is not None, "MD5 应已计算")
    check(g1[0].get("sha256") is not None, "SHA-256 应已计算")
    check(g1[0]["md5"] == hashlib.md5(PAY).hexdigest(), "MD5 应与独立计算结果一致")
    check(g1[0]["sha256"] == hashlib.sha256(PAY).hexdigest(), "SHA-256 应与独立计算结果一致")
    check(len(g1[0]["sha256"]) == 64, "SHA-256 应为 64 位十六进制")
    check(all("report.pdf" in f[0] for f in g1[0]["files"]), "组内应全是 report.pdf")
    # 保留策略：路径最短 => b/report.pdf 或 a/report.pdf（长度相同取字典序）
    kp = rel(g1[0]["keeps"][0])
    check(kp in ("a/report.pdf", "b/report.pdf"), f"路径最短应保留 a/ 或 b/ 下的，实际 {kp}")

g2, _ = run("content", True)
check(len(g2) == 2, f"content 模式应报 2 组（report.pdf + jpg 对），实际 {len(g2)}")
has_jpg_pair = any(any("vacation" in f[0] for f in g["files"]) and
                   any("IMG_2043" in f[0] for f in g["files"]) for g in g2)
check(has_jpg_pair, "content 模式应把改名副本 vacation.jpg / IMG_2043.jpg 识别为重复")

g3, _ = run("name_size", False)
# 不核验时只能靠「同名+同大小」判断，photo.jpg 这种同大小不同内容会被误报，
# 这是关闭 MD5 的必然代价（也是默认开启核验的原因），故此处应为 2 组。
check(len(g3) == 2, f"无核验模式应报 2 组（含 1 组同大小不同内容的误报），实际 {len(g3)}")
has_photo = any(any("photo.jpg" in f[0] for f in g["files"]) for g in g3)
check(has_photo, "无核验模式下 photo.jpg 因同名同大小被纳入（符合预期，说明核验开关有效）")
g3v, _ = run("name_size", True)
check(not any(any("photo.jpg" in f[0] for f in g["files"]) for g in g3v),
      "开启 MD5 核验后 photo.jpg 的误报应被排除")

# 最小大小过滤
g4, _ = run("name_size", True, min_kb=2)
check(all(not any("tiny.log" in f[0] for f in g["files"]) for g in g4), "tiny.log 应被最小大小过滤")

# 大文件同大小但内容不同，不能误报
w("a/big.bin", os.urandom(200000))
w("b/big.bin", os.urandom(200000))
g5, _ = run("name_size", True)
check(all(not any("big.bin" in f[0] for f in g["files"]) for g in g5),
      "同大小但内容不同的 big.bin 不应被报为重复")

print("\n" + ("全部通过 ✅" if ok else "存在失败项 ❌"))
shutil.rmtree(BASE, ignore_errors=True)
sys.exit(0 if ok else 1)
