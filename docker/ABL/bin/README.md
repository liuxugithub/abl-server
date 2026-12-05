# Docker 运行资产

CPU 镜像只使用 `ABLMediaServer.ini`、`simhei.ttf` 和 `start.sh`。

GPU 镜像还携带 x86_64 Linux 的 `libcudaCodecDLL.so`、`libcudaEncodeDLL.so` 及 Boost 1.73 运行库。CUDA 包装库依赖宿主机 NVIDIA 驱动提供的 `libcuda.so.1`、`libnvcuvid.so.1` 和 `libnvidia-encode.so.1`，这些驱动库不随镜像分发；运行时需要 NVIDIA Container Toolkit 和兼容驱动。Boost 源码和许可证分别见 https://github.com/boostorg/boost/tree/boost-1.73.0 及 `LICENSE_1_0.txt`。

GPU 镜像还携带 GCC 13.2.0 的 x86_64 `libstdc++.so.6`，对应源码见 https://github.com/gcc-mirror/gcc/tree/releases/gcc-13.2.0 。实际无缓存构建确认 Boost 1.73 的 `libboost_log` 和 `libboost_regex` 要求 `GLIBCXX_3.4.29`，Ubuntu 20.04 官方 `libstdc++6` 最高仅提供 `GLIBCXX_3.4.28`，因此不能用系统旧库替换。libstdc++ 按 GPLv3 及 GCC Runtime Library Exception 分发，例外条款见 `COPYING.RUNTIME`，GPLv3 文本见 FFmpeg 依赖目录。
