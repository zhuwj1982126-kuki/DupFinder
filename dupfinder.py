# -*- coding: utf-8 -*-
"""
DupFinder - 本地重复文件查找与清理工具
判重三级漏斗：文件大小 -> 文件名 -> 内容哈希(MD5)

纯标准库实现，无需安装任何依赖。
"""

import os
import sys
import stat
import csv
import time
import ctypes
import hashlib
import threading
import queue
import subprocess
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, font as tkfont
from collections import defaultdict

APP_NAME = "DupFinder"
APP_VER = "1.9.1"

# ============================================================ 多语言 i18n
# 简体中文(zh_cn, 默认) / 繁体中文(zh_tw) / English(en) / 日本語(ja)
# T() 为纯函数；字典缺 key 时回退中文原文，保证零缺失、零崩溃。
import json as _json

LANGS = [
    ("zh_cn", "简体中文 / Simplified Chinese"),
    ("zh_tw", "繁體中文 / Traditional Chinese"),
    ("en",    "English"),
    ("ja",    "日本語 / Japanese"),
]

I18N = {
    'zh_tw': {
        '保留': '保留',
        '删除': '刪除',
        '保护': '保護',
        '全删!': '全刪!',
        '文件正被其他程序占用': '檔案正被其他程式佔用',
        '权限不足': '權限不足',
        '文件不存在（可能已被删除）': '檔案不存在（可能已被刪除）',
        '路径不存在': '路徑不存在',
        '文件名或路径过长': '檔案名稱或路徑過長',
        '文件或目录损坏，无法读取': '檔案或目錄損毀，無法讀取',
        '仅保留 1 份': '僅保留 1 份',
        '每个目录各留一份': '每個目錄各留一份',
        '路径最短': '路徑最短',
        '最新修改': '最新修改',
        '最早修改': '最早修改',
        '路径最深': '路徑最深',
        '文件名最长': '檔案名最長',
        '文件已不存在（可能已被删除或移动）': '檔案已不存在（可能已被刪除或移動）',
        '路径过长，已打开所在目录（未能自动选中该文件）': '路徑過長，已開啟所在目錄（未能自動選取該檔案）',
        '打开目录失败：': '開啟目錄失敗：',
        '已在资源管理器中定位该文件（未执行文件本身）': '已在檔案總管中定位該檔案（未執行檔案本身）',
        '打开失败：': '開啟失敗：',
        ' 个文件（扩展名不匹配跳过 ': ' 個檔案（副檔名不符跳過 ',
        ' 个）': ' 個）',
        '正在遍历… 已发现 ': '正在遍歷… 已發現 ',
        ' 个文件': ' 個檔案',
        '遍历完成，正在筛选候选…': '遍歷完成，正在篩選候選…',
        '候选组 ': '候選組 ',
        '，开始核验…': '，開始驗證…',
        ' 组': ' 組',
        '核验中 ': '驗證中 ',
        ' — 重复文件查找器': ' — 重複檔案搜尋器',
        '开始扫描': '開始掃描',
        '停止': '停止',
        '全部选中': '全部選取',
        '全部取消': '全部取消',
        '恢复默认': '恢復預設',
        '导出 CSV': '匯出 CSV',
        '删除到回收站': '刪除到資源回收筒',
        '尚未扫描': '尚未掃描',
        '就绪。请添加要扫描的目录。': '就緒。請新增要掃描的目錄。',
        '添加文件夹…': '新增資料夾…',
        '添加磁盘…': '新增磁碟…',
        '移除所选目录': '移除所選目錄',
        '导出 CSV 报告…': '匯出 CSV 報告…',
        '退出': '結束',
        '文件': '檔案',
        '操作': '操作',
        '视图': '檢視',
        '帮助': '說明',
        '使用说明': '使用說明',
        '关于': '關於',
        '停止扫描': '停止掃描',
        '恢复默认标记': '恢復預設標記',
        '重置目录互换偏好': '重設目錄互換偏好',
        '展开全部分区': '展開所有分區',
        '折叠全部分区': '折疊所有分區',
        '\n\n本地重复文件查找与清理工具，纯标准库实现。\n判重：大小 → 首尾指纹 → MD5 + SHA-256。\n删除走回收站；超大文件（超出回收站容量上限）\n无法入回收站时会明确询问是否永久删除。': '本機重複檔案搜尋與清理工具，純標準函式庫實作。\n判重：大小 → 首尾指紋 → MD5 + SHA-256。\n刪除走資源回收筒；超大檔案（超出回收筒容量上限）\n無法回收時會明確詢問是否永久刪除。',
        '基本流程：\n1. 左侧「扫描位置」添加要查重的目录或磁盘\n2. 「扫描选项」按需调整（默认内容相同模式 + 小文件 1KB~100MB）\n3. 底部「开始扫描」，完成后在右侧列表勾选要删除的副本\n4. 底部「删除」执行；未勾选的文件不会做任何操作\n\n扫描前设定扫描对象（v1.7）：\n· 「只扫描这些扩展名」：填入 .mkv,.mp4 等（留空=全部类型），\n  不匹配的文件在预筛阶段直接跳过，不读内容、不计哈希\n· 「扫描文件大小范围」：\n  - 小文件模式：双滑块设定区间，默认 1KB~100MB，每 5MB 一档；\n    两个圆点不能互相穿过，鲜绿线段即本次实际扫描的大小范围\n  - 自定义 ≥ XX MB：只扫不小于该值的大文件\n\n查看文件位置（安全模式，不执行文件）：\n· 双击任意文件行 = 打开所在文件夹并选中该文件\n· 右键 = 打开所在文件夹并选中 / 复制完整路径 / 复制文件名\n· 程序不会运行任何文件（.exe/.bat/.scr 同样只定位），\n  也不会调用播放器打开文件\n\n保留份互换（批量调整，v1.8）：\n· 默认每组按「路径最短」保留 1 份，其余标删除\n· 想把保留份换到另一个目录：把那组里要留的改为「保留」、\n  原保留份改为「删除」，两个方向谁先点都可以\n· 检测到这种成对互换后，会提示是否把「B 目录优先于 A 目录」\n  批量套用到其它同时含这两个目录的组（3 份以上的组同样适用）\n· 只匹配这两个目录下的直接文件，不含子目录；\n  只含其中一个目录的组不动，避免整组被删空\n· 偏好只在本次运行有效，关闭软件即失效，下次扫描重新判定\n· 可重复执行：选「否」不记账，下次互换仍会再问；再换一次\n  仍照常生效。想把批量结果全部撤回，把某组的保留份改回\n  默认那份即可（会问是否连带恢复其它组），或点\n  「操作 → 恢复默认标记」/「操作 → 重置目录互换偏好」\n\n判重与保留：\n· 判重：大小 → 首尾指纹 → MD5 + SHA-256 双重校验\n· 每组保留固定为「仅保留 1 份」：同组内容相同（文件名、MD5、\n  SHA-256 全一致）的文件只留 1 个，其余全部标记删除\n· 需要多留时，在结果列表里手动把该行改回「保留」\n\n扩展名面板（共享信息区）：\n· 扫描完成后自动勾选全部扩展名，勾选即整类标记删除\n· 下方蓝色信息区显示所选扩展名的 删除数/总数 与可释放容量\n· 勾选 1 类显示该类明细；勾选多类（如 .MKV + .TS）显示合计\n· 每行只显示扩展名，扩展名再多也不会挤占显示空间，可滚动查看\n\n安全机制：\n· .dll/.exe 等程序文件默认受保护，不参与批量删除\n· 整组被全选时会自动保住保留份（安全锁）\n· 「删除方式」可选回收站（可还原）或直接删除（不可还原）；\n  超大文件放不进回收站时会明确询问，失败原因会写明\n\n小技巧：\n· 同扩展名的行用相同淡彩底色标记，左侧面板色块与其对应\n· 扫描完成后会自动在程序目录生成当天的 CSV 备份': '基本流程：\n1. 左側「掃描位置」新增要查重的目錄或磁碟\n2. 「掃描選項」視需要調整（預設內容相同模式 + 小檔案 1KB~100MB）\n3. 底部「開始掃描」，完成後在右側清單勾選要刪除的副本\n4. 底部「刪除」執行；未勾選的檔案不會有任何動作\n\n掃描前設定掃描對象（v1.7）：\n· 「只掃描這些副檔名」：填入 .mkv,.mp4 等（留空=全部類型），\n  不符的檔案在預篩階段直接跳過，不讀內容、不算雜湊\n· 「掃描檔案大小範圍」：\n  - 小檔案模式：雙滑桿設定區間，預設 1KB~100MB，每 5MB 一階；\n    兩個圓點不能互相穿越，鮮綠線段即本次實際掃描的大小範圍\n  - 自訂 ≥ XX MB：只掃不小於該值的大檔案\n\n查看檔案位置（安全模式，不執行檔案）：\n· 雙擊任意檔案列 = 開啟所在資料夾並選取該檔案\n· 右鍵 = 開啟所在資料夾並選取 / 複製完整路徑 / 複製檔案名稱\n· 程式不會執行任何檔案（.exe/.bat/.scr 同樣只定位），\n  也不會呼叫播放器開啟檔案\n\n保留份互換（批次調整，v1.8）：\n· 預設每組按「路徑最短」保留 1 份，其餘標刪除\n· 想把保留份換到另一個目錄：把那組裡要留的改為「保留」、\n  原保留份改為「刪除」，兩個方向誰先點都可以\n· 偵測到這種成對互換後，會詢問是否把「B 目錄優先於 A 目錄」\n  批次套用到其它同時含這兩個目錄的組（3 份以上的組同樣適用）\n· 只比對這兩個目錄下的直接檔案，不含子目錄；\n  只含其中一個目錄的組不動，避免整組被刪空\n· 偏好只在本次執行有效，關閉軟體即失效，下次掃描重新判定\n· 可重複執行：選「否」不記帳，下次互換仍會再問；再換一次\n  仍照常生效。想把批次結果全部撤回，把某組的保留份改回\n  預設那份即可（會問是否連帶恢復其它組），或點\n  「操作 → 恢復預設標記」/「操作 → 重設目錄互換偏好」\n\n判重與保留：\n· 判重：大小 → 首尾指紋 → MD5 + SHA-256 雙重驗證\n· 每組保留固定為「僅保留 1 份」：同組內容相同（檔案名稱、MD5、\n  SHA-256 全一致）的檔案只留 1 個，其餘全部標記刪除\n· 需要多留時，在結果清單裡手動把該列改回「保留」\n\n副檔名面板（共享資訊區）：\n· 掃描完成後自動勾選全部副檔名，勾選即整類標記刪除\n· 下方藍色資訊區顯示所選副檔名的 刪除數/總數 與可釋放容量\n· 勾選 1 類顯示該類明細；勾選多類（如 .MKV + .TS）顯示合計\n· 每列只顯示副檔名，副檔名再多也不會擠佔顯示空間，可捲動查看\n\n安全機制：\n· .dll/.exe 等程式檔案預設受保護，不參與批次刪除\n· 整組被全選時會自動保住保留份（安全鎖）\n· 「刪除方式」可選資源回收筒（可還原）或直接刪除（不可還原）；\n  超大檔案放不進資源回收筒時會明確詢問，失敗原因會寫明\n\n小技巧：\n· 同副檔名的列用相同淡彩底色標記，左側面板色塊與其對應\n· 掃描完成後會自動在程式目錄產生當天的 CSV 備份',
        '永久删除': '永久刪除',
        ' 个文件 · ': ' 個檔案 · ',
        '已勾选 ': '已勾選 ',
        '删除走回收站可还原': '刪除走資源回收筒可還原',
        '直接删除，不可还原': '直接刪除，不可還原',
        '扫描位置': '掃描位置',
        '添加文件夹': '新增資料夾',
        '添加磁盘': '新增磁碟',
        '移除': '移除',
        '扫描选项': '掃描選項',
        '内容相同（推荐）—— 忽略文件名，可找出改名副本': '內容相同（建議）—— 忽略檔案名稱，可找出更名副本',
        '仅同名 + 同大小 —— 文件名也必须一致，扫描更快': '僅同名 + 同大小 —— 檔案名稱也必須一致，掃描更快',
        '哈希核验：MD5 + SHA-256 双重校验': '雜湊驗證：MD5 + SHA-256 雙重驗證',
        '跳过 Windows 系统目录': '跳過 Windows 系統目錄',
        '只扫描这些扩展名（可选）': '只掃描這些副檔名（選填）',
        '留空=全部类型；逗号分隔，如 .mkv,.mp4（不匹配的直接跳过）': '留空=全部類型；逗號分隔，如 .mkv,.mp4（不符的直接跳過）',
        '扫描文件大小范围': '掃描檔案大小範圍',
        '小文件 1KB ~ 100MB（推荐）': '小檔案 1KB ~ 100MB（建議）',
        '自定义 ≥': '自訂 ≥',
        'MB（只扫不小于该值的大文件）': 'MB（只掃不小於該值的大檔案）',
        '每组保留：仅保留 1 份': '每組保留：僅保留 1 份',
        '内容完全相同（MD5+SHA-256）只留 1 个；需多留请在列表手动改「保留」': '內容完全相同（MD5+SHA-256）只留 1 個；需多留請在清單手動改「保留」',
        '删除方式': '刪除方式',
        '回收站（可还原，默认）': '資源回收筒（可還原，預設）',
        '直接删除（不可还原，跳过回收站）': '直接刪除（不可還原，跳過資源回收筒）',
        '允许整组删空（默认关闭：每组至少留 1 份）': '允許整組刪空（預設關閉：每組至少留 1 份）',
        '按扩展名批量操作': '按副檔名批次操作',
        '扫描完成后，此处会列出扫到的\n全部文件扩展名，勾选即整类删除，\n取消勾选即整类保留。': '掃描完成後，此處會列出掃到的\n全部檔案副檔名，勾選即整類刪除，\n取消勾選即整類保留。',
        '共享信息区：扫描完成后显示所选扩展名的\n文件数与占用容量': '共享資訊區：掃描完成後顯示所選副檔名的\n檔案數與佔用容量',
        '当前为「自定义下限」模式，滑块不生效': '當前為「自訂下限」模式，滑桿不生效',
        '本次扫描区间：': '本次掃描區間：',
        ' MB 一档）': ' MB 一階）',
        '（每 ': '（每 ',
        '绿色线段即扫描范围：': '綠色線段即掃描範圍：',
        '，区间外的文件一律跳过': '，區間外的檔案一律跳過',
        '重复组 / 文件名': '重複組 / 檔案名稱',
        '所在目录': '所在目錄',
        '大小': '大小',
        '修改时间': '修改時間',
        '安全模式：不运行文件，仅定位': '安全模式：不執行檔案，僅定位',
        '打开所在文件夹并选中该文件': '開啟所在資料夾並選取該檔案',
        '复制完整路径': '複製完整路徑',
        '复制文件名': '複製檔案名稱',
        '选择要扫描的文件夹': '選擇要掃描的資料夾',
        '选择磁盘': '選擇磁碟',
        '选择要扫描的磁盘：': '選擇要掃描的磁碟：',
        '变更「每组保留」规则将按新规则重算全部组的保留/删除标记，\n你手动改过的标记会被覆盖。\n\n继续并重算？': '變更「每組保留」規則將按新規則重算全部組的保留/刪除標記，\n你手動改過的標記會被覆蓋。\n\n繼續並重算？',
        '」重算全部组的保留/删除标记（无需重新扫描）。': '」重算全部組的保留/刪除標記（無需重新掃描）。',
        '已按「': '已按「',
        '请先添加至少一个扫描目录。': '請先新增至少一個掃描目錄。',
        '当前是「内容相同」模式：\n\n· 会找出文件名不同、但大小与内容一致的副本（即被改过名的文件）\n· 判重依据：文件大小 → 首尾指纹 → MD5 + SHA-256 双重校验\n· 因为不限文件名，候选文件会比「仅同名同大小」多，扫描稍慢\n\n此提示只显示一次。是否开始？': '當前是「內容相同」模式：\n\n· 會找出檔案名稱不同、但大小與內容一致的副本（即被更名過的檔案）\n· 判重依據：檔案大小 → 首尾指紋 → MD5 + SHA-256 雙重驗證\n· 因為不限檔案名稱，候選檔案會比「僅同名同大小」多，掃描稍慢\n\n此提示只顯示一次。是否開始？',
        '扫描中…': '掃描中…',
        '准备中…': '準備中…',
        '正在停止…': '正在停止…',
        '扫描出错：\n': '掃描出錯：\n',
        '已停止。': '已停止。',
        '扫描完成。': '掃描完成。',
        '  ·  已自动备份：': '  ·  已自動備份：',
        '组 ': '組 ',
        ' 个文件  ·  ': ' 個檔案  ·  ',
        '  ·  保留 ': '  ·  保留 ',
        ' 份（每个目录一份）': ' 份（每個目錄一份）',
        '(无)': '(無)',
        '删 ': '刪 ',
        '  ·  可释放 ': '  ·  可釋放 ',
        '  ·  冗余文件 ': '  ·  冗餘檔案 ',
        ' 个  ·  可释放 ': ' 個  ·  可釋放 ',
        '重复组 ': '重複組 ',
        '  ·  共扫描 ': '  ·  共掃描 ',
        ' 个文件（': ' 個檔案（',
        '），耗时 ': '），耗時 ',
        ' 个文件 · 预计释放 ': ' 個檔案 · 預計釋放 ',
        '直接删除不可还原，请确认列表无误。': '直接刪除不可還原，請確認清單無誤。',
        '删除走回收站，可随时还原。': '刪除走資源回收筒，可隨時還原。',
        ' 个文件，预计释放 ': ' 個檔案，預計釋放 ',
        '（程序文件）': '（程式檔案）',
        ' 个 ': ' 個 ',
        ' 文件标记为「': ' 檔案標記為「',
        '每组保留份由安全锁保护': '每組保留份由安全鎖保護',
        '该扩展名全部文件都不会删除': '該副檔名全部檔案都不會刪除',
        '未选择扩展名 —— 勾选上方任一扩展名即可整类标记删除': '未選擇副檔名 —— 勾選上方任一副檔名即可整類標記刪除',
        '  ·  删除 ': '  ·  刪除 ',
        ' 个文件  ·  可释放 ': ' 個檔案  ·  可釋放 ',
        '\n删除 ': ' \n刪除 ',
        ' 类：': ' 類：',
        '已选 ': '已選 ',
        '已复制完整路径：': '已複製完整路徑：',
        '已复制文件名：': '已複製檔案名稱：',
        ' 优先于 ': ' 優先於 ',
        '已记录：': '已記錄：',
        '（暂无其它同结构组）': '（暫無其它同結構組）',
        '检测到保留 / 删除互换：\n\n  原保留目录：': '偵測到保留 / 刪除互換：\n\n  原保留目錄：',
        '\n  改为保留目录：': '\n  改為保留目錄：',
        '\n\n是否把「': '\n\n是否把「',
        '」批量套用到\n其它 ': '」批次套用到\n其它 ',
        ' 个同时含这两个目录的组？\n\n· 只影响这两个目录下的文件，不含子目录\n· 每组仍只保留 1 份，其它目录的副本继续标删除\n· 选「否」不记账，下次互换仍会再次询问\n· 仅本次运行有效；随时可用\n  「操作 → 重置目录互换偏好」清空重来': ' 個同時含這兩個目錄的組？\n\n· 只影響這兩個目錄下的檔案，不含子目錄\n· 每組仍只保留 1 份，其它目錄的副本繼續標刪除\n· 選「否」不記帳，下次互換仍會再次詢問\n· 僅本次執行有效；隨時可用\n  「操作 → 重設目錄互換偏好」清空重來',
        '本次只调整了这一组（未批量套用；下次互换会再次询问）': '本次只調整了這一組（未批次套用；下次互換會再次詢問）',
        '，沿用本次运行已确认的偏好': '，沿用本次執行已確認的偏好',
        ' 个组': ' 組',
        '」批量调整 ': '」批次調整 ',
        '（可重复执行；操作 → 重置目录互换偏好 可清空重来）': '（可重複執行；操作 → 重設目錄互換偏好 可清空重來）',
        '检测到已恢复默认保留份：\n\n  该组当前保留：': '偵測到已恢復預設保留份：\n\n  該組當前保留：',
        '\n\n这一组此前按「': '\n\n這一組此前按「',
        '」批量调整过。\n是否把同样调整过的其它 ': '」批次調整過。\n是否把同樣調整過的其它 ',
        ' 个组也一并恢复？\n\n· 恢复 = 回到扫描时的默认保留份（路径最短）\n· 只影响这些组，其它手动标记保持不变': ' 個組也一併恢復？\n\n· 恢復 = 回到掃描時的預設保留份（路徑最短）\n· 只影響這些組，其它手動標記保持不變',
        '本次只恢复了这一组（其它组保持当前标记）': '本次只恢復了這一組（其它組保持當前標記）',
        ' 个组为默认保留份（撤销「': ' 個組為預設保留份（撤銷「',
        '已恢复 ': '已恢復 ',
        '清空本次运行累积的目录互换偏好与批量记录，不改动当前标记。': '清空本次執行累積的目錄互換偏好與批次記錄，不改動當前標記。',
        ' 条目录互换偏好，下次互换会重新询问': ' 條目錄互換偏好，下次互換會重新詢問',
        '已清空 ': '已清空 ',
        '当前没有目录互换偏好（本就每次都会询问）': '當前沒有目錄互換偏好（本就每次都會詢問）',
        '没有勾选任何文件。': '沒有勾選任何檔案。',
        ' 个文件都属于「整组被全选」的情况，已按安全设置全部保留。\n\n如需真的删空整组，请勾选左侧的「允许整组删空」。': ' 個檔案都屬於「整組被全選」的情況，已按安全設定全部保留。\n\n如需真的刪空整組，請勾選左側的「允許整組刪空」。',
        '选中的 ': '選中的 ',
        '⚠ 将永久删除 ': '⚠ 將永久刪除 ',
        '。\n\n不经过回收站，删除后无法还原！请确认列表无误。': '。\n\n不經過資源回收筒，刪除後無法還原！請確認清單無誤。',
        ' 个文件移入回收站，预计释放 ': ' 個檔案移入資源回收筒，預計釋放 ',
        '。\n\n文件不会被永久删除，可在回收站的「还原」中找回。': '。\n\n檔案不會被永久刪除，可在資源回收筒的「還原」中找回。',
        '即将把 ': '即將把 ',
        '\n\n安全保护：有 ': '\n\n安全保護：有 ',
        ' 个文件因所在组被整组勾选，已自动保留未删除（涉及 ': ' 個檔案因所在組被整組勾選，已自動保留未刪除（涉及 ',
        ' 个组）。': ' 個組）。',
        '\n\n⚠ 危险：以下组的所有副本都被勾选，删除后该组将一份不剩：\n': ' \n\n⚠ 危險：以下組的所有副本都被勾選，刪除後該組將一份不剩：\n',
        '\n\n确认继续？': ' \n\n確認繼續？',
        ' 个文件无法移入回收站。\n\n最常见原因：文件体积超过回收站容量上限（回收站默认约为磁盘\n空间的 5%~10%，数十 GB 的大文件经常放不下；本次最大 ': ' 個檔案無法移入資源回收筒。\n\n最常見原因：檔案體積超過資源回收筒容量上限（資源回收筒預設約為磁碟\n空間的 5%~10%，數十 GB 的大檔案經常放不下；本次最大 ',
        '）。\n也可能是文件被占用、权限不足或路径过长。\n\n—— 是（Yes）：永久删除这些文件，不可还原！\n—— 否（No）：跳过，保留这些文件（默认推荐）': '）。\n也可能是檔案被佔用、權限不足或路徑過長。\n\n—— 是（Yes）：永久刪除這些檔案，不可還原！\n—— 否（No）：跳過，保留這些檔案（預設建議）',
        ' 个失败': ' 個失敗',
        ' 个': ' 個',
        '，永久删除 ': '，永久刪除 ',
        ' 份': ' 份',
        '，另自动保留 ': '，另自動保留 ',
        '已永久删除 ': '已永久刪除 ',
        '（不可还原）。': '（不可還原）。',
        ' 个文件（回收站 ': ' 個檔案（資源回收筒 ',
        '已删除 ': '已刪除 ',
        '没有文件被删除。': '沒有檔案被刪除。',
        '原因未知': '原因未知',
        '\n\n提示：出现「权限不足」通常是文件所在目录的 NTFS 权限\n或文件所有者不属于当前账户。可关闭本程序后，\n右键 DupFinder.exe →「以管理员身份运行」再重试。': '\n\n提示：出現「權限不足」通常是檔案所在目錄的 NTFS 權限\n或檔案擁有者不屬於目前帳戶。可關閉本程式後，\n右鍵 DupFinder.exe →「以系統管理員身分執行」再重試。',
        ' 个文件删除失败，真实原因如下：\n\n': ' 個檔案刪除失敗，真實原因如下：\n\n',
        '大小(字节)': '大小(位元組)',
        '完整路径': '完整路徑',
        '文件名': '檔案名稱',
        '组号': '組號',
        '建议保留': '建議保留',
        '当前标记': '當前標記',
        '是': '是',
        '待删除': '待刪除',
        '还没有扫描结果可导出。': '還沒有掃描結果可匯出。',
        '保存扫描报告': '儲存掃描報告',
        'CSV 文件': 'CSV 檔案',
        '报告已导出：': '報告已匯出：',
        '报告已导出，是否打开所在文件夹？': '報告已匯出，是否開啟所在資料夾？',
        '导出失败：': '匯出失敗：',
        '已删': '已刪',
        '已将 ': '已將 ',
        '本工具针对 Windows 设计。': '本工具針對 Windows 設計。',
        '（扩展名不匹配跳过 ': '（副檔名不符跳過 ',
        ' 个  ·  ': ' 個  ·  ',
        '可释放 ': '可釋放 ',
        '删除 ': '刪除 ',
        '  原保留目录：': '  原保留目錄：',
        '  改为保留目录：': '  改為保留目錄：',
        '是否把「': '是否把「',
        '」批量套用到\n': '」批次套用到\n',
        '其它 ': '其它 ',
        ' 个同时含这两个目录的组？\n\n': ' 個同時含這兩個目錄的組？\n\n',
        '  该组当前保留：': '  該組當前保留：',
        '这一组此前按「': '這一組此前按「',
        '」批量调整过。\n': '」批次調整過。\n',
        '是否把同样调整过的其它 ': '是否把同樣調整過的其它 ',
        ' 个组也一并恢复？\n\n': ' 個組也一併恢復？\n\n',
        ' 个组为默认保留份': ' 個組為預設保留份',
        '（撤销「': '（撤銷「',
        ' 个文件都属于「整组被全选」的情况，': ' 個檔案都屬於「整組被全選」的情況，',
        '已按安全设置全部保留。\n\n如需真的删空整组，请勾选左侧的': '已按安全設定全部保留。\n\n如需真的刪空整組，請勾選左側的',
        '「允许整组删空」。': '「允許整組刪空」。',
        '不经过回收站，删除后无法还原！请确认列表无误。': '不經過資源回收筒，刪除後無法還原！請確認清單無誤。',
        '文件不会被永久删除，可在回收站的「还原」中找回。': '檔案不會被永久刪除，可在資源回收筒的「還原」中找回。',
        ' 个文件因所在组被整组勾选，': ' 個檔案因所在組被整組勾選，',
        '已自动保留未删除（涉及 ': '已自動保留未刪除（涉及 ',
        ' 个文件无法移入回收站。\n\n': ' 個檔案無法移入資源回收筒。\n\n',
        '最常见原因：文件体积超过回收站容量上限（回收站默认约为磁盘\n': '最常見原因：檔案體積超過資源回收筒容量上限（資源回收筒預設約為磁碟\n',
        '空间的 5%~10%，数十 GB 的大文件经常放不下；本次最大 ': '空間的 5%~10%，數十 GB 的大檔案經常放不下；本次最大 ',
        '）。\n也可能是文件被占用、权限不足或路径过长。\n\n': '）。\n也可能是檔案被佔用、權限不足或路徑過長。\n\n',
        '—— 是（Yes）：永久删除这些文件，不可还原！\n': '—— 是（Yes）：永久刪除這些檔案，不可還原！\n',
        '—— 否（No）：跳过，保留这些文件（默认推荐）': '—— 否（No）：跳過，保留這些檔案（預設建議）',
        '本地重复文件查找与清理工具，纯标准库实现。\n判重：大小 → 首尾指纹 → MD5 + SHA-256。\n删除走回收站；超大文件（超出回收站容量上限）\n无法入回收站时会明确询问是否永久删除。': '本機重複檔案搜尋與清理工具，純標準函式庫實作。\n判重：大小 → 首尾指紋 → MD5 + SHA-256。\n刪除走資源回收筒；超大檔案（超出回收筒容量上限）\n無法回收時會明確詢問是否永久刪除。',
        '检测到保留 / 删除互换：\n\n': '偵測到保留 / 刪除互換：\n\n',
        '· 只影响这两个目录下的文件，不含子目录\n· 每组仍只保留 1 份，其它目录的副本继续标删除\n· 选「否」不记账，下次互换仍会再次询问\n· 仅本次运行有效；随时可用\n  「操作 → 重置目录互换偏好」清空重来': '· 只影響這兩個目錄下的檔案，不含子目錄\n· 每組仍只保留 1 份，其它目錄的副本繼續標刪除\n· 選「否」不記帳，下次互換仍會再次詢問\n· 僅本次執行有效；隨時可用\n  「操作 → 重設目錄互換偏好」清空重來',
        '检测到已恢复默认保留份：\n\n': '偵測到已恢復預設保留份：\n\n',
        '· 恢复 = 回到扫描时的默认保留份（路径最短）\n· 只影响这些组，其它手动标记保持不变': '· 恢復 = 回到掃描時的預設保留份（路徑最短）\n· 只影響這些組，其它手動標記保持不變',
    },
    'en': {
        '保留': 'Keep',
        '删除': 'Delete',
        '保护': 'Protect',
        '全删!': 'Del All!',
        '文件正被其他程序占用': 'File is locked by another program',
        '权限不足': 'Permission denied',
        '文件不存在（可能已被删除）': 'File not found (possibly deleted)',
        '路径不存在': 'Path not found',
        '文件名或路径过长': 'Filename or path too long',
        '文件或目录损坏，无法读取': 'File or directory is corrupted',
        '仅保留 1 份': 'Keep only 1 copy',
        '每个目录各留一份': 'Keep one per folder',
        '路径最短': 'Shortest path',
        '最新修改': 'Newest first',
        '最早修改': 'Oldest first',
        '路径最深': 'Deepest path',
        '文件名最长': 'Longest filename',
        '文件已不存在（可能已被删除或移动）': 'File no longer exists (deleted or moved)',
        '路径过长，已打开所在目录（未能自动选中该文件）': 'Path too long; opened the folder instead',
        '打开目录失败：': 'Failed to open folder:',
        '已在资源管理器中定位该文件（未执行文件本身）': 'Located the file in Explorer (did not run it)',
        '打开失败：': 'Failed to open:',
        ' 个文件（扩展名不匹配跳过 ': ' files (skipped by extension: ',
        ' 个）': ' )',
        '正在遍历… 已发现 ': 'Scanning... found ',
        ' 个文件': ' files',
        '遍历完成，正在筛选候选…': 'Traversal done, filtering candidates...',
        '候选组 ': 'Candidate groups: ',
        '，开始核验…': ', verifying...',
        ' 组': ' groups',
        '核验中 ': 'Verifying ',
        ' — 重复文件查找器': ' — Duplicate File Finder',
        '开始扫描': 'Start Scan',
        '停止': 'Stop',
        '全部选中': 'Select All',
        '全部取消': 'Deselect All',
        '恢复默认': 'Reset',
        '导出 CSV': 'Export CSV',
        '删除到回收站': 'Delete to Recycle Bin',
        '尚未扫描': 'Not scanned yet',
        '就绪。请添加要扫描的目录。': 'Ready. Add a folder to scan.',
        '添加文件夹…': 'Add Folder...',
        '添加磁盘…': 'Add Drive...',
        '移除所选目录': 'Remove Selected Folder',
        '导出 CSV 报告…': 'Export CSV Report...',
        '退出': 'Exit',
        '文件': 'File',
        '操作': 'Actions',
        '视图': 'View',
        '帮助': 'Help',
        '使用说明': 'User Guide',
        '关于': 'About',
        '停止扫描': 'Stop Scan',
        '恢复默认标记': 'Reset Marks',
        '重置目录互换偏好': 'Reset Swap Preferences',
        '展开全部分区': 'Expand All Sections',
        '折叠全部分区': 'Collapse All Sections',
        '\n\n本地重复文件查找与清理工具，纯标准库实现。\n判重：大小 → 首尾指纹 → MD5 + SHA-256。\n删除走回收站；超大文件（超出回收站容量上限）\n无法入回收站时会明确询问是否永久删除。': 'Local duplicate file finder and cleaner, built with the standard library only.\nMatching: size → head/tail fingerprint → MD5 + SHA-256.\nDeletions go to the Recycle Bin; for files too large for the bin,\nyou will be explicitly asked whether to delete them permanently.',
        '基本流程：\n1. 左侧「扫描位置」添加要查重的目录或磁盘\n2. 「扫描选项」按需调整（默认内容相同模式 + 小文件 1KB~100MB）\n3. 底部「开始扫描」，完成后在右侧列表勾选要删除的副本\n4. 底部「删除」执行；未勾选的文件不会做任何操作\n\n扫描前设定扫描对象（v1.7）：\n· 「只扫描这些扩展名」：填入 .mkv,.mp4 等（留空=全部类型），\n  不匹配的文件在预筛阶段直接跳过，不读内容、不计哈希\n· 「扫描文件大小范围」：\n  - 小文件模式：双滑块设定区间，默认 1KB~100MB，每 5MB 一档；\n    两个圆点不能互相穿过，鲜绿线段即本次实际扫描的大小范围\n  - 自定义 ≥ XX MB：只扫不小于该值的大文件\n\n查看文件位置（安全模式，不执行文件）：\n· 双击任意文件行 = 打开所在文件夹并选中该文件\n· 右键 = 打开所在文件夹并选中 / 复制完整路径 / 复制文件名\n· 程序不会运行任何文件（.exe/.bat/.scr 同样只定位），\n  也不会调用播放器打开文件\n\n保留份互换（批量调整，v1.8）：\n· 默认每组按「路径最短」保留 1 份，其余标删除\n· 想把保留份换到另一个目录：把那组里要留的改为「保留」、\n  原保留份改为「删除」，两个方向谁先点都可以\n· 检测到这种成对互换后，会提示是否把「B 目录优先于 A 目录」\n  批量套用到其它同时含这两个目录的组（3 份以上的组同样适用）\n· 只匹配这两个目录下的直接文件，不含子目录；\n  只含其中一个目录的组不动，避免整组被删空\n· 偏好只在本次运行有效，关闭软件即失效，下次扫描重新判定\n· 可重复执行：选「否」不记账，下次互换仍会再问；再换一次\n  仍照常生效。想把批量结果全部撤回，把某组的保留份改回\n  默认那份即可（会问是否连带恢复其它组），或点\n  「操作 → 恢复默认标记」/「操作 → 重置目录互换偏好」\n\n判重与保留：\n· 判重：大小 → 首尾指纹 → MD5 + SHA-256 双重校验\n· 每组保留固定为「仅保留 1 份」：同组内容相同（文件名、MD5、\n  SHA-256 全一致）的文件只留 1 个，其余全部标记删除\n· 需要多留时，在结果列表里手动把该行改回「保留」\n\n扩展名面板（共享信息区）：\n· 扫描完成后自动勾选全部扩展名，勾选即整类标记删除\n· 下方蓝色信息区显示所选扩展名的 删除数/总数 与可释放容量\n· 勾选 1 类显示该类明细；勾选多类（如 .MKV + .TS）显示合计\n· 每行只显示扩展名，扩展名再多也不会挤占显示空间，可滚动查看\n\n安全机制：\n· .dll/.exe 等程序文件默认受保护，不参与批量删除\n· 整组被全选时会自动保住保留份（安全锁）\n· 「删除方式」可选回收站（可还原）或直接删除（不可还原）；\n  超大文件放不进回收站时会明确询问，失败原因会写明\n\n小技巧：\n· 同扩展名的行用相同淡彩底色标记，左侧面板色块与其对应\n· 扫描完成后会自动在程序目录生成当天的 CSV 备份': 'How to use:\n1. Use "Scan Locations" on the left to add folders or drives to check.\n2. Adjust "Scan Options" as needed (default: content match + small files 1KB-100MB).\n3. Click "Start Scan" at the bottom; when done, tick the copies to delete in the right list.\n4. Click "Delete" at the bottom; unticked files are left untouched.\n\nSet what to scan before scanning (v1.7):\n· "Only these extensions": enter .mkv,.mp4 etc. (blank = all types). Non-matching\n  files are skipped during pre-filtering without reading content or hashing.\n· "File size range":\n  - Small-file mode: two sliders set the range, default 1KB-100MB, in 5MB steps.\n    The two handles cannot cross; the bright green segment is the actual range.\n  - Custom >= XX MB: only scan files at least that large.\n\nLocate a file (safe mode, never runs files):\n· Double-click a file row = open its folder and select the file.\n· Right-click = open folder and select / copy full path / copy filename.\n· The program never runs any file (.exe/.bat/.scr are only located),\n  nor does it launch a player to open files.\n\nSwapping the kept copy (batch adjustment, v1.8):\n· By default each group keeps 1 copy by "shortest path"; the rest are marked delete.\n· To keep a copy in another folder, set that row to Keep and the original to Delete;\n  either direction can be clicked first.\n· Once such a paired swap is detected, it asks whether to apply "folder B before\n  folder A" to all other groups containing both folders (also works for 3+ copies).\n· Only direct files in those two folders are matched, not subfolders;\n  groups containing only one of them are left alone to avoid wiping a group.\n· The preference lasts only this run and is reset when the program closes.\n· It can be repeated: choosing No does not record it and you will be asked again.\n  To undo all batch results, set one group\'s kept copy back to the default\n  (it will ask whether to restore others too), or use Actions > Reset Marks /\n  Actions > Reset Swap Preferences.\n\nMatching and keeping:\n· Matching: size → head/tail fingerprint → MD5 + SHA-256 double check.\n· Each group always keeps exactly 1 copy: identical files (same name, MD5 and\n  SHA-256) keep 1, all others are marked for deletion.\n· To keep more, manually change that row back to Keep in the results list.\n\nExtension panel (shared info area):\n· After scanning, all extensions are auto-ticked; ticking marks the whole type for deletion.\n· The blue info area below shows deleted/total counts and releasable space.\n· Tick one type for its detail; tick several (e.g. .MKV + .TS) for a total.\n· Each row shows only the extension, so many types won\'t crowd the display; scroll to view.\n\nSafety:\n· Program files such as .dll/.exe are protected by default from batch deletion.\n· If a whole group is selected, the kept copy is auto-protected (safety lock).\n· "Delete mode" offers Recycle Bin (restorable) or direct delete (unrestorable);\n  you are asked explicitly when a large file won\'t fit in the bin.\n\nTips:\n· Rows of the same extension share a light background color, matching the panel swatch.\n· After scanning, a CSV backup for the day is created automatically in the program folder.',
        '永久删除': 'Delete Permanently',
        ' 个文件 · ': ' files · ',
        '已勾选 ': 'Selected ',
        '删除走回收站可还原': 'Recycle Bin (restorable)',
        '直接删除，不可还原': 'Direct delete (not restorable)',
        '扫描位置': 'Scan Locations',
        '添加文件夹': 'Add Folder',
        '添加磁盘': 'Add Drive',
        '移除': 'Remove',
        '扫描选项': 'Scan Options',
        '内容相同（推荐）—— 忽略文件名，可找出改名副本': 'Same content (recommended) - ignores filenames, finds renamed copies',
        '仅同名 + 同大小 —— 文件名也必须一致，扫描更快': 'Same name + size - filenames must also match, faster scan',
        '哈希核验：MD5 + SHA-256 双重校验': 'Hash check: MD5 + SHA-256 double verification',
        '跳过 Windows 系统目录': 'Skip Windows system folders',
        '只扫描这些扩展名（可选）': 'Only these extensions (optional)',
        '留空=全部类型；逗号分隔，如 .mkv,.mp4（不匹配的直接跳过）': 'Blank = all types; comma-separated, e.g. .mkv,.mp4 (non-matching are skipped)',
        '扫描文件大小范围': 'File size range',
        '小文件 1KB ~ 100MB（推荐）': 'Small files 1KB - 100MB (recommended)',
        '自定义 ≥': 'Custom >=',
        'MB（只扫不小于该值的大文件）': 'MB (only scan files at least this large)',
        '每组保留：仅保留 1 份': 'Keep per group: only 1 copy',
        '内容完全相同（MD5+SHA-256）只留 1 个；需多留请在列表手动改「保留」': 'Identical content (MD5+SHA-256): keep 1; to keep more, change a row to Keep',
        '删除方式': 'Delete mode',
        '回收站（可还原，默认）': 'Recycle Bin (restorable, default)',
        '直接删除（不可还原，跳过回收站）': 'Direct delete (unrestorable, skips Recycle Bin)',
        '允许整组删空（默认关闭：每组至少留 1 份）': 'Allow wiping a whole group (off by default: keep at least 1)',
        '按扩展名批量操作': 'Batch by Extension',
        '扫描完成后，此处会列出扫到的\n全部文件扩展名，勾选即整类删除，\n取消勾选即整类保留。': 'After scanning, all found extensions appear here. Tick to delete the whole type, untick to keep it.',
        '共享信息区：扫描完成后显示所选扩展名的\n文件数与占用容量': 'Shared info area: after scanning, shows file count and size for the selected extensions',
        '当前为「自定义下限」模式，滑块不生效': 'In "custom minimum" mode; sliders are inactive',
        '本次扫描区间：': 'Scan range: ',
        ' MB 一档）': ' MB steps)',
        '（每 ': ' (every ',
        '绿色线段即扫描范围：': 'The green segment is the scan range: ',
        '，区间外的文件一律跳过': ', files outside the range are skipped',
        '重复组 / 文件名': 'Duplicate Group / Filename',
        '所在目录': 'Folder',
        '大小': 'Size',
        '修改时间': 'Modified',
        '安全模式：不运行文件，仅定位': 'Safe mode: never runs files, only locates',
        '打开所在文件夹并选中该文件': 'Open folder and select the file',
        '复制完整路径': 'Copy Full Path',
        '复制文件名': 'Copy Filename',
        '选择要扫描的文件夹': 'Choose a folder to scan',
        '选择磁盘': 'Choose a Drive',
        '选择要扫描的磁盘：': 'Choose drives to scan:',
        '变更「每组保留」规则将按新规则重算全部组的保留/删除标记，\n你手动改过的标记会被覆盖。\n\n继续并重算？': 'Changing the "keep per group" rule will recalculate all groups\' keep/delete marks.\nYour manual changes will be overwritten.\n\nContinue and recalculate?',
        '」重算全部组的保留/删除标记（无需重新扫描）。': '" recalculated all groups\' keep/delete marks (no rescan needed).',
        '已按「': 'Applied "',
        '请先添加至少一个扫描目录。': 'Add at least one scan folder first.',
        '当前是「内容相同」模式：\n\n· 会找出文件名不同、但大小与内容一致的副本（即被改过名的文件）\n· 判重依据：文件大小 → 首尾指纹 → MD5 + SHA-256 双重校验\n· 因为不限文件名，候选文件会比「仅同名同大小」多，扫描稍慢\n\n此提示只显示一次。是否开始？': 'Currently in "Same content" mode:\n\n· Finds copies with different names but identical size and content (renamed files).\n· Matching: file size → head/tail fingerprint → MD5 + SHA-256 double check.\n· Since names are not limited, there are more candidates than "same name + size" and scanning is a bit slower.\n\nThis notice is shown once. Start now?',
        '扫描中…': 'Scanning...',
        '准备中…': 'Preparing...',
        '正在停止…': 'Stopping...',
        '扫描出错：\n': 'Scan error:\n',
        '已停止。': 'Stopped.',
        '扫描完成。': 'Scan complete.',
        '  ·  已自动备份：': '  ·  Auto-backed up: ',
        '组 ': 'Group ',
        ' 个文件  ·  ': ' files  ·  ',
        '  ·  保留 ': '  ·  Keep ',
        ' 份（每个目录一份）': ' copies (one per folder)',
        '(无)': '(none)',
        '删 ': 'Del ',
        '  ·  可释放 ': '  ·  Releasable ',
        '  ·  冗余文件 ': '  ·  Redundant files: ',
        ' 个  ·  可释放 ': '  ·  Releasable ',
        '重复组 ': 'Duplicate groups: ',
        '  ·  共扫描 ': '  ·  Scanned ',
        ' 个文件（': ' files (',
        '），耗时 ': '), took ',
        ' 个文件 · 预计释放 ': ' files · est. releasable ',
        '直接删除不可还原，请确认列表无误。': 'Direct deletion is permanent; please verify the list.',
        '删除走回收站，可随时还原。': 'Deletions go to the Recycle Bin and can be restored.',
        ' 个文件，预计释放 ': ' files, est. releasable ',
        '（程序文件）': '(program file)',
        ' 个 ': '  files',
        ' 文件标记为「': ' files marked "',
        '每组保留份由安全锁保护': 'Kept copy in each group is protected by safety lock',
        '该扩展名全部文件都不会删除': 'No file of this extension will be deleted',
        '未选择扩展名 —— 勾选上方任一扩展名即可整类标记删除': 'No extension selected - tick any extension above to mark the whole type for deletion',
        '  ·  删除 ': '  ·  Delete ',
        ' 个文件  ·  可释放 ': ' files  ·  Releasable ',
        '\n删除 ': ' \nDelete ',
        ' 类：': ' types: ',
        '已选 ': 'Selected ',
        '已复制完整路径：': 'Full path copied: ',
        '已复制文件名：': 'Filename copied: ',
        ' 优先于 ': ' before ',
        '已记录：': 'Recorded: ',
        '（暂无其它同结构组）': '(no other matching groups)',
        '检测到保留 / 删除互换：\n\n  原保留目录：': 'Detected a keep/delete swap:\n\n  Original keep folder: ',
        '\n  改为保留目录：': '\n  New keep folder: ',
        '\n\n是否把「': '\n\nApply "',
        '」批量套用到\n其它 ': '" to ',
        ' 个同时含这两个目录的组？\n\n· 只影响这两个目录下的文件，不含子目录\n· 每组仍只保留 1 份，其它目录的副本继续标删除\n· 选「否」不记账，下次互换仍会再次询问\n· 仅本次运行有效；随时可用\n  「操作 → 重置目录互换偏好」清空重来': " other groups containing both folders?\n\n· Only files directly in these two folders are affected, not subfolders.\n· Each group still keeps 1 copy; other folders' copies stay marked delete.\n· Choosing No does not record it; you will be asked again next time.\n· Valid only this run; use Actions > Reset Swap Preferences to clear.",
        '本次只调整了这一组（未批量套用；下次互换会再次询问）': 'Only this group was adjusted (not applied in batch; you will be asked again next time)',
        '，沿用本次运行已确认的偏好': ', reusing the preference confirmed this run',
        ' 个组': ' groups',
        '」批量调整 ': '" to  groups',
        '（可重复执行；操作 → 重置目录互换偏好 可清空重来）': '(can be repeated; Actions > Reset Swap Preferences clears it)',
        '检测到已恢复默认保留份：\n\n  该组当前保留：': 'Detected a return to the default kept copy:\n\n  Current keep in this group: ',
        '\n\n这一组此前按「': '\n\nThis group was previously adjusted by "',
        '」批量调整过。\n是否把同样调整过的其它 ': '" in batch. Restore the other ',
        ' 个组也一并恢复？\n\n· 恢复 = 回到扫描时的默认保留份（路径最短）\n· 只影响这些组，其它手动标记保持不变': ' groups as well?\n\n· Restore = back to the default kept copy from scanning (shortest path).\n· Only these groups are affected; other manual marks stay unchanged.',
        '本次只恢复了这一组（其它组保持当前标记）': 'Only this group was restored (others keep their current marks)',
        ' 个组为默认保留份（撤销「': ' groups back to the default keep (undo "',
        '已恢复 ': 'Restored ',
        '清空本次运行累积的目录互换偏好与批量记录，不改动当前标记。': 'Clear swap preferences and batch records accumulated this run, without changing current marks.',
        ' 条目录互换偏好，下次互换会重新询问': ' swap preferences; you will be asked again next time',
        '已清空 ': 'Cleared ',
        '当前没有目录互换偏好（本就每次都会询问）': 'No swap preferences (you are always asked anyway)',
        '没有勾选任何文件。': 'No files are selected.',
        ' 个文件都属于「整组被全选」的情况，已按安全设置全部保留。\n\n如需真的删空整组，请勾选左侧的「允许整组删空」。': ' files were in a "whole group selected" case and were all kept per the safety setting.\n\nTo really empty a group, tick "Allow wiping a whole group" on the left.',
        '选中的 ': 'Selected ',
        '⚠ 将永久删除 ': '⚠ Permanently delete ',
        '。\n\n不经过回收站，删除后无法还原！请确认列表无误。': '. This bypasses the Recycle Bin and cannot be undone! Please verify the list.',
        ' 个文件移入回收站，预计释放 ': ' files to the Recycle Bin, est. releasable ',
        '。\n\n文件不会被永久删除，可在回收站的「还原」中找回。': '. Files are not permanently deleted and can be restored from the Recycle Bin.',
        '即将把 ': 'Move ',
        '\n\n安全保护：有 ': '\n\nSafety: ',
        ' 个文件因所在组被整组勾选，已自动保留未删除（涉及 ': ' files were auto-kept because their group was fully selected (across ',
        ' 个组）。': ' groups).',
        '\n\n⚠ 危险：以下组的所有副本都被勾选，删除后该组将一份不剩：\n': ' \n\n⚠ Danger: all copies in the following groups are selected; they will be left empty:\n',
        '\n\n确认继续？': ' \n\nContinue?',
        ' 个文件无法移入回收站。\n\n最常见原因：文件体积超过回收站容量上限（回收站默认约为磁盘\n空间的 5%~10%，数十 GB 的大文件经常放不下；本次最大 ': " files could not be moved to the Recycle Bin.\n\nMost common cause: the files exceed the bin's capacity (the bin defaults to about\n5%-10% of the disk; files of tens of GB often do not fit; largest this time: ",
        '）。\n也可能是文件被占用、权限不足或路径过长。\n\n—— 是（Yes）：永久删除这些文件，不可还原！\n—— 否（No）：跳过，保留这些文件（默认推荐）': '). The files may also be locked, lack permissions, or have too long a path.\n\n- Yes: permanently delete these files (cannot be undone!).\n- No: skip and keep these files (recommended).',
        ' 个失败': ' failed',
        ' 个': ' ',
        '，永久删除 ': ', permanently deleted ',
        ' 份': ' copies',
        '，另自动保留 ': ',  auto-kept',
        '已永久删除 ': 'Permanently deleted ',
        '（不可还原）。': ' (cannot be undone).',
        ' 个文件（回收站 ': ' files (Recycle Bin ',
        '已删除 ': 'Deleted ',
        '没有文件被删除。': 'No files were deleted.',
        '原因未知': 'Unknown reason',
        '\n\n提示：出现「权限不足」通常是文件所在目录的 NTFS 权限\n或文件所有者不属于当前账户。可关闭本程序后，\n右键 DupFinder.exe →「以管理员身份运行」再重试。': '\n\nTip: "Permission denied" usually means the folder\'s NTFS permissions\nor that the file owner is not your account. Close this program, then\nright-click DupFinder.exe > "Run as administrator" and retry.',
        ' 个文件删除失败，真实原因如下：\n\n': ' files failed to delete; actual reasons:\n\n',
        '大小(字节)': 'Size (bytes)',
        '完整路径': 'Full Path',
        '文件名': 'Filename',
        '组号': 'Group',
        '建议保留': 'Suggested Keep',
        '当前标记': 'Current Mark',
        '是': 'Yes',
        '待删除': 'Pending Delete',
        '还没有扫描结果可导出。': 'No scan results to export.',
        '保存扫描报告': 'Save Scan Report',
        'CSV 文件': 'CSV files',
        '报告已导出：': 'Report exported: ',
        '报告已导出，是否打开所在文件夹？': 'Report exported. Open the containing folder?',
        '导出失败：': 'Export failed: ',
        '已删': 'Deleted',
        '已将 ': 'Marked ',
        '本工具针对 Windows 设计。': 'This tool is designed for Windows.',
        '（扩展名不匹配跳过 ': '(skipped by extension: ',
        ' 个  ·  ': '  ·  ',
        '可释放 ': 'releasable ',
        '删除 ': 'delete ',
        '  原保留目录：': '  Original keep folder: ',
        '  改为保留目录：': '  New keep folder: ',
        '是否把「': 'Apply "',
        '」批量套用到\n': '" to ',
        '其它 ': ' ',
        ' 个同时含这两个目录的组？\n\n': ' groups containing both folders?\n\n',
        '  该组当前保留：': '  Current keep in this group: ',
        '这一组此前按「': 'This group was adjusted by "',
        '」批量调整过。\n': '" in batch. ',
        '是否把同样调整过的其它 ': 'Restore the other ',
        ' 个组也一并恢复？\n\n': ' groups as well?\n\n',
        ' 个组为默认保留份': ' groups to the default keep',
        '（撤销「': ' (undo "',
        ' 个文件都属于「整组被全选」的情况，': ' files were in a "whole group selected" case, ',
        '已按安全设置全部保留。\n\n如需真的删空整组，请勾选左侧的': ' all kept per the safety setting.\n\nTo really empty a group, tick ',
        '「允许整组删空」。': '"Allow wiping a whole group".',
        '不经过回收站，删除后无法还原！请确认列表无误。': 'This bypasses the Recycle Bin and cannot be undone! Verify the list.',
        '文件不会被永久删除，可在回收站的「还原」中找回。': 'Files are not permanently deleted and can be restored from the Recycle Bin.',
        ' 个文件因所在组被整组勾选，': ' files were auto-kept because their group was fully selected (',
        '已自动保留未删除（涉及 ': 'across ',
        ' 个文件无法移入回收站。\n\n': ' files could not be moved to the Recycle Bin.\n\n',
        '最常见原因：文件体积超过回收站容量上限（回收站默认约为磁盘\n': 'Most common cause: files exceed the bin capacity (the bin defaults to about\n',
        '空间的 5%~10%，数十 GB 的大文件经常放不下；本次最大 ': '5%-10% of the disk; files of tens of GB often do not fit; largest this time: ',
        '）。\n也可能是文件被占用、权限不足或路径过长。\n\n': '). Files may also be locked, lack permissions, or have too long a path.\n\n',
        '—— 是（Yes）：永久删除这些文件，不可还原！\n': '- Yes: permanently delete these files (cannot be undone!)\n',
        '—— 否（No）：跳过，保留这些文件（默认推荐）': '- No: skip and keep these files (recommended)',
        '本地重复文件查找与清理工具，纯标准库实现。\n判重：大小 → 首尾指纹 → MD5 + SHA-256。\n删除走回收站；超大文件（超出回收站容量上限）\n无法入回收站时会明确询问是否永久删除。': 'Local duplicate file finder and cleaner, built with the standard library only.\nMatching: size → head/tail fingerprint → MD5 + SHA-256.\nDeletions go to the Recycle Bin; for files too large for the bin,\nyou will be explicitly asked whether to delete them permanently.',
        '检测到保留 / 删除互换：\n\n': 'Detected a keep/delete swap:/n/n',
        '· 只影响这两个目录下的文件，不含子目录\n· 每组仍只保留 1 份，其它目录的副本继续标删除\n· 选「否」不记账，下次互换仍会再次询问\n· 仅本次运行有效；随时可用\n  「操作 → 重置目录互换偏好」清空重来': "· Only files directly in these two folders are affected, not subfolders.\n· Each group still keeps 1 copy; other folders' copies stay marked delete.\n· Choosing No does not record it; you will be asked again next time.\n· Valid only this run; use Actions > Reset Swap Preferences to clear.",
        '检测到已恢复默认保留份：\n\n': 'Detected a return to the default kept copy:/n/n',
        '· 恢复 = 回到扫描时的默认保留份（路径最短）\n· 只影响这些组，其它手动标记保持不变': '· Restore = back to the default kept copy from scanning (shortest path).\n· Only these groups are affected; other manual marks stay unchanged.',
    },
    'ja': {
        '保留': '保持',
        '删除': '削除',
        '保护': '保護',
        '全删!': '全削除!',
        '文件正被其他程序占用': 'ファイルが他のプログラムで使用中です',
        '权限不足': '権限が不足しています',
        '文件不存在（可能已被删除）': 'ファイルが存在しません（削除された可能性があります）',
        '路径不存在': 'パスが存在しません',
        '文件名或路径过长': 'ファイル名またはパスが長すぎます',
        '文件或目录损坏，无法读取': 'ファイルまたはディレクトリが破損しています',
        '仅保留 1 份': '1 件のみ保持',
        '每个目录各留一份': 'フォルダごとに 1 件保持',
        '路径最短': '最短パス',
        '最新修改': '新しい順',
        '最早修改': '古い順',
        '路径最深': '最深パス',
        '文件名最长': '最長ファイル名',
        '文件已不存在（可能已被删除或移动）': 'ファイルが存在しません（削除または移動された可能性があります）',
        '路径过长，已打开所在目录（未能自动选中该文件）': 'パスが長すぎるため、フォルダを開きました（ファイルは自動選択できませんでした）',
        '打开目录失败：': 'フォルダを開けませんでした：',
        '已在资源管理器中定位该文件（未执行文件本身）': 'エクスプローラーでファイルを定位しました（ファイルは実行していません）',
        '打开失败：': '開けませんでした：',
        ' 个文件（扩展名不匹配跳过 ': ' 件のファイル（拡張子不一致でスキップ ',
        ' 个）': ' 件）',
        '正在遍历… 已发现 ': '走査中…  件を検出',
        ' 个文件': ' 件のファイル',
        '遍历完成，正在筛选候选…': '走査完了、候補を選別中…',
        '候选组 ': '候補グループ ',
        '，开始核验…': '、検証開始…',
        ' 组': ' グループ',
        '核验中 ': '検証中 ',
        ' — 重复文件查找器': ' — 重複ファイル検出ツール',
        '开始扫描': 'スキャン開始',
        '停止': '停止',
        '全部选中': 'すべて選択',
        '全部取消': 'すべて解除',
        '恢复默认': 'デフォルトに戻す',
        '导出 CSV': 'CSV を書き出す',
        '删除到回收站': 'ごみ箱に移動',
        '尚未扫描': '未スキャン',
        '就绪。请添加要扫描的目录。': '準備完了。スキャンするフォルダを追加してください。',
        '添加文件夹…': 'フォルダを追加…',
        '添加磁盘…': 'ドライブを追加…',
        '移除所选目录': '選択したフォルダを削除',
        '导出 CSV 报告…': 'CSV レポートを書き出す…',
        '退出': '終了',
        '文件': 'ファイル',
        '操作': '操作',
        '视图': '表示',
        '帮助': 'ヘルプ',
        '使用说明': '使い方',
        '关于': 'バージョン情報',
        '停止扫描': 'スキャン停止',
        '恢复默认标记': 'マークをリセット',
        '重置目录互换偏好': 'フォルダ入替設定をリセット',
        '展开全部分区': 'すべて展開',
        '折叠全部分区': 'すべて折りたたむ',
        '\n\n本地重复文件查找与清理工具，纯标准库实现。\n判重：大小 → 首尾指纹 → MD5 + SHA-256。\n删除走回收站；超大文件（超出回收站容量上限）\n无法入回收站时会明确询问是否永久删除。': 'ローカルな重複ファイル検索・削除ツールです。標準ライブラリのみで動作します。\n判定：サイズ → 先頭/末尾フィンガープリント → MD5 + SHA-256。\n削除はごみ箱に移動します。ごみ箱に入らない巨大ファイルは、\n永久削除するかどうかを明示的に確認します。',
        '基本流程：\n1. 左侧「扫描位置」添加要查重的目录或磁盘\n2. 「扫描选项」按需调整（默认内容相同模式 + 小文件 1KB~100MB）\n3. 底部「开始扫描」，完成后在右侧列表勾选要删除的副本\n4. 底部「删除」执行；未勾选的文件不会做任何操作\n\n扫描前设定扫描对象（v1.7）：\n· 「只扫描这些扩展名」：填入 .mkv,.mp4 等（留空=全部类型），\n  不匹配的文件在预筛阶段直接跳过，不读内容、不计哈希\n· 「扫描文件大小范围」：\n  - 小文件模式：双滑块设定区间，默认 1KB~100MB，每 5MB 一档；\n    两个圆点不能互相穿过，鲜绿线段即本次实际扫描的大小范围\n  - 自定义 ≥ XX MB：只扫不小于该值的大文件\n\n查看文件位置（安全模式，不执行文件）：\n· 双击任意文件行 = 打开所在文件夹并选中该文件\n· 右键 = 打开所在文件夹并选中 / 复制完整路径 / 复制文件名\n· 程序不会运行任何文件（.exe/.bat/.scr 同样只定位），\n  也不会调用播放器打开文件\n\n保留份互换（批量调整，v1.8）：\n· 默认每组按「路径最短」保留 1 份，其余标删除\n· 想把保留份换到另一个目录：把那组里要留的改为「保留」、\n  原保留份改为「删除」，两个方向谁先点都可以\n· 检测到这种成对互换后，会提示是否把「B 目录优先于 A 目录」\n  批量套用到其它同时含这两个目录的组（3 份以上的组同样适用）\n· 只匹配这两个目录下的直接文件，不含子目录；\n  只含其中一个目录的组不动，避免整组被删空\n· 偏好只在本次运行有效，关闭软件即失效，下次扫描重新判定\n· 可重复执行：选「否」不记账，下次互换仍会再问；再换一次\n  仍照常生效。想把批量结果全部撤回，把某组的保留份改回\n  默认那份即可（会问是否连带恢复其它组），或点\n  「操作 → 恢复默认标记」/「操作 → 重置目录互换偏好」\n\n判重与保留：\n· 判重：大小 → 首尾指纹 → MD5 + SHA-256 双重校验\n· 每组保留固定为「仅保留 1 份」：同组内容相同（文件名、MD5、\n  SHA-256 全一致）的文件只留 1 个，其余全部标记删除\n· 需要多留时，在结果列表里手动把该行改回「保留」\n\n扩展名面板（共享信息区）：\n· 扫描完成后自动勾选全部扩展名，勾选即整类标记删除\n· 下方蓝色信息区显示所选扩展名的 删除数/总数 与可释放容量\n· 勾选 1 类显示该类明细；勾选多类（如 .MKV + .TS）显示合计\n· 每行只显示扩展名，扩展名再多也不会挤占显示空间，可滚动查看\n\n安全机制：\n· .dll/.exe 等程序文件默认受保护，不参与批量删除\n· 整组被全选时会自动保住保留份（安全锁）\n· 「删除方式」可选回收站（可还原）或直接删除（不可还原）；\n  超大文件放不进回收站时会明确询问，失败原因会写明\n\n小技巧：\n· 同扩展名的行用相同淡彩底色标记，左侧面板色块与其对应\n· 扫描完成后会自动在程序目录生成当天的 CSV 备份': '|使い方：\n1. 左側の「スキャン場所」で検査するフォルダやドライブを追加します。\n2. 「スキャンオプション」を必要に応じて調整します（既定：内容一致＋小さいファイル 1KB〜100MB）。\n3. 下部の「スキャン開始」を押し、完了後に右側のリストで削除する複製にチェックを入れます。\n4. 下部の「削除」で実行します。チェックしていないファイルは何も変更されません。\n\nスキャン前に対象を設定（v1.7）：\n· 「これらの拡張子のみ」：.mkv,.mp4 などを入力（空欄＝すべて）。一致しないファイルは\n  前段階でスキップされ、内容読み取りやハッシュ計算も行われません。\n· 「ファイルサイズ範囲」：\n  - 小さいファイル モード：2 つのスライダーで範囲を設定、既定 1KB〜100MB、5MB 刻み。\n    2 つのつまみは交差できず、緑の線分が実際のスキャン範囲です。\n  - 自定义 ≥ XX MB：その値以上の大きなファイルのみスキャン。\n\nファイルの場所を表示（安全モード、ファイルは実行しません）：\n· ファイル行をダブルクリック = フォルダを開いてファイルを選択。\n· 右クリック = フォルダを開いて選択 / フルパスをコピー / ファイル名をコピー。\n· .exe/.bat/.scr も含め、ファイルは一切実行しません（場所を表示するだけ）。\n  プレイヤーでファイルを開くこともありません。\n\n保持する複製の入れ替え（一括調整、v1.8）：\n· 既定では各グループは「最短パス」で 1 件を保持し、他は削除印が付きます。\n· 保持を別フォルダに移すには、残したい行を「保持」、元を「削除」に変更します。\n  どちらを先に押しても構いません。\n· こうした対の入れ替えを検出すると、「B フォルダを A より優先」を両方の\n  フォルダを含む他のグループへ一括適用するか確認します（3 件以上も可）。\n· 対象はこれら 2 フォルダ直下のファイルのみで、サブフォルダは含みません。\n  片方だけのグループは変更せず、グループが空になるのを防ぎます。\n· 設定は今回の起動中のみ有効で、終了するとリセットされます。\n· 繰り返し実行できます。「いいえ」でも記録されず、次回も再度確認します。\n  一括結果をすべて取り消すには、あるグループの保持を既定に戻すか（他も\n  復元するか確認されます）、「操作 → マークをリセット」／\n  「操作 → フォルダ入替設定をリセット」を押してください。\n\n判定と保持：\n· 判定：サイズ → 先頭/末尾フィンガープリント → MD5 + SHA-256 二重検証。\n· 各グループは常に 1 件のみ保持：同一内容（名前・MD5・SHA-256 が一致）の\n  ファイルは 1 件だけ残し、他はすべて削除印を付けます。\n· 複数残したい場合は、結果リストでその行を手動で「保持」に戻してください。\n\n拡張子パネル（共有情報エリア）：\n· スキャン後、すべての拡張子が自動チェックされ、チェックでその種類を一括削除印にします。\n· 下の青い情報エリアに、選択した拡張子の削除数/総数と解放可能容量を表示します。\n· 1 種類で明細、複数（例 .MKV + .TS）で合計を表示します。\n· 各行は拡張子のみを表示するので、種類が多くても場所を取らず、スクロールで確認できます。\n\n安全機能：\n· .dll/.exe などのプログラムファイルは既定で保護され、一括削除されません。\n· グループがすべて選択された場合、保持分は自動的に守られます（安全ロック）。\n· 「削除モード」はごみ箱（復元可）か直接削除（復元不可）を選べます。\n  ごみ箱に入らない巨大ファイルは明示的に確認し、失敗理由も表示します。\n\nヒント：\n· 同じ拡張子の行は同じ淡い背景色で表示され、左パネルの色見本と対応します。\n· スキャン後、当日の CSV バックアップがプログラムフォルダに自動生成されます。',
        '永久删除': '完全に削除',
        ' 个文件 · ': ' 件のファイル · ',
        '已勾选 ': ' 件を選択',
        '删除走回收站可还原': 'ごみ箱へ移動（復元可）',
        '直接删除，不可还原': '直接削除（復元不可）',
        '扫描位置': 'スキャン場所',
        '添加文件夹': 'フォルダを追加',
        '添加磁盘': 'ドライブを追加',
        '移除': '削除',
        '扫描选项': 'スキャンオプション',
        '内容相同（推荐）—— 忽略文件名，可找出改名副本': '内容が同一（推奨）— ファイル名を無視し、名前変更された複製も検出',
        '仅同名 + 同大小 —— 文件名也必须一致，扫描更快': '同名＋同サイズ — ファイル名も一致が必要、高速',
        '哈希核验：MD5 + SHA-256 双重校验': 'ハッシュ検証：MD5 + SHA-256 二重チェック',
        '跳过 Windows 系统目录': 'Windows システムフォルダをスキップ',
        '只扫描这些扩展名（可选）': 'これらの拡張子のみ（任意）',
        '留空=全部类型；逗号分隔，如 .mkv,.mp4（不匹配的直接跳过）': '空欄＝すべての種類。カンマ区切り（例 .mkv,.mp4）、一致しないものはスキップ',
        '扫描文件大小范围': 'ファイルサイズ範囲',
        '小文件 1KB ~ 100MB（推荐）': '小さいファイル 1KB〜100MB（推奨）',
        '自定义 ≥': 'カスタム ≥',
        'MB（只扫不小于该值的大文件）': 'MB（この値以上の大きなファイルのみ）',
        '每组保留：仅保留 1 份': 'グループごとの保持：1 件のみ',
        '内容完全相同（MD5+SHA-256）只留 1 个；需多留请在列表手动改「保留」': '内容が同一（MD5+SHA-256）なら 1 件のみ保持。増やす場合はリストで手動で「保持」に変更',
        '删除方式': '削除モード',
        '回收站（可还原，默认）': 'ごみ箱（復元可、既定）',
        '直接删除（不可还原，跳过回收站）': '直接削除（復元不可、ごみ箱をスキップ）',
        '允许整组删空（默认关闭：每组至少留 1 份）': 'グループ全体の削除を許可（既定オフ：最低 1 件は保持）',
        '按扩展名批量操作': '拡張子ごとに一括操作',
        '扫描完成后，此处会列出扫到的\n全部文件扩展名，勾选即整类删除，\n取消勾选即整类保留。': '|スキャン完了後、検出されたすべての拡張子がここに表示されます。チェックでその種類を一括削除、解除で一括保持します。',
        '共享信息区：扫描完成后显示所选扩展名的\n文件数与占用容量': '共有情報エリア：スキャン完了後、選択した拡張子のファイル数と使用容量を表示',
        '当前为「自定义下限」模式，滑块不生效': '「カスタム下限」モード中はスライダーは無効です',
        '本次扫描区间：': 'スキャン範囲：',
        ' MB 一档）': ' MB 刻み）',
        '（每 ': '（',
        '绿色线段即扫描范围：': '緑の線分がスキャン範囲です：',
        '，区间外的文件一律跳过': '、範囲外のファイルはすべてスキップ',
        '重复组 / 文件名': '重複グループ / ファイル名',
        '所在目录': 'フォルダ',
        '大小': 'サイズ',
        '修改时间': '更新日時',
        '安全模式：不运行文件，仅定位': '安全モード：ファイルは実行せず、場所のみ表示',
        '打开所在文件夹并选中该文件': 'フォルダを開いてファイルを選択',
        '复制完整路径': 'フルパスをコピー',
        '复制文件名': 'ファイル名をコピー',
        '选择要扫描的文件夹': 'スキャンするフォルダを選択',
        '选择磁盘': 'ドライブを選択',
        '选择要扫描的磁盘：': 'スキャンするドライブを選択：',
        '变更「每组保留」规则将按新规则重算全部组的保留/删除标记，\n你手动改过的标记会被覆盖。\n\n继续并重算？': '「グループごとの保持」ルールを変更すると、すべてのグループの保持/削除印が再計算されます。\n手動で変更した印は上書きされます。\n\n続けて再計算しますか？',
        '」重算全部组的保留/删除标记（无需重新扫描）。': '」すべてのグループの保持/削除印を再計算しました（再スキャン不要）。',
        '已按「': '「 に従って',
        '请先添加至少一个扫描目录。': 'まずスキャンするフォルダを 1 つ以上追加してください。',
        '当前是「内容相同」模式：\n\n· 会找出文件名不同、但大小与内容一致的副本（即被改过名的文件）\n· 判重依据：文件大小 → 首尾指纹 → MD5 + SHA-256 双重校验\n· 因为不限文件名，候选文件会比「仅同名同大小」多，扫描稍慢\n\n此提示只显示一次。是否开始？': '現在は「内容が同一」モードです：\n\n· ファイル名が異なり、サイズと内容が同じ複製（名前変更されたファイル）を検出します。\n· 判定：ファイルサイズ → 先頭/末尾フィンガープリント → MD5 + SHA-256 二重検証。\n· ファイル名を限定しないため、「同名＋同サイズ」より候補が多く、少し遅くなります。\n\nこの通知は一度だけ表示されます。開始しますか？',
        '扫描中…': 'スキャン中…',
        '准备中…': '準備中…',
        '正在停止…': '停止中…',
        '扫描出错：\n': 'スキャンエラー：\n',
        '已停止。': '停止しました。',
        '扫描完成。': 'スキャン完了。',
        '  ·  已自动备份：': '  ·  自動バックアップ：',
        '组 ': 'グループ ',
        ' 个文件  ·  ': ' 件のファイル  ·  ',
        '  ·  保留 ': '  ·  保持 ',
        ' 份（每个目录一份）': ' 件（フォルダごとに 1 件）',
        '(无)': '（なし）',
        '删 ': '削除 ',
        '  ·  可释放 ': '  ·  解放可能 ',
        '  ·  冗余文件 ': '  ·  冗長ファイル ',
        ' 个  ·  可释放 ': ' 件  ·  解放可能 ',
        '重复组 ': '重複グループ ',
        '  ·  共扫描 ': '  ·  スキャン ',
        ' 个文件（': ' 件のファイル（',
        '），耗时 ': '）、所要時間 ',
        ' 个文件 · 预计释放 ': ' 件のファイル · 解放見込み ',
        '直接删除不可还原，请确认列表无误。': '直接削除は復元できません。リストを確認してください。',
        '删除走回收站，可随时还原。': 'ごみ箱に移動するので、いつでも復元できます。',
        ' 个文件，预计释放 ': ' 件のファイル、解放見込み ',
        '（程序文件）': '（プログラムファイル）',
        ' 个 ': '  件',
        ' 文件标记为「': ' 件のファイルを「 に設定',
        '每组保留份由安全锁保护': '各グループの保持分は安全ロックで保護',
        '该扩展名全部文件都不会删除': 'この拡張子のファイルは一切削除されません',
        '未选择扩展名 —— 勾选上方任一扩展名即可整类标记删除': '拡張子が未選択 — 上のいずれかをチェックするとその種類を一括削除印にします',
        '  ·  删除 ': '  ·  削除 ',
        ' 个文件  ·  可释放 ': ' 件のファイル  ·  解放可能 ',
        '\n删除 ': ' \n削除 ',
        ' 类：': ' 種類：',
        '已选 ': '選択中 ',
        '已复制完整路径：': 'フルパスをコピーしました：',
        '已复制文件名：': 'ファイル名をコピーしました：',
        ' 优先于 ': ' を  より優先',
        '已记录：': '記録しました：',
        '（暂无其它同结构组）': '（他の同構造グループはありません）',
        '检测到保留 / 删除互换：\n\n  原保留目录：': '保持/削除の入れ替えを検出：\n\n  元の保持フォルダ：',
        '\n  改为保留目录：': '\n  新しい保持フォルダ：',
        '\n\n是否把「': '\n\n「 を',
        '」批量套用到\n其它 ': ' を他の  個のグループに一括適用しますか？',
        ' 个同时含这两个目录的组？\n\n· 只影响这两个目录下的文件，不含子目录\n· 每组仍只保留 1 份，其它目录的副本继续标删除\n· 选「否」不记账，下次互换仍会再次询问\n· 仅本次运行有效；随时可用\n  「操作 → 重置目录互换偏好」清空重来': '| 件のグループに一括適用しますか？\n\n· 対象はこれら 2 フォルダ直下のファイルのみ（サブフォルダは不含）\n· 各グループは 1 件のみ保持、他フォルダの複製は削除印のまま\n· 「いいえ」では記録されず、次回も再度確認します\n· 今回の起動中のみ有効。「操作 → フォルダ入替設定をリセット」でクリア',
        '本次只调整了这一组（未批量套用；下次互换会再次询问）': 'このグループのみ調整しました（一括適用せず、次回も再度確認します）',
        '，沿用本次运行已确认的偏好': '、今回確認した設定を使用',
        ' 个组': ' グループ',
        '」批量调整 ': ' を  グループに一括調整',
        '（可重复执行；操作 → 重置目录互换偏好 可清空重来）': '（繰り返し実行可。「操作 → フォルダ入替設定をリセット」でクリア可能）',
        '检测到已恢复默认保留份：\n\n  该组当前保留：': '既定の保持分に戻ったことを検出：\n\n  現在の保持：',
        '\n\n这一组此前按「': '\n\nこのグループは以前「 に従って調整されました',
        '」批量调整过。\n是否把同样调整过的其它 ': '」一括調整されました。同じく調整した他の  件を復元しますか？',
        ' 个组也一并恢复？\n\n· 恢复 = 回到扫描时的默认保留份（路径最短）\n· 只影响这些组，其它手动标记保持不变': ' 件も復元しますか？\n\n· 復元＝スキャン時の既定（最短パス）に戻す\n· 対象はこれらのグループのみ、他の手動マークは維持',
        '本次只恢复了这一组（其它组保持当前标记）': 'このグループのみ復元しました（他は現在のマークを維持）',
        ' 个组为默认保留份（撤销「': ' グループを既定の保持分に戻しました（「 を取り消し',
        '已恢复 ': '復元しました ',
        '清空本次运行累积的目录互换偏好与批量记录，不改动当前标记。': '今回の実行中に溜まったフォルダ入替設定と一括記録をクリアします。現在のマークは変更しません。',
        ' 条目录互换偏好，下次互换会重新询问': ' 件のフォルダ入替設定をクリアしました。次回は再度確認します',
        '已清空 ': 'クリアしました ',
        '当前没有目录互换偏好（本就每次都会询问）': 'フォルダ入替設定はありません（常に確認します）',
        '没有勾选任何文件。': '選択されているファイルがありません。',
        ' 个文件都属于「整组被全选」的情况，已按安全设置全部保留。\n\n如需真的删空整组，请勾选左侧的「允许整组删空」。': '| 件のファイルは「グループ全体が選択」されたため、安全設定で保持されました。\n\n本当にグループを空にするには、左側の「グループ全体の削除を許可」をチェックしてください。',
        '选中的 ': '選択中の ',
        '⚠ 将永久删除 ': '⚠  件を完全に削除します',
        '。\n\n不经过回收站，删除后无法还原！请确认列表无误。': '。ごみ箱を通らず、削除後は復元できません！リストを確認してください。',
        ' 个文件移入回收站，预计释放 ': ' 件のファイルをごみ箱に移動、解放見込み ',
        '。\n\n文件不会被永久删除，可在回收站的「还原」中找回。': '。ファイルは完全には削除されず、ごみ箱の「復元」で戻せます。',
        '即将把 ': ' 件を',
        '\n\n安全保护：有 ': '\n\n安全保護： 件が',
        ' 个文件因所在组被整组勾选，已自动保留未删除（涉及 ': ' 件はグループ全体が選択されたため自動保持されました（ グループにわたります）',
        ' 个组）。': '）。',
        '\n\n⚠ 危险：以下组的所有副本都被勾选，删除后该组将一份不剩：\n': ' \n\n⚠ 危険：以下のグループはすべての複製が選択されており、削除後は 1 件も残りません：\n',
        '\n\n确认继续？': ' \n\n続けますか？',
        ' 个文件无法移入回收站。\n\n最常见原因：文件体积超过回收站容量上限（回收站默认约为磁盘\n空间的 5%~10%，数十 GB 的大文件经常放不下；本次最大 ': ' 件のファイルをごみ箱に移動できませんでした。\n\n最も多い原因：ファイルがごみ箱の容量上限を超えたことです（ごみ箱は既定で\nディスク容量の約 5〜10%。数十 GB のファイルは入らないことがあります。今回の最大：',
        '）。\n也可能是文件被占用、权限不足或路径过长。\n\n—— 是（Yes）：永久删除这些文件，不可还原！\n—— 否（No）：跳过，保留这些文件（默认推荐）': '）。ファイルが使用中、権限不足、パスが長すぎる場合もあります。\n\n—— はい（Yes）：これらのファイルを完全に削除します（復元不可）\n—— いいえ（No）：スキップして保持します（推奨）',
        ' 个失败': ' 件失敗',
        ' 个': ' 件',
        '，永久删除 ': '、完全削除 ',
        ' 份': ' 件',
        '，另自动保留 ': '、自動保持 ',
        '已永久删除 ': '完全に削除しました ',
        '（不可还原）。': '（復元不可）。',
        ' 个文件（回收站 ': ' 件のファイル（ごみ箱 ',
        '已删除 ': '削除しました ',
        '没有文件被删除。': '削除されたファイルはありません。',
        '原因未知': '理由不明',
        '\n\n提示：出现「权限不足」通常是文件所在目录的 NTFS 权限\n或文件所有者不属于当前账户。可关闭本程序后，\n右键 DupFinder.exe →「以管理员身份运行」再重试。': '\n\nヒント：「権限が不足しています」は、フォルダの NTFS 権限や、\nファイルの所有者が現在のアカウントでないことが原因です。\nプログラムを閉じ、DupFinder.exe を右クリックして\n「管理者として実行」を選んで再試行してください。',
        ' 个文件删除失败，真实原因如下：\n\n': ' 件のファイルの削除に失敗しました。実際の理由：\n\n',
        '大小(字节)': 'サイズ（バイト）',
        '完整路径': 'フルパス',
        '文件名': 'ファイル名',
        '组号': 'グループ',
        '建议保留': '保持推奨',
        '当前标记': '現在のマーク',
        '是': 'はい',
        '待删除': '削除予定',
        '还没有扫描结果可导出。': '書き出すスキャン結果がありません。',
        '保存扫描报告': 'スキャンレポートを保存',
        'CSV 文件': 'CSV ファイル',
        '报告已导出：': 'レポートを書き出しました：',
        '报告已导出，是否打开所在文件夹？': 'レポートを書き出しました。フォルダを開きますか？',
        '导出失败：': '書き出しに失敗しました：',
        '已删': '削除済み',
        '已将 ': ' 件の',
        '本工具针对 Windows 设计。': 'このツールは Windows 向けです。',
        '（扩展名不匹配跳过 ': '（拡張子不一致でスキップ ',
        ' 个  ·  ': ' 件  ·  ',
        '可释放 ': '解放可能 ',
        '删除 ': '削除 ',
        '  原保留目录：': '  元の保持フォルダ：',
        '  改为保留目录：': '  新しい保持フォルダ：',
        '是否把「': '「',
        '」批量套用到\n': '」を他の ',
        '其它 ': '他の ',
        ' 个同时含这两个目录的组？\n\n': ' 件のグループに一括適用しますか？\n\n',
        '  该组当前保留：': '  現在の保持：',
        '这一组此前按「': 'このグループは以前「',
        '」批量调整过。\n': '」に従って調整されました。\n',
        '是否把同样调整过的其它 ': '同じく調整した他の ',
        ' 个组也一并恢复？\n\n': ' 件も復元しますか？\n\n',
        ' 个组为默认保留份': ' グループを既定の保持分に',
        '（撤销「': '（「',
        ' 个文件都属于「整组被全选」的情况，': ' 件のファイルは「グループ全体が選択」され、',
        '已按安全设置全部保留。\n\n如需真的删空整组，请勾选左侧的': ' 安全設定で保持しました。\n\n本当に空にするには左側の',
        '「允许整组删空」。': '「グループ全体の削除を許可」。',
        '不经过回收站，删除后无法还原！请确认列表无误。': 'ごみ箱を通らず復元できません！リストを確認してください。',
        '文件不会被永久删除，可在回收站的「还原」中找回。': 'ファイルは完全削除されず、ごみ箱の「復元」で戻せます。',
        ' 个文件因所在组被整组勾选，': ' 件はグループ全体が選択されたため自動保持（',
        '已自动保留未删除（涉及 ': '対象 ',
        ' 个文件无法移入回收站。\n\n': ' 件のファイルをごみ箱に移動できませんでした。\n\n',
        '最常见原因：文件体积超过回收站容量上限（回收站默认约为磁盘\n': '最も多い原因：ファイルがごみ箱容量を超えたことです（ごみ箱は既定で\n',
        '空间的 5%~10%，数十 GB 的大文件经常放不下；本次最大 ': 'ディスク容量の約 5〜10%。数十 GB は入らないことも。今回の最大：',
        '）。\n也可能是文件被占用、权限不足或路径过长。\n\n': '）。ファイルが使用中・権限不足・パスが長すぎる場合もあります。\n\n',
        '—— 是（Yes）：永久删除这些文件，不可还原！\n': '—— はい（Yes）：完全に削除します（復元不可）\n',
        '—— 否（No）：跳过，保留这些文件（默认推荐）': '—— いいえ（No）：スキップして保持します（推奨）',
        '本地重复文件查找与清理工具，纯标准库实现。\n判重：大小 → 首尾指纹 → MD5 + SHA-256。\n删除走回收站；超大文件（超出回收站容量上限）\n无法入回收站时会明确询问是否永久删除。': 'ローカルな重複ファイル検索・削除ツールです。標準ライブラリのみで動作します。\n判定：サイズ → 先頭/末尾フィンガープリント → MD5 + SHA-256。\n削除はごみ箱に移動します。ごみ箱に入らない巨大ファイルは、\n永久削除するかどうかを明示的に確認します。',
        '检测到保留 / 删除互换：\n\n': '保持/削除の入れ替えを検出：\n\n',
        '· 只影响这两个目录下的文件，不含子目录\n· 每组仍只保留 1 份，其它目录的副本继续标删除\n· 选「否」不记账，下次互换仍会再次询问\n· 仅本次运行有效；随时可用\n  「操作 → 重置目录互换偏好」清空重来': '· 対象はこれら 2 フォルダ直下のファイルのみ（サブフォルダは不含）\n· 各グループは 1 件のみ保持、他フォルダの複製は削除印のまま\n· 「いいえ」では記録されず、次回も再度確認します\n· 今回の起動中のみ有効。「操作 → フォルダ入替設定をリセット」でクリア',
        '检测到已恢复默认保留份：\n\n': '既定の保持分に戻ったことを検出：\n\n',
        '· 恢复 = 回到扫描时的默认保留份（路径最短）\n· 只影响这些组，其它手动标记保持不变': '· 復元＝スキャン時の既定（最短パス）に戻す\n· 対象はこれらのグループのみ、他の手動マークは維持',
    },
}

def _lang_file():
    """语言偏好存储：用户主目录下的隐藏文件，不污染程序目录。"""
    try:
        return os.path.join(os.path.expanduser("~"), ".dupfinder_lang")
    except Exception:
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), ".dupfinder_lang")

def load_lang():
    try:
        with open(_lang_file(), "r", encoding="utf-8") as _f:
            code = _json.load(_f).get("lang", "zh_cn")
        if code in dict(LANGS):
            return code
    except Exception:
        pass
    return "zh_cn"

def save_lang(code):
    try:
        with open(_lang_file(), "w", encoding="utf-8") as _f:
            _json.dump({"lang": code}, _f)
    except Exception:
        pass

LANG = load_lang()

def T(s):
    """翻译：当前语言命中则返回译文，否则回退简体中文原文。"""
    if LANG == "zh_cn":
        return s
    return I18N.get(LANG, {}).get(s, s)

def _clean_restart_env():
    """构造用于重启的环境：剔除 PyInstaller/onefile 注入的内部变量。

    onefile 模式下 bootloader 会注入 _PYI_* 、_MEIPASS2 等变量，供父子进程
    传递解压目录。若新进程继承这些变量，会误判自己已经是「已解压的子进程」，
    跳过解压直接去旧的 _MEI 目录找 base_library.zip 里的 encodings，导致
    "Failed to import encodings module"。同时 execv 式的进程替换会打乱
    bootloader 的清理流程，退出时删不掉临时目录。故必须：
      1) 用 Popen 起一个全新进程（而非 execv 覆盖当前进程）；
      2) 清掉所有注入变量，让它走完整解压流程；
      3) 当前进程正常退出，让 bootloader 正常清理自己的 _MEI 目录。
    """
    env = dict(os.environ)
    for k in list(env.keys()):
        if k.startswith("_PYI") or k == "_MEIPASS2" or k.startswith("_MEIPASS"):
            env.pop(k, None)
    return env


def _bring_window_to_front(root):
    """把主窗口激活并置于最前（语言切换重启后使用）。"""
    try:
        root.deiconify()
        root.lift()
        root.attributes("-topmost", True)
        root.after(600, lambda: root.attributes("-topmost", False))
        root.focus_force()
    except Exception as exc:
        _log("窗口置前失败: %s" % exc)


def _request_restart():
    """启动一个干净的自身实例，随后正常退出当前实例。"""
    try:
        if getattr(sys, "frozen", False):
            args = [sys.executable]
        else:
            args = [sys.executable, os.path.abspath(__file__)]
        env = _clean_restart_env()
        # 标记本次为「语言切换重启」，新实例据此把窗口置前
        env["DUPFINDER_LANG_RESTART"] = "1"
        subprocess.Popen(args, env=env, cwd=os.getcwd(), close_fds=True)
    except Exception as exc:
        _log("启动新实例失败: %s" % exc)
        return False
    return True


def set_lang(code):
    """切换语言并以全新进程重启，确保所有界面与内部标记按新语言重建。"""
    if code not in dict(LANGS):
        return
    save_lang(code)
    if not _request_restart():
        return
    # 正常退出：让 Tk 主循环收尾，bootloader 得以清理自己的 _MEI 临时目录
    try:
        root = getattr(tk, "_default_root", None)
        if root is not None:
            root.after(80, root.destroy)
        else:
            raise RuntimeError("no root")
    except Exception:
        os._exit(0)

# ============================================================ 多语言 i18n 结束


# ---- 小文件扫描区间（v1.7）：1KB ~ 100MB，滑块每 5MB 一档
SIZE_SCAN_MIN = 1024                  # 1 KB
SIZE_SCAN_MAX = 100 * 1024 * 1024     # 100 MB
SIZE_STEP_MB = 5                      # 滑块步进（MB）

# 预筛跳过时的进度刷新节流（毫秒）。
# 注意：跳过判定依据是「精确的大小区间 + 扩展名白名单比对」，不是计时猜测，
# 因此该值只影响状态栏刷新频率，不会造成任何文件遗漏。
SKIP_UI_THROTTLE_MS = 100

# 勾选列的显示文字（用文字代替 ☑/☐，避免小字号下无法分辨）
KEEP_MARK = T('保留')
DEL_MARK = T('删除')
PROTECT_MARK = T('保护')      # 程序文件专用：不参与任何批量删除
ALL_MARK = T('全删!')

# 程序文件保护：这些扩展名默认整类豁免删除。
# 背景：v1.3 全盘去重时，多个 ComfyUI 环境中内容相同的 CUDA DLL 会被
# 「内容相同」模式归为一组、只保留一份，导致其余环境无法启动。
# 这些文件即使内容重复，也是各程序目录独立部署所需，不能当冗余清理。
# 如确需删除某个受保护文件，可在结果列表中逐个手动勾选。
PROTECTED_EXTS = {".dll", ".pyd", ".exe", ".sys", ".ocx", ".cpl", ".drv", ".node", ".so"}

# 扩展名着色（样式一：整行淡彩底色）。低饱和柔和色，按出现顺序循环使用；
# 左侧扩展名面板的色块与列表行使用相同颜色。
EXT_PALETTE = [
    "#E6F1FB",   # 淡蓝
    "#EAF3DE",   # 淡绿
    "#FAEEDA",   # 淡橙
    "#FBEAF0",   # 淡粉
    "#EEEDFE",   # 淡紫
    "#E1F5EE",   # 淡青
    "#FAECE7",   # 淡珊瑚
    "#F1EFE8",   # 淡灰
]

# ---------------------------------------------------------------- 系统目录过滤

SYS_DIR_NAMES = {
    "$recycle.bin",
    "system volume information",
    "windows",
    "recovery",
    "perflogs",
    "config.msi",
}

SYS_FULL_PREFIXES = (
    r"c:\windows",
    r"c:\$recycle.bin",
    r"c:\system volume information",
    r"c:\recovery",
    r"c:\perflogs",
    r"c:\programdata\microsoft\windows",
    r"c:\programdata\package cache",
    r"c:\program files\windowsapps",
)


def normalize_ext_filter(text):
    """把用户输入（如 ".mkv, mp4；.TS"）规范成 [".mkv", ".mp4", ".ts"]。"""
    import re as _re
    out, seen = [], set()
    for raw in _re.split(r"[,;，；\s]+", text or ""):
        p = raw.strip().lower()
        if not p:
            continue
        if not p.startswith("."):
            p = "." + p
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


def match_ext_filter(name, exts):
    """文件名是否命中扩展名白名单（大小写不敏感，支持 .tar.gz 这类多点后缀）。"""
    low = name.lower()
    return any(low.endswith(e) for e in exts)


def is_sys_path(path):
    p = path.lower().rstrip("\\")
    for pre in SYS_FULL_PREFIXES:
        if p == pre or p.startswith(pre + "\\"):
            return True
    parts = p.split("\\")
    for seg in parts[1:]:
        if seg in SYS_DIR_NAMES:
            return True
    return False


def list_drives():
    try:
        return sorted(os.listdrives())
    except Exception:
        import string
        return [f"{c}:\\" for c in string.ascii_uppercase if os.path.exists(f"{c}:\\")]


# ---------------------------------------------------------------- 哈希

def quick_hash(path, chunk=65536):
    """首尾各 64KB 的快速指纹，用于在算全量 MD5 前再篩一轮。"""
    try:
        size = os.path.getsize(path)
        h = hashlib.blake2b(digest_size=16)
        with open(path, "rb") as f:
            h.update(f.read(chunk))
            if size > chunk * 2:
                f.seek(-chunk, os.SEEK_END)
                h.update(f.read(chunk))
        return h.hexdigest()
    except OSError:
        return None


def full_hashes(path, cancel_event=None):
    """一次读盘同时算出 MD5 与 SHA-256，用于双重核验。返回 (md5, sha256)。"""
    h1 = hashlib.md5()
    h2 = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    return None, None
                buf = f.read(1024 * 1024)
                if not buf:
                    break
                h1.update(buf)
                h2.update(buf)
        return h1.hexdigest(), h2.hexdigest()
    except OSError:
        return None, None


# ---------------------------------------------------------------- 回收站

class SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [
        ("hwnd", ctypes.c_void_p),
        ("wFunc", ctypes.c_uint),
        ("pFrom", ctypes.c_wchar_p),
        ("pTo", ctypes.c_wchar_p),
        ("fFlags", ctypes.c_uint16),
        ("fAnyOperationsAborted", ctypes.c_int),
        ("hNameMappings", ctypes.c_void_p),
        ("lpszProgressTitle", ctypes.c_wchar_p),
    ]


FO_DELETE = 3
FOF_SILENT = 0x0004
FOF_NOCONFIRMATION = 0x0010
FOF_ALLOWUNDO = 0x0040
FOF_NOERRORUI = 0x0400


def _exists(path):
    """os.path.exists 的安全封装。"""
    try:
        return os.path.exists(path)
    except OSError:
        return False


def _win_long(path):
    r"""超长路径加 \\?\ 前缀（os 层函数专用，SHFileOperation 不支持）。"""
    if len(path) < 248 or path.startswith("\\\\?\\"):
        return path
    if path.startswith("\\\\"):                     # UNC 路径
        return "\\\\?\\UNC\\" + path[2:]
    return "\\\\?\\" + path


def _reason_of(exc):
    """把 OSError 翻译成用户能看懂的原因。"""
    code = getattr(exc, "winerror", None)
    table = {
        32: T('文件正被其他程序占用'),
        5: T('权限不足'),
        2: T('文件不存在（可能已被删除）'),
        3: T('路径不存在'),
        206: T('文件名或路径过长'),
        1392: T('文件或目录损坏，无法读取'),
    }
    if code in table:
        return table[code]
    return str(exc)


LAST_DELETE_ERRORS = {}     # path -> 人类可读的失败原因（delete_permanently 填充）


def _shell_delete(paths, undo, batch):
    """SHFileOperation 批量删除。undo=True 走回收站。返回（可能）失败的路径。"""
    failed = []
    flags = FOF_SILENT | FOF_NOCONFIRMATION | FOF_NOERRORUI | (FOF_ALLOWUNDO if undo else 0)
    for i in range(0, len(paths), batch):
        chunk = paths[i:i + batch]
        p_from = "\0".join(chunk) + "\0\0"
        op = SHFILEOPSTRUCTW(
            None, FO_DELETE, p_from, None, flags, False, None, None,
        )
        res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        if res != 0 or op.fAnyOperationsAborted:
            # 逐个重试定位；注意：批次被中止时，前面一部分文件可能已被
            # Windows 静默永久删除（回收站满时的默认行为），必须用
            # exists 复核，否则会把"实际已删除"误报为失败。
            for one in chunk:
                if not _exists(one):
                    continue
                p1 = one + "\0\0"
                op1 = SHFILEOPSTRUCTW(
                    None, FO_DELETE, p1, None, flags, False, None, None,
                )
                r1 = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op1))
                if (r1 != 0 or op1.fAnyOperationsAborted) and _exists(one):
                    failed.append(one)
    return failed


def move_to_recycle_bin(paths, batch=100):
    """移入回收站（可用 '还原' 找回）。返回失败路径列表。"""
    return _shell_delete(paths, True, batch)


def delete_permanently(paths, batch=50):
    """永久删除（仅在用户明确二次确认后调用，不可还原）。返回失败路径列表。

    shell 删除失败的文件会用 os.remove（带超长路径前缀）逐个兜底，
    仍失败的写入 LAST_DELETE_ERRORS[path] = 原因，供界面展示。
    """
    LAST_DELETE_ERRORS.clear()
    failed = []
    for one in _shell_delete(paths, False, batch):
        if not _exists(one):
            continue                    # 实际已删除
        try:
            os.remove(_win_long(one))
        except OSError as e:
            failed.append(one)
            LAST_DELETE_ERRORS[one] = _reason_of(e)
    return failed


# ---------------------------------------------------------------- 扫描引擎

KEEP_RULES = [T('仅保留 1 份'), T('每个目录各留一份'), T('路径最短'), T('最新修改'),
              T('最早修改'), T('路径最深'), T('文件名最长')]


def reveal_in_explorer(path):
    """在资源管理器中打开文件所在目录并选中该文件。

    安全设计：本函数只调用 explorer 的 /select 定位，**绝不执行文件本身**。
    .exe/.bat/.scr/.msi 等可执行文件同样只定位、不运行，避免误双击触发
    病毒或恶意脚本。返回 (是否成功, 提示文字)。
    """
    p = os.path.abspath(path)
    if not os.path.exists(p):
        return False, T('文件已不存在（可能已被删除或移动）')
    if len(p) > 255:
        # 资源管理器的 /select 不支持超长路径，退化为打开所在目录
        try:
            subprocess.Popen(f'explorer "{os.path.dirname(p)}"')
            return True, T('路径过长，已打开所在目录（未能自动选中该文件）')
        except OSError as exc:
            return False, f"{T('打开目录失败：')}{exc}"
    try:
        subprocess.Popen(f'explorer /select,"{p}"')
        return True, T('已在资源管理器中定位该文件（未执行文件本身）')
    except OSError as exc:
        return False, f"{T('打开失败：')}{exc}"


def pick_one(items, rule):
    """按规则从组内挑出 1 份保留文件，item 为 (path, name, mtime) 元组。"""
    try:
        if rule == T('最新修改'):
            return max(items, key=lambda x: x[2])
        if rule == T('最早修改'):
            return min(items, key=lambda x: x[2])
        if rule == T('路径最深'):
            return max(items, key=lambda x: (x[0].count(os.sep), x[0]))
        if rule == T('文件名最长'):
            return max(items, key=lambda x: len(x[1]))
        return min(items, key=lambda x: (len(x[0]), x[0]))  # 路径最短
    except ValueError:
        return items[0]


def match_root(path, roots):
    """返回该文件所属的扫描根目录（最长前缀匹配）。"""
    p = path.lower()
    best, best_len = None, -1
    for r in roots:
        rp = r.lower().rstrip("\\")
        if p == rp or p.startswith(rp + "\\"):
            if len(rp) > best_len:
                best, best_len = r, len(rp)
    if best is not None:
        return best
    return os.path.splitdrive(path)[0]


def pick_keeps(items, rule, roots):
    """返回本组应保留的路径字符串列表。
    「仅保留 1 份」：一组内容完全相同（MD5 + SHA-256 一致）的文件，
    无论分布在几个目录，全盘只保留 1 份，其余全部标记删除——适合
    电影/下载目录这类"副本毫无价值"的去重场景。
    「每个目录各留一份」：同一个文件被扫描进多个程序目录（如多个
    ComfyUI 环境）时，每个目录各自保留一份——内容一样不等于哪一处
    都可以缺，否则其他环境会因缺文件而无法启动。
    """
    if rule == T('仅保留 1 份'):
        return [pick_one(items, T('路径最短'))[0]]
    if rule == T('每个目录各留一份'):
        by_root = defaultdict(list)
        for it in items:
            by_root[match_root(it[0], roots)].append(it)
        if len(by_root) > 1:
            return [pick_one(g, T('路径最短'))[0] for g in by_root.values()]
        return [pick_one(items, T('路径最短'))[0]]
    return [pick_one(items, rule)[0]]


class ScanEngine(threading.Thread):
    def __init__(self, roots, mode, verify, min_size, skip_sys,
                 keep_rule, out_q, cancel_event, max_size=None, ext_filter=None):
        super().__init__(daemon=True)
        self.roots = roots
        self.mode = mode            # 'name_size' | 'content'
        self.verify = verify
        self.min_size = min_size
        self.max_size = max_size    # None = 不设上限
        self.ext_filter = ext_filter or []   # 扩展名白名单，空 = 全部类型
        self.skip_sys = skip_sys
        self.keep_rule = keep_rule
        self.q = out_q
        self.cancel = cancel_event

    # -- 工具
    def emit(self, kind, **kw):
        kw["kind"] = kind
        self.q.put(kw)

    # -- 主流程
    def run(self):
        try:
            self._run()
        except Exception as exc:  # noqa: BLE001
            import traceback
            tb = traceback.format_exc()
            _log(tb)  # 便于从控制台/日志定位
            self.emit("error", msg=f"{type(exc).__name__}: {exc}")
        finally:
            self.emit("done")

    def _run(self):
        t0 = time.time()
        by_size = defaultdict(list)
        scanned = 0
        total_bytes = 0
        errors = 0
        skipped_ext = 0
        last_skip_emit = 0.0

        for root in self.roots:
            if self.cancel.is_set():
                break
            for dirpath, dirnames, filenames in os.walk(root, onerror=lambda e: None):
                if self.cancel.is_set():
                    break
                if self.skip_sys:
                    dirnames[:] = [d for d in dirnames if not is_sys_path(os.path.join(dirpath, d))]
                    if is_sys_path(dirpath):
                        dirnames[:] = []
                        continue
                for fn in filenames:
                    # 扩展名白名单预筛：不匹配的文件立即跳过，不做 stat、不进哈希。
                    # 判定是精确的字符串比对（含 .tar.gz 这类多点后缀），不会漏文件。
                    if self.ext_filter and not match_ext_filter(fn, self.ext_filter):
                        skipped_ext += 1
                        now = time.time()
                        if now - last_skip_emit >= SKIP_UI_THROTTLE_MS / 1000.0:
                            last_skip_emit = now
                            self.emit("progress", scanned=scanned,
                                      msg=f"{T('正在遍历… 已发现 ')}{scanned}{T(' 个文件')}"
                                          f"{T('（扩展名不匹配跳过 ')}{skipped_ext}{T(' 个）')}")
                        continue
                    full = os.path.join(dirpath, fn)
                    try:
                        st = os.stat(full)
                    except OSError:
                        errors += 1
                        continue
                    if not stat.S_ISREG(st.st_mode):
                        continue
                    size = st.st_size
                    if size < self.min_size:
                        continue
                    if self.max_size is not None and size > self.max_size:
                        continue
                    bucket = by_size[size]
                    if len(bucket) < 8000:
                        bucket.append((full, fn, st.st_mtime))
                    scanned += 1
                    total_bytes += size
                    if scanned % 400 == 0:
                        self.emit("progress", scanned=scanned, msg=f"{T('正在遍历… 已发现 ')}{scanned}{T(' 个文件')}")

        self.emit("progress", scanned=scanned, msg=T('遍历完成，正在筛选候选…'))

        # 第一级：只保留大小重复的桶
        cand = [v for v in by_size.values() if len(v) >= 2]
        del by_size

        # 第二级：按文件名分组
        groups = []
        if self.mode == "name_size":
            for bucket in cand:
                by_name = defaultdict(list)
                for item in bucket:
                    by_name[item[1].lower()].append(item)
                for v in by_name.values():
                    if len(v) >= 2:
                        groups.append(v)
        else:
            groups = cand
        del cand

        total_g = len(groups)
        self.emit("progress", msg=f"{T('候选组 ')}{total_g}{T('，开始核验…')}", cand=total_g)

        found = 0
        dup_files = 0
        wasted = 0

        for idx, g in enumerate(groups, 1):
            if self.cancel.is_set():
                break
            if idx % 20 == 0 or idx == total_g:
                self.emit("progress", msg=f"{T('核验中 ')}{idx}/{total_g}{T(' 组')}", idx=idx, total=total_g)

            if self.verify:
                for sub, md5, sha in self._verify_group(g):
                    if self.cancel.is_set():
                        break
                    keeps = self._pick_keeps(sub)
                    found += 1
                    dup_files += max(0, len(sub) - len(keeps))
                    size = self._safe_size(keeps[0]) if keeps else 0
                    wasted += size * max(0, len(sub) - len(keeps))
                    self.emit("group", files=sub, md5=md5, sha256=sha, keeps=keeps)
            else:
                keeps = self._pick_keeps(g)
                found += 1
                size = self._safe_size(g[0])
                dup_files += max(0, len(g) - len(keeps))
                wasted += size * max(0, len(g) - len(keeps))
                self.emit("group", files=g, md5=None, sha256=None, keeps=keeps)

        self.emit(
            "stats",
            elapsed=time.time() - t0,
            scanned=scanned,
            total_bytes=total_bytes,
            errors=errors,
            groups=found,
            dup_files=dup_files,
            wasted=wasted,
        )

    def _safe_size(self, item):
        """item 可为路径字符串或 (path, name, mtime) 元组。"""
        try:
            if isinstance(item, tuple):
                item = item[0]
            return os.path.getsize(item)
        except OSError:
            return 0

    def _verify_group(self, items):
        """返回 [(子组, md5, sha256), ...]，子组内文件逐字节相同（MD5+SHA-256 双重确认）。"""
        by_quick = defaultdict(list)
        for it in items:
            if self.cancel.is_set():
                return
            q = quick_hash(it[0])
            if q is not None:
                by_quick[q].append(it)
        for v in by_quick.values():
            if len(v) < 2:
                continue
            # 一次性读取同时得到 MD5 与 SHA-256，两者都相同才判为重复
            by_hash = defaultdict(list)
            for it in v:
                if self.cancel.is_set():
                    return
                md5, sha = full_hashes(it[0], self.cancel)
                if md5 is not None and sha is not None:
                    by_hash[(md5, sha)].append(it)
            for (md5, sha), sub in by_hash.items():
                if len(sub) >= 2:
                    yield sub, md5, sha

    def _pick_one(self, items, rule):
        return pick_one(items, rule)

    def _match_root(self, path):
        return match_root(path, self.roots)

    def _pick_keeps(self, items):
        """返回本组应保留的路径字符串列表（详见模块级 pick_keeps）。"""
        return pick_keeps(items, self.keep_rule, self.roots)


# ---------------------------------------------------------------- 界面

class CollapsibleSection(ttk.Frame):
    """可折叠分区：标题按钮 + 内容体，点击标题展开/收起。"""

    def __init__(self, master, title, opened=True, **kw):
        super().__init__(master, **kw)
        self._title = title
        self._open = opened
        self.header = ttk.Button(self, text=f"▾  {title}", style="Toolbutton",
                                 command=self.toggle)
        self.header.pack(fill="x")
        self.body = ttk.Frame(self, padding=(4, 5))
        if opened:
            self.body.pack(fill="x")

    @property
    def opened(self):
        return self._open

    def toggle(self):
        self._open = not self._open
        if self._open:
            self.header.configure(text=f"▾  {self._title}")
            self.body.pack(fill="x")
        else:
            self.header.configure(text=f"▸  {self._title}")
            self.body.pack_forget()


class App:
    def __init__(self, root):
        self.root = root
        self.scan_thread = None
        self.cancel_event = threading.Event()
        self.q = queue.Queue()
        self.item_state = {}      # item_id -> bool(是否待删除)
        self.item_meta = {}       # item_id -> (group_idx, file_idx)
        self.groups = []          # [{'parent':iid, 'children':[iid], 'files':[(path,name,mtime)], 'md5':.., 'sha256':.., 'keep':path}]
        self.scanning = False
        self._content_warned = False
        self.file_ext = {}        # item_id -> 扩展名（小写，如 ".jpg"；无扩展名为 "(无)"）
        self.ext_vars = {}        # ext -> tk.StringVar（"1"/"0"/"part" 三态显示）
        self.ext_applied = {}     # ext -> bool（该扩展名当前是否整类标记删除）
        self._ext_rows = {}       # ext -> 信息 Label 引用
        self._ext_frames = {}     # ext -> 整行 Frame 引用（清理用）
        self.ext_color = {}       # ext -> 着色 tag 名（同扩展名同色）
        self.scan_roots = []      # 最近一次扫描的根目录（供规则重算使用）
        self._dir_swap_ok = {}    # (from_dir, to_dir) -> 已确认批量套用（仅记「是」，仅本次运行）
        self._swap_touched = {}   # gi -> (from_dir, to_dir) 被批量调整过的组，用于反向恢复
        self._build_ui()
        self._on_mode_change()
        self._on_min_mode()

    # ---------- 布局
    def _build_ui(self):
        self.root.title(f"{APP_NAME} {APP_VER}{T(' — 重复文件查找器')}")
        self.root.geometry("1180x720")
        self.root.minsize(820, 520)

        self._init_style()
        self._build_menubar()

        outer = ttk.Frame(self.root, padding=(10, 8, 10, 6))
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(1, weight=1)
        outer.rowconfigure(0, weight=1)

        left = ttk.Frame(outer, width=360)
        left.grid(row=0, column=0, sticky="nsw", padx=(0, 10))
        left.pack_propagate(False)
        self._build_left(left)

        right = ttk.Frame(outer)
        right.grid(row=0, column=1, sticky="nsew")
        self._build_right(right)

        # 底部固定操作条：窗口再小也始终可见可点击
        actbar = ttk.Frame(self.root, padding=(10, 4, 10, 2))
        actbar.pack(fill="x", side="bottom")
        self.btn_scan = ttk.Button(actbar, text=T('开始扫描'), command=self.start_scan)
        self.btn_scan.pack(side="left")
        self.btn_stop = ttk.Button(actbar, text=T('停止'), command=self.stop_scan, state="disabled")
        self.btn_stop.pack(side="left", padx=(6, 14))
        ttk.Button(actbar, text=T('全部选中'), command=lambda: self.bulk(True)).pack(side="left")
        ttk.Button(actbar, text=T('全部取消'), command=lambda: self.bulk(False)).pack(side="left", padx=(6, 0))
        ttk.Button(actbar, text=T('恢复默认'), command=self.reset_marks).pack(side="left", padx=(6, 0))
        ttk.Button(actbar, text=T('导出 CSV'), command=self.export_csv).pack(side="left", padx=(14, 0))
        self.btn_del = ttk.Button(actbar, text=T('删除到回收站'), style="Danger.TButton",
                                  command=self.delete_selected)
        self.btn_del.pack(side="left", padx=(6, 0))
        self.counter_lbl = ttk.Label(actbar, style="Hint.TLabel", text=T('尚未扫描'))
        self.counter_lbl.pack(side="right")

        # 底部状态栏
        bar = ttk.Frame(self.root, padding=(10, 2, 10, 8))
        bar.pack(fill="x", side="bottom")
        self.pb = ttk.Progressbar(bar, mode="indeterminate", length=150)
        self.pb.pack(side="left", padx=(0, 10))
        self.status = ttk.Label(bar, text=T('就绪。请添加要扫描的目录。'))
        self.status.pack(side="left")

    def _build_menubar(self):
        mb = tk.Menu(self.root)
        m_file = tk.Menu(mb, tearoff=0)
        m_file.add_command(label=T('添加文件夹…'), command=self.add_folder, accelerator="Ctrl+O")
        m_file.add_command(label=T('添加磁盘…'), command=self.add_drive)
        m_file.add_command(label=T('移除所选目录'), command=self.remove_dir)
        m_file.add_separator()
        m_file.add_command(label=T('导出 CSV 报告…'), command=self.export_csv, accelerator="Ctrl+E")
        m_file.add_separator()
        m_file.add_command(label=T('退出'), command=self.root.destroy)
        mb.add_cascade(label=T('文件'), menu=m_file)

        m_act = tk.Menu(mb, tearoff=0)
        m_act.add_command(label=T('开始扫描'), command=self.start_scan, accelerator="F5")
        m_act.add_command(label=T('停止扫描'), command=self.stop_scan)
        m_act.add_separator()
        m_act.add_command(label=T('全部选中'), command=lambda: self.bulk(True))
        m_act.add_command(label=T('全部取消'), command=lambda: self.bulk(False))
        m_act.add_command(label=T('恢复默认标记'), command=self.reset_marks)
        m_act.add_command(label=T('重置目录互换偏好'), command=self.reset_dir_swap)
        m_act.add_separator()
        m_act.add_command(label=T('删除到回收站'), command=self.delete_selected)
        mb.add_cascade(label=T('操作'), menu=m_act)

        m_view = tk.Menu(mb, tearoff=0)
        m_view.add_command(label=T('展开全部分区'), command=lambda: self._toggle_sections(True))
        m_view.add_command(label=T('折叠全部分区'), command=lambda: self._toggle_sections(False))
        mb.add_cascade(label=T('视图'), menu=m_view)

        m_help = tk.Menu(mb, tearoff=0)
        m_help.add_command(label=T('使用说明'), command=self._show_help)
        m_help.add_command(label=T('关于'), command=lambda: messagebox.showinfo(
            APP_NAME,
            f"{APP_NAME} {APP_VER}\n\n"
            + T('本地重复文件查找与清理工具，纯标准库实现。\n判重：大小 → 首尾指纹 → MD5 + SHA-256。\n删除走回收站；超大文件（超出回收站容量上限）\n无法入回收站时会明确询问是否永久删除。')))
        mb.add_cascade(label=T('帮助'), menu=m_help)

        # 语言菜单（重启生效）
        m_lang = tk.Menu(mb, tearoff=0)
        for _code, _label in LANGS:
            m_lang.add_command(label=_label, command=lambda c=_code: set_lang(c))
        mb.add_cascade(label=T("语言") + " / Language", menu=m_lang)

        self.root.config(menu=mb)
        self.root.bind("<F5>", lambda e: self.start_scan())
        self.root.bind("<Control-o>", lambda e: self.add_folder())
        self.root.bind("<Control-e>", lambda e: self.export_csv())

    def _show_help(self):
        messagebox.showinfo(
            APP_NAME,
            T('基本流程：\n1. 左侧「扫描位置」添加要查重的目录或磁盘\n2. 「扫描选项」按需调整（默认内容相同模式 + 小文件 1KB~100MB）\n3. 底部「开始扫描」，完成后在右侧列表勾选要删除的副本\n4. 底部「删除」执行；未勾选的文件不会做任何操作\n\n扫描前设定扫描对象（v1.7）：\n· 「只扫描这些扩展名」：填入 .mkv,.mp4 等（留空=全部类型），\n  不匹配的文件在预筛阶段直接跳过，不读内容、不计哈希\n· 「扫描文件大小范围」：\n  - 小文件模式：双滑块设定区间，默认 1KB~100MB，每 5MB 一档；\n    两个圆点不能互相穿过，鲜绿线段即本次实际扫描的大小范围\n  - 自定义 ≥ XX MB：只扫不小于该值的大文件\n\n查看文件位置（安全模式，不执行文件）：\n· 双击任意文件行 = 打开所在文件夹并选中该文件\n· 右键 = 打开所在文件夹并选中 / 复制完整路径 / 复制文件名\n· 程序不会运行任何文件（.exe/.bat/.scr 同样只定位），\n  也不会调用播放器打开文件\n\n保留份互换（批量调整，v1.8）：\n· 默认每组按「路径最短」保留 1 份，其余标删除\n· 想把保留份换到另一个目录：把那组里要留的改为「保留」、\n  原保留份改为「删除」，两个方向谁先点都可以\n· 检测到这种成对互换后，会提示是否把「B 目录优先于 A 目录」\n  批量套用到其它同时含这两个目录的组（3 份以上的组同样适用）\n· 只匹配这两个目录下的直接文件，不含子目录；\n  只含其中一个目录的组不动，避免整组被删空\n· 偏好只在本次运行有效，关闭软件即失效，下次扫描重新判定\n· 可重复执行：选「否」不记账，下次互换仍会再问；再换一次\n  仍照常生效。想把批量结果全部撤回，把某组的保留份改回\n  默认那份即可（会问是否连带恢复其它组），或点\n  「操作 → 恢复默认标记」/「操作 → 重置目录互换偏好」\n\n判重与保留：\n· 判重：大小 → 首尾指纹 → MD5 + SHA-256 双重校验\n· 每组保留固定为「仅保留 1 份」：同组内容相同（文件名、MD5、\n  SHA-256 全一致）的文件只留 1 个，其余全部标记删除\n· 需要多留时，在结果列表里手动把该行改回「保留」\n\n扩展名面板（共享信息区）：\n· 扫描完成后自动勾选全部扩展名，勾选即整类标记删除\n· 下方蓝色信息区显示所选扩展名的 删除数/总数 与可释放容量\n· 勾选 1 类显示该类明细；勾选多类（如 .MKV + .TS）显示合计\n· 每行只显示扩展名，扩展名再多也不会挤占显示空间，可滚动查看\n\n安全机制：\n· .dll/.exe 等程序文件默认受保护，不参与批量删除\n· 整组被全选时会自动保住保留份（安全锁）\n· 「删除方式」可选回收站（可还原）或直接删除（不可还原）；\n  超大文件放不进回收站时会明确询问，失败原因会写明\n\n小技巧：\n· 同扩展名的行用相同淡彩底色标记，左侧面板色块与其对应\n· 扫描完成后会自动在程序目录生成当天的 CSV 备份'))

    def _on_del_mode(self):
        direct = self.del_mode.get() == "direct"
        n = sum(1 for iid, v in self.item_state.items()
                if v and self.item_meta.get(iid, (0, -1))[1] >= 0)
        self.btn_del.configure(text=f"{T('永久删除') if direct else T('删除到回收站')} ({n})")
        self.counter_lbl.configure(
            text=f"{T('已勾选 ')}{n}{T(' 个文件 · ')}"
                 + (T('直接删除，不可还原') if direct else T('删除走回收站可还原')))

    def _toggle_sections(self, opened):
        for sec in getattr(self, "_sections", {}).values():
            if sec.opened != opened:
                sec.toggle()

    def _init_style(self):
        available = set(tkfont.families())
        if LANG == "ja":
            prefer = ["Yu Gothic UI", "Meiryo", "MS PGothic", "Microsoft YaHei UI"]
        elif LANG == "en":
            prefer = ["Segoe UI", "Microsoft YaHei UI"]
        else:
            prefer = ["Microsoft YaHei UI", "Microsoft JhengHei UI"]
        ui = next((f for f in prefer if f in available), "TkDefaultFont")
        self.ui_font = ui
        style = ttk.Style()
        try:
            style.theme_use("vista")
        except tk.TclError:
            pass
        style.configure(".", font=(ui, 10))
        style.configure("Treeview", font=(ui, 9), rowheight=23)
        style.configure("Treeview.Heading", font=(ui, 9, "bold"))
        style.configure("Title.TLabel", font=(ui, 11, "bold"))
        style.configure("Hint.TLabel", foreground="#777777", font=(ui, 9))
        style.configure("Stat.TLabel", foreground="#1a5fb4", font=(ui, 9, "bold"))
        style.configure("Danger.TButton", font=(ui, 9, "bold"))

    def _build_left(self, parent):
        self._sections = {}

        # 左面板整体可滚动：窗口变矮时不会把下方控件挤掉
        _canvas = tk.Canvas(parent, highlightthickness=0)
        _vsb = ttk.Scrollbar(parent, orient="vertical", command=_canvas.yview)
        _canvas.configure(yscrollcommand=_vsb.set)
        _canvas.pack(side="left", fill="both", expand=True)
        _vsb.pack(side="right", fill="y")
        body = ttk.Frame(_canvas)
        _win = _canvas.create_window((0, 0), window=body, anchor="nw")
        body.bind("<Configure>",
                  lambda e: _canvas.configure(scrollregion=_canvas.bbox("all")))
        _canvas.bind("<Configure>",
                     lambda e: _canvas.itemconfigure(_win, width=e.width))
        _canvas.bind("<Enter>", lambda e: _canvas.bind_all(
            "<MouseWheel>",
            lambda ev: _canvas.yview_scroll(int(-ev.delta / 120), "units")))
        _canvas.bind("<Leave>", lambda e: _canvas.unbind_all("<MouseWheel>"))
        self._left_canvas = _canvas

        # 分区 1：扫描位置
        sec1 = CollapsibleSection(body, T('扫描位置'), opened=True)
        sec1.pack(fill="x")
        self._sections["dirs"] = sec1
        box = sec1.body
        lf = ttk.Frame(box)
        lf.pack(fill="x")
        self.dirs = tk.Listbox(lf, height=4, font=(self.ui_font, 9),
                               activestyle="none", exportselection=False,
                               selectmode="extended", relief="solid", bd=1,
                               highlightthickness=0)
        sb = ttk.Scrollbar(lf, orient="vertical", command=self.dirs.yview)
        self.dirs.configure(yscrollcommand=sb.set)
        self.dirs.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        bf = ttk.Frame(box)
        bf.pack(fill="x", pady=(6, 0))
        ttk.Button(bf, text=T('添加文件夹'), width=11, command=self.add_folder).pack(side="left")
        ttk.Button(bf, text=T('添加磁盘'), width=10, command=self.add_drive).pack(side="left", padx=5)
        ttk.Button(bf, text=T('移除'), width=7, command=self.remove_dir).pack(side="left")

        # 分区 2：扫描选项
        sec2 = CollapsibleSection(body, T('扫描选项'), opened=True)
        sec2.pack(fill="x", pady=(6, 0))
        self._sections["opts"] = sec2
        opt = sec2.body

        self.mode = tk.StringVar(value="content")
        ttk.Radiobutton(opt, text=T('内容相同（推荐）—— 忽略文件名，可找出改名副本'),
                        variable=self.mode, value="content",
                        command=self._on_mode_change).pack(anchor="w")
        ttk.Radiobutton(opt, text=T('仅同名 + 同大小 —— 文件名也必须一致，扫描更快'),
                        variable=self.mode, value="name_size",
                        command=self._on_mode_change).pack(anchor="w", pady=(2, 6))

        self.verify = tk.BooleanVar(value=True)
        self.cb_verify = ttk.Checkbutton(
            opt, text=T('哈希核验：MD5 + SHA-256 双重校验'), variable=self.verify)
        self.cb_verify.pack(anchor="w")

        self.skip_sys = tk.BooleanVar(value=True)
        ttk.Checkbutton(opt, text=T('跳过 Windows 系统目录'), variable=self.skip_sys).pack(anchor="w", pady=(2, 6))

        # 扫描前限定扩展名（扫描对象设定）：不匹配的文件在预筛阶段直接跳过
        ttk.Label(opt, text=T('只扫描这些扩展名（可选）')).pack(anchor="w")
        row_ef = ttk.Frame(opt)
        row_ef.pack(fill="x", pady=(2, 0))
        self.ext_filter_var = tk.StringVar(value="")
        ttk.Entry(row_ef, textvariable=self.ext_filter_var).pack(
            side="left", fill="x", expand=True)
        ttk.Label(opt, style="Hint.TLabel", justify="left", wraplength=340,
                  text=T('留空=全部类型；逗号分隔，如 .mkv,.mp4（不匹配的直接跳过）')
                  ).pack(anchor="w", pady=(1, 6))

        # 扫描文件大小范围：小文件 1KB~100MB（双滑块设定区间）/ 自定义下限
        ttk.Label(opt, text=T('扫描文件大小范围')).pack(anchor="w")
        self.min_mode = tk.StringVar(value="fixed")
        self.min_mb_custom = tk.StringVar(value="100")
        self.sz_lo = 0        # 滑块左端（MB；0 代表 1KB）
        self.sz_hi = 100      # 滑块右端（MB）
        self._drag_which = None
        row_m1 = ttk.Frame(opt)
        row_m1.pack(fill="x", pady=(2, 0))
        ttk.Radiobutton(row_m1, text=T('小文件 1KB ~ 100MB（推荐）'),
                        variable=self.min_mode, value="fixed",
                        command=self._on_min_mode).pack(side="left")
        self.size_canvas = tk.Canvas(opt, height=30, highlightthickness=0,
                                     bg="#F7F7F5", cursor="hand2")
        self.size_canvas.pack(fill="x", pady=(2, 0))
        self.size_canvas.bind("<Configure>", lambda e: self._draw_size_slider())
        self.size_canvas.bind("<Button-1>", self._size_drag_start)
        self.size_canvas.bind("<B1-Motion>", self._size_drag)
        self.size_canvas.bind("<Enter>", lambda e: self._size_hint(True))
        self.size_canvas.bind("<Leave>", lambda e: self._size_hint(False))
        self.size_range_lbl = ttk.Label(opt, style="Hint.TLabel", text="")
        self.size_range_lbl.pack(anchor="w")
        row_m2 = ttk.Frame(opt)
        row_m2.pack(fill="x", pady=(2, 4))
        ttk.Radiobutton(row_m2, text=T('自定义 ≥'), variable=self.min_mode, value="custom",
                        command=self._on_min_mode).pack(side="left")
        self.min_mb_spin = ttk.Spinbox(row_m2, from_=0, to=1024 * 1024, increment=10,
                                       width=7, textvariable=self.min_mb_custom)
        self.min_mb_spin.pack(side="left", padx=6)
        ttk.Label(row_m2, text=T('MB（只扫不小于该值的大文件）')).pack(side="left")

        # 每组保留：固定「仅保留 1 份」（同 MD5+SHA-256 的文件全盘只留 1 个）
        row2 = ttk.Frame(opt)
        row2.pack(fill="x", pady=(2, 0))
        ttk.Label(row2, text=T('每组保留：仅保留 1 份')).pack(side="left")
        ttk.Label(opt, style="Hint.TLabel", justify="left", wraplength=340,
                  text=T('内容完全相同（MD5+SHA-256）只留 1 个；需多留请在列表手动改「保留」')
                  ).pack(anchor="w")
        self.keep_rule = tk.StringVar(value=T('仅保留 1 份'))
        self._last_rule = T('仅保留 1 份')

        # 删除方式：回收站（可还原）/ 直接删除（跳过回收站）
        ttk.Label(opt, text=T('删除方式')).pack(anchor="w", pady=(6, 0))
        self.del_mode = tk.StringVar(value="recycle")
        ttk.Radiobutton(opt, text=T('回收站（可还原，默认）'), variable=self.del_mode,
                        value="recycle", command=self._on_del_mode).pack(anchor="w")
        ttk.Radiobutton(opt, text=T('直接删除（不可还原，跳过回收站）'), variable=self.del_mode,
                        value="direct", command=self._on_del_mode).pack(anchor="w")

        self.allow_wipe = tk.BooleanVar(value=False)
        ttk.Checkbutton(opt, text=T('允许整组删空（默认关闭：每组至少留 1 份）'),
                        variable=self.allow_wipe).pack(anchor="w", pady=(8, 0))

        # 分区 3：按扩展名批量操作
        sec3 = CollapsibleSection(body, T('按扩展名批量操作'), opened=True)
        sec3.pack(fill="x", pady=(6, 0))
        self._sections["ext"] = sec3
        ext_box = sec3.body
        wrap = ttk.Frame(ext_box)
        wrap.pack(fill="both", expand=True)
        self._ext_canvas = tk.Canvas(wrap, height=130, highlightthickness=0)
        self._ext_vsb = ttk.Scrollbar(wrap, orient="vertical",
                                      command=self._ext_canvas.yview)
        self._ext_inner = ttk.Frame(self._ext_canvas)
        self._ext_win = self._ext_canvas.create_window(
            (0, 0), window=self._ext_inner, anchor="nw")
        self._ext_inner.bind(
            "<Configure>",
            lambda e: self._ext_canvas.configure(scrollregion=self._ext_canvas.bbox("all")))
        self._ext_canvas.bind(
            "<Configure>",
            lambda e: self._ext_canvas.itemconfigure(self._ext_win, width=e.width))
        self._ext_canvas.configure(yscrollcommand=self._ext_vsb.set)
        self._ext_canvas.pack(side="left", fill="both", expand=True)
        self._ext_vsb.pack(side="right", fill="y")
        ttk.Label(self._ext_inner, style="Hint.TLabel",
                  text=T('扫描完成后，此处会列出扫到的\n全部文件扩展名，勾选即整类删除，\n取消勾选即整类保留。'),
                  justify="left").pack(anchor="w")

        # 共享信息区：勾选 1 类显示该项明细，勾选多类显示合计
        self.ext_sum_lbl = tk.Label(
            ext_box, anchor="w", justify="left", bg="#E6F1FB", fg="#1F2937",
            padx=8, pady=5, font=(self.ui_font, 9), wraplength=320,
            text=T('共享信息区：扫描完成后显示所选扩展名的\n文件数与占用容量'))
        self.ext_sum_lbl.pack(fill="x", pady=(4, 0))

        # 提示文字已移至「帮助 → 使用说明」，左面板保持精简

    def _on_min_mode(self):
        custom = self.min_mode.get() == "custom"
        if custom:
            self.min_mb_spin.state(["!disabled"])
            self.size_canvas.configure(bg="#EFEFEF")
        else:
            self.min_mb_spin.state(["disabled"])
            self.size_canvas.configure(bg="#F7F7F5")
        self._draw_size_slider()

    # ---------- 大小区间双滑块（左/右把手不可互相穿越）
    SLIDER_PAD = 14

    def _size_x_of(self, v):
        w = self.size_canvas.winfo_width() or 300
        span = max(1, w - 2 * self.SLIDER_PAD)
        return self.SLIDER_PAD + span * (v / 100.0)

    def _size_v_of(self, x):
        w = self.size_canvas.winfo_width() or 300
        span = max(1, w - 2 * self.SLIDER_PAD)
        v = (x - self.SLIDER_PAD) * 100.0 / span
        v = round(v / SIZE_STEP_MB) * SIZE_STEP_MB
        return max(0, min(100, int(v)))

    @staticmethod
    def _size_fmt(v):
        return "1 KB" if v <= 0 else f"{int(v)} MB"

    def _draw_size_slider(self):
        """画轨道 + 鲜绿选中区间 + 两个把手。区间即本次将被扫描的大小范围。"""
        c = self.size_canvas
        c.delete("all")
        w = c.winfo_width() or 300
        h = c.winfo_height() or 30
        mid = h // 2
        x0, x1 = self._size_x_of(self.sz_lo), self._size_x_of(self.sz_hi)
        c.create_line(self.SLIDER_PAD, mid, w - self.SLIDER_PAD, mid,
                      fill="#C8C8C8", width=4, capstyle="round")
        if x1 - x0 > 1:
            c.create_line(x0, mid, x1, mid, fill="#22C55E", width=7, capstyle="round")
        for x in (x0, x1):
            c.create_oval(x - 7, mid - 7, x + 7, mid + 7,
                          fill="#FFFFFF", outline="#185FA5", width=2)
        self._size_update_label()

    def _size_update_label(self):
        if self.min_mode.get() == "custom":
            self.size_range_lbl.configure(
                text=T('当前为「自定义下限」模式，滑块不生效'))
            return
        self.size_range_lbl.configure(
            text=f"{T('本次扫描区间：')}{self._size_fmt(self.sz_lo)} ~ "
                 f"{self._size_fmt(self.sz_hi)}{T('（每 ')}{SIZE_STEP_MB}{T(' MB 一档）')}")

    def _size_hint(self, on):
        """悬停提示：说明鲜绿线段就是本次扫描的大小区间。"""
        if self.min_mode.get() == "custom":
            return
        if on:
            self.size_range_lbl.configure(
                text=f"{T('绿色线段即扫描范围：')}{self._size_fmt(self.sz_lo)} ~ "
                     f"{self._size_fmt(self.sz_hi)}{T('，区间外的文件一律跳过')}")
        else:
            self._size_update_label()

    def _size_drag_start(self, ev):
        dlo = abs(ev.x - self._size_x_of(self.sz_lo))
        dhi = abs(ev.x - self._size_x_of(self.sz_hi))
        self._drag_which = "lo" if dlo <= dhi else "hi"

    def _size_drag(self, ev):
        if self.min_mode.get() == "custom":
            return
        v = self._size_v_of(ev.x)
        if self._drag_which == "lo":
            # 左把手不得越过右把手（至少保留 1 档间隔）
            self.sz_lo = max(0, min(v, self.sz_hi - SIZE_STEP_MB))
        else:
            # 右把手不得越过左把手
            self.sz_hi = min(100, max(v, self.sz_lo + SIZE_STEP_MB))
        self._draw_size_slider()

    def _build_right(self, parent):
        # 顶部统计条
        self.stat_lbl = ttk.Label(parent, style="Stat.TLabel", text=T('尚未扫描'))
        self.stat_lbl.pack(anchor="w", pady=(0, 6))

        wrap = ttk.Frame(parent)
        wrap.pack(fill="both", expand=True)

        cols = ("chk", "path", "size", "mtime", "md5", "sha")
        self.tree = ttk.Treeview(wrap, columns=cols, show="tree headings",
                                 selectmode="extended")
        self.tree.heading("#0", text=T('重复组 / 文件名'))
        self.tree.heading("chk", text=T('操作'))
        self.tree.heading("path", text=T('所在目录'))
        self.tree.heading("size", text=T('大小'))
        self.tree.heading("mtime", text=T('修改时间'))
        self.tree.heading("md5", text="MD5")
        self.tree.heading("sha", text="SHA-256")

        self.tree.column("#0", width=270, minwidth=160)
        self.tree.column("chk", width=62, minwidth=62, stretch=False, anchor="center")
        self.tree.column("path", width=330, minwidth=140)
        self.tree.column("size", width=85, minwidth=68, stretch=False, anchor="e")
        self.tree.column("mtime", width=126, minwidth=106, stretch=False)
        self.tree.column("md5", width=118, minwidth=80, stretch=False)
        self.tree.column("sha", width=132, minwidth=80, stretch=False)

        vsb = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(wrap, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        wrap.columnconfigure(0, weight=1)
        wrap.rowconfigure(0, weight=1)

        self.tree.tag_configure("group", background="#eef3fb", font=(self.ui_font, 9, "bold"))
        self.tree.tag_configure("keep", foreground="#1a7f37")
        self.tree.tag_configure("dup", foreground="#b3261e")
        self.tree.tag_configure("prot", foreground="#8a6d00")
        self.tree.tag_configure("warn", background="#fff4e5")
        for i, color in enumerate(EXT_PALETTE):
            self.tree.tag_configure(f"ecolor{i}", background=color)

        self.tree.bind("<Button-1>", self.on_tree_click)
        self.tree.bind("<space>", self.on_space)
        self.tree.bind("<Double-1>", self.on_tree_dblclick)
        self.tree.bind("<Button-3>", self.on_tree_right)

        # 右键菜单：只提供定位与复制，绝不提供“打开/运行文件”
        self._ctx_path = None
        self._ctx_menu = tk.Menu(self.root, tearoff=0)
        self._ctx_menu.add_command(
            label=T('安全模式：不运行文件，仅定位'), state="disabled")
        self._ctx_menu.add_separator()
        self._ctx_menu.add_command(
            label=T('打开所在文件夹并选中该文件'), command=self._ctx_reveal)
        self._ctx_menu.add_separator()
        self._ctx_menu.add_command(label=T('复制完整路径'), command=self._ctx_copy_path)
        self._ctx_menu.add_command(label=T('复制文件名'), command=self._ctx_copy_name)

    # ---------- 目录操作
    def add_folder(self):
        d = filedialog.askdirectory(title=T('选择要扫描的文件夹'))
        if d:
            self._add_dir(os.path.normpath(d))

    def add_drive(self):
        win = tk.Toplevel(self.root)
        win.title(T('选择磁盘'))
        win.transient(self.root)
        win.grab_set()
        win.resizable(False, False)
        ttk.Label(win, text=T('选择要扫描的磁盘：'), padding=(12, 10, 12, 4)).pack(anchor="w")
        fr = ttk.Frame(win, padding=(12, 0, 12, 12))
        fr.pack(fill="both")
        for i, d in enumerate(list_drives()):
            ttk.Button(fr, text=f"  {d}  ", width=12,
                       command=lambda x=d: (self._add_dir(x), win.destroy())
                       ).grid(row=i // 3, column=i % 3, padx=4, pady=4)

    def _add_dir(self, d):
        items = list(self.dirs.get(0, "end"))
        if d in items:
            return
        for exist in items:
            if d.startswith(exist.rstrip("\\") + "\\"):
                return
        self.dirs.insert("end", d)

    def remove_dir(self):
        for i in reversed(self.dirs.curselection()):
            self.dirs.delete(i)

    def _on_mode_change(self):
        if self.mode.get() == "content":
            self.verify.set(True)
            self.cb_verify.state(["disabled"])
        else:
            self.cb_verify.state(["!disabled"])

    # ---------- 每组保留规则：扫描后可实时切换重算
    def _on_keep_rule_change(self, event=None):
        if not self.groups:
            self._last_rule = self.keep_rule.get()
            return
        # 检测是否存在手动改动（user_keeps 与扫描时的 keeps 不同）
        manual = any(g.get("user_keeps", set()) != set(g.get("keeps", ()))
                     for g in self.groups)
        if manual and not messagebox.askokcancel(
                APP_NAME,
                T('变更「每组保留」规则将按新规则重算全部组的保留/删除标记，\n你手动改过的标记会被覆盖。\n\n继续并重算？')):
            self.keep_rule.set(self._last_rule)   # 取消：恢复原选项显示
            return
        self._last_rule = self.keep_rule.get()
        self._apply_keep_rule()
        self.status.configure(
            text=f"{T('已按「')}{self._last_rule}{T('」重算全部组的保留/删除标记（无需重新扫描）。')}")

    def _apply_keep_rule(self):
        """对已扫描结果按当前规则重算 keeps 并重新标记（纯内存操作）。"""
        rule = self.keep_rule.get()
        roots = self.scan_roots or []
        for gi, g in enumerate(self.groups):
            if not g["children"]:
                continue                  # 已清空的组跳过
            keeps = pick_keeps(g["files"], rule, roots)
            g["keeps"] = keeps
            g["keep"] = keeps[0] if keeps else None
            g["user_keeps"] = set(keeps)
            keep_set = set(keeps)
            for cid, path in g["children"]:
                ext = self.file_ext.get(cid, "")
                if path in keep_set:
                    state, mark, tag = False, KEEP_MARK, "keep"
                elif ext in PROTECTED_EXTS:
                    state, mark, tag = False, PROTECT_MARK, "prot"
                else:
                    state, mark, tag = True, DEL_MARK, "dup"
                self.item_state[cid] = state
                self.tree.set(cid, "chk", mark)
                try:
                    self.tree.item(cid, tags=(tag, self._ext_tag_of(ext)))
                except tk.TclError:
                    pass
            self._refresh_group_head(gi)
        self._update_counter()
        self._refresh_ext_panel()

    # ---------- 扫描
    def start_scan(self):
        if self.scanning:
            return
        roots = list(self.dirs.get(0, "end"))
        if not roots:
            messagebox.showinfo(APP_NAME, T('请先添加至少一个扫描目录。'))
            return
        if self.min_mode.get() == "custom":
            try:
                min_mb = max(0, float(self.min_mb_custom.get() or 0))
            except ValueError:
                min_mb = 0
            min_size = int(min_mb * 1024 * 1024)
            max_size = None            # 自定义只设下限，不设上限
        else:
            # 小文件模式：按双滑块设定的区间（默认 1KB ~ 100MB）
            lo, hi = self.sz_lo, self.sz_hi
            min_size = SIZE_SCAN_MIN if lo <= 0 else int(lo * 1024 * 1024)
            max_size = SIZE_SCAN_MAX if hi >= 100 else int(hi * 1024 * 1024)
        ext_filter = normalize_ext_filter(self.ext_filter_var.get())
        if self.mode.get() == "content" and not self._content_warned:
            self._content_warned = True
            if not messagebox.askokcancel(
                    APP_NAME,
                    T('当前是「内容相同」模式：\n\n· 会找出文件名不同、但大小与内容一致的副本（即被改过名的文件）\n· 判重依据：文件大小 → 首尾指纹 → MD5 + SHA-256 双重校验\n· 因为不限文件名，候选文件会比「仅同名同大小」多，扫描稍慢\n\n此提示只显示一次。是否开始？')):
                return

        self.tree.delete(*self.tree.get_children())
        self.groups.clear()
        self.item_state.clear()
        self.item_meta.clear()
        self.file_ext.clear()
        self.ext_color.clear()
        self.scan_roots = list(roots)
        self._dir_swap_ok.clear()      # 每次扫描重新确认目录偏好（不做持久化）
        self._swap_touched.clear()
        self._clear_ext_panel()
        self.cancel_event.clear()
        self.scanning = True
        self.btn_scan.configure(state="disabled", text=T('扫描中…'))
        self.btn_stop.configure(state="normal")
        self.pb.start(12)
        self.status.configure(text=T('准备中…'))

        self.q = queue.Queue()
        eng = ScanEngine(
            roots=roots,
            mode=self.mode.get(),
            verify=self.verify.get(),
            min_size=min_size,
            max_size=max_size,
            skip_sys=self.skip_sys.get(),
            keep_rule=self.keep_rule.get(),
            out_q=self.q,
            ext_filter=ext_filter,
            cancel_event=self.cancel_event,
        )
        self.scan_thread = eng
        eng.start()
        self.root.after(60, self._drain)

    def stop_scan(self):
        if self.scanning:
            self.cancel_event.set()
            self.status.configure(text=T('正在停止…'))

    def _drain(self):
        n = 0
        finished = False
        try:
            while n < 200:
                msg = self.q.get_nowait()
                kind = msg["kind"]
                if kind == "progress":
                    txt = msg.get("msg", "")
                    if "scanned" in msg:
                        txt = f"{txt}  ·  {human_size(msg.get('total_bytes', 0))}"
                    self.status.configure(text=txt)
                elif kind == "group":
                    self._add_group(msg)
                elif kind == "stats":
                    self._show_stats(msg)
                elif kind == "error":
                    messagebox.showerror(APP_NAME, f"{T('扫描出错：\n')}{msg.get('msg')}")
                elif kind == "done":
                    finished = True
                n += 1
        except queue.Empty:
            pass

        if finished:
            self.scanning = False
            self.pb.stop()
            self.btn_scan.configure(state="normal", text=T('开始扫描'))
            self.btn_stop.configure(state="disabled")
            self._build_ext_panel()
            backup = self._auto_backup_csv()
            if self.cancel_event.is_set():
                self.status.configure(text=T('已停止。') + self.status.cget("text"))
            else:
                done = f"{T('扫描完成。')}{self.stat_lbl.cget('text')}"
                if backup:
                    done += f"{T('  ·  已自动备份：')}{os.path.basename(backup)}"
                self.status.configure(text=done)
        else:
            self.root.after(60, self._drain)

    def _add_group(self, msg):
        files = msg["files"]
        md5 = msg.get("md5")
        sha = msg.get("sha256")
        keeps = msg.get("keeps") or []
        keep_set = set(keeps)
        size = self._size_of(files[0][0])
        gi = len(self.groups)

        label = f"{T('组 ')}{gi + 1}  ·  {len(files)}{T(' 个文件  ·  ')}{human_size(size)}"
        if len(keeps) > 1:
            label += f"{T('  ·  保留 ')}{len(keeps)}{T(' 份（每个目录一份）')}"
        if md5:
            label += f"  ·  MD5 {md5[:8]}…"
        parent = self.tree.insert(
            "", "end", text=label,
            values=("", "", human_size(size), "", md5 or "", sha or ""),
            open=False, tags=("group",))
        children = []
        for fi, (path, name, mtime) in enumerate(files):
            is_keep = (path in keep_set)
            ext = os.path.splitext(name)[1].lower() or T('(无)')
            if is_keep:
                chk, tag, state = KEEP_MARK, "keep", False
            elif ext in PROTECTED_EXTS:
                chk, tag, state = PROTECT_MARK, "prot", False
            else:
                chk, tag, state = DEL_MARK, "dup", True
            cid = self.tree.insert(
                parent, "end", text=name,
                values=(chk, os.path.dirname(path), human_size(size),
                        fmt_time(mtime), md5[:16] + "…" if md5 else "",
                        sha[:16] + "…" if sha else ""),
                tags=(tag, self._ext_tag_of(ext)))
            children.append((cid, path))
            self.item_state[cid] = state
            self.item_meta[cid] = (gi, fi)
            self.file_ext[cid] = ext
        self.item_state[parent] = True
        self.item_meta[parent] = (gi, -1)
        self.groups.append({
            "parent": parent, "children": children, "files": files,
            "md5": md5, "sha256": sha, "keeps": keeps,
            "user_keeps": set(keep_set),
            "keep": keeps[0] if keeps else None, "size": size,
        })
        self._refresh_group_head(gi)

    def _size_of(self, path):
        try:
            return os.path.getsize(path)
        except OSError:
            return 0

    def _prune_deleted(self):
        """删除完成后清理列表：移除「已删」行；组内只剩保留份时整组移除。"""
        for gi, g in enumerate(self.groups):
            if not self.tree.exists(g["parent"]):
                continue
            alive = []
            for cid, path in g["children"]:
                if (not self.tree.exists(cid)
                        or self.tree.set(cid, "chk") == T('已删')
                        or not _exists(path)):
                    if self.tree.exists(cid):
                        self.tree.delete(cid)
                    self.item_state.pop(cid, None)
                    self.item_meta.pop(cid, None)
                    self.file_ext.pop(cid, None)
                else:
                    alive.append((cid, path))
            if len(alive) != len(g["children"]):
                g["children"] = alive
                alive_paths = {p for _, p in alive}
                g["files"] = [f for f in g["files"] if f[0] in alive_paths]
                for fi, (cid, _p) in enumerate(alive):   # 重编索引
                    self.item_meta[cid] = (gi, fi)
            if alive and all(p in set(g.get("keeps", ())) for _, p in alive):
                # 只剩保留份 → 该组已完成使命，整组从列表移除
                if self.tree.exists(g["parent"]):
                    self.tree.delete(g["parent"])
                self.item_state.pop(g["parent"], None)
                self.item_meta.pop(g["parent"], None)
                g["children"] = []
                g["files"] = []

    def _refresh_group_head(self, gi):
        g = self.groups[gi]
        if not g["children"] or not self.tree.exists(g["parent"]):
            return                       # 已清空的组不再刷新
        checked = sum(1 for cid, _ in g["children"] if self.item_state.get(cid))
        total = len(g["children"])
        if checked == total and total > 0:
            state = ALL_MARK          # 整组都被勾选，一份都不会留
        elif checked:
            state = f"{T('删 ')}{checked}"
        else:
            state = "—"
        self.tree.set(g["parent"], "chk", state)
        free = g["size"] * checked
        base = f"{T('组 ')}{gi + 1}  ·  {total}{T(' 个文件  ·  ')}{human_size(g['size'])}"
        if len(g.get("keeps", ())) > 1:
            base += f"{T('  ·  保留 ')}{len(g['keeps'])}{T(' 份（每个目录一份）')}"
        if free:
            base += f"{T('  ·  可释放 ')}{human_size(free)}"
        self.tree.item(g["parent"], text=base)

    def _show_stats(self, s):
        self.stat_lbl.configure(
            text=(f"{T('重复组 ')}{s['groups']}{T('  ·  冗余文件 ')}{s['dup_files']}{T(' 个  ·  ')}"
                  f"{T('可释放 ')}{human_size(s['wasted'])}{T('  ·  共扫描 ')}{s['scanned']}{T(' 个文件')}"
                  f"（{human_size(s['total_bytes'])}{T('），耗时 ')}{s['elapsed']:.1f}s"))
        self._update_counter()

    def _update_counter(self):
        n = sum(1 for iid, v in self.item_state.items()
                if v and self.item_meta.get(iid, (0, -1))[1] >= 0)
        total = sum(g["size"] for g in self.groups
                    for cid, _ in g["children"] if self.item_state.get(cid))
        direct = (self.del_mode.get() == "direct")
        self.btn_del.configure(
            text=f"{T('永久删除') if direct else T('删除到回收站')} ({n})")
        self.counter_lbl.configure(
            text=f"{T('已勾选 ')}{n}{T(' 个文件 · 预计释放 ')}{human_size(total)} · "
                 + (T('直接删除，不可还原') if direct else T('删除走回收站可还原')))
        self.status.configure(
            text=f"{T('已勾选 ')}{n}{T(' 个文件，预计释放 ')}{human_size(total)}。"
                 + (T('直接删除不可还原，请确认列表无误。')
                    if direct else T('删除走回收站，可随时还原。')))

    # ---------- 按扩展名批量操作
    def _ext_tag_of(self, ext):
        """返回该扩展名的着色 tag；首次遇到时分配下一个颜色。"""
        tag = self.ext_color.get(ext)
        if tag is None:
            idx = len(self.ext_color) % len(EXT_PALETTE)
            tag = f"ecolor{idx}"
            self.ext_color[ext] = tag
        return tag

    def _ext_color_of(self, ext):
        tag = self._ext_tag_of(ext)
        idx = int(tag.replace("ecolor", ""))
        return EXT_PALETTE[idx]

    def _clear_ext_panel(self):
        for wdg in self._ext_inner.winfo_children():
            wdg.destroy()
        self.ext_vars.clear()
        self.ext_applied.clear()
        self._ext_rows.clear()
        self._ext_frames.clear()
        ttk.Label(self._ext_inner, style="Hint.TLabel",
                  text=T('扫描完成后，此处会列出扫到的\n全部文件扩展名，勾选即整类删除，\n取消勾选即整类保留。'),
                  justify="left").pack(anchor="w")
        self._update_ext_summary()

    def _ext_stats(self):
        """ext -> [checked, total, wasted]。统计不含每组保留份。"""
        stats = defaultdict(lambda: [0, 0, 0])
        for gi, g in enumerate(self.groups):
            keeps = g.get("keeps", ())
            for cid, path in g["children"]:
                if path in keeps:
                    continue
                ext = self.file_ext.get(cid, T('(无)'))
                st = stats[ext]
                st[1] += 1
                if self.item_state.get(cid):
                    st[0] += 1
                    st[2] += g["size"]
        return stats

    def _build_ext_panel(self):
        """扫描结束后按扩展名生成批量勾选列表（按可释放空间降序）。"""
        if not self.groups:
            self._clear_ext_panel()
            return
        stats = self._ext_stats()
        for wdg in self._ext_inner.winfo_children():
            wdg.destroy()
        self.ext_vars.clear()
        self.ext_applied.clear()
        self._ext_rows.clear()
        self._ext_frames.clear()

        self._ext_inner.columnconfigure(0, weight=1)
        self._ext_inner.columnconfigure(1, weight=1)

        for idx, (ext, (checked, total, wasted)) in enumerate(sorted(
                stats.items(), key=lambda kv: (-kv[1][2], -kv[1][1], kv[0]))):
            is_prot = ext in PROTECTED_EXTS
            var = tk.StringVar(value="0" if is_prot
                               else ("1" if checked == total
                                     else ("0" if checked == 0 else "part")))
            self.ext_vars[ext] = var
            self.ext_applied[ext] = False if is_prot else (checked == total and total > 0)
            fr = ttk.Frame(self._ext_inner)
            # 两列网格：每行不再显示数量/容量，信息统一在下方共享信息区
            fr.grid(row=idx // 2, column=idx % 2, sticky="w", pady=1, padx=(0, 4))
            self._ext_frames[ext] = fr
            tk.Label(fr, width=2, bg=self._ext_color_of(ext),
                     relief="flat", highlightthickness=0).pack(side="left", padx=(0, 3))
            cb = ttk.Checkbutton(fr, text=ext + (T('（程序文件）') if is_prot else ""),
                                 variable=var,
                                 command=lambda e=ext: self._on_ext_toggle(e))
            if is_prot:
                cb.state(["disabled"])     # 程序文件：整类豁免，禁止批量勾删
            cb.pack(side="left")
        self._update_ext_summary()

    def _on_ext_toggle(self, ext):
        """勾选/取消某扩展名。
        勾选：该类冗余文件全部标记删除（每组保留份仍显示「保留」，
              由安全锁保证每组至少留一份）。
        取消：该扩展名的所有文件（含保留份）全部取消删除标记，
              即「这一类文件一个都不删」。
        """
        target = not self.ext_applied.get(ext, False)
        if ext in PROTECTED_EXTS:
            # 程序文件整类豁免：批量面板不允许触发
            return
        changed = 0
        for gi, g in enumerate(self.groups):
            keeps = g.get("keeps", ())
            for cid, path in g["children"]:
                if self.file_ext.get(cid) != ext:
                    continue
                if target and path in keeps:
                    # 保留份不标记删除，维持「保留」显示
                    self.item_state[cid] = False
                    mark = KEEP_MARK
                else:
                    self.item_state[cid] = target
                    mark = DEL_MARK if target else KEEP_MARK
                    uk = g.setdefault("user_keeps", set())
                    if target:
                        uk.discard(path)
                    else:
                        uk.add(path)
                try:
                    self.tree.set(cid, "chk", mark)
                except tk.TclError:
                    pass
                changed += 1
        for gi in range(len(self.groups)):
            self._refresh_group_head(gi)
        self._update_counter()
        self._refresh_ext_panel()
        self.status.configure(
            text=f"{T('已将 ')}{changed}{T(' 个 ')}{ext}{T(' 文件标记为「')}{T('删除') if target else T('保留')}」"
                 f"（{T('每组保留份由安全锁保护') if target else T('该扩展名全部文件都不会删除')}）。")

    def _refresh_ext_panel(self):
        """按当前勾选状态刷新扩展名面板的三态与统计文字。"""
        if not self.ext_vars:
            return
        stats = self._ext_stats()
        # 冗余份已全部删除的扩展名：整行从面板移除（列表已无该类信息）
        for ext in [e for e, f in self._ext_frames.items()
                    if stats.get(e, (0, 0, 0))[1] == 0]:
            fr = self._ext_frames.pop(ext, None)
            if fr is not None:
                fr.destroy()
            self.ext_vars.pop(ext, None)
            self.ext_applied.pop(ext, None)
            self._ext_rows.pop(ext, None)
        for ext, var in self.ext_vars.items():
            if ext in PROTECTED_EXTS:
                continue               # 受保护类：固定未勾选，不随批量操作变化
            checked, total, wasted = stats.get(ext, (0, 0, 0))
            self.ext_applied[ext] = (checked == total and total > 0)
            var.set("1" if (total > 0 and checked == total)
                    else ("0" if checked == 0 else "part"))
        self._update_ext_summary()

    def _update_ext_summary(self):
        """共享信息区：勾选 1 类显示该类明细，勾选多类显示合计。"""
        if not hasattr(self, "ext_sum_lbl"):
            return
        if not self.ext_vars:
            self.ext_sum_lbl.configure(
                text=T('共享信息区：扫描完成后显示所选扩展名的\n文件数与占用容量'))
            return
        stats = self._ext_stats()
        sel = [e for e, v in self.ext_vars.items()
               if v.get() != "0" and e not in PROTECTED_EXTS]
        if not sel:
            self.ext_sum_lbl.configure(
                text=T('未选择扩展名 —— 勾选上方任一扩展名即可整类标记删除'))
            return
        total_n = sum(stats.get(e, (0, 0, 0))[1] for e in sel)
        del_n = sum(stats.get(e, (0, 0, 0))[0] for e in sel)
        cap = sum(stats.get(e, (0, 0, 0))[2] for e in sel)
        if len(sel) == 1:
            self.ext_sum_lbl.configure(
                text=f"{sel[0]}{T('  ·  删除 ')}{del_n}/{total_n}{T(' 个文件')}"
                     f"{T('  ·  可释放 ')}{human_size(cap)}")
        else:
            head = "、".join(sel[:3]) + ("…" if len(sel) > 3 else "")
            self.ext_sum_lbl.configure(
                text=f"{T('已选 ')}{len(sel)}{T(' 类：')}{head}\n"
                     f"{T('删除 ')}{del_n}/{total_n}{T(' 个文件  ·  可释放 ')}{human_size(cap)}")

    # ---------- 文件定位（只定位不执行）
    def _path_of_iid(self, iid):
        gi, fi = self.item_meta.get(iid, (-1, -1))
        if gi < 0 or fi < 0:
            return None
        try:
            return self.groups[gi]["children"][fi][1]
        except (IndexError, KeyError):
            return None

    def on_tree_dblclick(self, ev):
        """双击：打开所在文件夹并选中该文件（不执行文件）。"""
        if self.tree.identify_region(ev.x, ev.y) != "cell":
            return None
        if self.tree.identify_column(ev.x) == "#1":
            return None                    # 勾选列保持只切换标记
        iid = self.tree.identify_row(ev.y)
        path = self._path_of_iid(iid)
        if not path:
            return None                    # 组标题行：不动作，保留默认展开行为
        ok, tip = reveal_in_explorer(path)
        self.status.configure(text=tip)
        return "break"

    def on_tree_right(self, ev):
        iid = self.tree.identify_row(ev.y)
        if not iid or iid not in self.item_meta:
            return None
        path = self._path_of_iid(iid)
        if not path:
            return None                    # 组标题行不弹菜单
        self.tree.selection_set(iid)
        self.tree.focus(iid)
        self._ctx_path = path
        try:
            self._ctx_menu.tk_popup(ev.x_root, ev.y_root)
        finally:
            self._ctx_menu.grab_release()
        return "break"

    def _ctx_reveal(self):
        if self._ctx_path:
            ok, tip = reveal_in_explorer(self._ctx_path)
            self.status.configure(text=tip)

    def _ctx_copy_path(self):
        if self._ctx_path:
            self.root.clipboard_clear()
            self.root.clipboard_append(self._ctx_path)
            self.status.configure(text=f"{T('已复制完整路径：')}{self._ctx_path}")

    def _ctx_copy_name(self):
        if self._ctx_path:
            name = os.path.basename(self._ctx_path)
            self.root.clipboard_clear()
            self.root.clipboard_append(name)
            self.status.configure(text=f"{T('已复制文件名：')}{name}")

    # ---------- 勾选交互
    def on_tree_click(self, ev):
        region = self.tree.identify_region(ev.x, ev.y)
        if region == "cell":
            col = self.tree.identify_column(ev.x)
            if col == "#1":
                iid = self.tree.identify_row(ev.y)
                if iid:
                    self.toggle(iid)
                    return "break"
        return None

    def on_space(self, _ev):
        for iid in self.tree.selection():
            self.toggle(iid)

    def toggle(self, iid):
        gi, fi = self.item_meta.get(iid, (-1, -1))
        if gi < 0:
            return
        swap_msg = None
        if fi == -1:
            g = self.groups[gi]
            target = not all(self.item_state.get(c) for c, _ in g["children"])
            for cid, _ in g["children"]:
                if self.file_ext.get(cid) in PROTECTED_EXTS:
                    continue          # 程序文件不受组级开关影响
                self.item_state[cid] = target
                self.tree.set(cid, "chk", DEL_MARK if target else KEEP_MARK)
        else:
            new = not self.item_state.get(iid, False)
            self.item_state[iid] = new
            self.tree.set(iid, "chk", DEL_MARK if new else KEEP_MARK)
            # 记录用户手动改动的保留意图：安全锁据此保护手动保留份
            uk = self.groups[gi].setdefault("user_keeps", set())
            path = self.groups[gi]["children"][fi][1]
            if new:
                uk.discard(path)
            else:
                uk.add(path)
            # 单文件改动后检测成对互换（不依赖先点哪一边）
            swap_msg = self._maybe_dir_swap(gi)
        self._refresh_group_head(gi)
        self._update_counter()
        self._refresh_ext_panel()
        if swap_msg:
            # 放在最后：避免被 _update_counter 的提示覆盖
            self.status.configure(text=swap_msg)

    # ---------- 目录优先级的批量互换（仅本次运行有效，不写配置）
    def _maybe_dir_swap(self, gi):
        """检测一次「保留份被换到另一个目录」的成对互换。

        判定不依赖点击顺序：改组当前恰好只有 1 个保留、该保留不是扫描时的
        默认保留份、而默认保留份已被标为删除，即视为一次互换。
        3 个以上副本的组同样适用（只关心在哪两个目录之间互换）。
        """
        g = self.groups[gi]
        keeps = g.get("keeps") or ()
        if not keeps or not g["children"]:
            return
        default_keep = keeps[0]
        cur_keep, free_keep = None, 0
        for cid, path in g["children"]:
            if self.file_ext.get(cid) in PROTECTED_EXTS:
                continue
            if not self.item_state.get(cid):
                free_keep += 1
                cur_keep = path
        if free_keep != 1 or not cur_keep:
            return
        if cur_keep == default_keep:
            # 保留份已回到默认份：若本组此前被批量调整过，询问是否一并撤销
            return self._maybe_undo_dir_swap(gi)
        default_cid = next((c for c, p in g["children"] if p == default_keep), None)
        if default_cid is None or not self.item_state.get(default_cid):
            return                       # 默认保留份没有被改成删除，不算互换
        from_dir = os.path.dirname(default_keep)
        to_dir = os.path.dirname(cur_keep)
        if not from_dir or not to_dir or from_dir.lower() == to_dir.lower():
            return None
        return self._apply_dir_swap(from_dir, to_dir)

    def _apply_dir_swap(self, from_dir, to_dir):
        """把「to_dir 优先于 from_dir」套用到所有同时含这两个目录的组。

        只处理这两个目录的直接子文件（不含子目录）；只有一个目录的组不动，
        避免整组被删空；其它目录的副本继续标记删除，保持每组 1 份。
        """
        hit = []
        for gi, g in enumerate(self.groups):
            if not g["children"]:
                continue
            dirs = {os.path.dirname(p) for _, p in g["children"]}
            if from_dir in dirs and to_dir in dirs:
                hit.append(gi)
        if not hit:
            return f"{T('已记录：')}{to_dir}{T(' 优先于 ')}{from_dir}{T('（暂无其它同结构组）')}"
        key = (from_dir.lower(), to_dir.lower())
        confirmed = bool(self._dir_swap_ok.get(key))
        if not confirmed:
            ans = messagebox.askyesno(
                APP_NAME,
                T('检测到保留 / 删除互换：\n\n') +
                f"{T('  原保留目录：')}{from_dir}\n"
                f"{T('  改为保留目录：')}{to_dir}\n\n"
                f"{T('是否把「')}{to_dir}{T(' 优先于 ')}{from_dir}{T('」批量套用到\n')}"
                f"{T('其它 ')}{len(hit)}{T(' 个同时含这两个目录的组？\n\n')}"
                + T('· 只影响这两个目录下的文件，不含子目录\n· 每组仍只保留 1 份，其它目录的副本继续标删除\n· 选「否」不记账，下次互换仍会再次询问\n· 仅本次运行有效；随时可用\n  「操作 → 重置目录互换偏好」清空重来'))
            if not ans:
                return (T('本次只调整了这一组（未批量套用；下次互换会再次询问）'))
            self._dir_swap_ok[key] = True
        done = 0
        for gi in hit:
            g = self.groups[gi]
            to_items = [(c, p) for c, p in g["children"]
                        if os.path.dirname(p) == to_dir]
            keep_cid, keep_path = min(to_items, key=lambda cp: (len(cp[1]), cp[1]))
            for cid, p in g["children"]:
                if self.file_ext.get(cid) in PROTECTED_EXTS:
                    continue
                want_del = (cid != keep_cid)
                self.item_state[cid] = want_del
                self.tree.set(cid, "chk", DEL_MARK if want_del else KEEP_MARK)
            g["user_keeps"] = {keep_path}
            self._refresh_group_head(gi)
            self._swap_touched[gi] = (from_dir, to_dir)   # 供反向恢复
            done += 1
        self._update_counter()
        self._refresh_ext_panel()
        tail = T('，沿用本次运行已确认的偏好') if confirmed else ""
        return (f"{T('已按「')}{to_dir}{T(' 优先于 ')}{from_dir}{T('」批量调整 ')}{done}{T(' 个组')}{tail}"
                f"{T('（可重复执行；操作 → 重置目录互换偏好 可清空重来）')}")

    # ---------- 反向恢复（把互换做回默认份，支持反复来回）
    def _maybe_undo_dir_swap(self, gi):
        pair = self._swap_touched.get(gi)
        if not pair:
            return None
        from_dir, to_dir = pair
        others = [g2 for g2, p in self._swap_touched.items()
                  if p == pair and g2 != gi]
        if not others:
            return self._undo_dir_swap(gi)
        ans = messagebox.askyesno(
            APP_NAME,
            T('检测到已恢复默认保留份：\n\n') +
            f"{T('  该组当前保留：')}{self.groups[gi].get('keeps', ('',))[0]}\n\n"
            f"{T('这一组此前按「')}{to_dir}{T(' 优先于 ')}{from_dir}{T('」批量调整过。\n')}"
            f"{T('是否把同样调整过的其它 ')}{len(others)}{T(' 个组也一并恢复？\n\n')}"
            + T('· 恢复 = 回到扫描时的默认保留份（路径最短）\n· 只影响这些组，其它手动标记保持不变'))
        if not ans:
            self._swap_touched.pop(gi, None)
            return T('本次只恢复了这一组（其它组保持当前标记）')
        return self._undo_dir_swap(gi)

    def _undo_dir_swap(self, gi):
        pair = self._swap_touched.get(gi)
        if not pair:
            return None
        from_dir, to_dir = pair
        targets = [g2 for g2, p in self._swap_touched.items() if p == pair]
        done = 0
        for g2 in targets:
            g = self.groups[g2]
            keeps = g.get("keeps") or ()
            if not keeps:
                continue
            default_keep = keeps[0]
            for cid, p in g["children"]:
                if self.file_ext.get(cid) in PROTECTED_EXTS:
                    self.item_state[cid] = False
                    self.tree.set(cid, "chk", PROTECT_MARK)
                    continue
                want_del = (p != default_keep)
                self.item_state[cid] = want_del
                self.tree.set(cid, "chk", DEL_MARK if want_del else KEEP_MARK)
            g["user_keeps"] = {default_keep}
            self._refresh_group_head(g2)
            self._swap_touched.pop(g2, None)
            done += 1
        self._dir_swap_ok.pop((from_dir.lower(), to_dir.lower()), None)
        self._update_counter()
        self._refresh_ext_panel()
        return (f"{T('已恢复 ')}{done}{T(' 个组为默认保留份')}"
                f"{T('（撤销「')}{to_dir}{T(' 优先于 ')}{from_dir}」）")

    def reset_dir_swap(self):
        """清空本次运行累积的目录互换偏好与批量记录，不改动当前标记。"""
        n = len(self._dir_swap_ok) + len(self._swap_touched)
        self._dir_swap_ok.clear()
        self._swap_touched.clear()
        self.status.configure(
            text=(f"{T('已清空 ')}{n}{T(' 条目录互换偏好，下次互换会重新询问')}" if n
                  else T('当前没有目录互换偏好（本就每次都会询问）')))

    def bulk(self, value):
        for g in self.groups:
            for cid, _ in g["children"]:
                if self.file_ext.get(cid) in PROTECTED_EXTS:
                    # 程序文件不受「全部选中」影响，恒为保护状态
                    self.item_state[cid] = False
                    self.tree.set(cid, "chk", PROTECT_MARK)
                    continue
                self.item_state[cid] = value
                self.tree.set(cid, "chk", DEL_MARK if value else KEEP_MARK)
            # 批量操作重置手动保留意图：全删→回到默认保留份；全留→记录全部
            g["user_keeps"] = set(g.get("keeps", ())) if value \
                else {p for _, p in g["children"]}
        for gi in range(len(self.groups)):
            self._refresh_group_head(gi)
        self._update_counter()
        self._refresh_ext_panel()

    def reset_marks(self):
        # 恢复默认标记 = 同时放弃本次运行的目录互换偏好，之后可重新询问
        self._dir_swap_ok.clear()
        self._swap_touched.clear()
        for gi, g in enumerate(self.groups):
            keeps = g.get("keeps", ())
            g["user_keeps"] = set(keeps)
            for cid, path in g["children"]:
                keep = (path in keeps)
                if not keep and self.file_ext.get(cid) in PROTECTED_EXTS:
                    self.item_state[cid] = False
                    self.tree.set(cid, "chk", PROTECT_MARK)
                else:
                    self.item_state[cid] = not keep
                    self.tree.set(cid, "chk", KEEP_MARK if keep else DEL_MARK)
            self._refresh_group_head(gi)
        self._update_counter()
        self._refresh_ext_panel()

    # ---------- 删除
    def delete_selected(self):
        targets = []
        for iid, v in self.item_state.items():
            gi, fi = self.item_meta.get(iid, (-1, -1))
            if v and fi >= 0:
                targets.append((iid, self.groups[gi]["children"][fi][1]))
        if not targets:
            messagebox.showinfo(APP_NAME, T('没有勾选任何文件。'))
            return

        total = 0
        for _, p in targets:
            try:
                total += os.path.getsize(p)
            except OSError:
                pass

        # 检查是否会把某个组整个删空
        wiped = []
        auto_ids = []
        if not self.allow_wipe.get():
            kept_paths = set()
            for gi, g in enumerate(self.groups):
                if g["children"] and all(self.item_state.get(c) for c, _ in g["children"]):
                    saved = set(g.get("keeps", ())) | set(g.get("user_keeps", ()))
                    if saved:
                        kept_paths.update(saved)
                        wiped.append(gi + 1)
            auto_saved = 0
            if kept_paths:
                before = len(targets)
                auto_ids = [iid for (iid, p) in targets if p in kept_paths]
                targets = [(iid, p) for (iid, p) in targets if p not in kept_paths]
                auto_saved = before - len(targets)
        else:
            auto_saved = 0
            for gi, g in enumerate(self.groups):
                if g["children"] and all(self.item_state.get(c) for c, _ in g["children"]):
                    wiped.append(gi + 1)

        if not targets:
            messagebox.showinfo(
                APP_NAME,
                f"{T('选中的 ')}{auto_saved}{T(' 个文件都属于「整组被全选」的情况，')}"
                f"{T('已按安全设置全部保留。\n\n如需真的删空整组，请勾选左侧的')}"
                f"{T('「允许整组删空」。')}")
            return

        total = 0
        for _, p in targets:
            try:
                total += os.path.getsize(p)
            except OSError:
                pass

        direct = (self.del_mode.get() == "direct")
        if direct:
            msg = f"{T('⚠ 将永久删除 ')}{len(targets)}{T(' 个文件，预计释放 ')}{human_size(total)}。\n\n" \
                  f"{T('不经过回收站，删除后无法还原！请确认列表无误。')}"
        else:
            msg = f"{T('即将把 ')}{len(targets)}{T(' 个文件移入回收站，预计释放 ')}{human_size(total)}。\n\n" \
                  f"{T('文件不会被永久删除，可在回收站的「还原」中找回。')}"
        if auto_saved:
            msg += f"{T('\n\n安全保护：有 ')}{auto_saved}{T(' 个文件因所在组被整组勾选，')}" \
                   f"{T('已自动保留未删除（涉及 ')}{len(wiped)}{T(' 个组）。')}"
        if wiped and self.allow_wipe.get():
            msg += T('\n\n⚠ 危险：以下组的所有副本都被勾选，删除后该组将一份不剩：\n') \
                   + "、".join(f"{T('组 ')}{i}" for i in wiped[:15]) \
                   + ("…" if len(wiped) > 15 else "")

        if not messagebox.askyesno(APP_NAME, msg + T('\n\n确认继续？'), icon="warning"):
            return

        self.pb.start(12)
        self.root.update_idletasks()
        if direct:
            failed = delete_permanently([p for _, p in targets])
            permanent = len(targets) - len(failed)
        else:
            failed = move_to_recycle_bin([p for _, p in targets])
        self.pb.stop()

        ok_count = len(targets) - len(failed)
        failed_set = set(failed)
        removed = 0
        permanent = len(targets) - len(failed) if direct else 0
        for iid, p in targets:
            if p in failed_set:
                continue
            self.item_state[iid] = False
            try:
                extag = self._ext_tag_of(self.file_ext.get(iid, ""))
                self.tree.item(iid, values=(T('已删'),) + tuple(self.tree.item(iid, "values"))[1:],
                               tags=("warn", extag))
            except tk.TclError:
                pass
            removed += 1

        # 回收站失败 → 说明真实原因，提供「永久删除（二次确认）/ 跳过」
        if failed and not direct:
            biggest = max(os.path.getsize(p) for p in failed
                          if os.path.exists(p)) if any(os.path.exists(p) for p in failed) else 0
            if messagebox.askyesno(
                    APP_NAME,
                    f"{len(failed)}{T(' 个文件无法移入回收站。\n\n')}"
                    f"{T('最常见原因：文件体积超过回收站容量上限（回收站默认约为磁盘\n')}"
                    f"{T('空间的 5%~10%，数十 GB 的大文件经常放不下；本次最大 ')}"
                    f"{human_size(biggest)}{T('）。\n也可能是文件被占用、权限不足或路径过长。\n\n')}"
                    f"{T('—— 是（Yes）：永久删除这些文件，不可还原！\n')}"
                    f"{T('—— 否（No）：跳过，保留这些文件（默认推荐）')}",
                    icon="warning"):
                failed2 = delete_permanently(failed)
                permanent = len(failed) - len(failed2)
                perm_set = set(failed) - set(failed2)
                failed = failed2
                for iid, p in targets:
                    if p in perm_set:
                        self.item_state[iid] = False
                        try:
                            extag = self._ext_tag_of(self.file_ext.get(iid, ""))
                            self.tree.item(
                                iid,
                                values=(T('已删'),) + tuple(self.tree.item(iid, "values"))[1:],
                                tags=("warn", extag))
                        except tk.TclError:
                            pass
                        removed += 1

        # 被安全保护自动保留的文件，界面上同步改回「保留」
        for iid in auto_ids:
            self.item_state[iid] = False
            try:
                extag = self._ext_tag_of(self.file_ext.get(iid, ""))
                self.tree.set(iid, "chk", KEEP_MARK)
                self.tree.item(iid, tags=("keep", extag))
            except tk.TclError:
                pass

        # 清理列表：已删行移除；组内只剩保留份时整组移除
        self._prune_deleted()

        for gi in range(len(self.groups)):
            self._refresh_group_head(gi)
        self._update_counter()

        tail = f"，{len(failed)}{T(' 个失败')}" if failed else ""
        perm_tip = f"{T('，永久删除 ')}{permanent}{T(' 个')}" if permanent else ""
        saved_tip = f"{T('，另自动保留 ')}{len(auto_ids)}{T(' 份')}" if auto_ids else ""
        self._refresh_ext_panel()
        if removed:
            if direct:
                self.status.configure(
                    text=f"{T('已永久删除 ')}{removed}{T(' 个文件')}{tail}{saved_tip}{T('（不可还原）。')}")
            else:
                self.status.configure(
                    text=f"{T('已删除 ')}{removed}{T(' 个文件（回收站 ')}{removed - permanent}{T(' 个')}{perm_tip}）{tail}{saved_tip}。")
        else:
            self.status.configure(text=T('没有文件被删除。'))
        if failed:
            reasons = [f"{os.path.basename(p)} — {LAST_DELETE_ERRORS.get(p, T('原因未知'))}"
                       for p in failed[:8]]
            hint = ""
            if any(T('权限不足') in LAST_DELETE_ERRORS.get(p, "") for p in failed):
                hint = (T('\n\n提示：出现「权限不足」通常是文件所在目录的 NTFS 权限\n或文件所有者不属于当前账户。可关闭本程序后，\n右键 DupFinder.exe →「以管理员身份运行」再重试。'))
            messagebox.showwarning(
                APP_NAME,
                f"{len(failed)}{T(' 个文件删除失败，真实原因如下：\n\n')}" + "\n".join(reasons)
                + ("\n…" if len(failed) > 8 else "") + hint)

    # ---------- 导出
    def _write_csv(self, path):
        """把当前扫描结果写入 CSV（供手动导出与自动备份共用）。

        采用「先写临时文件、写完再原子替换」的方式，避免写入被中断时
        留下 0 字节的残缺报告（v1.9 曾因 execv 暴力重启导致该问题）。
        """
        tmp = path + ".tmp"
        try:
            with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow([T('组号'), T('文件名'), T('完整路径'), T('大小(字节)'), T('修改时间'),
                            "MD5", "SHA-256", T('建议保留'), T('当前标记')])
                rows = 0
                for gi, g in enumerate(self.groups):
                    for cid, (full, name, mtime) in zip(g["children"], g["files"]):
                        w.writerow([
                            gi + 1, name, full, g["size"],
                            fmt_time(mtime), g["md5"] or "", g.get("sha256") or "",
                            T('是') if full in g.get("keeps", ()) else "",
                            T('待删除') if self.item_state.get(cid) else "",
                        ])
                        rows += 1
            if rows == 0:
                # 没有任何可写记录：删除临时文件，不生成空洞报告
                try:
                    os.remove(tmp)
                except OSError:
                    pass
                return False
            os.replace(tmp, path)
            return True
        finally:
            # 兜底：若中途异常，清掉可能残留的临时文件
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass

    def _app_dir(self):
        """程序所在目录（exe 或源码）。"""
        if getattr(sys, "frozen", False):
            return os.path.dirname(sys.executable)
        return os.path.dirname(os.path.abspath(__file__))

    def _auto_backup_csv(self):
        """扫描完成后自动在程序目录生成当天日期的备份 CSV。"""
        if not self.groups:
            return None
        path = os.path.join(
            self._app_dir(),
            f"DupFinder-重复文件扫描结果_{time.strftime('%Y-%m-%d')}.csv")
        try:
            if self._write_csv(path):
                return path
            return None
        except OSError as exc:
            _log(f"auto backup csv failed: {exc}")
            return None

    def export_csv(self):
        if not self.groups:
            messagebox.showinfo(APP_NAME, T('还没有扫描结果可导出。'))
            return
        path = filedialog.asksaveasfilename(
            title=T('保存扫描报告'), defaultextension=".csv",
            initialfile=f"dupfinder_{time.strftime('%Y%m%d_%H%M%S')}.csv",
            filetypes=[(T('CSV 文件'), "*.csv")])
        if not path:
            return
        try:
            self._write_csv(path)
            self.status.configure(text=f"{T('报告已导出：')}{path}")
            if messagebox.askyesno(APP_NAME, T('报告已导出，是否打开所在文件夹？')):
                os.startfile(os.path.dirname(path))
        except OSError as exc:
            messagebox.showerror(APP_NAME, f"{T('导出失败：')}{exc}")


# ---------------------------------------------------------------- 辅助

def _log(msg):
    """windowed 打包模式下 sys.stderr/stdout 可能为 None，写日志要容错。"""
    stream = sys.stderr or sys.stdout
    if stream is None:
        return
    try:
        print(msg, file=stream)
    except Exception:
        pass


def human_size(n):
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def fmt_time(ts):
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))
    except (ValueError, OSError):
        return ""



def _app_icon_path():
    """定位 ico：打包后从 _MEIPASS，源码运行时从脚本目录。"""
    candidates = []
    if getattr(sys, "frozen", False):
        base = getattr(sys, "_MEIPASS", "")
        if base:
            candidates.append(os.path.join(base, "文件查重工具.ico"))
    try:
        candidates.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "文件查重工具.ico"))
    except Exception:
        pass
    candidates.append(os.path.join(os.getcwd(), "文件查重工具.ico"))
    for c in candidates:
        if c and os.path.exists(c):
            return c
    return None

def apply_window_icon(root):
    p = _app_icon_path()
    if not p:
        return
    try:
        root.iconbitmap(p)
    except Exception:
        pass

def _cleanup_stale_mei():
    """清理本程序遗留的陈旧 _MEI 临时目录（onefile 解压残留）。

    只处理 %TEMP% 下名字匹配 _MEI* 且明显早于当前进程的目录；清理失败
    （被占用/权限不足）一律静默跳过，绝不影响本进程运行。
    """
    if sys.platform != "win32":
        return
    try:
        tmp = os.environ.get("TEMP") or os.environ.get("TMP")
        if not tmp or not os.path.isdir(tmp):
            return
        import time as _t
        now = _t.time()
        my_mei = os.path.realpath(getattr(sys, "_MEIPASS", "") or "")
        for name in os.listdir(tmp):
            if not name.startswith("_MEI"):
                continue
            p = os.path.join(tmp, name)
            try:
                if not os.path.isdir(p) or os.path.realpath(p) == my_mei:
                    continue
                # 只清理 10 分钟以上的目录，避免误删正在运行的其它 onefile 程序
                if now - os.path.getmtime(p) < 600:
                    continue
                import shutil as _sh
                _sh.rmtree(p, ignore_errors=True)
            except Exception:
                continue
    except Exception:
        return


def main():
    if sys.platform != "win32":
        _log(T('本工具针对 Windows 设计。'))
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    _cleanup_stale_mei()
    root = tk.Tk()
    apply_window_icon(root)
    App(root)
    # 语言切换重启的新实例：主动把窗口激活并置于最前
    if os.environ.get("DUPFINDER_LANG_RESTART") == "1":
        root.after(0, lambda: _bring_window_to_front(root))
    root.mainloop()


if __name__ == "__main__":
    main()
