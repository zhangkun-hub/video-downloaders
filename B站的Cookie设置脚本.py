#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
B站Cookie设置脚本（自定义保存路径）
"""

import os
import sys

# ====== 自定义路径配置 ======
COOKIE_DIR = r"F:\视频\b站视频"
# F盘不存在时回退到脚本所在目录
if not os.path.exists(os.path.splitdrive(COOKIE_DIR)[0] + os.sep):
    print("⚠️  未检测到F盘，Cookie将保存到脚本所在目录")
    COOKIE_DIR = os.path.dirname(os.path.abspath(__file__))
COOKIE_FILE = os.path.join(COOKIE_DIR, "bilibili_cookies.txt")
# ===========================

def ensure_dir():
    """确保目标目录存在"""
    os.makedirs(COOKIE_DIR, exist_ok=True)

def setup_cookie_manual():
    """手动设置Cookie"""
    ensure_dir()  # 确保目录存在
    print("=" * 60)
    print("🎬 B站Cookie设置工具")
    print("=" * 60)
    print("\n请按照以下步骤获取Cookie：")
    print("")
    print("1. 在浏览器中登录B站 (www.bilibili.com)")
    print("2. 按F12打开开发者工具")
    print("3. 点击'Network'(网络)标签")
    print("4. 刷新页面 (F5)")
    print("5. 在请求列表中找到www.bilibili.com")
    print("6. 点击它，在右侧找到'Request Headers'(请求头)")
    print("7. 找到'Cookie'字段")
    print("8. 复制整个Cookie值")
    print("")
    print("或者更简单的方法：")
    print("1. 登录B站后，在地址栏输入：javascript:alert(document.cookie)")
    print("2. 按回车")
    print("3. 复制弹出框中的所有内容")
    print("")
    print("=" * 60)
    
    cookie_input = input("\n请粘贴您的Cookie（回车结束输入）:\n")

    cookie_str = cookie_input.strip()
    
    # 清理Cookie字符串
    cookie_str = ' '.join(cookie_str.split())  # 移除多余空格
    
    # 检查关键字段
    required_fields = ['SESSDATA', 'bili_jct', 'DedeUserID']
    missing_fields = []
    
    for field in required_fields:
        if field not in cookie_str:
            missing_fields.append(field)
    
    if missing_fields:
        print(f"\n⚠️  警告：缺少关键Cookie字段: {', '.join(missing_fields)}")
        print("这可能导致无法下载充电专属视频")
        proceed = input("是否继续保存? (y/n): ").lower()
        if proceed != 'y':
            print("❌ 已取消")
            return False
    
    # 保存Cookie到自定义路径
    with open(COOKIE_FILE, 'w', encoding='utf-8') as f:
        f.write(cookie_str)
    
    print(f"\n✅ Cookie已保存到 {COOKIE_FILE}")
    print(f"   文件大小: {len(cookie_str)} 字符")
    
    # 显示部分Cookie（不显示完整值）
    cookies = {}
    for item in cookie_str.split(';'):
        item = item.strip()
        if '=' in item:
            key, value = item.split('=', 1)
            cookies[key] = value
    
    print(f"   包含的Cookie字段: {len(cookies)} 个")
    for key in cookies.keys():
        print(f"   - {key}")
    
    return True

def setup_cookie_from_browser():
    """从浏览器自动获取Cookie"""
    ensure_dir()  # 确保目录存在
    try:
        import browser_cookie3
        
        print("🔍 正在从浏览器获取Cookie...")
        
        # 尝试各种浏览器
        browsers = [
            ('Chrome', browser_cookie3.chrome),
            ('Edge', browser_cookie3.edge),
            ('Firefox', browser_cookie3.firefox),
            ('Opera', browser_cookie3.opera),
            ('Brave', browser_cookie3.brave),
        ]
        
        for browser_name, browser_func in browsers:
            try:
                print(f"   尝试 {browser_name}...")
                cookies = browser_func(domain_name='.bilibili.com')
                
                if cookies:
                    cookie_dict = {}
                    for cookie in cookies:
                        cookie_dict[cookie.name] = cookie.value
                    
                    # 构建cookie字符串
                    cookie_str = '; '.join([f'{k}={v}' for k, v in cookie_dict.items()])
                    
                    # 检查是否包含关键cookie
                    required_cookies = ['SESSDATA', 'bili_jct', 'DedeUserID']
                    if all(req in cookie_dict for req in required_cookies):
                        with open(COOKIE_FILE, 'w', encoding='utf-8') as f:
                            f.write(cookie_str)
                        
                        print(f"✅ 从 {browser_name} 成功获取Cookie")
                        print(f"   已保存到 {COOKIE_FILE}")
                        return True
            except Exception as e:
                continue
        
        print("❌ 无法从浏览器获取完整Cookie")
        return False
        
    except ImportError:
        print("❌ 未安装 browser-cookie3 库")
        print("💡 可以安装: pip install browser-cookie3")
        return False

def test_cookie():
    """测试Cookie是否有效"""
    if not os.path.exists(COOKIE_FILE):
        print(f"❌ 未找到cookie文件: {COOKIE_FILE}")
        return False
    
    with open(COOKIE_FILE, 'r', encoding='utf-8') as f:
        cookie_str = f.read().strip()
    
    if not cookie_str:
        print("❌ cookie文件为空")
        return False
    
    import requests
    
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 Edg/120.0.0.0',
        'Cookie': cookie_str
    }
    
    try:
        print("🔍 测试登录状态...")
        response = requests.get('https://api.bilibili.com/x/web-interface/nav', 
                               headers=headers, timeout=5)
        
        if response.status_code == 200:
            data = response.json()
            if data.get('code') == 0 and data.get('data', {}).get('isLogin', False):
                username = data['data'].get('uname', '未知')
                print(f"✅ Cookie有效！登录用户: {username}")
                return True
            else:
                print("❌ Cookie无效或已过期")
                return False
        else:
            print(f"❌ 请求失败: HTTP {response.status_code}")
            return False
            
    except Exception as e:
        print(f"❌ 测试失败: {e}")
        return False

def main():
    """主函数"""
    print("=" * 60)
    print("🎬 B站Cookie管理器")
    print("=" * 60)
    
    if os.path.exists(COOKIE_FILE):
        print(f"📁 已发现现有cookie文件: {COOKIE_FILE}")
        choice = input("是否重新设置Cookie? (y/n): ").lower()
        if choice != 'y':
            print("使用现有Cookie文件")
            test_cookie()
            return
    
    print("\n请选择Cookie获取方式:")
    print("1. 手动粘贴Cookie")
    print("2. 从浏览器自动获取 (需要browser-cookie3)")
    print("3. 测试现有Cookie")
    print("4. 退出")
    
    choice = input("\n请选择 (1-4): ").strip()
    
    if choice == '1':
        setup_cookie_manual()
    elif choice == '2':
        if not setup_cookie_from_browser():
            print("\n⚠️  自动获取失败，请尝试手动方式")
            setup_cookie_manual()
    elif choice == '3':
        if os.path.exists(COOKIE_FILE):
            test_cookie()
        else:
            print(f"❌ 未找到cookie文件: {COOKIE_FILE}")
    elif choice == '4':
        print("👋 退出")
        return
    else:
        print("❌ 无效选择")
    
    # 最后测试一次
    if os.path.exists(COOKIE_FILE):
        print("\n" + "=" * 60)
        test_cookie()

if __name__ == "__main__":
    main()