# The free stand-in for the paid embedding service (video/stack/embed.mjs), for the test environment.
# Build from the repo root. Same base as genos-collab.
FROM node:24-trixie-slim@sha256:83079001d4ca6bf276035aa1c7b819b9542fc87a858a4fdc52ccc014bbf92143
COPY video/stack/embed.mjs /embed.mjs
USER node
CMD ["node", "/embed.mjs"]
