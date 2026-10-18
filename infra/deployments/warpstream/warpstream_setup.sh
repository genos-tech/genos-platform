#!/bin/bash

#####################
# 0. start minikube
#####################
minikube start --cpus=6 --memory=16384
# 1-1. open minikube dashboard
minikube dashboard

#####################
# 1. MinIO
#####################
cd ./infra/deployments/minio || exit
# ref: https://medium.com/@kurangdoa/minio-in-kubernetes-minikube-c45d92fc5f93
# kubectl delete namespace minio-dev
kubectl create namespace minio-dev

# PV and PVC
# kubectl delete pv minio-volume-0
# kubectl delete pv minio-volume-1
kubectl apply -f minio-pv.yaml -n minio-dev
kubectl apply -f minio-pvclaim.yaml -n minio-dev

# The password is $MINIO_ROOT_PASSWORD (see ../README.md); kubectl base64-encodes it.
kubectl create secret generic minio-secret -n minio-dev \
  --from-literal=minio-password="$MINIO_ROOT_PASSWORD" \
  --dry-run=client -o yaml | kubectl apply -f -

kubectl apply -f minio-sts.yaml -n minio-dev
kubectl apply -f minio-headless-service.yaml -n minio-dev
kubectl apply -f minio-service.yaml -n minio-dev

# for UI
kubectl port-forward service/minio-service -n minio-dev 6543:6543 --address='0.0.0.0'
# for API
kubectl port-forward service/minio -n minio-dev 9001:9000 --address='0.0.0.0'

export AWS_ACCESS_KEY_ID="$MINIO_ROOT_USER"
export AWS_SECRET_ACCESS_KEY="$MINIO_ROOT_PASSWORD"

# Check the bucket in Minio by aws cli
aws --endpoint-url http://localhost:9000 s3 ls

# Create a bucket
# name: warpstream-volume

#####################
# 2. WarpStream
#####################
# Deploy Warpstream agents (for Kafka stuff).
helm repo add warpstream https://warpstreamlabs.github.io/charts
helm repo update
helm upgrade --install warpstream-agent warpstream/warpstream-agent -f warpstream-values.yaml \
  --set config.agentKey="$WARPSTREAM_AGENT_KEY" \
  --set config.virtualClusterID="$WARPSTREAM_VIRTUAL_CLUSTER_ID" \
  --set "extraEnv[0].value=$MINIO_ROOT_USER" \
  --set "extraEnv[1].value=$MINIO_ROOT_PASSWORD"

# Deploy schema-registry cluster
curl https://api.warpstream.com/api/v1/create_virtual_cluster \
-H "warpstream-api-key: $WARPSTREAM_API_KEY" \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_name": "vcn_kds_debezium_poc", "virtual_cluster_type": "byoc_schema_registry", "virtual_cluster_region": "ap-northeast-1", "virtual_cluster_cloud_provider": "aws"}'

# create agents for the schema registry
helm upgrade --install warpstream-schema-registry-agent warpstream/warpstream-agent -f warpstream-schema-registry-values.yaml \
  --set config.agentKey="$WARPSTREAM_AGENT_KEY" \
  --set config.virtualClusterID="$WARPSTREAM_VIRTUAL_CLUSTER_ID" \
  --set "extraEnv[0].value=$MINIO_ROOT_USER" \
  --set "extraEnv[1].value=$MINIO_ROOT_PASSWORD"

# Demo using an auto-generated sample cluster (not my cluster)
# AWS_ACCESS_KEY_ID="$MINIO_ROOT_USER" \
# AWS_SECRET_ACCESS_KEY="$MINIO_ROOT_PASSWORD" \
# warpstream demo -bucketURL "s3://warpstream-volume?region=us-east-1&s3ForcePathStyle=true&endpoint=http://localhost:9002" -httpPort 8088


#####################
# 3. Debezium
#####################
export debezium_service_name="debezium-connect"

cd infra/deployments || exit

# this needs to use docker image in minikube
eval "$(minikube docker-env)"

# Build the image
docker build -t custom-kafka-connect:2.1 -f Dockerfile .

# deploy kafka-connect with debezium
cd warpstream || exit
kubectl apply -f debezium-kafka-connect.yaml

# Rollout
# kubectl rollout restart deployment $debezium_service_name

# Port forward to test  the debezium
kubectl port-forward svc/$debezium_service_name 8083:8083

# Delete connect
curl -X DELETE http://localhost:8083/connectors/avro-postgres-connector-001

curl -X GET http://localhost:8083/connectors/
curl -X GET http://localhost:8083/connectors/avro-postgres-connector-001/status

# Connector to send transformed CDC logs from PG
cd infra/deployments || exit
curl -X POST http://localhost:8083/connectors \
  -H "Content-Type: application/json" \
  -d @<(envsubst '$PG_PASSWORD $MINIO_ROOT_USER $MINIO_ROOT_PASSWORD' < connector_configs/debezium.json)

# Connector to send all raw CDC logs from PG
cd infra/deployments || exit
curl -X POST http://localhost:8083/connectors \
  -H "Content-Type: application/json" \
  -d @<(envsubst '$PG_PASSWORD $MINIO_ROOT_USER $MINIO_ROOT_PASSWORD' < connector_configs/debezium-avro-connector-full-cdc-log.json)

# Check the connect status
curl http://localhost:8083/connectors/avro-postgres-connector-5/status

# Delete topics
curl https://api.warpstream.com/api/v1/delete_topic \
-H "warpstream-api-key: $WARPSTREAM_API_KEY" \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_id": "vci_8cc023a0_08da_4189_9c20_d5f5e0950ebe", "topic_name": "debezium-connect-configs", "soft_delete": false}'

# Get all topics
curl https://api.warpstream.com/api/v1/list_topics \
-H "warpstream-api-key: $WARPSTREAM_API_KEY" \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_id": "vci_8cc023a0_08da_4189_9c20_d5f5e0950ebe", "include_recently_deleted": false}'

#####################
# 4. S3 Sink
#####################
export s3_sink_service_name="s3-sink-connect"

kub apply -f s3-sink-kafka-connect.yaml

# # check if the AWS secrets are exported
# kubectl rollout restart deployment s3-sink-connect
# kub exec -it s3-sink-connect-6b69674bf5-6bc6r -c connect -- printenv | grep AWS

kubectl port-forward svc/$s3_sink_service_name 8084:8083

# Delete connect
curl -X GET http://localhost:8084/connectors/
curl -X GET http://localhost:8084/connectors/minio-s3-sink-parquet-010/status
curl -X DELETE http://localhost:8084/connectors/minio-s3-sink-parquet-010

# create a connect
cd infra/deployments || exit
curl -X POST http://localhost:8084/connectors \
  -H "Content-Type: application/json" \
  -d @<(envsubst '$PG_PASSWORD $MINIO_ROOT_USER $MINIO_ROOT_PASSWORD' < connector_configs/minio-s3-sink.json)

curl -X PUT http://localhost:8084/connectors/s3-sink-parquet-10/config \
  -H "Content-Type: application/json" \
  -d @<(envsubst '$PG_PASSWORD $MINIO_ROOT_USER $MINIO_ROOT_PASSWORD' < connector_configs/minio-s3-sink.json)

# Check the connect status
curl http://localhost:8084/connectors/s3-sink-parquet-1/status

# Get all existing connects.
curl -X GET http://localhost:8084/connectors/

#####################
# 5. deploy kafdrop
#####################
git clone https://github.com/obsidiandynamics/kafdrop
cd infra/kafdrop || exit
helm upgrade -i kafdrop chart --set image.tag=4.1.0 \
    --set kafka.brokerConnect=warpstream-agent:9092 \
    --set server.servlet.contextPath="/" \
    --set cmdArgs="--message.format=AVRO --schemaregistry.connect=http://warpstream-schema-registry-agent-warpstream-agent:9094" \
    --set jvm.opts="-Xms32M -Xmx64M"

# 4-1. open kafdrop ui
kubectl port-forward svc/kafdrop 9000:9000
# open localhost:9000

#################
# Appendix
#################
# Check network (pod-pod)
kub get pods                                                                                                     
# NAME                                                              READY   STATUS    RESTARTS   AGE
# warpstream-agent-59f6bc7c8-ntdpj                                  1/1     Running   0          111m
# warpstream-schema-registry-agent-warpstream-agent-cc8969bcl4wtv   1/1     Running   0          110m

kub exec -it s3-sink-connect-867f58775c-8r8gk -- /bin/sh

nc -zv warpstream-agent 9092
# warpstream-agent (10.99.131.19:9092) open

nc -zv warpstream-schema-registry-agent-warpstream-agent 9094
# warpstream-schema-registry-agent-warpstream-agent (10.108.33.184:9094) open

# Get schema from warpstream schema registry
kubectl port-forward service/warpstream-schema-registry-agent-warpstream-agent 9094:9094 --address='0.0.0.0'
curl http://localhost:9094/subjects
curl http://localhost:9094/subjects/origin_avro_pg_001.public.origin_taskmaster-value/versions/latest

