FROM confluentinc/cp-kafka-connect:7.6.0

# Add Debezium PostgreSQL connector
ENV DEBEZIUM_VERSION=2.7.3.Final
RUN curl -L https://repo1.maven.org/maven2/io/debezium/debezium-connector-postgres/${DEBEZIUM_VERSION}/debezium-connector-postgres-${DEBEZIUM_VERSION}-plugin.tar.gz \
    | tar -xvz -C /usr/share/confluent-hub-components
