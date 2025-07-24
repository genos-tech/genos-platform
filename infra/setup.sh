#!/bin/bash

#####################
# 1. start minikube
#####################
minikube start --cpus=6 --memory=12288
# 1-1. open minikube dashboard
minikube dashboard

export kafka_service_name="kafka-cluster"
export schema_registry_service_name="schema-registry"
export debezium_service_name="debezium-connect"

#####################
# 2. deploy kafka-cluster
#####################
cd /Users/ken.kamiya/personal/chat-app-prototype/infra || exit
helm install $kafka_service_name bitnami/kafka -f ./deployments/kafka-cluster-values.yaml
# helm upgrade $kafka_service_name bitnami/kafka -f ./deployments/kafka-cluster-values.yaml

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

# Install a new helm chart
# helm install $schema_registry_service_name \
#     --set kafka.bootstrapServers="PLAINTEXT://$kafka_service_name:9092" \
#     cp-helm-charts/charts/cp-schema-registry

cd ./infra || exit
# Install a new helm chart
helm install $schema_registry_service_name \
  -f deployments/schema-registry-values.yaml \
  cp-helm-charts/charts/cp-schema-registry

# Update the existing helm chart
helm upgrade $schema_registry_service_name \
  -f deployments/schema-registry-values.yaml \
  cp-helm-charts/charts/cp-schema-registry

# port forward
kubectl port-forward svc/$schema_registry_service_name-cp-schema-registry 8081:8081
# Or, attach the container 
schema_registry_pod=XXX
kubectl exec -it $schema_registry_pod -c cp-schema-registry-server -- bash

# Check the schema-registry config
$ curl http://localhost:8081/config

# Get Avro schema for a CDC message
# 1. get connector key/value name
curl http://localhost:8081/subjects
# 2. get the schema of the connector (e.g., origin_avro_pg_3.public.origin_teammaster-key)
curl http://localhost:8081/subjects/origin_avro_pg_3.public.origin_teammaster-key/versions/latest


#####################
# 4. deploy kafdrop
#####################
git clone https://github.com/obsidiandynamics/kafdrop
cd kafdrop && helm upgrade -i kafdrop chart --set image.tag=4.1.0 \
    --set kafka.brokerConnect=$kafka_service_name:9092 \
    --set server.servlet.contextPath="/" \
    --set cmdArgs="--message.format=AVRO --schemaregistry.connect=http://schema-registry-cp-schema-registry:8081" \
    --set jvm.opts="-Xms32M -Xmx64M"

# 4-1. open kafdrop ui
kubectl port-forward svc/kafdrop 9000:9000
# open localhost:9000

#####################
# 5. deploy debezium
#####################
cd infra/deployments || exit
mkdir kafka-connect-custom && cd kafka-connect-custom || exit
# download plugin from here https://debezium.io/documentation/reference/stable/install.html

# this needs to use docker image in minikube
eval "$(minikube docker-env)"

# Build the image
docker build -t custom-kafka-connect:2.0 -f Dockerfile .

# check the image
docker images | grep custom-kafka

# deploy kafka-connect with debezium
cd infra/deployments || exit
kubectl apply -f debezium-kafka-connect.yaml

# Rollout
# kubectl rollout restart deployment $debezium_service_name

# Port forward to test  the debezium
kubectl port-forward svc/$debezium_service_name 8083:8083

# Delete connect
curl -X DELETE http://localhost:8083/connectors/s3-sink-parquet

# Connector to send transformed CDC logs from PG
cd infra/deployments/kafka_connectors_configs || exit
curl -X POST http://localhost:8083/connectors \
  -H "Content-Type: application/json" \
  -d @debezium-avro-connector.json

# Connector to send all raw CDC logs from PG
cd infra/deployments/kafka_connectors_configs || exit
curl -X POST http://localhost:8083/connectors \
  -H "Content-Type: application/json" \
  -d @debezium-avro-connector-full-cdc-log.json

# Check the connect status
curl http://localhost:8084/connectors/avro-postgres-connector-5/status

#####################
# 6. deploy s3-sink-connect
#####################
# Get AWS secret and upload them as k8s secret.
eval $(aws-vault exec ktl-data-services-test-data_platform_engineer -- env | grep AWS_ | awk '{print "export " $0}')
kubectl delete secret aws-credentials || true
kubectl create secret generic aws-credentials \
  --from-literal=AWS_ACCESS_KEY_ID=$AWS_ACCESS_KEY_ID \
  --from-literal=AWS_SECRET_ACCESS_KEY=$AWS_SECRET_ACCESS_KEY \
  --from-literal=AWS_SESSION_TOKEN=$AWS_SESSION_TOKEN \
  --from-literal=AWS_REGION=$AWS_REGION
# Need rollout if the deployment is already there.
kubectl rollout restart deployment s3-sink-connect

cd infra/deployments || exit
kub apply -f s3-sink-connector.yaml

# check if the AWS secrets are exported
kubectl rollout restart deployment s3-sink-connect
kub exec -it s3-sink-connect-6b69674bf5-6bc6r -c connect -- printenv | grep AWS

# Delete connect
curl -X DELETE http://localhost:8084/connectors/s3-sink-parquet

# create a connect
cd infra/deployments/kafka_connectors_configs || exit
curl -X POST http://localhost:8084/connectors \
  -H "Content-Type: application/json" \
  -d @s3-parquet-connector.json

# Check the connect status
curl http://localhost:8084/connectors/s3-sink-parquet/status

# Get all existing connects.
curl -X GET http://localhost:8084/connectors/

#####################
# Appendix
#####################
# attach container
kubectl exec -it kafka-cluster-controller-0 -- bash

# delete topics with prefix
for topic in $(kafka-topics.sh --bootstrap-server localhost:9092 --list | grep '^origin_avro_pg_2'); do
  echo "Deleting topic: $topic"
  kafka-topics.sh --bootstrap-server localhost:9092 --delete --topic "$topic"
done

# delete debezium connector
curl -X DELETE http://localhost:8083/connectors/avro-postgres-connector-1
curl -X GET http://localhost:8083/connectors/

# show debezium connectors
curl http://localhost:8084/connectors

# Get the latest AWS secrets
aws-vault exec ktl-data-services-test-data_platform_engineer -- env | grep AWS_