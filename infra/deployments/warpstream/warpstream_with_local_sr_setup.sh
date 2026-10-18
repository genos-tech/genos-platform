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

#####################
# 3. deploy local schema-registry
#####################
export schema_registry_service_name="schema-registry"


cd ./infra || exit
# Install a new helm chart
helm install $schema_registry_service_name \
  -f local-schema-registry-values.yaml \
  ../../cp-helm-charts/charts/cp-schema-registry

# Update the existing helm chart
helm upgrade $schema_registry_service_name \
  -f local-schema-registry-values.yaml \
  ../../cp-helm-charts/charts/cp-schema-registry

# port forward
kubectl port-forward svc/$schema_registry_service_name-cp-schema-registry 8081:8081
# Or, attach the container 
schema_registry_pod=XXX
kubectl exec -it $schema_registry_pod -c cp-schema-registry-server -- bash

# Check the schema-registry config
curl http://localhost:8081/config

# Get Avro schema for a CDC message
# 1. get connector key/value name
curl http://localhost:8081/subjects
# 2. get the schema of the connector (e.g., origin_avro_pg_3.public.origin_teammaster-key)
curl http://localhost:8081/subjects/origin_avro_pg-3.public.origin_dmmessages-value/versions/latest



#####################
# 4. Debezium
#####################
export debezium_service_name="debezium-connect"

# this needs to use docker image in minikube
cd infra/deployments || exit
eval "$(minikube docker-env)"
# Build the image
docker build -t custom-kafka-connect:2.1 -f Dockerfile .

# deploy kafka-connect with debezium
cd warpstream || exit
kubectl apply -f local-sr-debezium-kafka-connect.yaml

# Rollout
# kubectl rollout restart deployment $debezium_service_name

# Port forward to test  the debezium
kubectl port-forward svc/$debezium_service_name 8083:8083

# Delete connect
curl -X DELETE http://localhost:8083/connectors/avro-postgres-connector-001

curl -X GET http://localhost:8083/connectors/
curl -X GET http://localhost:8083/connectors/avro-postgres-connector-005/status

# Connector to send transformed CDC logs from PG
curl -X POST http://localhost:8083/connectors \
  -H "Content-Type: application/json" \
  -d @<(envsubst '$PG_PASSWORD $MINIO_ROOT_USER $MINIO_ROOT_PASSWORD' < connector_configs/local-sr-debezium.json)


# Check the connect status
curl http://localhost:8084/connectors/avro-postgres-connector-5/status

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
# 5. S3 Sink
#####################
export s3_sink_service_name="s3-sink-connect"

kub apply -f local-sr-s3-sink-kafka-connect.yaml

# check if the AWS secrets are exported
kubectl rollout restart deployment s3-sink-connect
kub exec -it s3-sink-connect-6b69674bf5-6bc6r -c connect -- printenv | grep AWS
kubectl port-forward svc/$s3_sink_service_name 8084:8083

# Delete connect
curl -X GET http://localhost:8084/connectors/
curl -X GET http://localhost:8084/connectors/minio-s3-sink-parquet-011/status
curl -X DELETE http://localhost:8084/connectors/minio-s3-sink-parquet-01

# create a connect
curl -X POST http://localhost:8084/connectors \
  -H "Content-Type: application/json" \
  -d @<(envsubst '$PG_PASSWORD $MINIO_ROOT_USER $MINIO_ROOT_PASSWORD' < connector_configs/local-sr-minio-s3-sink.json)

# Check the connect status
curl http://localhost:8084/connectors/s3-sink-parquet-1/status

# Get all existing connects.
curl -X GET http://localhost:8084/connectors/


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