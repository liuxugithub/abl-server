SHELL := /bin/sh

PROJECT_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
DOCKER ?= docker
DOCKER_PLATFORM ?= linux/amd64
IMAGE ?= ablmediaserver:6.3.6-ubuntu20.04
GPU_IMAGE ?= ablmediaserver:6.3.6-ubuntu20.04-gpu
DOCKER_BUILD_FLAGS ?= --no-cache --progress=plain
CONTAINER_NAME ?= ablmediaserver

.PHONY: docker-build docker-build-gpu docker-check docker-run

docker-build:
	$(DOCKER) build $(DOCKER_BUILD_FLAGS) --platform $(DOCKER_PLATFORM) \
		-f "$(PROJECT_ROOT)/docker/ABL/Dockerfile" \
		-t "$(IMAGE)" "$(PROJECT_ROOT)"

docker-build-gpu:
	$(DOCKER) build $(DOCKER_BUILD_FLAGS) --platform $(DOCKER_PLATFORM) \
		-f "$(PROJECT_ROOT)/docker/ABL/Dockerfile.gpu" \
		-t "$(GPU_IMAGE)" "$(PROJECT_ROOT)"

docker-check:
	@$(DOCKER) run --rm --platform $(DOCKER_PLATFORM) --entrypoint /bin/sh "$(IMAGE)" -c ' \
		set -eu; \
		cd /opt/media/ABLMediaServer; \
		for binary in ./ABLMediaServer ./lib*.so*; do \
			output="$$(LD_LIBRARY_PATH=. ldd "$$binary")"; \
			printf "\n==> %s\n%s\n" "$$binary" "$$output"; \
			! printf "%s\n" "$$output" | grep -q "not found"; \
		done'

docker-run:
	$(DOCKER) run --rm --platform $(DOCKER_PLATFORM) --name "$(CONTAINER_NAME)" \
		-p 5088:5088/tcp -p 6088:6088/tcp -p 7088:7088/tcp \
		-p 8088:8088/tcp -p 9088:9088/tcp -p 554:554/tcp \
		-p 1938:1938/tcp -p 2078:2078/tcp -p 8192:8192/tcp \
		-p 9298:9298/tcp -p 10000:10000/tcp -p 10000:10000/udp \
		-v "$(PROJECT_ROOT)/docker/ABL/bin/ABLMediaServer.ini:/etc/ablmediaserver/ABLMediaServer.ini:ro" \
		-v "$(PROJECT_ROOT)/docker/ABL/data:/data" \
		"$(IMAGE)"
