
ARG BASE_IMAGE="nvcr.io/nvidia/isaac-sim:6.2.0.1"
ARG TEST_TOOLS_IMAGE="test-tools:local"

# hadolint ignore=DL3006
FROM ${BASE_IMAGE} AS base
RUN id -u > /tmp/base-uid && id -g > /tmp/base-gid

# hadolint ignore=DL3006
FROM ${BASE_IMAGE} AS sys

ARG USER_NAME="user"
ARG USER_GID=1000
ARG USER_UID=1000
ARG USER_GROUP="user"
ARG TZ="Asia/Taipei"
ARG APT_MIRROR_UBUNTU="tw.archive.ubuntu.com"
ARG DEBIAN_FRONTEND=noninteractive

# hadolint ignore=DL3002,DL3066
USER root

SHELL ["/bin/bash", "-x", "-euo", "pipefail", "-c"]

RUN find /etc/apt -maxdepth 2 -type f \( -path /etc/apt/sources.list -o -path '/etc/apt/sources.list.d/*.sources' \) \
        -exec sed -i "s@://archive[.]ubuntu[.]com/@://${APT_MIRROR_UBUNTU}/@g" {} + && \
    apt-get update && \
    apt-get install -y --no-install-recommends \
        tzdata \
        locales \
        && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/* && \
    sed -i 's/^# *en_US.UTF-8/en_US.UTF-8/' /etc/locale.gen && \
    locale-gen && \
    update-locale LANG="en_US.UTF-8" && \
    ln -snf /usr/share/zoneinfo/"${TZ}" /etc/localtime && echo "${TZ}" > /etc/timezone

ENV LC_ALL="en_US.UTF-8"
ENV LANG="en_US.UTF-8"
ENV LANGUAGE="en_US:en"
ENV TZ="${TZ}"

COPY --from=base /tmp/base-uid /tmp/base-gid /etc/isaac/

RUN set -e; official_gid="$(cat /etc/isaac/base-gid)"; \
    for dir in /isaac-sim/exts/isaacsim.asset.importer.mjcf/data \
               /isaac-sim/exts/isaacsim.asset.importer.mjcf.ui/data \
               /isaac-sim/exts/isaacsim.asset.importer.mjcf/data/mjcf; do \
        [ -d "${dir}" ] || continue; \
        chgrp "${official_gid}" "${dir}"; \
        chmod g+w "${dir}"; \
    done

RUN official_gid="$(cat /etc/isaac/base-gid)" && \
    mkdir -p /isaac-sim/kit/data /isaac-sim/kit/cache /isaac-sim/_testoutput && \
    chgrp "${official_gid}" /isaac-sim/kit/data /isaac-sim/kit/cache /isaac-sim/_testoutput && \
    chmod g+wx /isaac-sim/kit/data /isaac-sim/kit/cache /isaac-sim/_testoutput

RUN if getent group "${USER_GID}" >/dev/null; then \
        groupmod -n "${USER_GROUP}" "$(getent group "${USER_GID}" | cut -d: -f1)"; \
    else \
        groupadd -g "${USER_GID}" "${USER_GROUP}"; \
    fi && \
    if getent passwd "${USER_UID}" >/dev/null; then \
        usermod -l "${USER_NAME}" -d "/home/${USER_NAME}" \
            "$(getent passwd "${USER_UID}" | cut -d: -f1)" && \
        install -d -o "${USER_UID}" -g "${USER_GID}" "/home/${USER_NAME}" && \
        if [ "$(id -nu "${USER_UID}")" != "${USER_NAME}" ]; then \
            awk -F: -v uid="${USER_UID}" -v entry="$(getent passwd "${USER_NAME}")" \
                '$3 == uid && !seen++ { print entry } $0 != entry' /etc/passwd > /tmp/host-passwd && \
            cat /tmp/host-passwd > /etc/passwd && rm /tmp/host-passwd; \
        fi; \
    else \
        useradd -l -m -s /bin/bash -u "${USER_UID}" -g "${USER_GID}" "${USER_NAME}"; \
    fi && \
    official_gid="$(cat /etc/isaac/base-gid)" && \
    if ! official_group="$(getent group "${official_gid}" | cut -d: -f1)"; then \
        official_group="base-${official_gid}"; \
        groupadd -g "${official_gid}" "${official_group}"; \
    fi && \
    usermod -g "${USER_GID}" -aG "${official_group}" "${USER_NAME}" && \
    echo "#${USER_UID} ALL=(ALL) NOPASSWD:ALL" >> /etc/sudoers

FROM sys AS devel-base

ARG DEBIAN_FRONTEND=noninteractive

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        -o Dpkg::Options::="--force-confdef" \
        -o Dpkg::Options::="--force-confold" \
        sudo \
        git \
        vim \
        tmux \
        terminator \
        curl \
        wget \
        python3 \
        python3-pip \
        python3-tomli \
        && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/*

FROM devel-base AS devel

ARG USER="${USER_NAME}"
ARG GROUP="${USER_GROUP}"
ARG ENTRYPOINT_FILE="script/entrypoint.sh"
ARG CONFIG_DIR="/tmp/config"
ARG CONFIG_SRC="config"

COPY --chmod=0755 "./${ENTRYPOINT_FILE}" "/entrypoint.sh"
COPY --chmod=0755 .base/dist/script/docker/runtime/ /usr/local/lib/base/
RUN chmod 0755 /usr/local/lib/base/*.sh
COPY --chown="${USER}":"${GROUP}" --chmod=0755 .base/dist/config "${CONFIG_DIR}"
COPY --chown="${USER}":"${GROUP}" --chmod=0755 "${CONFIG_SRC}" "${CONFIG_DIR}"


RUN mkdir -p /isaac-sim/extsUser /isaac-sim/kit/exts /isaac-sim/kit/extsPhysics

COPY --chmod=0755 script/runheadless-host-config.sh /usr/local/bin/runheadless-host-config.sh
COPY --chmod=0755 script/host_yaml.sh /usr/local/lib/host_yaml.sh

USER "${USER}"

ENV HOME="/home/${USER_NAME}"

RUN cat "${CONFIG_DIR}"/shell/bashrc >> "${HOME}/.bashrc" && \
    chown "${USER}":"${GROUP}" "${HOME}/.bashrc" && \
    mkdir -p "${HOME}/.bashrc.d" && \
    cp -n "${CONFIG_DIR}"/shell/bashrc.d/*.sh "${HOME}/.bashrc.d/" 2>/dev/null || true && \
    chown -R "${USER}":"${GROUP}" "${HOME}/.bashrc.d" && \
    "${CONFIG_DIR}"/shell/terminator/setup.sh && \
    "${CONFIG_DIR}"/shell/tmux/setup.sh && \
    sudo rm -rf "${CONFIG_DIR}"

RUN mkdir -p "${HOME}/.cache" "${HOME}/.nv" && \
    chown "${USER}":"${GROUP}" "${HOME}/.cache" "${HOME}/.nv"

WORKDIR "${HOME}/work"

COPY framework/isaac_devkit/*.py ./framework/isaac_devkit/
COPY config/isaac/config.toml ./config/isaac/config.toml
ENV PYTHONPATH="${HOME}/work/framework"

HEALTHCHECK NONE

ENTRYPOINT ["/usr/local/lib/base/entrypoint.sh"]
CMD ["bash"]

# hadolint ignore=DL3006
FROM ${TEST_TOOLS_IMAGE} AS test-tools-stage

FROM devel AS devel-test

# hadolint ignore=DL3066
USER root

COPY --from=test-tools-stage /usr/local/bin/shellcheck /usr/local/bin/shellcheck
COPY --from=test-tools-stage /usr/local/bin/hadolint /usr/local/bin/hadolint

COPY .hadolint.yaml /lint/.hadolint.yaml
COPY Dockerfile /lint/Dockerfile
COPY script/*.sh /lint/
COPY script/*.sh /lint/script/
COPY .base/dist/script/docker/lib /lint/lib
RUN shellcheck -S warning /lint/*.sh /lint/lib/*.sh
COPY script/hooks /lint/hooks
COPY script/local/run/viewer_url.sh /lint/local/run/viewer_url.sh
RUN shellcheck -S warning /lint/hooks/pre/*.sh /lint/hooks/post/*.sh /lint/local/run/viewer_url.sh
COPY script/ci /lint/ci
RUN shellcheck -S warning -x /lint/ci/*.sh
WORKDIR /lint
RUN hadolint Dockerfile

RUN /isaac-sim/python.sh -m pip install --no-cache-dir \
        pytest pyyaml pytest-cov && \
    /isaac-sim/python.sh -m pytest --version

COPY --from=test-tools-stage /opt/bats /opt/bats
COPY --from=test-tools-stage /usr/lib/bats /usr/lib/bats
RUN ln -sf /opt/bats/bin/bats /usr/local/bin/bats

ENV BATS_LIB_PATH="/usr/lib/bats"

COPY .base/dist/test/bats/smoke/shared/ /smoke_test/
COPY .base/dist/test/bats/smoke/devel-test/ /smoke_test/
COPY test/bats/smoke/ /smoke_test/
COPY setup.toml CONTRIBUTING.md /lint/
COPY .github/pull_request_template.md /lint/.github/
COPY .github/workflows/ /smoke_test/workflows/
COPY test/unit/pytest/gpu_pin.py /smoke_test/gpu_pin.py
COPY script/host_yaml.sh /smoke_test/host_yaml.sh
COPY script/ci/stream_smoke_lib.sh /smoke_test/stream_smoke_lib.sh
COPY --chmod=0755 script/ci/stream_smoke.sh /smoke_test/stream_smoke.sh
COPY --chmod=0755 script/ci/headless_smoke.sh /smoke_test/headless_smoke.sh
COPY --chmod=0755 script/ci/uid_matrix.sh /smoke_test/uid_matrix.sh
COPY --chmod=0755 script/ci/gpu_job_lib.sh script/ci/gpu_integration_job.sh \
     script/ci/official_startuptests.sh script/ci/startuptests_in_container.sh \
     script/ci/stream_smoke_job.sh script/ci/headless_smoke_job.sh \
     /smoke_test/
COPY --chmod=0755 script/runheadless-host-config.sh /smoke_test/runheadless-host-config.sh
COPY --chmod=0755 script/hooks/post/run.sh /smoke_test/post_run_hook.sh
COPY --chmod=0755 script/hooks/post/stop.sh /smoke_test/post_stop_hook.sh
COPY --chmod=0755 script/hooks/pre/build.sh /smoke_test/pre_build_hook.sh
COPY --chmod=0755 script/hooks/pre/run.sh /smoke_test/pre_run_hook.sh
COPY --chmod=0755 script/hooks/pre/stop.sh /smoke_test/pre_stop_hook.sh
COPY --chmod=0755 script/checkout_identity.sh /smoke_test/checkout_identity.sh
COPY --chmod=0755 test/assert_pytest_baseline.sh /smoke_test/assert_pytest_baseline.sh

COPY --chmod=0755 script/ci/run_bats.sh /smoke_test/run_bats.sh

ARG USER="${USER_NAME}"
USER "${USER}"

ARG BATS_SKIP_GROUPS=""
RUN --mount=type=bind,target=/checkout \
    SETUP_TEST_ROOT=/checkout BATS_SKIP_GROUPS="${BATS_SKIP_GROUPS}" /smoke_test/run_bats.sh /smoke_test/

WORKDIR "${HOME}/work"

CMD ["sleep", "infinity"]

FROM devel AS gui

RUN sudo mv /isaac-sim/isaac-sim.sh /isaac-sim/isaac-sim-desktop.sh
COPY --chmod=0755 script/run-gui-config.sh /isaac-sim/isaac-sim.sh

ENV ISAAC_LIVESTREAM=0
CMD ["sleep", "infinity"]

FROM devel AS headless

ENV ISAAC_LIVESTREAM=0
CMD ["sleep", "infinity"]

FROM devel AS stream

ENV ISAAC_LIVESTREAM=2
CMD ["sleep", "infinity"]
