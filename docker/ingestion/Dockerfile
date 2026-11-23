# Pinned by digest (MIP-2269); Dependabot (docker) moves it.
FROM confluentinc/cp-kafka-connect:7.5.0@sha256:09356387a73723692aa0c7aa60eb259c1e7d57c74da2ac8ced768617613739ce

# Create plugin directory
RUN mkdir -p /usr/share/confluent-hub-components/debezium-connector-postgresql

# Copy Debezium PostgreSQL connector JARs
COPY kafka-plugins/debezium-connector-postgres /usr/share/confluent-hub-components/debezium-connector-postgresql

# Set plugin path to include Debezium plugin
ENV CONNECT_PLUGIN_PATH="/usr/share/confluent-hub-components,/usr/share/java"
