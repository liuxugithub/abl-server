#!/usr/bin/env python3
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

EVIDENCE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("ABL_ROOT", str(EVIDENCE.parents[1]))).resolve()
SAMPLE = ROOT / "8080.bin"
SERVER = ROOT / "bin" / "linux86" / "ABLMediaServer"
HTTP_PORT = 17088
RTSP_PORT = 15544
JT1078_PORT = 12078
SECRET = "jt1078_verify_only"
LIB_DIRS = [ROOT / "bin" / "linux86"]


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def inspect_sample():
    data = SAMPLE.read_bytes()
    pos = 0
    packets = 0
    sequences = []
    frame_types = Counter()
    packet_types = Counter()
    video_frames = Counter()
    video_timestamps = []
    fifth_bytes = set()
    cc_values = set()
    audio_payload_sizes = set()
    audio_payload_types = set()
    sim_values = set()
    channels = set()
    header_lengths = {0: 30, 1: 30, 2: 30, 3: 26, 4: 18}

    while pos < len(data):
        if len(data) - pos < 18 or data[pos:pos + 4] != b"01cd":
            raise ValueError(f"invalid JT1078 header at offset {pos}")
        frame_type = data[pos + 15] >> 4
        packet_type = data[pos + 15] & 0x0F
        if frame_type not in header_lengths:
            raise ValueError(f"unknown frame type {frame_type} at offset {pos}")
        header_length = header_lengths[frame_type]
        if len(data) - pos < header_length:
            raise ValueError(f"truncated JT1078 header at offset {pos}")
        payload_size = int.from_bytes(data[pos + header_length - 2:pos + header_length], "big")
        packet_end = pos + header_length + payload_size
        if packet_end > len(data):
            raise ValueError(f"truncated JT1078 payload at offset {pos}")

        packets += 1
        sequences.append(int.from_bytes(data[pos + 6:pos + 8], "big"))
        fifth_bytes.add(data[pos + 4])
        cc_values.add(data[pos + 4] & 0x0F)
        frame_types[frame_type] += 1
        packet_types[packet_type] += 1
        sim_values.add("".join(f"{value:02X}" for value in data[pos + 8:pos + 14]))
        channels.add(data[pos + 14])
        if frame_type in (0, 1, 2):
            if packet_type in (0, 2):
                video_frames[frame_type] += 1
                video_timestamps.append(int.from_bytes(data[pos + 16:pos + 24], "big"))
        elif frame_type == 3:
            audio_payload_sizes.add(payload_size)
            audio_payload_types.add(data[pos + 5] & 0x7F)
        pos = packet_end

    if sequences != list(range(len(sequences))):
        raise ValueError("JT1078 sequence numbers are not continuous from zero")

    result = {
        "file": str(SAMPLE),
        "size": len(data),
        "sha256": sha256(SAMPLE),
        "packets": packets,
        "bytes_consumed": pos,
        "sequence_first": sequences[0],
        "sequence_last": sequences[-1],
        "fifth_bytes": [f"0x{value:02X}" for value in sorted(fifth_bytes)],
        "cc_values": sorted(cc_values),
        "sim_values": sorted(sim_values),
        "channels": sorted(channels),
        "frame_type_packet_counts": {str(key): value for key, value in sorted(frame_types.items())},
        "packet_type_counts": {str(key): value for key, value in sorted(packet_types.items())},
        "complete_video_frames": {str(key): value for key, value in sorted(video_frames.items())},
        "audio_packet_count": frame_types[3],
        "audio_payload_sizes": sorted(audio_payload_sizes),
        "audio_payload_types": sorted(audio_payload_types),
        "video_timestamp_span_ms": max(video_timestamps) - min(video_timestamps),
    }
    (EVIDENCE / "06-sample-inspection.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return data, result


def wait_port(process, port, timeout=20):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"server exited early with code {process.returncode}")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                return
        except OSError:
            time.sleep(0.2)
    raise TimeoutError(f"timed out waiting for port {port}")


def get_media_list(timeout=15):
    url = (
        f"http://127.0.0.1:{HTTP_PORT}/index/api/getMediaList"
        f"?secret={urllib.parse.quote(SECRET)}"
    )
    deadline = time.time() + timeout
    last_result = None
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=3) as response:
                last_result = json.loads(response.read().decode("utf-8"))
            if last_result.get("code") == 0 and last_result.get("mediaList"):
                return last_result
        except (OSError, ValueError):
            pass
        time.sleep(0.5)
    return last_result


def rtsp_describe(target):
    parsed = urllib.parse.urlparse(target)
    with socket.create_connection((parsed.hostname, parsed.port or 554), timeout=3) as sock:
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
                raise RuntimeError("incomplete RTSP response headers")
            response += chunk
        headers, body = response.split(b"\r\n\r\n", 1)
        content_length = 0
        for line in headers.split(b"\r\n"):
            if line.lower().startswith(b"content-length:"):
                content_length = int(line.split(b":", 1)[1].strip())
        while len(body) < content_length:
            chunk = sock.recv(4096)
            if not chunk:
                raise RuntimeError("incomplete RTSP SDP body")
            body += chunk
    text = headers.decode("ascii", errors="replace") + "\r\n\r\n" + body.decode(
        "utf-8", errors="replace"
    )
    (EVIDENCE / "09-source-rtsp-describe.txt").write_text(text, encoding="utf-8")
    return text


def run_to_log(command, log_name, timeout, env=None, on_start=None):
    log_path = EVIDENCE / log_name
    with log_path.open("wb") as log:
        log.write(("+ " + " ".join(str(item) for item in command) + "\n").encode("utf-8"))
        log.flush()
        process = subprocess.Popen(
            [str(item) for item in command],
            stdout=log,
            stderr=subprocess.STDOUT,
            env=env,
        )
        try:
            if on_start is not None:
                on_start()
            return process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            log.write(b"ERROR: command timed out\n")
            return 124
        except Exception:
            process.terminate()
            process.wait(timeout=5)
            raise


def stop_server(process):
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def main():
    for path in (SAMPLE, SERVER):
        if not path.is_file():
            raise FileNotFoundError(path)

    data, sample_result = inspect_sample()
    runtime = Path(tempfile.mkdtemp(prefix="runtime_", dir=EVIDENCE))
    shutil.copy2(EVIDENCE / "ABLMediaServer.ini", runtime / "ABLMediaServer.ini")
    env = os.environ.copy()
    env["LD_LIBRARY_PATH"] = ":".join(str(path) for path in LIB_DIRS) + os.pathsep + env.get(
        "LD_LIBRARY_PATH", ""
    )
    result = {
        "sample": sample_result,
        "server": str(SERVER),
        "server_sha256": sha256(SERVER),
        "runtime": str(runtime),
        "ld_library_path": env["LD_LIBRARY_PATH"],
        "success": False,
    }
    server = None
    server_log_path = EVIDENCE / "07-source-server.log"

    try:
        with server_log_path.open("wb") as server_log:
            server = subprocess.Popen(
                [str(SERVER)], cwd=runtime, env=env, stdout=server_log, stderr=subprocess.STDOUT
            )
            wait_port(server, HTTP_PORT)
            wait_port(server, JT1078_PORT)
            result["server_started"] = True
            result["server_pid"] = server.pid

            with socket.create_connection(("127.0.0.1", JT1078_PORT), timeout=3) as source_socket:
                result["tcp_connected"] = True
                time.sleep(1)
                for offset in range(0, len(data), 4096):
                    source_socket.sendall(data[offset:offset + 4096])
                    time.sleep(0.003)
                result["initial_tcp_bytes_sent"] = len(data)
                result["tcp_bytes_sent"] = len(data)
                time.sleep(2)

                media = get_media_list()
                (EVIDENCE / "08-source-media.json").write_text(
                    json.dumps(media, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                result["media_code"] = media.get("code") if media else None
                if not media or media.get("code") != 0 or not media.get("mediaList"):
                    raise RuntimeError(f"no media source: {media}")
                item = media["mediaList"][0]
                result["media"] = {
                    key: item.get(key)
                    for key in (
                        "app",
                        "stream",
                        "videoCodec",
                        "width",
                        "height",
                        "audioCodec",
                        "audioChannels",
                        "audioSampleRate",
                        "videoFrameSpeed",
                    )
                }
                target = item["url"]["rtsp"]
                result["rtsp_url"] = target
                describe = rtsp_describe(target)
                result["rtsp_describe_200"] = "200 OK" in describe
                if not result["rtsp_describe_200"]:
                    raise RuntimeError("RTSP DESCRIBE did not return 200")

                capture = EVIDENCE / "10-source-rtsp-capture.mp4"
                capture_command = [
                    "ffmpeg",
                    "-hide_banner",
                    "-nostdin",
                    "-loglevel",
                    "debug",
                    "-rtsp_transport",
                    "tcp",
                    "-i",
                    target,
                    "-t",
                    "12",
                    "-map",
                    "0",
                    "-c",
                    "copy",
                    "-movflags",
                    "+faststart",
                    "-y",
                    capture,
                ]
                def replay_during_capture():
                    time.sleep(1)
                    for offset in range(0, len(data), 4096):
                        source_socket.sendall(data[offset:offset + 4096])
                        time.sleep(0.003)
                    result["capture_replay_bytes_sent"] = len(data)
                    result["tcp_bytes_sent"] += len(data)

                result["capture_command"] = [str(value) for value in capture_command]
                result["ffmpeg_capture_returncode"] = run_to_log(
                    capture_command,
                    "10-source-ffmpeg-capture.log",
                    45,
                    on_start=replay_during_capture,
                )

                probe_command = [
                    "ffprobe",
                    "-v",
                    "error",
                    "-show_entries",
                    "stream=index,codec_name,codec_type,width,height,sample_rate,channels,r_frame_rate,avg_frame_rate,duration,nb_frames:format=duration,size",
                    "-of",
                    "json",
                    str(capture),
                ]
                probe = subprocess.run(
                    probe_command, capture_output=True, text=True, timeout=20
                )
                (EVIDENCE / "11-source-ffprobe.json").write_text(probe.stdout, encoding="utf-8")
                (EVIDENCE / "11-source-ffprobe.stderr.log").write_text(probe.stderr, encoding="utf-8")
                result["ffprobe_returncode"] = probe.returncode
                probe_data = json.loads(probe.stdout)
                codec_types = {
                    stream.get("codec_type"): stream.get("codec_name")
                    for stream in probe_data.get("streams", [])
                }
                result["captured_codecs"] = codec_types

                decode_command = [
                    "ffmpeg",
                    "-hide_banner",
                    "-nostdin",
                    "-loglevel",
                    "info",
                    "-i",
                    capture,
                    "-map",
                    "0:v:0",
                    "-map",
                    "0:a:0?",
                    "-f",
                    "null",
                    "-",
                ]
                result["decode_command"] = [str(value) for value in decode_command]
                result["ffmpeg_decode_returncode"] = run_to_log(
                    decode_command, "12-source-decode.log", 30
                )
                result["server_alive_after_capture"] = server.poll() is None

        result["success"] = all(
            (
                sample_result["packets"] == 1497,
                sample_result["cc_values"] == [7],
                result.get("server_started"),
                result.get("tcp_connected"),
                result.get("initial_tcp_bytes_sent") == len(data),
                result.get("capture_replay_bytes_sent") == len(data),
                result.get("tcp_bytes_sent") == 2 * len(data),
                result.get("media_code") == 0,
                result.get("rtsp_describe_200"),
                result.get("ffmpeg_capture_returncode") == 0,
                result.get("ffprobe_returncode") == 0,
                codec_types.get("video") == "h264",
                codec_types.get("audio") == "aac",
                result.get("ffmpeg_decode_returncode") == 0,
                result.get("server_alive_after_capture"),
            )
        )
    except Exception as error:
        result["error"] = f"{type(error).__name__}: {error}"
        traceback.print_exc()
    finally:
        stop_server(server)
        result["server_returncode_after_stop"] = server.poll() if server is not None else None
        (EVIDENCE / "13-source-result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        print(f"RESULT: {'PASS' if result['success'] else 'FAIL'}")

    return 0 if result["success"] else 1


if __name__ == "__main__":
    sys.exit(main())
