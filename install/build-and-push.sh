#!/bin/bash
# Builds the Classy image for the Docker host (linux/arm64) and pushes it to Docker Hub (morphe777/classy),
# tagged with the version and "latest". Only from a clean commit tagged vVERSION, so that each image matches
# one commit.
#
#   install/build-and-push.sh            # build arm64 + checks + push
#   install/build-and-push.sh --no-push  # build + checks only
#
# On an x86_64 machine: arm64 emulation (qemu) registered in binfmt_misc, e.g.
#   sudo apt-get install -y qemu-user-static
set -euo pipefail

DOCKER_USERNAME="morphe777"
REPO_NAME="classy"
PLATFORM="linux/arm64"
# linux/arm64 (v8) manifest of the python:3.12-slim index pinned in install/Dockerfile (sha256:5b5fe805…6016).
# Otherwise the legacy builder would reuse an amd64 variant already present locally.
PYTHON_IMAGE_ARM64="python:3.12-slim@sha256:d85015f061f0c189e6cc615135bf107d344b9eedcfaaf9d13c45aca0377c6a35"
BUILD_DATE=$(date -u +"%Y-%m-%dT%H:%M:%SZ")
cd "$(dirname "$0")/.."

VERSION=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' src/classy/__init__.py)
IMAGE="$DOCKER_USERNAME/$REPO_NAME"
echo "🐳 Build & Push Classy v${VERSION} ($PLATFORM)"
echo "======================================="
echo "Image: $IMAGE:$VERSION"
echo ""

if ! docker info &> /dev/null; then
    echo "❌ Docker not reachable"; exit 1
fi
if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
    echo "❌ Uncommitted changes: commit first"; exit 1
fi
if [ "$(git describe --exact-match --tags HEAD 2>/dev/null)" != "v$VERSION" ]; then
    echo "❌ The current commit is not tagged v$VERSION (git tag v$VERSION, after make check)"; exit 1
fi
if [ "$(uname -m)" != "aarch64" ] && [ "$(uname -m)" != "arm64" ] && [ ! -e /proc/sys/fs/binfmt_misc/qemu-aarch64 ]; then
    echo "❌ No arm64 emulation (qemu-aarch64 missing from binfmt_misc): sudo apt-get install -y qemu-user-static"
    exit 1
fi

echo "🔨 Building the image ($PLATFORM, emulated: several minutes)..."
docker build \
    --platform "$PLATFORM" \
    --build-arg PYTHON_IMAGE="$PYTHON_IMAGE_ARM64" \
    --build-arg VERSION="$VERSION" \
    --build-arg BUILD_DATE="$BUILD_DATE" \
    --build-arg REVISION="$(git rev-parse --short HEAD)" \
    -f install/Dockerfile \
    -t "$IMAGE:$VERSION" \
    -t "$IMAGE:latest" \
    .

echo "🔎 Checks..."
ARCH=$(docker image inspect --format '{{.Os}}/{{.Architecture}}' "$IMAGE:$VERSION")
[ "$ARCH" = "$PLATFORM" ] || { echo "❌ Unexpected architecture: $ARCH"; exit 1; }
docker run --rm --platform "$PLATFORM" "$IMAGE:$VERSION" classy --version
LABEL=$(docker image inspect --format '{{ index .Config.Labels "org.opencontainers.image.version" }}' "$IMAGE:$VERSION")
[ "$LABEL" = "$VERSION" ] || { echo "❌ Version label: $LABEL"; exit 1; }
# Dev skill: the app runs as 1000:1000 (the host folder of /data belongs to that user).
[ "$(docker run --rm --platform "$PLATFORM" --entrypoint id "$IMAGE:$VERSION" -u):$(docker run --rm --platform "$PLATFORM" --entrypoint id "$IMAGE:$VERSION" -g)" = "1000:1000" ] || { echo "❌ uid:gid"; exit 1; }
echo "   $ARCH, uid:gid 1000:1000: OK"

if [ "${1:-}" = "--no-push" ]; then
    echo "✅ Image built (not pushed): $IMAGE:$VERSION"; exit 0
fi

echo "🔑 Login Docker Hub..."
docker login

echo "📤 Pushing to Docker Hub..."
docker push "$IMAGE:$VERSION"
docker push "$IMAGE:latest"

echo ""
echo "✅ Image available:"
echo "   $IMAGE:$VERSION"
echo "   $IMAGE:latest"
