#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
B站Cookie一键设置脚本（手动获取 + 自动验证保存）

使用流程（先登录 bilibili.com，然后任选一种方式获取）：
方式A（无需装任何东西）：
  1. 按 F12 打开开发者工具 → Network（网络）标签 → F5 刷新页面
  2. 点任意 www.bilibili.com 的请求 → Request Headers 里找到 Cookie 一行
  3. 右键它的值 → Copy value
  4. 运行本脚本 → 自动读取剪贴板并验证
方式B（一次性装扩展，之后最快）：
  1. Edge 装 cookie 导出扩展（如 Get cookies.txt）
  2. 登录后点扩展图标 → Export，保存到 Downloads/cookies.txt
  3. 运行本脚本 → 自动读取该文件并验证

注意：SESSDATA 是 HttpOnly cookie，控制台的 document.cookie 拿不到它，不要用
"""

import os
import subprocess

# ====== 自定义路径配置 ======
COOKIE_DIR = r"F:\视频\b站视频"
# F盘不存在时回退到脚本所在目录
if not os.path.exists(os.path.splitdrive(COOKIE_DIR)[0] + os.sep):
    print("⚠️  未检测到F盘，Cookie将保存到脚本所在目录")
    COOKIE_DIR = os.path.dirname(os.path.abspath(__file__))
COOKIE_FILE = os.path.join(COOKIE_DIR, "bilibili_cookies.txt")
# ===========================

REQUIRED_FIELDS = ["SESSDATA", "bili_jct", "DedeUserID"]
# 判定字符串是否为B站Cookie的特征字段
COOKIE_MARKERS = ["SESSDATA=", "buvid3=", "bili_jct=", "DedeUserID="]


def read_clipboard():
    """读取剪贴板文本（Windows PowerShell），不是B站Cookie则返回None"""
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"],
            capture_output=True, timeout=5,
        )
        text = result.stdout.decode("gbk", errors="replace").strip()
        if any(marker in text for marker in COOKIE_MARKERS):
            return text
    except Exception:
        pass
    return None


def read_extension_export():
    """读取扩展导出的 Netscape 格式 cookies.txt（Downloads 目录）"""
    path = os.path.join(os.path.expanduser("~"), "Downloads", "cookies.txt")
    if not os.path.isfile(path):
        return None
    try:
        parts = []
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                cols = line.split("\t")
                if len(cols) >= 7 and "bilibili.com" in cols[0]:
                    parts.append(f"{cols[5]}={cols[6]}")
        cookie_str = "; ".join(parts)
        if any(marker in cookie_str for marker in COOKIE_MARKERS):
            return cookie_str
    except Exception:
        pass
    return None


def test_and_save(cookie_str: str) -> bool:
    """验证登录状态，有效则保存到 Cookie 文件"""
    import requests  # 延迟导入

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 Edg/120.0.0.0",
        "Cookie": cookie_str,
    }
    try:
        print("🔍 验证登录状态...")
        response = requests.get(
            "https://api.bilibili.com/x/web-interface/nav", headers=headers, timeout=10
        )
        data = response.json()
        if data.get("code") == 0 and data.get("data", {}).get("isLogin", False):
            print(f"✅ Cookie有效！登录用户: {data['data'].get('uname', '未知')}")
        else:
            cookie_dict = dict(p.split("=", 1) for p in cookie_str.split("; ") if "=" in p)
            if "SESSDATA" not in cookie_dict:
                print("❌ 缺少 SESSDATA 字段")
                print("   SESSDATA 是 HttpOnly cookie，控制台的 document.cookie 拿不到")
                print("   请改用 Network 面板复制 Cookie 请求头（见下方指引）")
            else:
                print("❌ Cookie无效或已过期，请重新获取")
            return False
    except Exception as e:
        print(f"❌ 验证失败: {e}")
        return False

    cookie_dict = dict(p.split("=", 1) for p in cookie_str.split("; ") if "=" in p)
    missing = [f for f in REQUIRED_FIELDS if f not in cookie_dict]
    if missing:
        print(f"⚠️  缺少关键字段: {', '.join(missing)}（可能影响充电视频下载）")

    os.makedirs(COOKIE_DIR, exist_ok=True)
    with open(COOKIE_FILE, "w", encoding="utf-8") as f:
        f.write(cookie_str)
    print(f"✅ Cookie已保存到 {COOKIE_FILE}")
    return True


def print_guides():
    """打印两种获取方式的详细步骤"""
    print("\n" + "=" * 60)
    print("请先登录 bilibili.com，然后按任一方式获取Cookie：")
    print("=" * 60)
    print("方式A（无需装任何东西）：")
    print("  1. 按 F12 打开开发者工具 → Network（网络）标签")
    print("  2. 按 F5 刷新页面")
    print("  3. 点任意 www.bilibili.com 开头的请求")
    print("  4. 右侧 Request Headers 里找到 Cookie 一行")
    print("  5. 右键该行的值 → Copy value（整段复制）")
    print("方式B（一次性装扩展，之后每次最快）：")
    print("  1. Edge 装 cookie 导出扩展（如 Get cookies.txt）")
    print("  2. 点扩展图标 → Export，保存到 Downloads/cookies.txt")
    print("=" * 60)


def manual_paste():
    """手动粘贴兜底"""
    cookie_input = input("\n请粘贴Cookie（回车结束输入）:\n")
    cookie_str = " ".join(cookie_input.strip().split())
    if cookie_str:
        test_and_save(cookie_str)
    else:
        print("❌ 未输入Cookie")


def main():
    print("=" * 60)
    print("🎬 B站Cookie一键设置")
    print("=" * 60)

    # 依次尝试：剪贴板 → 扩展导出文件
    sources = []
    clipboard = read_clipboard()
    if clipboard:
        sources.append(("剪贴板", clipboard))
    exported = read_extension_export()
    if exported:
        sources.append(("Downloads/cookies.txt", exported))

    if sources:
        for name, cookie_str in sources:
            print(f"\n🔎 尝试 {name} 中的 Cookie...")
            if test_and_save(cookie_str):
                return
        print("\n⚠️  以上来源的 Cookie 均无效，请重新获取")

    print_guides()
    manual_paste()


if __name__ == "__main__":
    main()
    input("\n按回车键退出...")
