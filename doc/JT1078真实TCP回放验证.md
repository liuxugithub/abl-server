# JT/T 1078 真实 TCP 回放验证

## 1. 目的与结论

本文记录如何使用仓库自带的 Linux 可执行文件 `docker/ABL/bin/ABLMediaServer`，把根目录的 `8080.bin` 通过真实 TCP socket 发给 JT/T 1078 接收端口，并验证：

1. 服务是否实际收到数据；
2. 是否生成媒体源；
3. RTSP `DESCRIBE` 是否能返回 H.264/AAC 的 SDP；
4. 原始流与仅修改 RTP 头 `CC` 的对照流有何差异。

当前仓库样本和二进制的实测结论是：

- `8080.bin` 本身结构完整，1497 个 JT/T 1078-2016 包可以全部按长度消费，序列号 `0–1496` 连续，没有截断。
- 随附 Linux 二进制接收原始文件后不生成媒体源，RTSP 返回 404。
- 根因是该二进制的 `Jude1078Version()` 自动判版要求 `V=2、P=0、X=0、CC=1`，而文件所有包都是 `CC=7`。
- 只在内存中把各包头的 `CC` 从 7 改为 1、保持负载不变后，能够生成 `704×576` 的 H.264/AAC 媒体源，RTSP `DESCRIBE` 返回 200。

这里的“真实 TCP 回放”是指运行真实媒体服务并走真实网络接收链路，不是只用 Python 模拟解析。验证覆盖到媒体源注册和 RTSP SDP，不包含 RTSP `SETUP/PLAY` 后的完整 30 秒视频解码播放。

## 2. 测试环境

本文使用：

- Windows 主机；
- WSL 中的 Ubuntu 20.04；
- WSL 自带 Python 3；
- 仓库自带的 `docker/ABL/bin/ABLMediaServer` 及其同目录 `.so` 运行库。

不要求：

- Docker Desktop 或 Docker 容器；
- FFmpeg/ffprobe；
- 修改仓库现有 `ABLMediaServer.ini`；
- 修改磁盘上的 `8080.bin`。

检查 WSL：

```bash
wsl.exe -l -q
wsl.exe -d Ubuntu-20.04 -- python3 --version
```

如果发行版名称不同，将后续命令中的 `Ubuntu-20.04` 换成实际名称。

默认项目路径为：

```text
Windows：E:\projects\ABLMediaServer
WSL：    /mnt/e/projects/ABLMediaServer
```

路径不同时，不需要改脚本，可以在运行时设置 `ABL_ROOT`，例如：

```bash
wsl.exe -d Ubuntu-20.04 -- env ABL_ROOT=/mnt/d/ABLMediaServer python3 replay.py
```

## 3. 样本基本信息

| 项目 | 结果 |
|---|---|
| 文件大小 | 656035 字节 |
| 封装 | 连续的 JT/T 1078 TCP 裸码流，不是 pcap，不是 GB28181 PS/RTP |
| 包数量 | 1497 |
| 序列号 | `0–1496` 连续 |
| 第 5 字节 | `0x87`，即 `V=2、P=0、X=0、CC=7` |
| SIM / 通道 | BCD `015194780139`，通道 `2` |
| 视频 | H.264，30 个 I 帧、388 个 P 帧，共 418 帧 |
| 视频时间 | 约 29.8 秒，平均约 `13.99 fps` |
| 音频 | 744 包 G711A，每包 320 字节、40ms，单声道 8000Hz |
| 透传数据 | 5 包，每包 1 字节 `0x71`，frame type 为 4 |

不要把该文件直接发到 `10000` 的 GB28181 PS/TS 接入口，也不要额外添加 GB28181 TCP 长度头。

## 4. 一键对照回放脚本

### 4.1 使用方法

1. 将下面整个代码块保存为 WSL 可访问的 `replay.py`，例如项目根目录下的 `replay.py`。
2. 在 Git Bash 中从项目根目录执行：

```bash
wsl.exe -d Ubuntu-20.04 -- python3 replay.py
```

也可以把脚本放在 Windows 其他目录，再在 WSL 中使用对应的 `/mnt/<盘符>/.../replay.py` 路径运行。

脚本会自动：

- 创建唯一的临时运行目录；
- 复制服务器及运行库；
- 写入独立测试配置；
- 启动真实服务；
- 回放原始流并查询媒体列表；
- 在内存中生成 `CC=1` 对照流并再次回放；
- 对成功生成的媒体源执行 RTSP `DESCRIBE`；
- 停止服务并清理临时目录。

默认测试端口如下，使用前确认未被占用：

| 用途 | 端口 |
|---|---|
| HTTP API | 17088/TCP |
| RTSP | 15544/TCP |
| JT/T 1078 接入 | 12078/TCP |

测试日志、媒体列表 JSON 和 SDP 默认随临时目录一起删除。若需要保留，设置：

```bash
wsl.exe -d Ubuntu-20.04 -- env ABL_KEEP_TEST=1 python3 replay.py
```

脚本结束时会打印保留目录路径。

### 4.2 完整脚本

```python
#!/usr/bin/env python3
# BEGIN_JT1078_REPLAY_SCRIPT
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(os.environ.get("ABL_ROOT", "/mnt/e/projects/ABLMediaServer"))
SAMPLE = ROOT / "8080.bin"
SERVER = ROOT / "docker" / "ABL" / "bin" / "ABLMediaServer"
LIB_DIR = ROOT / "docker" / "ABL" / "bin"

HTTP_PORT = 17088
RTSP_PORT = 15544
JT1078_PORT = 12078
SECRET = "jt1078_verify_only"
KEEP_TEST = os.environ.get("ABL_KEEP_TEST") == "1"

CONFIG = f"""[ABLMediaServer]
mediaServerID=JT1078_VERIFY
secret={SECRET}
localipAddress=127.0.0.1
maxTimeNoOneWatch=10
hook_enable=0
httpServerPort={HTTP_PORT}
rtspPort={RTSP_PORT}
rtmpPort=11938
httpMp4Port=15088
wsFlvPort=16088
httpFlvPort=18088
webrtcPort=18192
WsRecvPcmPort=19298
ps_tsRecvPort=11000
1078Port={JT1078_PORT}
jtt1078Version=2016
hls_enable=0
hlsPort=19088
enable_audio=1
flvPlayAddMute=0
G711ConvertAAC=1
IOContentNumber=2
ThreadCountOfIOContent=1
RecvThreadCount=2
SendThreadCount=2
RecordReplayThread=1
GB28181RtpTCPHeadType=2
GB28181RtpMinPort=35000
GB28181RtpMaxPort=35100
MaxDiconnectTimeoutSecond=40
ForceSendingIFrame=0

[rtp_proxy]
port_range=34000-34100

[rtc]
listening-ip=127.0.0.1
external-ip=127.0.0.1
listening-port=13478
min-port=55000
max-port=55100
"""


def prepare_workspace():
    for path in (SAMPLE, SERVER):
        if not path.is_file():
            raise FileNotFoundError(f"缺少文件: {path}")

    work = Path(tempfile.mkdtemp(prefix=".jt1078_tcp_replay_", dir=ROOT))
    shutil.copy2(SERVER, work / "ABLMediaServer")
    os.chmod(work / "ABLMediaServer", 0o755)

    for library in LIB_DIR.glob("*.so*"):
        if library.is_file():
            shutil.copy2(library, work / library.name)

    (work / "ABLMediaServer.ini").write_text(CONFIG, encoding="utf-8")
    return work


def make_cc1_copy(original):
    """仅适用于本文的 2016 样本；不改磁盘文件。"""
    data = bytearray(original)
    pos = 0
    packets = 0

    while pos < len(data):
        if len(data) - pos < 18 or data[pos:pos + 4] != b"01cd":
            raise ValueError(f"在偏移 {pos} 处找不到完整 1078 帧头")

        frame_type = data[pos + 15] >> 4
        header_lengths = {0: 30, 1: 30, 2: 30, 3: 26, 4: 18}
        if frame_type not in header_lengths:
            raise ValueError(f"偏移 {pos} 处存在未知 frame type: {frame_type}")

        header_len = header_lengths[frame_type]
        if len(data) - pos < header_len:
            raise ValueError(f"偏移 {pos} 处的包头不完整")

        payload_size = int.from_bytes(
            data[pos + header_len - 2:pos + header_len], "big"
        )
        packet_end = pos + header_len + payload_size
        if packet_end > len(data):
            raise ValueError(f"偏移 {pos} 处的包负载被截断")

        # 保留 V/P/X，仅把 CC 改为 1，例如 0x87 -> 0x81。
        data[pos + 4] = (data[pos + 4] & 0xF0) | 1
        pos = packet_end
        packets += 1

    return bytes(data), packets


def stop_server(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def wait_port(process, port, timeout=20):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"服务提前退出，退出码: {process.returncode}")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                return
        except OSError:
            time.sleep(0.2)
    raise TimeoutError(f"等待端口 {port} 超时")


def get_media_list():
    url = (
        f"http://127.0.0.1:{HTTP_PORT}/index/api/getMediaList"
        f"?secret={urllib.parse.quote(SECRET)}"
    )
    with urllib.request.urlopen(url, timeout=5) as response:
        return json.loads(response.read().decode("utf-8"))


def rtsp_describe(target):
    parsed = urllib.parse.urlparse(target)
    port = parsed.port or 554

    with socket.create_connection((parsed.hostname, port), timeout=3) as sock:
        sock.settimeout(3)
        request = (
            f"DESCRIBE {target} RTSP/1.0\r\n"
            "CSeq: 1\r\n"
            "Accept: application/sdp\r\n\r\n"
        )
        sock.sendall(request.encode("ascii"))

        response = b""
        while b"\r\n\r\n" not in response:
            chunk = sock.recv(4096)
            if not chunk:
                raise RuntimeError("RTSP 响应头不完整")
            response += chunk

        headers, body = response.split(b"\r\n\r\n", 1)
        content_length = 0
        for line in headers.split(b"\r\n"):
            if line.lower().startswith(b"content-length:"):
                content_length = int(line.split(b":", 1)[1].strip())

        while len(body) < content_length:
            chunk = sock.recv(4096)
            if not chunk:
                raise RuntimeError("RTSP SDP 内容不完整")
            body += chunk

    return headers.decode("ascii", errors="replace"), body.decode(
        "utf-8", errors="replace"
    )


def run_case(work, label, data):
    log_path = work / f"{label}-server.log"
    env = os.environ.copy()
    env["LD_LIBRARY_PATH"] = str(work) + os.pathsep + env.get("LD_LIBRARY_PATH", "")

    with log_path.open("wb") as log:
        process = subprocess.Popen(
            [str(work / "ABLMediaServer")],
            cwd=work,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )

        try:
            wait_port(process, HTTP_PORT)
            wait_port(process, JT1078_PORT)

            with socket.create_connection(("127.0.0.1", JT1078_PORT), timeout=3) as sock:
                # 等待 accept 和媒体接收对象初始化完成。
                time.sleep(1)

                for offset in range(0, len(data), 4096):
                    sock.sendall(data[offset:offset + 4096])
                    time.sleep(0.003)

                # 保持推流连接，等待分包及媒体源注册。
                time.sleep(2)
                media = get_media_list()
                (work / f"{label}-media.json").write_text(
                    json.dumps(media, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                print(f"\n[{label}] getMediaList:")
                print(json.dumps(media, ensure_ascii=False))

                if media.get("code") != 0 or not media.get("mediaList"):
                    print(f"[{label}] 未生成媒体源")
                    return False

                target = media["mediaList"][0]["url"]["rtsp"]
                headers, sdp = rtsp_describe(target)
                (work / f"{label}-rtsp.txt").write_text(
                    headers + "\r\n\r\n" + sdp, encoding="utf-8"
                )
                print(f"[{label}] RTSP 地址: {target}")
                print(f"[{label}] RTSP 响应头:\n{headers}")
                print(f"[{label}] SDP:\n{sdp}")
                return "200 OK" in headers
        finally:
            stop_server(process)


def main():
    work = prepare_workspace()
    print(f"测试目录: {work}")

    try:
        original = SAMPLE.read_bytes()
        original_ok = run_case(work, "original", original)

        cc1_data, packet_count = make_cc1_copy(original)
        print(f"\n已在内存中处理 {packet_count} 个包，仅将 CC 改为 1")
        cc1_ok = run_case(work, "cc1", cc1_data)

        print("\n========== 结果汇总 ==========")
        print(f"原始 CC=7 流可生成媒体源并获得 RTSP 200: {original_ok}")
        print(f"对照 CC=1 流可生成媒体源并获得 RTSP 200: {cc1_ok}")

        if not cc1_ok:
            print("对照流也未成功，需要继续检查运行环境、端口或服务器日志。")
            return 2
        if original_ok:
            print("当前二进制已经可以接收 CC=7，可能使用了修正后的版本。")
        else:
            print("对照结果确认：当前二进制不接受 CC=7，负载本身可以解析。")
        return 0
    finally:
        if KEEP_TEST:
            print(f"\n已保留测试目录: {work}")
        else:
            shutil.rmtree(work, ignore_errors=True)
            print("\n临时测试目录已清理")


if __name__ == "__main__":
    sys.exit(main())
# END_JT1078_REPLAY_SCRIPT
```

## 5. 当前样本的预期输出

### 5.1 原始流

`getMediaList` 返回：

```json
{
  "code": -1005,
  "memo": "MediaSource [app:  , stream: ] Not Found ."
}
```

结果表示：

```text
原始 CC=7 流可生成媒体源并获得 RTSP 200: False
```

### 5.2 CC=1 对照流

媒体列表中的关键字段应类似：

```json
{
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

注意：随附二进制会去掉 SIM 前导零，所以实际流名是 `15194780139_2`，不是 `015194780139_2`。后续验证应始终使用 `getMediaList` 返回的 URL，不要硬编码。

RTSP 返回：

```text
RTSP/1.0 200 OK
Content-Type: application/sdp
```

SDP 中应包含：

```text
m=video 0 RTP/AVP 98
a=rtpmap:98 H264/90000
m=audio 0 RTP/AVP 104
a=rtpmap:104 MPEG4-GENERIC/8000/1
```

最终汇总应为：

```text
原始 CC=7 流可生成媒体源并获得 RTSP 200: False
对照 CC=1 流可生成媒体源并获得 RTSP 200: True
对照结果确认：当前二进制不接受 CC=7，负载本身可以解析。
```

如果原始流也返回成功，说明当前使用的二进制可能已经修复，不应再机械地认为 CC=7 一定失败。

## 6. 可选：用 GDB 确认为什么没有进入分包

只有当需要重新证明判版问题时才执行本节，普通回放不需要 GDB。

在临时运行目录中创建 `trace.gdb`：

```gdb
set pagination off
set confirm off
break CNetGB28181RtpServer::InputNetData(unsigned long, unsigned long, unsigned char*, unsigned int, void*)
commands
silent
printf "TRACE InputNetData length=%u\n", $r8d
continue
end
break CNetGB28181RtpServer::ProcessNetData()
commands
silent
printf "TRACE ProcessNetData\n"
continue
end
break CNetGB28181RtpServer::SplitterJt1078CacheBuffer()
commands
silent
printf "TRACE SplitterJt1078CacheBuffer\n"
continue
end
run
```

启动：

```bash
export LD_LIBRARY_PATH="$PWD"
gdb --batch -x trace.gdb --args ./ABLMediaServer
```

另开一个终端执行原始 TCP 回放。当前二进制的现象是：

```text
TRACE InputNetData length=...
TRACE ProcessNetData
```

但没有：

```text
TRACE SplitterJt1078CacheBuffer
```

进一步反汇编可以看到 `ProcessNetData()` 先调用：

```text
CNetRevcBase::Jude1078Version(unsigned char*, int)
```

其判断包括：

- 魔数必须为 `30 31 63 64`；
- `V=2`；
- `P=0`；
- `X=0`；
- `CC=1`。

样本的 `0x87` 因 `CC=7` 被判为未知版本。当前 C++ 源码 `ABLMediaServer/NetGB28181RtpServer.cpp:1290` 已改为根据配置版本直接选择分包函数，与随附二进制并不完全一致，因此验证结论必须注明测试的是源码还是发布二进制。

## 7. 常见失败排查

### 启动即退出或提示找不到共享库

确认 `docker/ABL/bin/*.so*` 已复制到临时目录，并设置：

```bash
export LD_LIBRARY_PATH="$PWD"
```

Windows 的 `bin/WinX64` 是另一套运行包，不能用本 Linux 方法直接运行；其 FFmpeg、WebRTC、OpenSSL 等 DLL 需要另行补齐。

### 端口等待超时或连接被拒绝

检查 17088、15544、12078 是否被占用，以及是否残留上一次测试进程：

```bash
wsl.exe -d Ubuntu-20.04 -- ps -ef
```

不要使用 kill 命令模糊匹配并结束其他业务进程；只停止自己启动的测试 PID。

### `getMediaList` 一直返回 -1005

依次确认：

1. 数据确实发往 `1078Port`，不是 GB28181 的 10000 端口；
2. 发送的是原始 1078 字节流，没有额外 TCP 长度头；
3. TCP 连接在查询期间仍然保持；
4. 当前样本是否仍是 `CC=7`；
5. 保留测试目录并查看 `original-server.log`。

### 媒体源成功但 RTSP 404

不要猜流名。使用 `getMediaList` 返回的完整 RTSP URL，尤其注意该发布二进制会去掉 SIM 前导零。

### 结果成功是否代表所有帧都能播放

不代表。本文验证到 RTSP SDP。若还要验证真实播放，需要继续执行 RTSP `SETUP/PLAY`，接收 RTP，并用 FFmpeg、VLC 或其他解码器检查花屏、卡顿、音画同步和实际时长。

该样本还有一个独立问题：实际平均约 14fps，但服务根据第一个非零 `frame_interval=80` 算出 12fps。因此，即使 CC 问题解决，也仍应检查播放节奏和录像时长。

## 8. 清理

默认情况下脚本已自动停止测试服务并删除临时目录，可检查：

```bash
wsl.exe -d Ubuntu-20.04 -- ps -ef
```

若使用了 `ABL_KEEP_TEST=1`，确认不再需要日志后，只删除脚本打印的那个 `.jt1078_tcp_replay_*` 临时目录，不要删除仓库其他文件。
