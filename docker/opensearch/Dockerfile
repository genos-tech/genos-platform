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
# genos-api origin/search_engine/index_config.py (v3) for the analyzers
# that depend on these plugins.
#
# Build from the repo root, as Railway does (`COPY docker/opensearch/...`);
# docker-compose sets the same context.
# Pinned by digest (MIP-2269); Dependabot (docker) moves it.
FROM opensearchproject/opensearch:3.10.1@sha256:02358b2be62b268a404a54581184d027ac0dfa8f875be15fe4c4fa3f8884f464

RUN /usr/share/opensearch/bin/opensearch-plugin install --batch analysis-icu \
 && /usr/share/opensearch/bin/opensearch-plugin install --batch analysis-kuromoji

USER root

# Security config (MIP-721). The stock files define demo users whose password
# hashes are published, so every file the plugin loads is replaced: one user,
# genos_app (added at boot by entrypoint.sh), with one role on
# knowledge_chunks*. The demo certificates are deleted too.
RUN rm -f /usr/share/opensearch/config/opensearch-security/*.yml \
          /usr/share/opensearch/config/*.pem
COPY --chown=opensearch:opensearch --chmod=640 docker/opensearch/security/ \
     /usr/share/opensearch/config/opensearch-security/
RUN cp /usr/share/opensearch/config/opensearch.yml \
       /usr/share/opensearch/config/opensearch.yml.image

# The wrapper starts as root so it can chown a root-owned Railway volume and
# write the certs, then drops to the opensearch user via `chroot --userspec`
# (the stock entrypoint refuses root). UID=0/GID=0 is not needed and does
# nothing here.
COPY --chmod=755 docker/opensearch/entrypoint.sh /genos-entrypoint.sh
COPY --chmod=755 docker/opensearch/load-security-config.sh /genos-load-security-config.sh
ENTRYPOINT ["/genos-entrypoint.sh"]
