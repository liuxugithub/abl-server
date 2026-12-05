# FFmpeg 6 预编译依赖

本目录由项目随源码一起提供，Docker 构建不会从原机器的 `/Linux/ffmpeg-6.0` 或其他主机目录取文件。

- 二进制版本：`n6.0-31-g1ebb0e43f9-20230723`，库 ABI 为 `libavcodec 60`、`libavformat 60`、`libavutil 58`、`libavfilter 9`、`libpostproc 57`、`libswresample 4`、`libswscale 7`。
- 上游源码：https://github.com/FFmpeg/FFmpeg/commit/1ebb0e43f9
- `lib/linux86`：ELF64、x86-64、小端、Linux、glibc；已检查到最高 `GLIBC_2.22` 符号要求。CPU Docker 镜像使用此目录。
- `lib/arm64`：ELF64、AArch64、小端、Linux、glibc；可供本机 CMake 构建使用，当前 CPU/GPU Dockerfile 仅验证并支持 linux/amd64。
- 库内构建配置启用了 `--enable-gpl --enable-version3`，许可证见 `COPYING.GPLv3`。该完整构建还静态包含其他编解码组件；对外重新分发二进制时，分发者仍需履行对应源码提供及各组件许可证义务。
- CMake 直接引用带完整 ABI 版本的库文件，不要求额外创建 `libavcodec.so` 等本机软链接。最终程序通过 `$ORIGIN` 和镜像内明确的 `LD_LIBRARY_PATH` 查找运行库。
