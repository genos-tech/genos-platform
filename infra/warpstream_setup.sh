#!/bin/bash

#####################
# MinIO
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

# the secrete 'minio123' is from: echo -n ‘minio123’ | base64
kubectl apply -f minio-secret.yaml -n minio-dev

kubectl apply -f minio-sts.yaml -n minio-dev
kubectl apply -f minio-headless-service.yaml -n minio-dev
kubectl apply -f minio-service.yaml -n minio-dev

# for UI
kubectl port-forward service/minio-service -n minio-dev 6543:6543 --address='0.0.0.0'
# for API
kubectl port-forward service/minio -n minio-dev 9001:9000 --address='0.0.0.0'

export AWS_ACCESS_KEY_ID="minio"
export AWS_SECRET_ACCESS_KEY="minio123"

# Check the bucket in Minio by aws cli
aws --endpoint-url http://localhost:9000 s3 ls


#####################
# WarpStream Agents
#####################
helm repo add warpstream https://warpstreamlabs.github.io/charts
helm repo update

helm upgrade --install warpstream-agent warpstream/warpstream-agent -f warpstream-values.yaml

# Demo using an auto-generated sample cluster (not my cluster)
AWS_ACCESS_KEY_ID="minio" \
AWS_SECRET_ACCESS_KEY="minio123" \
warpstream demo -bucketURL "s3://warpstream-volume?region=us-east-1&s3ForcePathStyle=true&endpoint=http://localhost:9002" -httpPort 8088