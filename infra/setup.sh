#!/bin/bash

#####################
# 1. start minikube
#####################
minikube start --cpus=6 --memory=12288
# 1-1. open minikube dashboard
minikube dashboard

export kafka_service_name="kafka-cluster"

#####################
# 2. deploy kafka-cluster
#####################
cd /Users/ken.kamiya/personal/chat-app-prototype/infra || exit
helm install $kafka_service_name bitnami/kafka -f ./deployments/kafka-cluster-values.yaml

# 2-1. check the deployed kafka-cluster
helm list
# NAME         	NAMESPACE	REVISION	UPDATED                             	STATUS  	CHART       	APP VERSION
# kafka-cluster	default  	1       	2025-07-16 00:11:05.366645 +0900 JST	deployed	kafka-32.3.1	4.0.0

# 2-2. check the service
kubectl get svc
# NAME                                TYPE        CLUSTER-IP     EXTERNAL-IP   PORT(S)                      AGE
# kafka-cluster                       ClusterIP   10.98.16.163   <none>        9092/TCP                     5m13s
# kafka-cluster-controller-headless   ClusterIP   None           <none>        9094/TCP,9092/TCP,9093/TCP   5m13s

# 2-3. check pods status
kub get pods

#####################
# 3. deploy schema-registry
#####################
git clone https://github.com/confluentinc/cp-helm-charts.git
helm install schema-registry \
    --set kafka.bootstrapServers="PLAINTEXT://$kafka_service_name:9092" \
    cp-helm-charts/charts/cp-schema-registry

#####################
# 4. deploy kafdrop
#####################
git clone https://github.com/obsidiandynamics/kafdrop
cd kafdrop && helm upgrade -i kafdrop chart --set image.tag=4.1.0 \
    --set kafka.brokerConnect=$kafka_service_name:9092 \
    --set server.servlet.contextPath="/" \
    --set cmdArgs="--schemaregistry.connect=http://schema-registry-cp-schema-registry:8081" \
    --set jvm.opts="-Xms32M -Xmx64M"

# 4-1. open kafdrop ui
kubectl port-forward svc/kafdrop 9000:9000
# open localhost:9000

#####################
# 5. deploy debezium
#####################
# --------------------- Not using custom image ---------------------
# --------------------- Using debezium/connect from docker hub ---------------------
# cd deployments || exit
# mkdir kafka-connect-custom && cd kafka-connect-custom || exit
# # download plugin from here https://debezium.io/documentation/reference/stable/install.html

# # this needs to use docker image in minikube
# eval "$(minikube docker-env)"

# # Build the image
# docker build -t custom-kafka-connect:1.0 -f Dockerfile .

# # check the image
# docker images | grep custom-kafka
# # custom-kafka-connect                      1.0                  390816fdad73   22 seconds ago   1.66GB

# # deploy kafka-connect with debezium
# cd infra || exit
# kubectl apply -f debezium-kafka-connect.yaml
# ---------------------------------------------------------------

# Port forward to test  the debezium
kubectl port-forward svc/debezium-connect 8083:8083

curl -X POST http://localhost:8083/connectors -H "Content-Type: application/json" -d '{
  "name": "avro-postgres-connector",
  "config": {
    "connector.class": "io.debezium.connector.postgresql.PostgresConnector",
    "database.hostname": "192.168.10.8",
    "database.port": "15432",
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
