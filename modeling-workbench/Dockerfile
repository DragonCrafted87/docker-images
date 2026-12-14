# syntax=docker/dockerfile:1
# GPU modeling workbench. amd64 only: ROCm and the Blender HIP kernels.
# Tag v1.0.3 of blender_mcp is commit 2cea8d566dde07fbac28a61d698909d69724e853.
FROM rocm/dev-ubuntu-24.04:7.2.4@sha256:bdc8e61026cbb844ede93d44d2c50055f51ebb2041906b60182bf3bee3139054

ARG BLENDER_VERSION=5.3.1
ARG BLENDER_SHA256=32949925325bb85ee4273ea4c05841aa7abad81c5549c1543409f6824bc182fe
ARG BLENDER_MCP_SHA256=8dc1dd7433755857bd2ae35420f8cf4f59cdc61846d1a75416659c34fd17c972
ARG VRM_SHA256=5f0dd6a277f33961cc453ca401d36ae99272f6bcd06994e8c375d2b922b44bf1
ARG RESVG_VERSION=0.51.0
ARG RESVG_SHA256=e2a3e1fd663fe4d1bb9569b8080dd86115194a47cdf3462c98bdcb2f1c453bb8

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates=20261130ubuntu0.24.04.1 \
        curl=8.5.0-2ubuntu10.16 \
        xz-utils=5.6.1+really5.4.5-1ubuntu0.4 \
        python3-pip=24.0+dfsg-1ubuntu1.3 \
        python3-venv=3.12.3-0ubuntu2.1 \
        tini=0.19.0-1 \
        libx11-6=2:1.8.7-1ubuntu0.1 \
        libxi6=2:1.8.1-1ubuntu0.2 \
        libxxf86vm1=1:1.1.4-1build4 \
        libxfixes3=1:6.0.0-2build1 \
        libxrender1=1:0.9.10-1.1ubuntu0.1 \
        libxkbcommon0=1.6.0-1build1 \
        libsm6=2:1.2.3-1build3 \
        libice6=2:1.0.10-1build3 \
        libgl1=1.7.0-1build1 \
        libegl1=1.7.0-1build1 \
        libxext6=2:1.3.4-1build2 \
        libgomp1=14.2.0-4ubuntu2~24.04.2 \
        mesa-vulkan-drivers=25.2.8-0ubuntu0.24.04.5 \
        libvulkan1=1.3.275.0-1build1 \
        libegl-mesa0=25.2.8-0ubuntu0.24.04.5 \
        libgl1-mesa-dri=25.2.8-0ubuntu0.24.04.5 \
        imagemagick=8:6.9.12.98+dfsg1-5.2build2 \
        ffmpeg=7:6.1.1-3ubuntu5 \
        openimageio-tools=2.4.17.0+dfsg-1.1build4 \
    && rm -rf /var/lib/apt/lists/*

RUN set -eu; \
    official="https://download.blender.org/release/Blender5.3/blender-${BLENDER_VERSION}-linux-x64.tar.xz"; \
    mirror="https://ftp.nluug.nl/pub/graphics/blender/release/Blender5.3/blender-${BLENDER_VERSION}-linux-x64.tar.xz"; \
    if ! curl -fsSL -A "Mozilla/5.0" -o /tmp/blender.tar.xz "$official"; then \
        curl -fsSL -o /tmp/blender.tar.xz "$mirror"; \
    fi; \
    echo "${BLENDER_SHA256}  /tmp/blender.tar.xz" | sha256sum -c -; \
    tar -C /opt -xJf /tmp/blender.tar.xz; \
    mv "/opt/blender-${BLENDER_VERSION}-linux-x64" /opt/blender; \
    ln -s /opt/blender/blender /usr/local/bin/blender; \
    curl -fsSL -A "curl/8.5.0" -o /tmp/blender_mcp.tar.gz \
        "https://projects.blender.org/api/v1/repos/lab/blender_mcp/archive/v1.0.3.tar.gz"; \
    echo "${BLENDER_MCP_SHA256}  /tmp/blender_mcp.tar.gz" | sha256sum -c -; \
    mkdir -p /tmp/src; \
    tar -C /tmp/src -xzf /tmp/blender_mcp.tar.gz; \
    curl -fsSL -L -o /tmp/vrm.zip \
        "https://github.com/saturday06/VRM-Addon-for-Blender/releases/download/v4.10.5/VRM_Addon_for_Blender-Extension-4_10_5.zip"; \
    echo "${VRM_SHA256}  /tmp/vrm.zip" | sha256sum -c -; \
    curl -fsSL -L -o /tmp/resvg.tar.gz \
        "https://github.com/linebender/resvg/releases/download/v${RESVG_VERSION}/resvg-linux-x86_64.tar.gz"; \
    echo "${RESVG_SHA256}  /tmp/resvg.tar.gz" | sha256sum -c -; \
    tar -C /usr/local/bin -xzf /tmp/resvg.tar.gz; \
    chmod 755 /usr/local/bin/resvg; \
    rm -f /tmp/blender.tar.xz /tmp/blender_mcp.tar.gz /tmp/resvg.tar.gz

COPY locks/ /locks/

RUN python3 -m venv /opt/venv/blender-mcp \
    && /opt/venv/blender-mcp/bin/pip install --no-cache-dir --require-hashes -r /locks/blender-mcp.txt \
    && /opt/venv/blender-mcp/bin/pip install --no-cache-dir --no-deps --no-build-isolation /tmp/src/blender_mcp/mcp \
    && python3 -m venv /opt/venv/b123d \
    && /opt/venv/b123d/bin/pip install --no-cache-dir --require-hashes -r /locks/b123d.txt \
    && python3 -m venv /opt/venv/mesh \
    && /opt/venv/mesh/bin/pip install --no-cache-dir --require-hashes -r /locks/mesh.txt

COPY install-extensions.sh /tmp/install-extensions.sh
RUN bash /tmp/install-extensions.sh \
    && rm -rf /tmp/src /tmp/vrm.zip /tmp/mcp-1.0.3.zip /tmp/empty.blend /tmp/mcp-install.log /tmp/install-extensions.sh \
    && chmod -R a+rX /opt/model-seed /opt/venv /opt/blender

COPY modelctl.py /usr/local/bin/modelctl
COPY blender_preview.py vrm_export.py /opt/model/
COPY examples/ /opt/model/examples/

RUN chmod 755 /usr/local/bin/modelctl \
    && groupadd --gid 1001 modeler \
    && useradd --uid 1001 --gid 1001 --create-home --home-dir /home/modeler --shell /usr/sbin/nologin modeler \
    && mkdir -p /work /cache /opt/model \
    && chown 1001:1001 /work /cache \
    && chmod -R a+rX /opt/model /usr/local/bin/modelctl

ENV HOME=/cache/home \
    XDG_CACHE_HOME=/cache/xdg \
    TMPDIR=/tmp \
    HIP_VISIBLE_DEVICES=0 \
    MODEL_SEED=/opt/model-seed \
    MODEL_LIB=/opt/model \
    BLENDER_BIN=/opt/blender/blender \
    B123D_PYTHON=/opt/venv/b123d/bin/python \
    MESH_PYTHON=/opt/venv/mesh/bin/python \
    BLENDER_MCP_BIN=/opt/venv/blender-mcp/bin/blender-mcp \
    B123D_MCP_BIN=/opt/venv/b123d/bin/build123d-mcp \
    PATH="/opt/blender:/opt/venv/b123d/bin:/opt/venv/blender-mcp/bin:/opt/venv/mesh/bin:${PATH}"

USER 1001:1001
WORKDIR /work
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["sleep", "infinity"]
