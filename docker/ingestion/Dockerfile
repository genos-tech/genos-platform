# Pinned by digest (MIP-2269); Dependabot (docker) moves it.
FROM confluentinc/cp-kafka-connect:7.9.11@sha256:af5df4711e8f7ebfd40d3587dc972ba0131c5cdaa86afafabd2fb2e36a85c65c

# Create plugin directory
RUN mkdir -p /usr/share/confluent-hub-components/debezium-connector-postgresql

# Copy Debezium PostgreSQL connector JARs
COPY kafka-plugins/debezium-connector-postgres /usr/share/confluent-hub-components/debezium-connector-postgresql

# Set plugin path to include Debezium plugin
ENV CONNECT_PLUGIN_PATH="/usr/share/confluent-hub-components,/usr/share/java"
