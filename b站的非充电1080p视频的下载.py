import requests
import json
import re
import time
import os
import tempfile
from typing import Tuple, Dict, Optional
from tqdm import tqdm
import sys

class BilibiliVideoDownloader:
    def __init__(self):
        """初始化下载器"""
        self.session = requests.Session()
        self.base_headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Referer': 'https://www.bilibili.com/',
            'Origin': 'https://www.bilibili.com',
            'Accept': 'application/json, text/plain, */*',
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
            'Accept-Encoding': 'gzip, deflate, br',
            'Connection': 'keep-alive',
        }
        
        # 从环境变量或文件中读取cookie
        self.cookies = self._load_cookies()
        print(f"🔑 使用Cookie长度: {len(self.cookies) if self.cookies else 0}")

    def _clean_cookie(self, cookie_str: str) -> str:
        """清理cookie字符串"""
        if not cookie_str:
            return ""
        # 移除所有空白字符并重新组合
        parts = [part.strip() for part in cookie_str.split(';') if part.strip()]
        return '; '.join(parts)
    
    def _load_cookies(self) -> Optional[str]:
        """从多种来源加载cookie"""
        # 1. 从环境变量读取
        cookie_env = os.getenv('BILIBILI_COOKIE')
        if cookie_env:
            print("✅ 从环境变量加载cookie")
            return self._clean_cookie(cookie_env)
            
        # 2. 从文件读取
        cookie_file = 'bilibili_cookies.txt'
        if os.path.exists(cookie_file):
            with open(cookie_file, 'r', encoding='utf-8') as f:
                cookie = f.read().strip()
                if cookie:
                    print("✅ 从文件加载cookie")
                    return self._clean_cookie(cookie)
        
        # 3. 使用简化的cookie（可能需要更新）
        default_cookie = "buvid3=381E57F3-D9D4-EF36-2C74-8BDD900E0B4402398infoc; b_nut=1743521902"
        
        print("⚠️  使用默认cookie，可能需要更新")
        return self._clean_cookie(default_cookie)
    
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
    
    def get_video_info(self, bvid: str) -> Tuple[Optional[int], Optional[str]]:
        """获取视频信息（cid和标题）"""
        api_url = f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}"
        
        headers = {
            **self.base_headers,
            'Referer': f'https://www.bilibili.com/video/{bvid}',
        }
        
        try:
            print(f"📡 正在获取视频信息...")
            response = self.session.get(api_url, headers=headers, timeout=10)
            
            if response.status_code == 200:
                data = response.json()
                
                if data['code'] == 0:
                    video_data = data['data']
                    cid = video_data['cid']
                    title = video_data['title']
                    
                    print(f"✅ 获取视频信息成功")
                    print(f"   📝 标题: {title}")
                    print(f"   🔢 CID: {cid}")
                    
                    # 清理标题（移除文件名非法字符）
                    safe_title = re.sub(r'[\\/*?:"<>|]', '', title)[:100]
                    return cid, safe_title
                else:
                    print(f"❌ API错误: {data.get('message', '未知错误')}")
                    return None, None
            else:
                print(f"❌ 请求失败: HTTP {response.status_code}")
                return None, None
                
        except Exception as e:
            print(f"❌ 获取视频信息时出错: {e}")
            return None, None
    
    def get_play_urls(self, bvid: str, cid: int, quality: int = 80) -> Tuple[Optional[str], Optional[str], Dict]:
        """获取最新的播放URL和headers"""
        api_url = "https://api.bilibili.com/x/player/playurl"
        
        params = {
            'bvid': bvid,
            'cid': cid,
            'qn': quality,
            'fnval': 4048,  # DASH格式
            'fnver': 0,
            'fourk': 1,
        }
        
        headers = {
            **self.base_headers,
            'Referer': f'https://www.bilibili.com/video/{bvid}',
        }
        
        print()
        # 清晰度代码映射表
        self.quality_map = {
            16: "360P 流畅",
            32: "480P 清晰",
            64: "720P 高清",
            80: "1080P 高清",
            112: "1080P+ 高码率",
            120: "4K 超清"
        }
        print("b站视频质量列表：",self.quality_map)

        # 如果有cookie，添加到headers（确保格式正确）
        if self.cookies:
            headers['Cookie'] = self.cookies
        
        try:
            print(f"📡 正在获取播放地址（质量: {quality}）...")
            response = self.session.get(api_url, headers=headers, params=params, timeout=15)
            
            if response.status_code == 200:
                data = response.json()
                
                if data['code'] == 0:
                    play_info = data['data']
                    
                    if 'dash' in play_info:
                        dash = play_info['dash']
                        
                        # 获取视频流
                        if dash['video']:
                            video_url = dash['video'][0]['baseUrl']
                            video_size_mb = dash['video'][0]['bandwidth'] / 8000  # 转换为KB/s
                            print(f"✅ 获取到视频流: {video_size_mb:.0f} KB/s")
                        else:
                            print("❌ 未找到视频流")
                            return None, None, {}
                        
                        # 获取音频流
                        if dash['audio']:
                            audio_url = dash['audio'][0]['baseUrl']
                            audio_size_kb = dash['audio'][0]['bandwidth'] / 1000  # Kbps
                            print(f"✅ 获取到音频流: {audio_size_kb:.0f} Kbps")
                        else:
                            print("❌ 未找到音频流")
                            return None, None, {}
                        
                        # 构建下载headers
                        download_headers = {
                            'User-Agent': self.base_headers['User-Agent'],
                            'Referer': f'https://www.bilibili.com/video/{bvid}',
                            'Origin': 'https://www.bilibili.com',
                            'Accept': '*/*',
                            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
                            'Accept-Encoding': 'gzip, deflate, br',
                            'Connection': 'keep-alive',
                        }
                        
                        # 添加cookie到下载headers
                        if self.cookies:
                            download_headers['Cookie'] = self.cookies
                        
                        return video_url, audio_url, download_headers
                    else:
                        print("❌ 不支持的视频格式")
                        return None, None, {}
                else:
                    error_msg = data.get('message', '未知错误')
                    print(f"❌ API错误: {error_msg}")
                    
                    # 如果是因为需要登录，尝试降低质量
                    if "需要登录" in error_msg or "大会员" in error_msg:
                        print("🔒 可能需要登录或大会员，尝试降低质量...")
                        if quality > 16:
                            return self.get_play_urls(bvid, cid, max(16, quality // 2))
                    
                    return None, None, {}
            else:
                print(f"❌ 请求失败: HTTP {response.status_code}")
                return None, None, {}
                
        except Exception as e:
            print(f"❌ 获取播放地址时出错: {e}")
            return None, None, {}
    
    def download_file(self, url: str, headers: Dict, filename: str) -> bool:
        """下载文件到指定路径，带进度条"""
        try:
            response = self.session.get(url, headers=headers, stream=True, timeout=30)
            
            if response.status_code != 200:
                print(f"❌ 下载失败: HTTP {response.status_code}")
                return False
            
            # 获取文件大小
            total_size = int(response.headers.get('content-length', 0))
            
            # 创建目录
            os.makedirs(os.path.dirname(filename) if os.path.dirname(filename) else '.', exist_ok=True)
            
            print(f"📥 下载 {os.path.basename(filename)}...")
            
            # 使用进度条下载
            with open(filename, 'wb') as f:
                if total_size == 0:
                    # 如果没有content-length，直接写入
                    f.write(response.content)
                    print(f"✅ 下载完成: {filename}")
                else:
                    # 使用tqdm显示进度
                    with tqdm(total=total_size, unit='B', unit_scale=True, 
                              desc=os.path.basename(filename)[:20], ncols=80) as pbar:
                        for chunk in response.iter_content(chunk_size=8192):
                            if chunk:
                                f.write(chunk)
                                pbar.update(len(chunk))
            
            # 验证文件大小
            downloaded_size = os.path.getsize(filename)
            if total_size > 0 and downloaded_size != total_size:
                print(f"⚠️  文件大小不匹配: 预期 {total_size}, 实际 {downloaded_size}")
                return False
            
            return True
            
        except Exception as e:
            print(f"❌ 下载过程中出错: {e}")
            return False
    
    def merge_video_audio(self, video_path: str, audio_path: str, output_path: str) -> bool:
        """合并视频和音频"""
        try:
            print("🔧 合并视频和音频...")
            
            # 尝试导入moviepy
            try:
                from moviepy.editor import VideoFileClip, AudioFileClip
            except ImportError:
                print("❌ 未安装moviepy库，请先安装: pip install moviepy")
                return False
            
            # 加载视频和音频
            video = VideoFileClip(video_path)
            audio = AudioFileClip(audio_path)
            
            # 设置音频到视频
            final_video = video.set_audio(audio)
            
            # 写入合并后的视频
            print(f"💾 保存合并视频到: {output_path}")
            
            # 使用适当的参数写入视频
            final_video.write_videofile(
                output_path,
                codec='libx264',
                audio_codec='aac',
                temp_audiofile='temp-audio.m4a',
                remove_temp=True,
                verbose=False,
                logger=None
            )
            
            # 关闭视频和音频对象
            video.close()
            audio.close()
            final_video.close()
            
            print(f"✅ 合并完成: {output_path}")
            return True
            
        except Exception as e:
            print(f"❌ 合并过程中出错: {e}")
            return False
    
    def download_and_merge_video(self, bilibili_url: str, output_dir: str = "downloads") -> Optional[str]:
        """
        主函数：下载并合并视频
        
        Args:
            bilibili_url: B站视频URL
            output_dir: 输出目录
            
        Returns:
            成功返回最终视频路径，失败返回None
        """
        print(f"🎬 开始处理: {bilibili_url}")
        print("=" * 60)
        
        # 1. 提取BV号
        bvid = self.extract_bvid(bilibili_url)
        if not bvid:
            print("❌ 无法提取BV号")
            return None
        
        # 2. 获取视频信息
        cid, title = self.get_video_info(bvid)
        if not cid or not title:
            print("❌ 无法获取视频信息")
            return None
        
        # 3. 获取播放地址
        video_url, audio_url, headers = self.get_play_urls(bvid, cid)
        if not video_url or not audio_url:
            print("❌ 无法获取播放地址")
            
            # 如果是cookie问题，提示用户
            print("\n🔑 可能需要更新Cookie:")
            print("1. 在浏览器中登录B站")
            print("2. 按F12打开开发者工具")
            print("3. 在Console中执行: document.cookie")
            print("4. 复制输出的cookie")
            print("5. 保存到 bilibili_cookies.txt 文件中")
            return None
        
        print("=" * 60)
        print("📥 开始下载音视频文件...")
        
        # 创建临时文件
        temp_dir = tempfile.mkdtemp(prefix="bilibili_")
        video_temp_path = os.path.join(temp_dir, "video_temp.mp4")
        audio_temp_path = os.path.join(temp_dir, "audio_temp.m4a")
        
        try:
            # 4. 下载视频
            if not self.download_file(video_url, headers, video_temp_path):
                print("❌ 视频下载失败")
                return None
            
            # 5. 下载音频
            if not self.download_file(audio_url, headers, audio_temp_path):
                print("❌ 音频下载失败")
                return None
            
            print("=" * 60)
            print("✅ 音视频下载完成")
            
            # 6. 合并视频
            # 创建输出目录
            os.makedirs(output_dir, exist_ok=True)
            
            # 清理文件名
            safe_filename = re.sub(r'[\\/*?:"<>|]', '', title)[:50]
            output_path = os.path.join(output_dir, f"{safe_filename}.mp4")
            
            # 避免文件名重复
            counter = 1
            while os.path.exists(output_path):
                output_path = os.path.join(output_dir, f"{safe_filename}_{counter}.mp4")
                counter += 1
            
            if not self.merge_video_audio(video_temp_path, audio_temp_path, output_path):
                print("❌ 视频合并失败")
                return None
            
            # 7. 清理临时文件
            try:
                import shutil
                shutil.rmtree(temp_dir)
                print(f"🧹 已清理临时文件")
            except:
                pass
            
            print("=" * 60)
            print(f"🎉 视频处理完成!")
            print(f"📁 保存位置: {output_path}")
            
            # 显示文件大小
            file_size = os.path.getsize(output_path) / (1024 * 1024)  # MB
            print(f"📊 文件大小: {file_size:.2f} MB")
            
            return output_path
            
        except Exception as e:
            print(f"❌ 处理过程中出错: {e}")
            # 清理临时文件
            try:
                import shutil
                shutil.rmtree(temp_dir)
            except:
                pass
            return None

def main():
    """主函数"""
    downloader = BilibiliVideoDownloader()
    
    # 从命令行参数获取URL或用户输入
    if len(sys.argv) > 1:
        url = sys.argv[1]
    else:
        url = input("请输入B站视频URL: ").strip()
    
    if not url:
        print("❌ 请输入有效的URL")
        return
    
    # 下载并合并视频
    output_path = downloader.download_and_merge_video(url)
    
    if output_path:
        print("\n✅ 操作成功完成!")
        print(f"最终视频: {output_path}")
        
        # 尝试打开文件所在目录（仅Windows）
        if os.name == 'nt':
            try:
                os.startfile(os.path.dirname(output_path))
            except:
                pass
    else:
        print("\n❌ 操作失败，请检查错误信息")

if __name__ == "__main__":
    main()