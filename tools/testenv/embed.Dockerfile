# The free stand-in for the paid embedding service (video/stack/embed.mjs), for the test environment.
# Build from the repo root. Same base as genos-collab.
FROM node:24-trixie-slim@sha256:fc3d17e5f2086c620cceb5410af6a7b1e44e6e3079865fbd991101784c896fe6
COPY video/stack/embed.mjs /embed.mjs
USER node
CMD ["node", "/embed.mjs"]
