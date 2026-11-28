# Pinned by digest (MIP-2269); Dependabot (docker) moves it.
FROM confluentinc/cp-kafka-connect:7.9.11@sha256:d942a9a33b49631bd24badf55443de48cabd2c9a32bde50238d332983b4192c2

# Create plugin directory
RUN mkdir -p /usr/share/confluent-hub-components/debezium-connector-postgresql

# Copy Debezium PostgreSQL connector JARs
COPY kafka-plugins/debezium-connector-postgres /usr/share/confluent-hub-components/debezium-connector-postgresql

# Set plugin path to include Debezium plugin
ENV CONNECT_PLUGIN_PATH="/usr/share/confluent-hub-components,/usr/share/java"
