PROJECT_ROOT ?= $(abspath $(CURDIR)/..)
BUILD_DIR ?= $(PROJECT_ROOT)/build/native
FFMPEG_DIR ?= $(PROJECT_ROOT)/3rd/ffmpeg6
FAAC_DIR ?= $(PROJECT_ROOT)/3rd/faac-1.30
CMAKE ?= cmake
CMAKE_BUILD_TYPE ?= Release
USE_BOOST ?= OFF
USE_WEBRTC ?= OFF
JOBS ?= 4

.PHONY: all ABLMediaServer clean

all: ABLMediaServer

ABLMediaServer:
	$(CMAKE) -S "$(PROJECT_ROOT)" -B "$(BUILD_DIR)" \
		-DCMAKE_BUILD_TYPE="$(CMAKE_BUILD_TYPE)" \
		-DFFMPEG_DIR="$(FFMPEG_DIR)" \
		-DFAAC_DIR="$(FAAC_DIR)" \
		-DUSE_BOOST="$(USE_BOOST)" \
		-DUSE_WEBRTC="$(USE_WEBRTC)"
	$(CMAKE) --build "$(BUILD_DIR)" --target ABLMediaServer --parallel "$(JOBS)"

clean:
	@if [ -f "$(BUILD_DIR)/CMakeCache.txt" ]; then \
		$(CMAKE) --build "$(BUILD_DIR)" --target clean; \
	fi
