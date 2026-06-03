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
# root, but OpenSearch runs as uid 1000 and its entrypoint refuses to run
# as root, so it cannot write to a freshly-mounted (root-owned) volume —
# startup dies with `AccessDeniedException: .../data/nodes`.
# `railway-entrypoint.sh` runs as root, chowns the data dir, then drops
# back to the opensearch user. No effect on local docker-compose (its
# named volume is already owned by 1000); the chown is idempotent.
USER root
COPY railway-entrypoint.sh /railway-entrypoint.sh
RUN chmod +x /railway-entrypoint.sh
ENTRYPOINT ["/railway-entrypoint.sh"]
