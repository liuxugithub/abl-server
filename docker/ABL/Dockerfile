# syntax=docker/dockerfile:1
FROM ubuntu:20.04@sha256:8feb4d8ca5354def3d8fce243717141ce31e2c428701f6682bd2fafe15388214 AS builder

ARG DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        build-essential \
        cmake \
        pkg-config \
    && rm -rf /var/lib/apt/lists/* /var/cache/apt/archives/*

WORKDIR /src
COPY CMakeLists.txt ./
COPY ABLMediaServer ./ABLMediaServer
COPY XHNetSDK ./XHNetSDK
COPY 3rd ./3rd
COPY packet ./packet
COPY media-server-master ./media-server-master
COPY rapidjson-master ./rapidjson-master
COPY webrtc-streamer ./webrtc-streamer

RUN set -eu; \
    test "$(uname -m)" = "x86_64"; \
    export PKG_CONFIG_PATH=/src/3rd/ffmpeg6/lib/linux86/pkgconfig; \
    pkg-config --exists libavcodec libavformat libavfilter libavutil libswresample libswscale; \
    test -d "$(pkg-config --variable=includedir libavcodec)"; \
    test -d "$(pkg-config --variable=libdir libavcodec)"; \
    pkg-config --cflags --libs libavcodec libavformat libavfilter libavutil libswresample libswscale

RUN cmake -S . -B build/ubuntu20.04 \
        -DCMAKE_BUILD_TYPE=Release \
        -DUSE_BOOST=OFF \
        -DUSE_WEBRTC=OFF \
    && cmake --build build/ubuntu20.04 -- -j4

RUN set -eu; \
    test "$(uname -m)" = "x86_64"; \
    mkdir -p /runtime; \
    cp \
        bin/linux86/ABLMediaServer \
        bin/linux86/libXHNetSDK.so.1.0.0 \
        bin/linux86/libps_demux.so \
        bin/linux86/libps_mux.so \
        bin/linux86/librtpdepacket.so \
        bin/linux86/librtppacket.so \
        bin/linux86/libspdloghead.so \
        /runtime/; \
    cp \
        3rd/faac-1.30/lib/linux86/libfaac.so.0.0.0 \
        3rd/ffmpeg6/lib/linux86/libavcodec.so.60.3.100 \
        3rd/ffmpeg6/lib/linux86/libavfilter.so.9.3.100 \
        3rd/ffmpeg6/lib/linux86/libavformat.so.60.3.100 \
        3rd/ffmpeg6/lib/linux86/libavutil.so.58.2.100 \
        3rd/ffmpeg6/lib/linux86/libpostproc.so.57.1.100 \
        3rd/ffmpeg6/lib/linux86/libswresample.so.4.10.100 \
        3rd/ffmpeg6/lib/linux86/libswscale.so.7.1.100 \
        /runtime/; \
    ln -s libXHNetSDK.so.1.0.0 /runtime/libXHNetSDK.so.1; \
    ln -s libfaac.so.0.0.0 /runtime/libfaac.so.0; \
    ln -s libavcodec.so.60.3.100 /runtime/libavcodec.so.60; \
    ln -s libavfilter.so.9.3.100 /runtime/libavfilter.so.9; \
    ln -s libavformat.so.60.3.100 /runtime/libavformat.so.60; \
    ln -s libavutil.so.58.2.100 /runtime/libavutil.so.58; \
    ln -s libpostproc.so.57.1.100 /runtime/libpostproc.so.57; \
    ln -s libswresample.so.4.10.100 /runtime/libswresample.so.4; \
    ln -s libswscale.so.7.1.100 /runtime/libswscale.so.7; \
    strip --strip-unneeded \
        /runtime/ABLMediaServer \
        /runtime/libXHNetSDK.so.1.0.0 \
        /runtime/libps_demux.so \
        /runtime/libps_mux.so \
        /runtime/librtpdepacket.so \
        /runtime/librtppacket.so \
        /runtime/libspdloghead.so \
        /runtime/libfaac.so.0.0.0 \
        /runtime/libavcodec.so.60.3.100 \
        /runtime/libavfilter.so.9.3.100 \
        /runtime/libavformat.so.60.3.100 \
        /runtime/libavutil.so.58.2.100 \
        /runtime/libpostproc.so.57.1.100 \
        /runtime/libswresample.so.4.10.100 \
        /runtime/libswscale.so.7.1.100; \
    chmod 0755 /runtime/ABLMediaServer

RUN LD_LIBRARY_PATH=/runtime ldd /runtime/ABLMediaServer > /tmp/abl-ldd.txt \
    && cat /tmp/abl-ldd.txt \
    && ! grep -q "not found" /tmp/abl-ldd.txt

FROM ubuntu:20.04@sha256:8feb4d8ca5354def3d8fce243717141ce31e2c428701f6682bd2fafe15388214

ARG DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
    && apt-get install -y --no-install-recommends libstdc++6 tini locales \
    && locale-gen en_US.UTF-8 \
    && update-locale LANG=en_US.UTF-8 \
    && rm -rf /var/lib/apt/lists/* /var/cache/apt/archives/*

ENV LANG=en_US.UTF-8 \
    LANGUAGE=en_US:en \
    LC_ALL=en_US.UTF-8 \
    LD_LIBRARY_PATH=/opt/media/ABLMediaServer
WORKDIR /opt/media/ABLMediaServer

COPY --from=builder /runtime/ ./
COPY docker/ABL/bin/ABLMediaServer.ini ./ABLMediaServer.ini
COPY docker/ABL/bin/simhei.ttf ./simhei.ttf
COPY docker/ABL/bin/start.sh /usr/local/bin/ablmediaserver
COPY LICENSE /usr/share/doc/ablmediaserver/LICENSE
COPY media-server-master/LICENSE /usr/share/doc/ablmediaserver/LICENSE.media-server
COPY 3rd/ffmpeg6/COPYING.GPLv3 3rd/ffmpeg6/README.md /usr/share/doc/ablmediaserver/ffmpeg/
COPY 3rd/faac-1.30/COPYING 3rd/faac-1.30/README.md /usr/share/doc/ablmediaserver/faac/

RUN chmod 0755 /usr/local/bin/ablmediaserver ./ABLMediaServer \
    && mkdir -p /data /etc/ablmediaserver \
    && for directory in record picture www debugFile log; do \
        ln -s "/data/${directory}" "./${directory}"; \
    done
VOLUME ["/data"]
STOPSIGNAL SIGTERM
ENTRYPOINT ["/usr/local/bin/ablmediaserver"]