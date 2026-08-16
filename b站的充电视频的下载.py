import requests
import json
import re
import time
import os
import tempfile
import threading
import queue
import socket
from typing import Tuple, Dict, Optional, List
from tqdm import tqdm
import sys
import hashlib
import urllib.parse
import subprocess
import shutil
from concurrent.futures import ThreadPoolExecutor, as_completed
import urllib3
from requests.adapters import HTTPAdapter, Retry
import psutil

# 禁用SSL警告
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

class BilibiliVideoDownloader:
    def __init__(self, base_dir: str = None, cookie_file: str = None, max_workers: int = 4):
        """
        初始化下载器
        
        Args:
            base_dir: 基础目录，用于存放cookie文件和下载的视频
            cookie_file: cookie文件名，默认从基础目录下的bilibili_cookies.txt读取
            max_workers: 最大下载线程数
        """
        # 优化系统socket设置
        socket.setdefaulttimeout(30)
        
        # 创建自定义session
        self.session = requests.Session()
        
        # 配置HTTP适配器（连接池、重试策略）
        retry_strategy = Retry(
            total=3,
            backoff_factor=1,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["HEAD", "GET", "OPTIONS"]
        )
        
        adapter = HTTPAdapter(
            max_retries=retry_strategy,
            pool_connections=20,
            pool_maxsize=30,
            pool_block=False
        )
        
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)
        
        # 设置session超时
        self.session.timeout = 30
        
        # 禁用SSL验证（可提高速度，但降低安全性）
        self.session.verify = False
        
        self.base_headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 Edg/120.0.0.0',
            'Referer': 'https://www.bilibili.com/',
            'Origin': 'https://www.bilibili.com',
            'Accept': 'application/json, text/plain, */*',
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
            'Accept-Encoding': 'gzip, deflate, br',
            'Connection': 'keep-alive',
            'Cache-Control': 'no-cache',
            'Pragma': 'no-cache',
            'sec-ch-ua': '"Not_A Brand";v="8", "Chromium";v="120", "Microsoft Edge";v="120"',
            'sec-ch-ua-mobile': '?0',
            'sec-ch-ua-platform': '"Windows"',
            'Sec-Fetch-Dest': 'empty',
            'Sec-Fetch-Mode': 'cors',
            'Sec-Fetch-Site': 'same-site',
        }
        
        # 设置基础目录
        if base_dir:
            self.base_dir = base_dir
        else:
            # 默认使用当前脚本所在目录
            self.base_dir = os.path.dirname(os.path.abspath(__file__))
        
        # 设置cookie文件路径
        if cookie_file:
            self.cookie_file = cookie_file
        else:
            self.cookie_file = os.path.join(self.base_dir, "bilibili_cookies.txt")
        
        print(f"📁 基础目录: {self.base_dir}")
        print(f"🍪 Cookie文件: {self.cookie_file}")
        print(f"🚀 多线程设置: {max_workers} 线程")
        
        # 检查系统资源
        self._check_system_resources()
        
        # 确保基础目录存在
        os.makedirs(self.base_dir, exist_ok=True)
        
        # 从环境变量或文件中读取cookie
        self.cookies = self._load_cookies()
        if self.cookies:
            self.session.cookies.update(self._parse_cookies(self.cookies))
        
        # 访问密钥
        self.access_key = None
        
        # 多线程设置
        self.max_workers = max_workers
        self.download_speed = 0
        self.downloaded_bytes = 0
        self.start_time = 0
        
        # 锁用于线程同步
        self.lock = threading.Lock()
        
        # 系统资源信息
        self.system_info = self._get_system_info()
        
    def _check_system_resources(self):
        """检查系统资源"""
        print("🔍 检查系统资源...")
        
        # 检查内存
        mem = psutil.virtual_memory()
        mem_total_gb = mem.total / (1024**3)
        mem_available_gb = mem.available / (1024**3)
        mem_percent = mem.percent
        
        print(f"   💾 内存: {mem_total_gb:.1f}GB 可用 ({mem_available_gb:.1f}GB) 使用率: {mem_percent}%")
        
        # 检查CPU
        cpu_count = os.cpu_count()
        cpu_percent = psutil.cpu_percent(interval=0.1)
        print(f"   🖥️  CPU: {cpu_count}核心 使用率: {cpu_percent:.1f}%")
        
        # 检查磁盘空间
        try:
            disk = psutil.disk_usage(self.base_dir)
            disk_free_gb = disk.free / (1024**3)
            print(f"   💿 磁盘剩余空间: {disk_free_gb:.1f}GB")
        except:
            print(f"   💿 磁盘剩余空间: 未知")
        
        # 检查FFmpeg
        try:
            result = subprocess.run(['ffmpeg', '-version'], capture_output=True, text=True)
            if result.returncode == 0:
                print("   ✅ FFmpeg: 已安装")
            else:
                print("   ❌ FFmpeg: 未安装或不可用")
        except:
            print("   ❌ FFmpeg: 未安装或不可用")
    
    def _get_system_info(self) -> Dict:
        """获取系统信息用于优化"""
        system_info = {
            'cpu_cores': os.cpu_count() or 4,
            'total_memory_gb': psutil.virtual_memory().total / (1024**3),
            'available_memory_gb': psutil.virtual_memory().available / (1024**3),
            'has_ssd': self._detect_fast_storage(),
        }
        return system_info
    
    def _detect_fast_storage(self) -> bool:
        """检测是否使用快速存储"""
        try:
            # Windows系统通常C盘是SSD
            if os.name == 'nt':
                import win32api
                import win32file
                
                drive = os.path.splitdrive(self.base_dir)[0]
                if drive:
                    # 获取磁盘类型
                    drive_type = win32file.GetDriveType(drive + '\\')
                    # DRIVE_FIXED通常是硬盘，可能是SSD或HDD
                    # 更准确的检测需要其他方法
                    return True  # 简化处理，假设都是快速存储
        except:
            pass
        return True  # 默认假设是快速存储
    
    def _parse_cookies(self, cookie_str: str) -> Dict:
        """解析cookie字符串为字典"""
        cookies = {}
        if cookie_str:
            for item in cookie_str.split(';'):
                item = item.strip()
                if '=' in item:
                    key, value = item.split('=', 1)
                    cookies[key.strip()] = value.strip()
        return cookies
    
    def _clean_cookie(self, cookie_str: str) -> str:
        """清理cookie字符串"""
        if not cookie_str:
            return ""
        parts = [part.strip() for part in cookie_str.split(';') if part.strip()]
        return '; '.join(parts)
    
    def _load_cookies(self) -> Optional[str]:
        """从多种来源加载cookie"""
        # 1. 首先尝试从指定的cookie文件读取
        if os.path.exists(self.cookie_file):
            try:
                with open(self.cookie_file, 'r', encoding='utf-8') as f:
                    cookie = f.read().strip()
                    if cookie:
                        print(f"✅ 从指定文件加载cookie: {self.cookie_file}")
                        return self._clean_cookie(cookie)
            except Exception as e:
                print(f"⚠️  读取cookie文件失败: {e}")
        
        # 2. 从环境变量读取
        cookie_env = os.getenv('BILIBILI_COOKIE')
        if cookie_env:
            print("✅ 从环境变量加载cookie")
            return self._clean_cookie(cookie_env)
            
        # 3. 尝试从浏览器获取
        browser_cookie = self._get_cookie_from_browser()
        if browser_cookie:
            print("✅ 从浏览器获取cookie")
            return browser_cookie
        
        print("⚠️  未找到有效的cookie，充电专属视频可能无法下载")
        print("💡 请按照以下步骤获取cookie：")
        print("   1. 在浏览器中登录B站")
        print("   2. 访问 https://www.bilibili.com")
        print("   3. 按F12打开开发者工具")
        print("   4. 进入Application/存储 → Cookies → https://www.bilibili.com")
        print("   5. 复制所有cookie值")
        print(f"   6. 保存到 {self.cookie_file} 文件中")
        
        return None
    
    def _get_cookie_from_browser(self) -> Optional[str]:
        """尝试从浏览器获取cookie"""
        try:
            import browser_cookie3
            
            browsers = [
                browser_cookie3.chrome,
                browser_cookie3.edge,
                browser_cookie3.firefox,
                browser_cookie3.opera,
                browser_cookie3.brave,
                browser_cookie3.safari,
                browser_cookie3.vivaldi,
            ]
            
            required_cookies = ['SESSDATA', 'bili_jct', 'DedeUserID', 'sid']
            
            for browser_func in browsers:
                try:
                    cookies = browser_func(domain_name='.bilibili.com')
                    cookie_dict = {}
                    for cookie in cookies:
                        if cookie.name in required_cookies:
                            cookie_dict[cookie.name] = cookie.value
                    
                    if all(req in cookie_dict for req in required_cookies):
                        cookie_str = '; '.join([f'{k}={v}' for k, v in cookie_dict.items()])
                        return cookie_str
                except:
                    continue
        except ImportError:
            print("⚠️  未安装browser-cookie3库，无法自动获取浏览器cookie")
            print("💡 可以安装: pip install browser-cookie3")
        
        return None
    
    def _clean_filename(self, filename: str) -> str:
        """彻底清理文件名，移除所有可能引起问题的字符"""
        # Windows文件名非法字符
        illegal_chars = r'[\\/*?:"<>|\']'
        filename = re.sub(illegal_chars, '', filename)
        
        # 移除中文特殊标点和其他可能引起问题的字符
        chinese_special = r'[，。！？；："「」『』【】《》〈〉（）［］｛｝‘’"～·、]'
        filename = re.sub(chinese_special, ' ', filename)
        
        # 移除控制字符
        filename = re.sub(r'[\x00-\x1f\x7f-\x9f]', '', filename)
        
        # 替换连续的空格为单个空格
        filename = re.sub(r'\s+', ' ', filename)
        
        # 移除开头和结尾的空格
        filename = filename.strip()
        
        # 如果清理后为空，使用默认名称
        if not filename:
            filename = f"bilibili_video_{int(time.time())}"
        
        # 限制文件名长度
        if len(filename) > 100:
            filename = filename[:100]
        
        return filename
    
    def _generate_wbi_sign(self, params: Dict) -> Dict:
        """生成WBI签名（B站新版API签名）"""
        # 获取WBI密钥
        wbi_keys = self._get_wbi_keys()
        if not wbi_keys:
            return params
        
        # 分离img_key和sub_key
        img_key = wbi_keys[0]
        sub_key = wbi_keys[1]
        
        # 检查密钥长度
        if len(img_key) < 32 or len(sub_key) < 32:
            print(f"⚠️  WBI密钥长度异常: img_key={len(img_key)}, sub_key={len(sub_key)}")
            return params
        
        # 混合密钥
        mixin_key_enc_tab = [
            46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35, 27, 43, 5, 49,
            33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13, 37, 48, 7, 16, 24, 55, 40,
            61, 26, 17, 0, 1, 60, 51, 30, 4, 22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11,
            36, 20, 34, 44, 52
        ]
        
        # 修复索引越界问题
        mixin_key = ''.join([img_key[i % 32] for i in mixin_key_enc_tab])[:32]
        
        # 参数排序
        params_sorted = dict(sorted(params.items()))
        query = urllib.parse.urlencode(params_sorted)
        
        # 添加w_rid
        w_rid = hashlib.md5((query + mixin_key).encode()).hexdigest()
        params['w_rid'] = w_rid
        
        return params
    
    def _get_wbi_keys(self) -> Tuple[str, str]:
        """获取WBI密钥"""
        try:
            nav_url = "https://api.bilibili.com/x/web-interface/nav"
            headers = {
                **self.base_headers,
                'Cookie': self.cookies if self.cookies else '',
            }
            
            response = self.session.get(nav_url, headers=headers, timeout=5)
            if response.status_code == 200:
                data = response.json()
                if data.get('code') == 0 and 'wbi_img' in data.get('data', {}):
                    wbi_img = data['data']['wbi_img']
                    img_key = wbi_img['img_url'].split('/')[-1].split('.')[0]
                    sub_key = wbi_img['sub_url'].split('/')[-1].split('.')[0]
                    
                    if len(img_key) >= 32 and len(sub_key) >= 32:
                        return img_key, sub_key
                    else:
                        print(f"⚠️  WBI密钥长度不足: img_key={len(img_key)}, sub_key={len(sub_key)}")
                        return None
        except Exception as e:
            print(f"⚠️  获取WBI密钥失败: {e}")
        
        return None
    
    def extract_bvid(self, url: str) -> Optional[str]:
        """从B站URL中提取BV号"""
        patterns = [
            r'BV[a-zA-Z0-9]{10}',
            r'video/(BV[a-zA-Z0-9]{10})',
            r'bilibili\.com/video/(BV[a-zA-Z0-9]{10})'
        ]
        
        for pattern in patterns:
            match = re.search(pattern, url)
            if match:
                bvid = match.group(1) if len(match.groups()) > 0 else match.group()
                print(f"✅ 提取到BV号: {bvid}")
                return bvid
        
        print(f"❌ 无法从URL中提取BV号: {url}")
        return None
    
    def get_video_info(self, bvid: str) -> Tuple[Optional[int], Optional[str], Optional[Dict]]:
        """获取视频信息（cid、标题和视频详情）"""
        # 使用简单的参数，不进行WBI签名
        params = {
            'bvid': bvid,
        }
        
        api_url = f"https://api.bilibili.com/x/web-interface/view"
        
        headers = {
            **self.base_headers,
            'Referer': f'https://www.bilibili.com/video/{bvid}',
        }
        
        # 添加cookie到headers
        if self.cookies:
            headers['Cookie'] = self.cookies
        
        try:
            print(f"📡 正在获取视频信息...")
            response = self.session.get(api_url, headers=headers, params=params, timeout=10)
            
            if response.status_code == 200:
                data = response.json()
                
                if data['code'] == 0:
                    video_data = data['data']
                    cid = video_data['cid']
                    title = video_data['title']
                    
                    print(f"✅ 获取视频信息成功")
                    print(f"   📝 原始标题: {title}")
                    
                    # 检查是否为充电专属视频
                    if video_data.get('rights', {}).get('elec', 0) == 1:
                        print("🔋 检测到充电专属视频")
                        
                        for page in video_data.get('pages', []):
                            if page.get('cid') == cid:
                                if page.get('duration', 0) < 300:
                                    print("⚠️  警告: 视频可能只有试看部分")
                    
                    # 清理标题
                    safe_title = self._clean_filename(title)
                    print(f"   🆔 安全标题: {safe_title}")
                    
                    return cid, safe_title, video_data
                else:
                    error_msg = data.get('message', '未知错误')
                    print(f"❌ API错误: {error_msg}")
                    
                    if "大会员" in error_msg or "充电" in error_msg or "权限" in error_msg:
                        print("💡 提示：这是充电专属视频，需要登录已充电账号")
                    
                    return None, None, None
            else:
                print(f"❌ 请求失败: HTTP {response.status_code}")
                return None, None, None
                
        except Exception as e:
            print(f"❌ 获取视频信息时出错: {e}")
            return None, None, None
    
    def check_login_status(self) -> bool:
        """检查登录状态"""
        if not self.cookies:
            return False
        
        try:
            nav_url = "https://api.bilibili.com/x/web-interface/nav"
            headers = {
                **self.base_headers,
                'Cookie': self.cookies,
            }
            
            response = self.session.get(nav_url, headers=headers, timeout=5)
            if response.status_code == 200:
                data = response.json()
                if data.get('code') == 0 and data.get('data', {}).get('isLogin', False):
                    username = data['data'].get('uname', '未知')
                    vip_status = data['data'].get('vip', {}).get('status', 0)
                    vip_type = data['data'].get('vip', {}).get('type', 0)
                    
                    print(f"✅ 登录状态: 已登录 (用户: {username})")
                    if vip_status == 1:
                        vip_types = {0: "无大会员", 1: "月度大会员", 2: "年度大会员"}
                        print(f"🌟 大会员状态: {vip_types.get(vip_type, '未知')}")
                    
                    return True
                else:
                    print("❌ 登录状态: 未登录或cookie已失效")
                    return False
            else:
                print(f"❌ 检查登录状态失败: HTTP {response.status_code}")
                return False
        except Exception as e:
            print(f"❌ 检查登录状态时出错: {e}")
            return False
    
    def get_play_urls(self, bvid: str, cid: int, quality: int = 80) -> Tuple[Optional[str], Optional[str], Dict, Optional[int]]:
        """获取播放URL，支持充电专属视频"""
        quality_map = {
            16: "360P 流畅",
            32: "480P 清晰", 
            64: "720P 高清",
            74: "720P 高帧率",
            80: "1080P 高清",
            112: "1080P+ 高码率",
            116: "1080P 高帧率",
            120: "4K 超清",
            125: "HDR 真彩",
            126: "杜比视界"
        }
        
        print(f"\n📊 可用清晰度选项：")
        for qid, desc in quality_map.items():
            print(f"   {qid:3d}: {desc}")
        
        print(f"🎯 已选择: {quality} - {quality_map.get(quality, '未知')}")
        
        # 尝试多种API接口
        api_endpoints = [
            # 接口1: 旧版接口
            {
                'url': "https://api.bilibili.com/x/player/playurl",
                'params': {
                    'bvid': bvid,
                    'cid': cid,
                    'qn': quality,
                    'fnval': 4048,
                    'fnver': 0,
                    'fourk': 1,
                    'platform': 'pc',
                    'high_quality': 1,
                }
            },
            # 接口2: 纯DASH接口
            {
                'url': "https://api.bilibili.com/x/player/playurl",
                'params': {
                    'bvid': bvid,
                    'cid': cid,
                    'qn': quality,
                    'fnval': 16,
                    'fourk': 1,
                }
            },
            # 接口3: 简单接口
            {
                'url': "https://api.bilibili.com/x/player/playurl",
                'params': {
                    'bvid': bvid,
                    'cid': cid,
                    'qn': quality,
                }
            }
        ]
        
        headers = {
            **self.base_headers,
            'Referer': f'https://www.bilibili.com/video/{bvid}',
        }
        
        if self.cookies:
            headers['Cookie'] = self.cookies
        
        # 记录实际获取到的清晰度
        actual_quality = None
        
        # 尝试不同接口
        for i, endpoint in enumerate(api_endpoints):
            print(f"🔍 尝试接口 {i+1}: {endpoint['url']}")
            
            try:
                response = self.session.get(
                    endpoint['url'], 
                    headers=headers, 
                    params=endpoint['params'], 
                    timeout=15
                )
                
                if response.status_code == 200:
                    data = response.json()
                    
                    if data.get('code') == 0:
                        play_info = data.get('data', {})
                        
                        # 检查是否有dash格式
                        if 'dash' in play_info:
                            dash = play_info['dash']
                            
                            # 获取视频流
                            if dash.get('video'):
                                videos = sorted(dash['video'], key=lambda x: x.get('id', 0), reverse=True)
                                if videos:
                                    video_url = videos[0]['baseUrl']
                                    video_quality = videos[0].get('id', quality)
                                    actual_quality = video_quality
                                    
                                    # 显示视频信息
                                    if 'codecs' in videos[0]:
                                        print(f"   视频编码: {videos[0].get('codecs', '未知')}")
                                    if 'bandwidth' in videos[0]:
                                        bandwidth = videos[0].get('bandwidth', 0)
                                        print(f"   视频码率: {bandwidth/1000:.0f} kbps")
                                    
                                    # 检查清晰度
                                    if video_quality >= quality:
                                        print(f"✅ 接口 {i+1}: 获取到视频流 (质量: {video_quality} - {quality_map.get(video_quality, '未知')})")
                                    else:
                                        print(f"⚠️  接口 {i+1}: 实际清晰度低于所选 ({video_quality} < {quality})")
                                        print(f"   实际: {quality_map.get(video_quality, '未知')}，所选: {quality_map.get(quality, '未知')}")
                                        proceed = input("是否继续下载? (y/n): ").strip().lower()
                                        if proceed != 'y':
                                            continue
                                else:
                                    continue
                            
                            # 获取音频流
                            if dash.get('audio'):
                                audios = sorted(dash['audio'], key=lambda x: x.get('id', 0), reverse=True)
                                if audios:
                                    audio_url = audios[0]['baseUrl']
                                    if 'codecs' in audios[0]:
                                        print(f"   音频编码: {audios[0].get('codecs', '未知')}")
                                    if 'bandwidth' in audios[0]:
                                        audio_bandwidth = audios[0].get('bandwidth', 0)
                                        print(f"   音频码率: {audio_bandwidth/1000:.0f} kbps")
                                    print(f"✅ 接口 {i+1}: 获取到音频流")
                                else:
                                    continue
                            
                            # 构建下载headers
                            download_headers = {
                                'User-Agent': self.base_headers['User-Agent'],
                                'Referer': f'https://www.bilibili.com/video/{bvid}',
                                'Origin': 'https://www.bilibili.com',
                                'Accept': '*/*',
                                'Accept-Encoding': 'identity',
                                'Range': 'bytes=0-',
                            }
                            
                            if self.cookies:
                                download_headers['Cookie'] = self.cookies
                            
                            return video_url, audio_url, download_headers, actual_quality
                        
                        # 如果没有dash格式，尝试durl格式
                        elif 'durl' in play_info:
                            print(f"📼 接口 {i+1}: 检测到旧格式视频（FLV/MP4）")
                            if play_info['durl']:
                                video_url = play_info['durl'][0]['url']
                                actual_quality = play_info.get('quality', quality)
                                print(f"✅ 接口 {i+1}: 获取到视频流 (质量: {actual_quality} - {quality_map.get(actual_quality, '未知')})")
                                
                                download_headers = {
                                    'User-Agent': self.base_headers['User-Agent'],
                                    'Referer': f'https://www.bilibili.com/video/{bvid}',
                                    'Origin': 'https://www.bilibili.com',
                                    'Accept': '*/*',
                                    'Accept-Encoding': 'identity',
                                }
                                
                                if self.cookies:
                                    download_headers['Cookie'] = self.cookies
                                
                                return video_url, None, download_headers, actual_quality
                    
                    else:
                        error_msg = data.get('message', '未知错误')
                        error_code = data.get('code', -1)
                        print(f"❌ 接口 {i+1} 错误 (代码: {error_code}): {error_msg}")
                        
                        if error_code in [-404, -403, -101]:
                            continue
                
                else:
                    print(f"❌ 接口 {i+1} 请求失败: HTTP {response.status_code}")
            
            except Exception as e:
                print(f"❌ 接口 {i+1} 异常: {e}")
                continue
        
        print("❌ 所有接口都失败了")
        return None, None, {}, None
    
    def download_file_multithreaded(self, url: str, headers: Dict, filename: str, chunk_size: int = 1024 * 1024) -> bool:
        """多线程下载文件，大幅提高下载速度"""
        try:
            # 第一次请求获取文件大小
            response = self.session.head(url, headers=headers, timeout=10)
            
            if response.status_code == 403:
                print("❌ 403禁止访问，可能需要更新cookie或登录状态")
                return False
            
            total_size = int(response.headers.get('content-length', 0))
            if total_size == 0:
                print("⚠️  无法获取文件大小，使用单线程下载")
                return self.download_file_single(url, headers, filename, chunk_size)
            
            file_size_mb = total_size / (1024 * 1024)
            print(f"📥 开始多线程下载 ({self.max_workers}线程)")
            print(f"📊 文件大小: {file_size_mb:.2f} MB")
            
            # 根据文件大小调整线程数
            optimal_workers = self.max_workers
            if file_size_mb < 100:
                optimal_workers = min(2, self.max_workers)
            elif file_size_mb < 500:
                optimal_workers = min(4, self.max_workers)
            
            print(f"⚡ 使用 {optimal_workers} 个线程下载")
            
            # 初始化下载统计
            self.downloaded_bytes = 0
            self.start_time = time.time()
            
            # 计算每个线程的下载范围
            chunk_ranges = []
            chunk_size_per_thread = total_size // optimal_workers
            
            for i in range(optimal_workers):
                start = i * chunk_size_per_thread
                end = start + chunk_size_per_thread - 1 if i < optimal_workers - 1 else total_size - 1
                chunk_ranges.append((start, end))
            
            # 创建临时文件
            temp_files = []
            for i in range(optimal_workers):
                temp_file = f"{filename}.part{i}"
                temp_files.append(temp_file)
            
            # 创建下载队列
            download_queue = queue.Queue()
            for i, (start, end) in enumerate(chunk_ranges):
                download_queue.put((i, start, end, temp_files[i]))
            
            # 进度条
            progress_bar = tqdm(total=total_size, unit='B', unit_scale=True, 
                              desc=os.path.basename(filename)[:20], ncols=80)
            
            # 下载函数
            def download_chunk():
                while not download_queue.empty():
                    try:
                        thread_id, start, end, temp_file = download_queue.get_nowait()
                    except queue.Empty:
                        break
                    
                    chunk_headers = headers.copy()
                    chunk_headers['Range'] = f'bytes={start}-{end}'
                    
                    try:
                        response = self.session.get(url, headers=chunk_headers, stream=True, timeout=30)
                        
                        if response.status_code not in [200, 206]:
                            print(f"❌ 线程{thread_id}下载失败: HTTP {response.status_code}")
                            return False
                        
                        with open(temp_file, 'wb') as f:
                            for chunk in response.iter_content(chunk_size=chunk_size):
                                if chunk:
                                    f.write(chunk)
                                    with self.lock:
                                        self.downloaded_bytes += len(chunk)
                                        progress_bar.update(len(chunk))
                    
                    except Exception as e:
                        print(f"❌ 线程{thread_id}下载异常: {e}")
                        return False
                    
                    download_queue.task_done()
                return True
            
            # 使用线程池下载
            with ThreadPoolExecutor(max_workers=optimal_workers) as executor:
                futures = [executor.submit(download_chunk) for _ in range(optimal_workers)]
                results = [future.result() for future in as_completed(futures)]
            
            progress_bar.close()
            
            # 检查是否有线程失败
            if not all(results):
                print("❌ 部分线程下载失败")
                return False
            
            # 合并文件
            print("🔗 合并下载的分块...")
            merge_start_time = time.time()
            
            with open(filename, 'wb') as outfile:
                for temp_file in temp_files:
                    try:
                        with open(temp_file, 'rb') as infile:
                            shutil.copyfileobj(infile, outfile, 1024 * 1024)
                    except FileNotFoundError:
                        print(f"⚠️  临时文件不存在: {temp_file}")
                        return False
                    finally:
                        # 删除临时文件
                        try:
                            os.remove(temp_file)
                        except:
                            pass
            
            merge_time = time.time() - merge_start_time
            print(f"✅ 合并完成，耗时 {merge_time:.2f} 秒")
            
            # 验证文件大小
            final_size = os.path.getsize(filename)
            if final_size != total_size:
                print(f"⚠️  文件大小不匹配: 预期 {total_size}, 实际 {final_size}")
                return False
            
            # 计算最终速度
            total_time = time.time() - self.start_time
            speed_mbps = (total_size / total_time) / (1024 * 1024)
            print(f"✅ 多线程下载完成: {filename}")
            print(f"⏱️  总用时: {total_time:.2f}秒, 平均速度: {speed_mbps:.2f} MB/s")
            
            return True
            
        except Exception as e:
            print(f"❌ 多线程下载过程中出错: {e}")
            import traceback
            traceback.print_exc()
            return False
    
    def download_file_single(self, url: str, headers: Dict, filename: str, chunk_size: int = 1024 * 1024) -> bool:
        """单线程下载文件（备用）"""
        try:
            response = self.session.head(url, headers=headers, timeout=10)
            
            if response.status_code == 403:
                print("❌ 403禁止访问，可能需要更新cookie或登录状态")
                return False
            
            total_size = int(response.headers.get('content-length', 0))
            
            downloaded_size = 0
            mode = 'wb'
            if os.path.exists(filename):
                downloaded_size = os.path.getsize(filename)
                if downloaded_size < total_size:
                    mode = 'ab'
                    headers['Range'] = f'bytes={downloaded_size}-'
                    print(f"🔄 恢复下载: 已下载 {downloaded_size/(1024 * 1024):.2f} MB")
            
            response = self.session.get(url, headers=headers, stream=True, timeout=30)
            
            if response.status_code not in [200, 206]:
                print(f"❌ 下载失败: HTTP {response.status_code}")
                return False
            
            os.makedirs(os.path.dirname(filename) if os.path.dirname(filename) else '.', exist_ok=True)
            
            print(f"📥 下载 {os.path.basename(filename)}...")
            
            with open(filename, mode) as f:
                if total_size == 0:
                    f.write(response.content)
                    print(f"✅ 下载完成: {filename}")
                else:
                    total_to_download = total_size - downloaded_size
                    
                    with tqdm(total=total_to_download, unit='B', unit_scale=True, 
                              desc=os.path.basename(filename)[:20], 
                              initial=downloaded_size, ncols=80) as pbar:
                        for chunk in response.iter_content(chunk_size=chunk_size):
                            if chunk:
                                f.write(chunk)
                                pbar.update(len(chunk))
            
            final_size = os.path.getsize(filename)
            if total_size > 0 and final_size != total_size:
                print(f"⚠️  文件大小不匹配: 预期 {total_size}, 实际 {final_size}")
                return False
            
            print(f"✅ 下载完成: {filename} ({final_size/(1024 * 1024):.2f} MB)")
            return True
            
        except Exception as e:
            print(f"❌ 下载过程中出错: {e}")
            return False
    
    def download_file(self, url: str, headers: Dict, filename: str, chunk_size: int = 1024 * 1024) -> bool:
        """智能选择下载方式"""
        # 根据文件大小决定使用多线程还是单线程
        try:
            response = self.session.head(url, headers=headers, timeout=5)
            total_size = int(response.headers.get('content-length', 0))
            
            # 文件大于50MB且线程数大于1时使用多线程
            if total_size > 50 * 1024 * 1024 and self.max_workers > 1:
                return self.download_file_multithreaded(url, headers, filename, chunk_size)
            else:
                return self.download_file_single(url, headers, filename, chunk_size)
        except:
            return self.download_file_single(url, headers, filename, chunk_size)
    
    def _detect_audio_codec(self, audio_path: str) -> Optional[str]:
        """检测音频编码格式"""
        try:
            cmd = [
                'ffprobe',
                '-v', 'error',
                '-select_streams', 'a:0',
                '-show_entries', 'stream=codec_name',
                '-of', 'default=noprint_wrappers=1:nokey=1',
                audio_path
            ]
            
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            if result.returncode == 0:
                return result.stdout.strip()
        except:
            pass
        return None
    
    def _get_optimized_merge_command(self, video_path: str, audio_path: str, output_path: str) -> List[str]:
        """获取优化的合并命令"""
        cmd = ['ffmpeg', '-hide_banner', '-loglevel', 'error']
        
        # 输入文件
        cmd.extend(['-i', video_path])
        if audio_path and os.path.exists(audio_path):
            cmd.extend(['-i', audio_path])
        
        # 视频流处理（复制，不重新编码）
        cmd.extend(['-c:v', 'copy'])
        
        # 音频流处理
        if audio_path and os.path.exists(audio_path):
            # 检测音频编码
            audio_codec = self._detect_audio_codec(audio_path)
            
            # B站DASH格式的音频通常是AAC，可以直接复制
            if audio_codec and audio_codec.lower() in ['aac']:
                cmd.extend(['-c:a', 'copy'])
                print(f"✅ 音频编码为 {audio_codec}，使用流复制（最快）")
            else:
                # 重新编码为AAC
                cmd.extend(['-c:a', 'aac', '-b:a', '128k'])
                print(f"⚠️  音频编码为 {audio_codec if audio_codec else '未知'}，需要重新编码为AAC")
        else:
            print("⚠️  未检测到音频文件，只合并视频")
        
        # 优化参数
        cmd.extend([
            '-movflags', '+faststart',  # 优化网络播放
            '-map_metadata', '-1',      # 不复制元数据
            '-map_chapters', '-1',      # 不复制章节
            '-threads', str(min(8, self.system_info['cpu_cores'])),  # 使用多线程
            '-max_muxing_queue_size', '1024',  # 增加复用队列大小
            '-y',  # 覆盖输出文件
            output_path
        ])
        
        return cmd
    
    def _merge_with_ramdisk(self, video_path: str, audio_path: str, output_path: str) -> bool:
        """使用RAM磁盘加速合并（需要足够内存）"""
        try:
            # 计算所需内存
            video_size = os.path.getsize(video_path)
            audio_size = os.path.getsize(audio_path) if audio_path and os.path.exists(audio_path) else 0
            estimated_output_size = int((video_size + audio_size) * 1.1)  # 加10%余量
            
            # 检查可用内存
            available_memory = psutil.virtual_memory().available
            
            if available_memory < estimated_output_size * 2:
                print(f"⚠️  内存不足，无法使用RAM磁盘加速（需要{estimated_output_size*2/(1024**3):.1f}GB，可用{available_memory/(1024**3):.1f}GB）")
                return False
            
            print(f"💾 使用RAM磁盘加速合并（需要{estimated_output_size/(1024**3):.1f}GB内存）")
            
            # 创建临时目录（实际在内存中）
            temp_dir = tempfile.mkdtemp(prefix="ram_merge_")
            
            try:
                # 复制文件到临时目录
                temp_video = os.path.join(temp_dir, "video.m4s")
                temp_audio = os.path.join(temp_dir, "audio.m4s") if audio_path else None
                temp_output = os.path.join(temp_dir, "output.mp4")
                
                print("📥 复制文件到内存...")
                
                # 使用大缓冲区复制文件
                buffer_size = 1024 * 1024 * 64  # 64MB
                
                # 复制视频
                with open(video_path, 'rb') as src, open(temp_video, 'wb') as dst:
                    shutil.copyfileobj(src, dst, buffer_size)
                
                # 复制音频（如果有）
                if audio_path and os.path.exists(audio_path):
                    with open(audio_path, 'rb') as src, open(temp_audio, 'wb') as dst:
                        shutil.copyfileobj(src, dst, buffer_size)
                
                print("⚡ 在内存中合并文件...")
                
                # 在内存中执行合并
                start_time = time.time()
                
                # 构建命令
                cmd = self._get_optimized_merge_command(temp_video, temp_audio, temp_output)
                
                result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
                
                if result.returncode == 0:
                    # 将结果复制回硬盘
                    print("💾 将结果保存到硬盘...")
                    shutil.copy2(temp_output, output_path)
                    
                    elapsed_time = time.time() - start_time
                    file_size = os.path.getsize(output_path) / (1024 * 1024)
                    speed = file_size / elapsed_time if elapsed_time > 0 else 0
                    
                    print(f"✅ RAM磁盘合并完成! 耗时: {elapsed_time:.1f}秒, 速度: {speed:.1f} MB/s")
                    return True
                else:
                    print(f"❌ 内存合并失败: {result.stderr[:500]}")
                    return False
                    
            finally:
                # 清理临时文件
                try:
                    shutil.rmtree(temp_dir, ignore_errors=True)
                except:
                    pass
                    
        except Exception as e:
            print(f"❌ RAM磁盘合并失败: {e}")
            return False
    
    def _merge_basic(self, video_path: str, audio_path: str, output_path: str) -> bool:
        """基础合并方法"""
        try:
            start_time = time.time()
            
            cmd = self._get_optimized_merge_command(video_path, audio_path, output_path)
            
            print(f"🚀 执行命令: {' '.join(cmd[:8])}...")
            
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
            
            if result.returncode == 0:
                elapsed_time = time.time() - start_time
                file_size = os.path.getsize(output_path) / (1024 * 1024)
                speed = file_size / elapsed_time if elapsed_time > 0 else 0
                
                print(f"✅ 合并成功! 耗时: {elapsed_time:.1f}秒, 速度: {speed:.1f} MB/s")
                return True
            else:
                print(f"❌ 合并失败: {result.stderr[:500]}")
                return False
                
        except Exception as e:
            print(f"❌ 合并过程中出错: {e}")
            return False
    
    def merge_video_audio(self, video_path: str, audio_path: str, output_path: str) -> bool:
        """智能合并视频和音频"""
        try:
            print("🔧 合并视频和音频...")
            
            # 获取文件大小
            video_size_mb = os.path.getsize(video_path) / (1024 * 1024)
            audio_size_mb = os.path.getsize(audio_path) / (1024 * 1024) if audio_path and os.path.exists(audio_path) else 0
            total_size_mb = video_size_mb + audio_size_mb
            
            print(f"📊 文件大小: 视频 {video_size_mb:.1f}MB + 音频 {audio_size_mb:.1f}MB = 总计 {total_size_mb:.1f}MB")
            
            # 选择合并策略
            if total_size_mb > 500 and self.system_info['available_memory_gb'] > 8:
                # 大文件且有足够内存，尝试RAM磁盘
                print("🚀 尝试使用RAM磁盘加速合并...")
                if self._merge_with_ramdisk(video_path, audio_path, output_path):
                    return True
                else:
                    print("⚠️  RAM磁盘合并失败，回退到基础合并")
            
            # 基础合并
            print("⚡ 使用基础合并方法...")
            return self._merge_basic(video_path, audio_path, output_path)
            
        except Exception as e:
            print(f"❌ 合并过程中出错: {e}")
            import traceback
            traceback.print_exc()
            return False
    
    def _check_video_resolution(self, video_path: str, expected_quality: int) -> None:
        """检查视频的实际分辨率"""
        try:
            # 使用ffprobe检查视频信息
            cmd = [
                'ffprobe',
                '-v', 'error',
                '-select_streams', 'v:0',
                '-show_entries', 'stream=width,height,bit_rate,codec_name',
                '-of', 'csv=p=0',
                video_path
            ]
            
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            
            if result.returncode == 0 and result.stdout.strip():
                parts = result.stdout.strip().split(',')
                if len(parts) >= 4:
                    width, height, bitrate, codec = parts[:4]
                    width = int(width) if width else 0
                    height = int(height) if height else 0
                    bitrate = int(bitrate) if bitrate else 0
                    
                    print(f"📊 视频信息:")
                    print(f"   📏 分辨率: {width} × {height}")
                    print(f"   📦 编码: {codec}")
                    if bitrate > 0:
                        print(f"   📶 码率: {bitrate/1000:.0f} kbps")
                    else:
                        print(f"   📶 码率: 未知")
                    
                    # 根据分辨率判断清晰度
                    if height >= 2160:
                        actual_quality_desc = "4K"
                    elif height >= 1440:
                        actual_quality_desc = "2K"
                    elif height >= 1080:
                        actual_quality_desc = "1080P"
                    elif height >= 720:
                        actual_quality_desc = "720P"
                    elif height >= 480:
                        actual_quality_desc = "480P"
                    else:
                        actual_quality_desc = f"{height}P"
                    
                    print(f"   🎯 实际分辨率等级: {actual_quality_desc}")
                    
                    # 清晰度映射
                    quality_to_resolution = {
                        16: 360,   # 360P
                        32: 480,   # 480P
                        64: 720,   # 720P
                        74: 720,   # 720P高帧率
                        80: 1080,  # 1080P
                        112: 1080, # 1080P+高码率
                        116: 1080, # 1080P高帧率
                        120: 2160  # 4K
                    }
                    
                    if expected_quality in quality_to_resolution:
                        expected_height = quality_to_resolution[expected_quality]
                        if height >= expected_height:
                            print(f"✅ 分辨率达标: {height}P >= {expected_height}P")
                        else:
                            print(f"⚠️  分辨率不达标: {height}P < {expected_height}P")
                    
                    # 检查是否为高码率1080P
                    if height == 1080 and bitrate > 4000000:  # 大于4000kbps
                        print(f"✅ 检测到高码率1080P视频: {bitrate/1000:.0f} kbps")
                        print("   💡 这是112: 1080P+ 高码率视频")
                    elif height == 1080 and bitrate > 0:
                        print(f"📊 普通1080P视频: {bitrate/1000:.0f} kbps")
                        print("   💡 这是80: 1080P 高清视频")
                        
        except Exception as e:
            print(f"⚠️  检查视频分辨率失败: {e}")
    
    def download_and_merge_video(self, bilibili_url: str, output_dir: str = None, quality: int = 80) -> Optional[str]:
        """
        主函数：下载并合并视频
        
        Args:
            bilibili_url: B站视频URL
            output_dir: 输出目录，如果为None则使用基础目录下的downloads文件夹
            quality: 视频质量
        """
        print(f"🎬 开始处理: {bilibili_url}")
        print("=" * 60)
        
        # 设置输出目录
        if output_dir is None:
            output_dir = os.path.join(self.base_dir, "downloads")
        
        print(f"📁 输出目录: {output_dir}")
        
        # 1. 检查登录状态
        login_ok = self.check_login_status()
        if not login_ok:
            print("⚠️  未登录或登录状态失效")
            print("💡 充电专属视频需要登录已充电的账号")
            proceed = input("是否继续? (y/n): ").strip().lower()
            if proceed != 'y':
                return None
        
        # 2. 提取BV号
        bvid = self.extract_bvid(bilibili_url)
        if not bvid:
            print("❌ 无法提取BV号")
            return None
        
        # 3. 获取视频信息
        cid, title, video_data = self.get_video_info(bvid)
        if not cid or not title:
            print("❌ 无法获取视频信息")
            return None
        
        # 显示视频时长
        if video_data and 'duration' in video_data:
            duration_seconds = video_data['duration']
            minutes, seconds = divmod(duration_seconds, 60)
            hours, minutes = divmod(minutes, 60)
            print(f"⏱️  视频时长: {hours:02d}:{minutes:02d}:{seconds:02d}")
        
        # 4. 获取播放地址
        video_url, audio_url, headers, actual_quality = self.get_play_urls(bvid, cid, quality)
        if not video_url:
            print("❌ 无法获取播放地址")
            return None
        
        # 清晰度映射
        quality_map = {
            16: "360P 流畅", 32: "480P 清晰", 64: "720P 高清", 74: "720P 高帧率",
            80: "1080P 高清", 112: "1080P+ 高码率", 116: "1080P 高帧率", 120: "4K 超清"
        }
        
        if actual_quality:
            if actual_quality < quality:
                print(f"⚠️  警告: 实际下载清晰度 ({quality_map.get(actual_quality, '未知')}) 低于所选清晰度 ({quality_map.get(quality, '未知')})")
            elif actual_quality > quality:
                print(f"✅ 惊喜: 实际下载清晰度 ({quality_map.get(actual_quality, '未知')}) 高于所选清晰度 ({quality_map.get(quality, '未知')})")
            else:
                print(f"✅ 完美: 实际下载清晰度 ({quality_map.get(actual_quality, '未知')}) 与所选清晰度一致")
        else:
            print("⚠️  无法确定实际下载清晰度")
        
        print("=" * 60)
        print("📥 开始下载音视频文件...")
        
        # 创建临时文件
        temp_dir = tempfile.mkdtemp(prefix="bilibili_")
        
        try:
            # 5. 下载视频
            video_temp_path = os.path.join(temp_dir, "video_temp.m4s" if audio_url else "video_temp.mp4")
            print(f"📹 下载视频文件到: {video_temp_path}")
            if not self.download_file(video_url, headers, video_temp_path):
                print("❌ 视频下载失败")
                return None
            
            # 6. 下载音频（如果有）
            audio_temp_path = None
            if audio_url:
                audio_temp_path = os.path.join(temp_dir, "audio_temp.m4s")
                print(f"🎵 下载音频文件到: {audio_temp_path}")
                if not self.download_file(audio_url, headers, audio_temp_path):
                    print("⚠️  音频下载失败，继续处理...")
                    audio_temp_path = None
            
            print("=" * 60)
            print("✅ 下载完成，开始处理...")
            
            # 7. 处理输出文件
            os.makedirs(output_dir, exist_ok=True)
            
            # 确保文件名安全
            safe_filename = title
            
            # 在文件名中添加清晰度信息
            if actual_quality and actual_quality in quality_map:
                quality_desc = quality_map[actual_quality].split()[0]  # 只取前面的分辨率部分
                safe_filename = f"{safe_filename}_{quality_desc}"
            
            output_path = os.path.join(output_dir, f"{safe_filename}.mp4")
            
            # 避免文件名冲突
            counter = 1
            while os.path.exists(output_path):
                output_path = os.path.join(output_dir, f"{safe_filename}_{counter}.mp4")
                counter += 1
            
            print(f"💾 输出文件: {output_path}")
            
            if not self.merge_video_audio(video_temp_path, audio_temp_path, output_path):
                print("❌ 视频合并失败")
                return None
            
            # 8. 检查视频实际分辨率
            self._check_video_resolution(output_path, actual_quality if actual_quality else quality)
            
            # 9. 清理临时文件
            try:
                shutil.rmtree(temp_dir)
                print(f"🧹 已清理临时文件")
            except Exception as e:
                print(f"⚠️  清理临时文件失败: {e}")
            
            print("=" * 60)
            print(f"🎉 视频处理完成!")
            print(f"📁 保存位置: {output_path}")
            
            # 显示文件大小
            file_size = os.path.getsize(output_path) / (1024 * 1024)  # MB
            print(f"📊 文件大小: {file_size:.2f} MB")
            
            return output_path
            
        except Exception as e:
            print(f"❌ 处理过程中出错: {e}")
            import traceback
            traceback.print_exc()
            # 清理临时文件
            try:
                shutil.rmtree(temp_dir)
            except:
                pass
            return None

def main():
    """主函数"""
    # 设置目录
    base_dir = r"F:\视频\b站视频"
    
    # 询问线程数
    print("=" * 60)
    print("🎬 B站视频下载器 (支持充电专属视频)")
    print("=" * 60)
    print("线程数设置(建议设置：100M宽带4线程，200M宽带6-8线程，500M+宽带8-12线程)：")
    
    # 获取线程数设置
    try:
        threads_input = input("请输入下载线程数 (1-16, 默认4): ").strip()
        max_workers = int(threads_input) if threads_input.isdigit() and 1 <= int(threads_input) <= 16 else 4
    except:
        max_workers = 4
    
    print(f"🚀 使用 {max_workers} 线程下载")
    
    # 初始化下载器
    downloader = BilibiliVideoDownloader(base_dir=base_dir, max_workers=max_workers)
    
    # 从命令行参数获取URL或用户输入
    if len(sys.argv) > 1:
        url = sys.argv[1]
        quality = 80
        
        if len(sys.argv) > 2:
            try:
                quality = int(sys.argv[2])
            except:
                print(f"⚠️  无效的质量参数，使用默认值: 80")
    else:
        url = input("请输入B站视频URL: ").strip()
        
        print("\n🎯 选择视频质量:")
        print("   16: 360P  32: 480P  64: 720P")
        print("   80: 1080P  112: 1080P+  120: 4K")
        quality_input = input("请输入质量代码 (默认80): ").strip()
        quality = int(quality_input) if quality_input.isdigit() else 80
    
    if not url:
        print("❌ 请输入有效的URL")
        return
    
    # 下载并合并视频
    output_path = downloader.download_and_merge_video(url, quality=quality)
    
    if output_path:
        print("\n" + "=" * 60)
        print("✅ 操作成功完成!")
        print(f"🎉 最终视频: {output_path}")
        
        # 尝试打开文件所在目录
        try:
            if os.name == 'nt':  # Windows
                os.startfile(os.path.dirname(output_path))
            elif sys.platform == 'darwin':  # macOS
                os.system(f'open "{os.path.dirname(output_path)}"')
            else:  # Linux
                os.system(f'xdg-open "{os.path.dirname(output_path)}"')
        except:
            pass
    else:
        print("\n❌ 操作失败，请检查错误信息")
        print("\n💡 如果遇到充电视频无法下载的问题:")
        print("   1. 确认已在B站登录并已为该UP主充电")
        print(f"   2. 重新获取cookie并保存到 {downloader.cookie_file}")
        print("   3. 确保cookie包含: SESSDATA, bili_jct, DedeUserID, sid")
        print("   4. 充电有时效性，确认充电未过期")

if __name__ == "__main__":
    main()