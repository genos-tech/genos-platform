# OpenSearch with multilingual analysis plugins baked in.
#
#   analysis-icu      — icu_tokenizer (dictionary-based CJK word
#                       segmentation) + icu_folding / icu_normalizer
#                       (Unicode/accent normalisation). Universal base
#                       analyzer for all 7 UI languages.
#   analysis-kuromoji — Japanese morphological analyzer: base-form /
#                       inflection matching (走った/走って → 走る),
#                       cjk_width normalisation, ja_stop particle removal.
#
# Both are official OpenSearch plugins pinned to the base image version.
# `--batch` accepts the security prompt non-interactively. See
# backend_django/origin/search_engine/index_config.py (v3) for the
# analyzers that depend on these plugins.
FROM opensearchproject/opensearch:3.6.0

RUN /usr/share/opensearch/bin/opensearch-plugin install --batch analysis-icu \
 && /usr/share/opensearch/bin/opensearch-plugin install --batch analysis-kuromoji

# Persistent-volume support (Railway). Railway mounts volumes owned by
# root, but OpenSearch runs as uid 1000 and its stock entrypoint refuses
# to run as root, so it cannot write to a freshly-mounted (root-owned)
# volume — startup dies with `AccessDeniedException: .../data/nodes`.
# (UID=0/GID=0 does NOT help: the process still runs as 1000 and this
# image has no TAKE_FILE_OWNERSHIP chown.)
#
# Fix: start as root and run a tiny wrapper that chowns the data dir, then
# drops back to the opensearch user via `chroot --userspec` (the mechanism
# the official Elasticsearch image uses) before handing off to the stock
# entrypoint (which, with no args, defaults to running `opensearch`). The
# wrapper is written inline rather than COPYed so the build does NOT depend
# on the build context — Railway builds this image from the repo root,
# where `COPY railway-entrypoint.sh` does not resolve. No effect on local
# docker-compose (named volume already owned by 1000); the chown is
# idempotent.
USER root
RUN { \
      echo '#!/bin/bash'; \
      echo 'set -e'; \
      echo 'chown -R opensearch:opensearch /usr/share/opensearch/data'; \
      echo 'exec /usr/sbin/chroot --userspec=opensearch:opensearch / /usr/share/opensearch/opensearch-docker-entrypoint.sh'; \
    } > /railway-entrypoint.sh \
 && chmod +x /railway-entrypoint.sh
ENTRYPOINT ["/railway-entrypoint.sh"]
