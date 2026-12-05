# FAAC 1.30 预编译依赖

- 上游源码：https://github.com/knik0/faac/tree/1_30
- `lib/linux86`：ELF64、x86-64、Linux、glibc，最高已检查到 `GLIBC_2.14`；用于 CPU/GPU Docker 镜像。
- `lib/arm64`：AArch64 版本，供本机 CMake 构建使用；当前 Dockerfile 未验证 ARM64 镜像。
- CMake 直接链接 `libfaac.so.0.0.0`，运行镜像内创建 SONAME 所需的相对软链接 `libfaac.so.0`。
- 上游许可证见 `COPYING`。`include/Makefile` 是旧机器生成的 Autotools 中间文件，不参与构建，已从版本库移除；实际头文件为 `faac.h` 和 `faaccfg.h`。
