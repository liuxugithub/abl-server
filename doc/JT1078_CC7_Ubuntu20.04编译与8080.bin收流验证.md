# JT/T 1078 CC=7：Ubuntu 20.04 源码编译与 8080.bin 收流验证

## 1. 目的与结论范围

本文记录从当前 ABLMediaServer 源码构建 Linux x86_64 程序，并在真实 Ubuntu 20.04 环境中把项目根目录的原始 `8080.bin` 通过 TCP 发往 JT/T 1078 接入口的完整过程和实际结果。

验证链路为：

```text
原始 8080.bin
→ 真实 TCP 连接
→ 1078Port 接收与 JT/T 1078-2016 分包
→ H.264/G711A 媒体处理（G711A 转 AAC）
→ 媒体源注册
→ RTSP DESCRIBE / SETUP / PLAY
→ FFmpeg 接收 MP4 并实际解码音视频
```

旧二进制对照仅用于定位问题，不作为交付程序。新程序由本文所列源码和命令重新编译。

## 2. 问题背景与原因分析

### 2.1 故障现象

问题记录见 [JT1078_CC7兼容性问题记录.md](JT1078_CC7兼容性问题记录.md)。随附程序 `docker/ABL/bin/ABLMediaServer` 的标识为 `ABLMediaServer-6.3.6(2025-08-08)`。将原始文件发往其 JT/T 1078 TCP 端口后，TCP 能连接，但不生成媒体源，`getMediaList` 返回 `-1005`，RTSP 返回 404。

这不是 Windows 路径或目录识别问题。`8080.bin` 是连续的 JT/T 1078-2016 TCP 裸码流，不是供服务直接打开的点播文件，也不是 pcap 或 GB28181 PS/RTP 文件；正确测试方法是通过 TCP 把文件字节原样推送到 `1078Port`。

### 2.2 样本完整性

本次独立解析结果保存在 [06-sample-inspection.json](JT1078_CC7_Ubuntu20.04验证证据/06-sample-inspection.json)：

| 项目 | 实际结果 |
|---|---|
| 文件大小 | 656035 字节 |
| SHA-256 | `5d46acb16cb807300a1c99e47820794c093f9baf3b16685e75cc1c439f3ab5c4` |
| 包数 | 1497，恰好消费全部 656035 字节 |
| 序列号 | 0–1496 连续 |
| 第 5 字节 | 全部为 `0x87`，即 V=2、P=0、X=0、CC=7 |
| SIM / 通道 | BCD `015194780139` / 通道 2 |
| 完整视频帧 | I 帧 30 个、P 帧 388 个，共 418 帧 |
| 视频时间戳跨度 | 29800 ms |
| 音频 | 744 包，负载类型 6（G711A），每包 320 字节 |
| 透传数据 | 5 包 |

样本没有截断、无法解释尾部或序列号中断。测试中不修改磁盘上的 `8080.bin`。

### 2.3 旧二进制的直接证据

本次重新执行了旧二进制原始流/CC=1 对照回放，日志见 [02-legacy-binary-replay.log](JT1078_CC7_Ubuntu20.04验证证据/02-legacy-binary-replay.log)：

```text
[original] getMediaList:
{"code": -1005, "memo": "MediaSource [app:  , stream: ] Not Found ."}

已在内存中处理 1497 个包，仅将 CC 改为 1
[cc1] getMediaList:
{"code": 0, ... "videoCodec": "H264", "audioCodec": "AAC", ...}

原始 CC=7 流可生成媒体源并获得 RTSP 200: False
对照 CC=1 流可生成媒体源并获得 RTSP 200: True
```

旧程序的 `Jude1078Version()` 反汇编见 [02b-legacy-jude1078-disassembly.txt](JT1078_CC7_Ubuntu20.04验证证据/02b-legacy-jude1078-disassembly.txt)。关键指令为：

```text
4d3861: movzbl 0x4(%rax),%eax   # 取包头第 5 字节
4d3865: and    $0xf,%eax        # 取 CC
4d3868: cmp    $0x1,%al         # 强制要求 CC=1
4d386a: je     ...
4d386c: mov    $0x0,%eax        # 否则返回未知版本
```

因此完整故障链是：原始包 `0x87 & 0x0f = 7` → 旧二进制自动判版返回未知 → 不进入 2016/2019 分包 → 不创建媒体源。CC=1 对照没有改变媒体负载，却可立即出流，排除了文件目录、样本截断和 H.264/G711A 负载损坏。

### 2.4 当前源码路径

当前源码与旧发布二进制不同：

- `ABLMediaServer/ABLMediaServer.cpp:1763`：全局 1078 端口接受连接后设置 `RtpPayloadDataType=4`（字符 `'4'` 的 `0x34`）。
- `ABLMediaServer/ABLMediaServer.cpp:4294-4295`：读取 `1078Port` 和 `jtt1078Version`，后者默认 2016。
- `ABLMediaServer/NetGB28181RtpServer.cpp:1270-1294`：`ProcessNetData()` 按配置的 `jtt1078_version` 直接选择 2013/2016 或 2019 分包，没有调用旧二进制的 `Jude1078Version()`，也没有 `CC==1` 条件。
- `ABLMediaServer/NetGB28181RtpServer.cpp:187`：2016 分包入口 `SplitterJt1078CacsheBuffer()`。

动态 API 入口也存在：`NetServerHTTP.cpp` 的 `openRtpServer` 支持 `RtpPayloadDataType=4`、`jtt1078_version=2016`、`enable_tcp=1`。本次优先验证更直接的全局 `1078Port` 路径。

## 3. 源码版本与改动

源码提交：

```text
062f7412a2b200082f8ceeca3c724ef28370e610
062f741 2026-01-07T15:37:36+08:00 新增了缺少的头文件
```

工作区在任务开始前已有用户修改和未跟踪文件，包括 `docker/ABL/Dockerfile`、问题记录和 `8080.bin`，均未回退或覆盖。本次协议源码及 CMake 配置的修改为：

```text
无。当前源码已经按配置版本分流，无需为 CC=7 再修改协议代码。
```

首次完整拉流后只调整了验证脚本的文件回放时序：在 FFmpeg PLAY 后第二轮发送同一原始文件，原因和证据见第 8.2 节。这不属于服务源码或构建配置修改，新二进制哈希未因此改变。

新增的验证资料为：

- `doc/JT1078_CC7_Ubuntu20.04编译与8080.bin收流验证.md`；
- `doc/JT1078_CC7_Ubuntu20.04验证证据/ABLMediaServer.ini`；
- `doc/JT1078_CC7_Ubuntu20.04验证证据/verify_jt1078.py`；
- 同目录下的依赖安装、构建、样本检查、服务、RTSP、FFmpeg 和结果日志。

程序版本宏位于 `ABLMediaServer/stdafx.h:507`，当前源码标识为 `ABLMediaServer-6.3.6(2025-06-19)`。版本日期与旧发布程序不同，判断交付物时应同时使用文件路径、SHA-256 和构建日志，不能只看版本号。

## 4. 构建环境和依赖

本次不是交叉编译，也不是仅检查其他系统上的 ELF；实际构建和运行环境为 WSL2 中的 Ubuntu 20.04.6 LTS x86_64。Docker CLI 虽存在，但 Docker 引擎未运行，因此使用可复现的真实 Ubuntu 20.04 WSL 环境。

| 项目 | 实际版本 |
|---|---|
| 系统 | Ubuntu 20.04.6 LTS (focal) |
| 架构 | x86_64 |
| glibc | 2.31-0ubuntu9.18 |
| GCC / G++ | 9.4.0-1ubuntu1~20.04.2 |
| CMake | 3.16.3-1ubuntu1.20.04.1 |
| GNU Make | 4.2.1 |
| Python | 3.8.10 |
| 验证用 FFmpeg / ffprobe | Ubuntu 4.2.7-0ubuntu0.1 |
| 服务链接的 FFmpeg | 仓库 `3rd/ffmpeg6`，libavcodec/libavformat 60.3.100 等 |
| FAAC | 仓库 `3rd/faac-1.30` |

完整环境输出见 [03-build-environment.log](JT1078_CC7_Ubuntu20.04验证证据/03-build-environment.log)。系统 FFmpeg 仅用作 RTSP 客户端和解码验证工具；被测服务仍链接仓库内 FFmpeg 6 库。

在干净 Ubuntu 20.04 中，root 用户（包括默认 `ubuntu:20.04` 容器）执行：

```bash
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y \
  build-essential cmake pkg-config ffmpeg curl ca-certificates python3 file
```

非 root 用户在两条命令前加 `sudo`；也可使用 `sudo env DEBIAN_FRONTEND=noninteractive apt-get install ...`。最小容器不需要额外安装 sudo。

本次实际安装日志见 [01-dependencies.log](JT1078_CC7_Ubuntu20.04验证证据/01-dependencies.log)。不需要单独下载 Boost、WebRTC、FFmpeg 或 FAAC 开发包；本配置关闭可选 Boost/WebRTC，使用仓库已有依赖。

## 5. 完整配置与编译命令

以下命令在仓库根目录执行，Linux/WSL 下假设仓库为 `/mnt/e/projects/ABLMediaServer`；其他路径先设置 `ROOT` 并进入该目录：

```bash
export ROOT=/mnt/e/projects/ABLMediaServer
cd "$ROOT"

cmake -S . -B build/ubuntu20.04 \
  -DCMAKE_BUILD_TYPE=Release \
  -DUSE_BOOST=OFF \
  -DUSE_WEBRTC=OFF

cmake --build build/ubuntu20.04 -- -j4
```

实际配置日志见 [04-cmake-configure.log](JT1078_CC7_Ubuntu20.04验证证据/04-cmake-configure.log)，完整编译日志见 [05-build.log](JT1078_CC7_Ubuntu20.04验证证据/05-build.log)。首次工具等待达到 5 分钟后，使用同一构建目录和同一条 `cmake --build` 命令续建；日志中保留了续建标记，没有更换源码、编译器或构建参数。

项目顶层 CMake 强制 Release，并将 Release 主程序编译选项设为 `-O0 -Wall`，这是项目当前构建行为，本次没有擅自改成其他优化级别。构建中有项目已有的 `%llu`/指针格式及字符串截断等警告；它们与本次 CC=7 问题无关，未为消除警告扩大改动范围。

## 6. 二进制产出、架构和动态库检查

产出路径：

```text
Windows：E:\projects\ABLMediaServer\bin\linux86\ABLMediaServer
WSL：    /mnt/e/projects/ABLMediaServer/bin/linux86/ABLMediaServer
```

实际构建完成标记和检查结果：

```text
[100%] Built target ABLMediaServer
ELF 64-bit LSB shared object, x86-64, dynamically linked
BuildID[sha1]=ad122d1fa196bd40fff20b2d28aa94fef39cacc7
文件大小：6216824 字节
SHA-256：4bc16a3d267d94573c69a5e5e978a22f29468b95fde0e25eabcf51761c995186
RUNPATH：[$ORIGIN]
```

`file` 将 PIE 可执行程序显示为 `shared object`，ELF 头类型为 `DYN`，这是位置无关可执行文件的正常表现；入口点、解释器 `/lib64/ld-linux-x86-64.so.2` 和机器类型 `X86-64` 均已检查。

本次故意只设置 `LD_LIBRARY_PATH=/mnt/e/projects/ABLMediaServer/bin/linux86` 后执行 `ldd`，所有项目库均从该目录解析，其余库解析到 Ubuntu 20.04 系统路径，**没有 `not found`**。关键解析结果包括：

```text
libfaac.so.0       => .../bin/linux86/libfaac.so.0
libavcodec.so.60   => .../bin/linux86/libavcodec.so.60
libavformat.so.60  => .../bin/linux86/libavformat.so.60
libavfilter.so.9   => .../bin/linux86/libavfilter.so.9
libXHNetSDK.so.1   => .../bin/linux86/libXHNetSDK.so.1
libps_mux.so       => .../bin/linux86/libps_mux.so
libps_demux.so     => .../bin/linux86/libps_demux.so
librtpdepacket.so  => .../bin/linux86/librtpdepacket.so
librtppacket.so    => .../bin/linux86/librtppacket.so
libspdloghead.so   => .../bin/linux86/libspdloghead.so
libstdc++.so.6     => /lib/x86_64-linux-gnu/libstdc++.so.6
libc.so.6          => /lib/x86_64-linux-gnu/libc.so.6
```

完整输出见 [05c-binary-inspection.log](JT1078_CC7_Ubuntu20.04验证证据/05c-binary-inspection.log)，新构建共享库的 x86-64 检查见 [05b-built-libraries-file.log](JT1078_CC7_Ubuntu20.04验证证据/05b-built-libraries-file.log)。交付和复制运行文件时，不能只复制主程序而漏掉同目录新构建的 `libXHNetSDK.so.1*`、`libps_*.so`、`librtp*.so` 和 `libspdloghead.so`。

复现时可执行以下检查：

```bash
cd "$ROOT"
file bin/linux86/ABLMediaServer
sha256sum bin/linux86/ABLMediaServer 8080.bin
readelf -h bin/linux86/ABLMediaServer
readelf -d bin/linux86/ABLMediaServer

export LD_LIBRARY_PATH="$ROOT/bin/linux86${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
ldd bin/linux86/ABLMediaServer
```

不得忽略 `ldd` 中的 `not found`。服务应在包含 `ABLMediaServer.ini` 的工作目录启动；工作目录不是二进制必须所在的目录。例如：

```bash
RUN_DIR="$ROOT/doc/JT1078_CC7_Ubuntu20.04验证证据/manual_runtime"
mkdir -p "$RUN_DIR"
cp "$ROOT/doc/JT1078_CC7_Ubuntu20.04验证证据/ABLMediaServer.ini" "$RUN_DIR/"
cd "$RUN_DIR"
export LD_LIBRARY_PATH="$ROOT/bin/linux86${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
"$ROOT/bin/linux86/ABLMediaServer" 2>&1 | tee server.log
```

程序从工作目录读取 `ABLMediaServer.ini`，不是从命令行把 `8080.bin` 当文件打开。生产环境也可参考 `docker/ABL/bin/start.sh`，但该脚本使用 `sudo chmod` 和 `setsid`，验证脚本改用可捕获 PID 和日志的直接进程启动方式。

## 7. 8080.bin 验证配置和完整步骤

### 7.1 端口与关键配置

独立测试配置见 [ABLMediaServer.ini](JT1078_CC7_Ubuntu20.04验证证据/ABLMediaServer.ini)，不修改仓库原有运行配置。

| 用途 | 配置/地址 |
|---|---|
| HTTP API | `17088/TCP` |
| RTSP | `15544/TCP` |
| JT/T 1078 输入 | `12078/TCP` |
| 协议版本 | `jtt1078Version=2016` |
| 音频输出 | `enable_audio=1`、`G711ConvertAAC=1` |
| API 密钥 | `jt1078_verify_only` |
| 本机地址 | `localipAddress=127.0.0.1` |

注意：不要把该裸流发往 `ps_tsRecvPort=11000`，也不要在文件前增加 GB28181 的两字节或四字节 TCP 长度头。若 17088、15544、12078 被占用，应同时修改独立配置和验证脚本中的端口，不能修改生产配置冒险测试。

### 7.2 一键实际验证

在 Ubuntu 20.04 中安装第 4 节依赖并完成第 5 节编译后，执行：

```bash
cd "$ROOT"
set -o pipefail
python3 doc/JT1078_CC7_Ubuntu20.04验证证据/verify_jt1078.py 2>&1 | \
  tee doc/JT1078_CC7_Ubuntu20.04验证证据/14-verification-console.log
```

脚本自动完成：

1. 解析样本全部 1497 包并核对长度、序列号、CC、帧类型和音频负载；
2. 创建独立运行目录并复制测试配置；
3. 启动新编译的 `bin/linux86/ABLMediaServer`，等待 HTTP 和 1078 端口；
4. 建立真实 TCP socket，第一轮以 4096 字节分块原样发送 `8080.bin`，共 656035 字节，并保持连接；
5. 请求 `http://127.0.0.1:17088/index/api/getMediaList?secret=jt1078_verify_only`；
6. 使用返回的 RTSP URL 执行 `DESCRIBE`，不硬编码 SIM 流名；
7. 启动 FFmpeg 并等待 1 秒完成 SETUP/PLAY，再从同一原始文件回放第二轮 656035 字节，通过 RTSP/TCP 拉流 12 秒，保存 MP4 和 debug 协议日志；
8. 用 ffprobe 检查实际音视频轨，再让 FFmpeg 解码视频和音频到 null；
9. 检查拉流后服务仍存活，停止自己启动的 PID，并输出 `RESULT: PASS` 或 `RESULT: FAIL`。

两轮回放合计发送 1312070 字节。第二轮不是修改样本或绕过服务，而是避免有限文件在 RTSP 客户端开始接收前已经全部发完；首次单轮快速回放的失败证据和修正原因见第 8.2 节。

等价的核心拉流命令如下，实际 URL 应以 `getMediaList` 返回值为准：

```bash
ffmpeg -hide_banner -nostdin -loglevel debug \
  -rtsp_transport tcp \
  -i 'rtsp://127.0.0.1:15544/1078/15194780139_2' \
  -t 12 -map 0 -c copy -movflags +faststart -y \
  doc/JT1078_CC7_Ubuntu20.04验证证据/10-source-rtsp-capture.mp4
```

脚本成功退出码为 0；任一样本、服务、媒体源、RTSP、音视频轨或解码条件不满足即返回非零。不能用“进程启动”或“编译成功”替代收流成功。

### 7.3 手工逐步验证

先按第 6 节在终端 A 启动服务，再在终端 B 原样推送文件。为避免样本在 RTSP PLAY 前全部发完，下面命令在同一 TCP 连接上循环回放原始文件，直到验证结束后按 Ctrl+C：

```bash
cd "$ROOT"
python3 - <<'PY'
import socket
import time
from pathlib import Path

data = Path("8080.bin").read_bytes()
with socket.create_connection(("127.0.0.1", 12078), timeout=3) as sock:
    time.sleep(1)
    replay = 0
    try:
        while True:
            for offset in range(0, len(data), 4096):
                sock.sendall(data[offset:offset + 4096])
                time.sleep(0.003)
            replay += 1
            print(f"replay {replay}: sent {len(data)} original bytes", flush=True)
            time.sleep(1)
    except KeyboardInterrupt:
        print("replay stopped; closing TCP")
PY
```

在终端 C 查询媒体源，并使用返回的 RTSP 地址拉流：

```bash
curl -sS 'http://127.0.0.1:17088/index/api/getMediaList?secret=jt1078_verify_only'
ffmpeg -hide_banner -nostdin -loglevel debug \
  -rtsp_transport tcp \
  -i 'rtsp://127.0.0.1:15544/1078/15194780139_2' \
  -t 12 -map 0 -c copy -movflags +faststart -y capture.mp4
ffprobe -v error -show_streams -show_format -of json capture.mp4
ffmpeg -hide_banner -nostdin -i capture.mp4 -map 0:v:0 -map '0:a:0?' -f null -
```

看到终端 B 完成第一轮回放后，在终端 C 查询媒体源并启动拉流；后续循环回放会为客户端持续提供关键帧。验证结束后先在终端 B 按 Ctrl+C，再停止终端 A 的服务。若实际媒体流名追加了连接 ID，必须替换上述 RTSP URL。循环回放只用于有限文件验证，不是按原始时间戳进行的实时设备模拟；需要严格实时设备行为时，应按 1078 时间戳控制发送节奏。

## 8. 实际验证结果与日志证据

### 8.1 服务启动和原始 CC=7 协议接入

最终使用的新程序 SHA-256 为 `4bc16a3d267d94573c69a5e5e978a22f29468b95fde0e25eabcf51761c995186`，RTSP 响应标识为 `ABLMediaServer-6.3.6(2025-06-19)`，与当前源码版本宏一致，不是旧发布程序。

服务日志 [07-source-server.log](JT1078_CC7_Ubuntu20.04验证证据/07-source-server.log) 显示：

```text
ABL SERVER vABLMediaServer-6.3.6(2025-06-19)
绑定端口 [ http ] 17088 成功(success)
绑定端口 [ rtsp ] 15544 成功(success)
绑定端口 [ rtp_1078 ] 12078 成功(success)
新媒体源 /1078/15194780139_2
分析出媒体源 /1078/15194780139_2 宽 = 704 ,高 = 576
```

[08-source-media.json](JT1078_CC7_Ubuntu20.04验证证据/08-source-media.json) 的实际关键字段为：

```json
{
  "code": 0,
  "app": "1078",
  "stream": "15194780139_2",
  "videoCodec": "H264",
  "videoFrameSpeed": 12,
  "width": 704,
  "height": 576,
  "audioCodec": "AAC",
  "audioChannels": 1,
  "audioSampleRate": 8000
}
```

[09-source-rtsp-describe.txt](JT1078_CC7_Ubuntu20.04验证证据/09-source-rtsp-describe.txt) 返回 `RTSP/1.0 200 OK`，SDP 包含：

```text
m=video 0 RTP/AVP 98
a=rtpmap:98 H264/90000
m=audio 0 RTP/AVP 104
a=rtpmap:104 MPEG4-GENERIC/8000/1
```

这直接证明当前源码构建的程序能够接收**未修改的 CC=7 原始样本**，而旧二进制在同一文件上返回 `-1005`。

### 8.2 首次拉流失败、判断依据和修正

首次执行时，媒体源和 RTSP DESCRIBE 已成功，但 FFmpeg 报：

```text
Could not find codec parameters for stream 0 ... unspecified size
[mp4] dimensions not set
Could not write header ... Invalid argument
```

服务日志同时显示两个 `SETUP 200` 和 `AddClientToMap`，说明客户端确实进入播放准备流程；失败不是端口、CC 或 SDP 问题。检查时间顺序发现，首轮 656035 字节已在 FFmpeg 加入发送列表前全部快速发完，此后没有新 I 帧到达，视频探测一直得不到可写 MP4 的尺寸。首次 MP4 为 0 字节，不能把该次结果记为成功。原始日志保留在 [initial_failure](JT1078_CC7_Ubuntu20.04验证证据/initial_failure/) 目录。

只修改了验证脚本 `verify_jt1078.py`，没有修改服务源码，也没有重新替换二进制：

1. 第一轮原样发送 `8080.bin`，用于建立媒体源；
2. 启动 FFmpeg，等待 1 秒让其完成 SETUP/PLAY；
3. 在同一个输入 TCP 连接上再次原样发送同一文件，为实际拉流提供后续 I/P 帧和音频；
4. 两轮各发送 656035 字节，总计 1312070 字节，原始文件本身始终不变。

该修正只解决有限文件回放与实时拉流客户端之间的时序关系，不是通过修改 CC、转封装文件或绕开服务接收路径来制造成功。

### 8.3 最终实际收流、录制和解码结果

最终机器可读结果见 [13-source-result.json](JT1078_CC7_Ubuntu20.04验证证据/13-source-result.json)，控制台见 [14-verification-console.log](JT1078_CC7_Ubuntu20.04验证证据/14-verification-console.log)：

```text
"success": true
"server_started": true
"tcp_connected": true
"initial_tcp_bytes_sent": 656035
"capture_replay_bytes_sent": 656035
"tcp_bytes_sent": 1312070
"media_code": 0
"rtsp_describe_200": true
"ffmpeg_capture_returncode": 0
"ffprobe_returncode": 0
"captured_codecs": {"video": "h264", "audio": "aac"}
"ffmpeg_decode_returncode": 0
"server_alive_after_capture": true
RESULT: PASS
```

RTSP 服务日志还包含两个实际 `SETUP 200`、视频通道 `interleaved=0-1`、音频通道 `interleaved=2-3`，以及把客户端 18 加入 `/1078/15194780139_2` 发送列表的记录。客户端完整 debug 日志见 [10-source-ffmpeg-capture.log](JT1078_CC7_Ubuntu20.04验证证据/10-source-ffmpeg-capture.log)。

[11-source-ffprobe.json](JT1078_CC7_Ubuntu20.04验证证据/11-source-ffprobe.json) 的实际结果：

| 项目 | 实测值 |
|---|---|
| MP4 文件 | `10-source-rtsp-capture.mp4` |
| MP4 SHA-256 | `57d4f0d20858c212848bbfa5ae1887a76def219f951e25e0fea931b253912552` |
| 容器时长 / 大小 | 12.032 秒 / 218516 字节 |
| 视频 | H.264 Baseline，704×576 |
| 视频帧数 / 视频时长 | 139 帧 / 11.571422 秒 |
| 音频 | AAC LC，单声道，8000Hz |
| 音频帧数 / 音频时长 | 95 帧 / 12.032 秒 |

主程序、原始样本、MP4 和抽帧 JPEG 的完整哈希见 [16-artifact-sha256.txt](JT1078_CC7_Ubuntu20.04验证证据/16-artifact-sha256.txt)。

[12-source-decode.log](JT1078_CC7_Ubuntu20.04验证证据/12-source-decode.log) 显示视频实际解码为 `wrapped_avframe`、音频实际解码为 `pcm_s16le`，最终：

```text
frame=  139 ... time=00:00:12.03
video:73kB audio:190kB ... global headers:0kB
```

FFmpeg 解码进程返回 0。为排除只生成容器但没有有效画面的情况，又从 MP4 的 2 秒位置抽取一帧，得到 704×576 JPEG；已实际打开检查，能看到监控场景以及通道和 SIM 的 OSD。证据见 [15-source-frame.jpg](JT1078_CC7_Ubuntu20.04验证证据/15-source-frame.jpg) 和 [15-source-frame.log](JT1078_CC7_Ubuntu20.04验证证据/15-source-frame.log)。

拉流起始探测阶段的 debug 日志仍保留若干 `decode_slice_header error`，随后成功识别 704×576 并完成录制；本文不宣称全过程无警告。最终成功判断依据是：真实 RTSP 接收返回 0、捕获文件包含音视频轨、捕获后的整段解码无错误输出并返回 0、抽帧有效，而不是只看前面的 SDP 或进程状态。

脚本停止测试服务时返回码为 `-15`，对应主动发送的 SIGTERM；在停止前 `server_alive_after_capture=true`，不能将该退出码误解为运行中崩溃。

## 9. 常见问题与排查

### 9.1 `getMediaList` 返回 -1005

- 确认被测程序是新编译的 `bin/linux86/ABLMediaServer`，不是 `docker/ABL/bin/ABLMediaServer`。
- 确认发送端口是配置中的 `1078Port`，不是 GB28181 PS/TS 端口。
- 确认发送的是原始 1078 字节流，没有额外长度头，且查询时 TCP 连接仍保持。
- 核对 `jtt1078Version=2016`，该样本不是 2019 头格式。
- 查看 `07-source-server.log`；旧二进制的根因排查可对照 `02-legacy-binary-replay.log` 和反汇编。

### 9.2 RTSP 404

不要猜测流名。`UpdateSim()` 会去掉 SIM 前导零，所以样本通常生成 `/1078/15194780139_2`，不是 `/1078/015194780139_2`。若同名媒体源已存在，程序还可能给流名追加连接 ID；始终使用 `getMediaList` 返回的 URL。

### 9.3 启动时报共享库错误

执行第 6 节 `LD_LIBRARY_PATH` 和 `ldd` 检查。Ubuntu 自带 FFmpeg 4 的 `libavcodec.so.58` 不能替代服务所需的 FFmpeg 6 `libavcodec.so.60`；不要错误地链接到系统 `/usr/lib` 中的旧版本。验证用 FFmpeg 客户端与服务链接的库是两回事。

### 9.4 端口等待超时

只检查并停止本次脚本启动的 PID，不要模糊 kill 其他 ABL 进程。检查 17088、15544、12078 及其他独立测试端口是否被占用。脚本异常时也会尝试停止自己启动的服务，运行目录和日志会保留。

### 9.5 只有 SDP，没有实际画面

`DESCRIBE 200` 只证明媒体描述可用。继续检查 `10-source-ffmpeg-capture.log` 是否完成 SETUP/PLAY，`11-source-ffprobe.json` 是否包含 h264/aac，`12-source-decode.log` 是否实际输出帧并正常结束。

### 9.6 FFmpeg 报 `dimensions not set`

先检查是否在客户端 PLAY 前已经把有限文件全部发完。若是，应在保持输入 TCP 连接的同时继续回放同一原始文件，让客户端在探测和录制期间能够收到新的 I 帧；不要盲目增大 `analyzeduration` 来掩盖没有后续数据的问题。本次首次失败和修正后的命令分别保存在 `initial_failure/` 与最终日志中。

起始阶段在关键帧到达前可能出现短暂 H.264 探测错误，应继续核对最终捕获文件是否能完整解码；若最终 decode 日志也持续报错，则不能用 RTSP 200 代替收流成功。

## 10. 遗留问题与验证边界

- 当前源码在 `ABLMediaServer/NetGB28181RtpServer.cpp:315-321` 取第一个非零 `frame_interval`，用整数 `1000 / frame_interval` 计算帧率。该样本首个间隔为 80ms，因此媒体源报告 12fps，而原始视频时间戳跨度 29.8 秒、418 帧，平均约 14fps。这是独立于 CC 的既有时间轴风险，本次没有为收流验证扩大修改范围。
- 验证使用 RTSP/TCP 拉取 12 秒并解码，用于证明真实音视频收发；不据此宣称完成全部 30 秒画面质量、全量 418 帧、长时间音画同步、录像时长或浏览器兼容性验证。
- 当前环境为真实 WSL2 Ubuntu 20.04.6，不是物理机或云主机；Docker 引擎未运行，未声称完成 Docker 镜像构建。所有命令均可在原生 Ubuntu 20.04 或 `ubuntu:20.04` 容器中按相同路径依赖执行。
- 本次验证全局 `1078Port` 路径；没有重复验证 `openRtpServer` 动态端口、JT/T 808 信令、2019 版本或真实车载设备。1078 媒体端口不替代 JT/T 808 信令平台。

## 11. 从零复现清单

仅按本文复现时，按顺序执行：

1. 准备包含本仓库源码、仓库内第三方库和原始 `8080.bin` 的 Ubuntu 20.04 x86_64 环境。
2. 执行第 4 节 apt 安装命令。
3. 设置 `ROOT` 为仓库实际路径，执行第 5 节 CMake 配置和编译命令。
4. 执行第 6 节 `file`、`sha256sum`、`readelf` 和 `ldd`，确认 x86-64 且无 `not found`。
5. 核对第 7 节独立配置中的端口未被占用，执行一键验证命令。
6. 确认控制台为 `RESULT: PASS`，并核对 `13-source-result.json`、`08-source-media.json`、`09-source-rtsp-describe.txt`、`10-source-ffmpeg-capture.log`、`11-source-ffprobe.json` 和 `12-source-decode.log`。
7. 如需手工启动，按第 6 节命令在独立工作目录运行；另用脚本或 Python socket 原样推送 `8080.bin`，保持连接后查询媒体列表和拉流。不要直接双击或以文件参数方式让服务打开该裸码流。

证据文件均位于 `doc/JT1078_CC7_Ubuntu20.04验证证据/`，最终机器可读汇总为 [13-source-result.json](JT1078_CC7_Ubuntu20.04验证证据/13-source-result.json)。
