#!/bin/bash

curl -X POST http://192.168.10.7:8083/connectors -H "Content-Type: application/json" -d '{
  "name": "avro-postgres-connector",
  "config": {
    "connector.class": "io.debezium.connector.postgresql.PostgresConnector",
    "database.hostname": "172.29.30.3",
    "database.port": "5432",
    "database.user": "postgres",
    
    "database.password": "postgres",
    "database.dbname": "origin",
    "topic.prefix": "avro_pg",
    "plugin.name": "pgoutput",
    "slot.name": "debezium_slot",
    "publication.name": "debezium_publication",
    "tombstones.on.delete": "false"
  }
}'

curl -X PUT http://192.168.10.7:8083/connectors/avro-postgres-connector/config \
    -H "Content-Type: application/json" \
    -d '{
       "connector.class": "io.debezium.connector.postgresql.PostgresConnector",
        "database.hostname": "172.29.30.3",
        "database.port": "5432",
        "database.user": "postgres",
        "database.password": "postgres",
        "database.dbname": "origin",
       "topic.prefix": "avro_pg",
       "plugin.name": "pgoutput",
       "slot.name": "debezium_slot",
       "publication.name": "debezium_publication",
       "tombstones.on.delete": "false"
     }'
