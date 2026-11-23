# Pinned by digest (MIP-2269); Dependabot (docker) moves it.
FROM confluentinc/cp-kafka-connect:7.9.11@sha256:af5df4711e8f7ebfd40d3587dc972ba0131c5cdaa86afafabd2fb2e36a85c65c

# Add Debezium PostgreSQL connector
ENV DEBEZIUM_VERSION=2.7.3.Final
RUN curl -L https://repo1.maven.org/maven2/io/debezium/debezium-connector-postgres/${DEBEZIUM_VERSION}/debezium-connector-postgres-${DEBEZIUM_VERSION}-plugin.tar.gz \
    | tar -xvz -C /usr/share/confluent-hub-components

# Add s3-sink connect
RUN mkdir -p /usr/share/confluent-hub-components/confluentinc-kafka-connect-s3
COPY ./kafka-connect-custom/confluentinc-kafka-connect-s3-10.6.7 /usr/share/confluent-hub-components/confluentinc-kafka-connect-s3
