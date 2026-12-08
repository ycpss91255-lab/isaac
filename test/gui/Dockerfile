# Build against this checkout's gui target. Add the virtual display only here.
ARG GUI_IMAGE=cc-isaac:gui
FROM ${GUI_IMAGE}
# The gui base provides root for package installation inside the build only.
# hadolint ignore=DL3066
USER root
RUN apt-get update && apt-get install -y --no-install-recommends \
        python3-pytest x11-utils xauth xvfb \
    && rm -rf /var/lib/apt/lists/*
ARG RUN_USER=user
USER ${RUN_USER}
