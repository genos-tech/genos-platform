FROM confluentinc/cp-kafka-connect:7.5.0

# Create plugin directory
RUN mkdir -p /usr/share/confluent-hub-components/debezium-connector-postgresql

# Copy Debezium PostgreSQL connector JARs
COPY kafka-plugins/debezium-connector-postgres /usr/share/confluent-hub-components/debezium-connector-postgresql

# Set plugin path to include Debezium plugin
ENV CONNECT_PLUGIN_PATH="/usr/share/confluent-hub-components,/usr/share/java"
