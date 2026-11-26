# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 项目概述

B 站（Bilibili）视频下载工具，由两个互相独立的 Python 脚本组成，无共享模块、无测试、无 requirements.txt。文件名为中文，脚本内注释和输出也为中文。

## 运行方式

```bash
# 下载器：支持普通视频 + 充电专属视频
python "b站的充电视频的下载.py" [视频URL] [质量代码]

# Cookie 设置：双击运行（推荐）或
python "B站的Cookie设置脚本.py"
```

- 下载器不带参数运行时交互式询问 URL/质量/线程数；质量代码：16=360P, 32=480P, 64=720P, 80=1080P, 112=1080P+, 120=4K
- Cookie 脚本会自动读取剪贴板或 `Downloads/cookies.txt`（扩展导出）中的 B 站 Cookie，经 nav 接口验证后保存；两种获取方式的步骤见脚本内 docstring 和运行时指引
- 外部依赖：合并依赖系统 PATH 中的 **ffmpeg/ffprobe**
- Python 依赖：`requests`、`tqdm`、`psutil`、`urllib3`；`browser_cookie3`（可选，下载器 Cookie 加载链的兜底，对较新版本 Chrome/Edge 已失效）
- `.vscode/settings.json` 指定 conda 为环境/包管理器，并把项目绑定到 `D:\Anaconda\envs\Automation` 虚拟环境（`python.defaultInterpreterPath`）

## 架构

### Cookie 加载链（下载器）

优先级：`base_dir/bilibili_cookies.txt` 文件 → 环境变量 `BILIBILI_COOKIE` → browser_cookie3 从浏览器读取。充电视频必须登录且已为 UP 主充电，Cookie 需含 `SESSDATA`、`bili_jct`、`DedeUserID`、`sid`。

### 下载流程（B 站 API）

1. 从 URL 正则提取 BV 号
2. `api.bilibili.com/x/web-interface/view?bvid=` 取 cid、标题、`rights.elec` 判断是否充电专属
3. `api.bilibili.com/x/player/playurl`（`fnval=4048` 请求 DASH 格式，视频/音频流按清晰度降序选取）取分离的视频流/音频流 URL
4. 文件 >50MB 走多线程分段下载（HTTP Range + ThreadPoolExecutor，分块字节数校验），否则单线程下载（支持断点续传）；HEAD 请求必须去掉 `Range` 头（带 Range 的 HEAD 部分 CDN 不返回 content-length），拿不到大小时回退解析 GET 响应的 `Content-Range`，再不行则无百分比进度条流式下载
5. ffmpeg `-c copy` 流复制合并（不重编码），ffprobe 校验实际分辨率

### 关键实现点

- WBI 签名：`_generate_wbi_sign`（`img_key+sub_key` 拼接按置换表取字符 + `wts` 时间戳 + md5），依赖 `api.bilibili.com/x/web-interface/nav` 返回的 `wbi_img` 密钥，密钥会变动；目前主流程未使用该函数
- `get_play_urls` 依次尝试 3 个 playurl 接口参数组合；实际清晰度低于所选时只询问一次，拒绝则取消下载
- SESSDATA 是 HttpOnly Cookie，`document.cookie` 拿不到，获取方式必须走 Network 面板复制请求头或扩展导出

### 注意事项

- `F:\视频\b站视频` 硬编码在下载器 `main()` 和 Cookie 脚本中（base_dir、Cookie 文件位置、默认输出目录 `base_dir/downloads`）；F 盘不存在时自动回退到脚本所在目录
- `获取B站Cookie.bat` 必须保持 **GBK 编码 + CRLF 换行**：UTF-8 + `chcp 65001` + LF 的组合会导致 cmd 解析错位（踩过的坑）
- Windows 专用假设：`os.startfile` 打开文件夹、Cookie 脚本用 PowerShell `Get-Clipboard` 读剪贴板
- 远程仓库：`video-downloaders` → `github.com/zhangkun-hub/video-downloaders`
