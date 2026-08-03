#!/bin/sh
set -eu

image=${BFF_RUNTIME_IMAGE:-benchflow-fast-acp:dev}
platforms=${BFF_PLATFORMS:-linux/arm64,linux/amd64}

exec docker buildx build \
    --platform "$platforms" \
    --file images/universal-acp/Dockerfile \
    --tag "$image" \
    "$@" \
    .
