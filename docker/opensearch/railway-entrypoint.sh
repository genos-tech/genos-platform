#!/bin/bash
# Entrypoint wrapper that makes a persistent volume usable by OpenSearch.
#
# Railway mounts persistent volumes owned by root:root, but the OpenSearch
# process runs as the `opensearch` user (uid 1000) and the stock entrypoint
# refuses to run as root — so a root-owned volume mounted at
# /usr/share/opensearch/data is unwritable and OpenSearch dies on startup
# with `AccessDeniedException: .../data/nodes`. (Setting UID=0/GID=0 does
# NOT help: this image's process still runs as 1000, and there is no
# TAKE_FILE_OWNERSHIP chown in its entrypoint.)
#
# The image is built with `USER root` (see Dockerfile) so this wrapper runs
# as root first: it fixes ownership of the data dir, then drops back to the
# opensearch user via `chroot --userspec` (the same privilege-drop the
# official Elasticsearch image uses) and hands off to the stock entrypoint.
#
# Idempotent and safe without a volume: chown on the already-1000-owned
# image/named-volume dir is a no-op-cost recursive chown.
set -e

DATA_DIR="/usr/share/opensearch/data"

if [ "$(id -u)" = "0" ]; then
    chown -R opensearch:opensearch "$DATA_DIR"
    exec /usr/sbin/chroot --userspec=opensearch:opensearch / \
        /usr/share/opensearch/opensearch-docker-entrypoint.sh "$@"
fi

# Defensive: if we are somehow not root, just hand off unchanged.
exec /usr/share/opensearch/opensearch-docker-entrypoint.sh "$@"
