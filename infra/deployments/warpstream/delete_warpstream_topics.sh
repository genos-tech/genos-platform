#!/bin/bash

curl https://api.warpstream.com/api/v1/delete_topic \
-H 'warpstream-api-key: aks_914247dc092c5efd69196cc802a1f4ebfaacfe1eb4d8a7d8297164414263a1e1' \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_id": "vci_8cc023a0_08da_4189_9c20_d5f5e0950ebe", "topic_name": "__debezium-heartbeat.origin_avro_pg_001", "soft_delete": false}'

curl https://api.warpstream.com/api/v1/delete_topic \
-H 'warpstream-api-key: aks_914247dc092c5efd69196cc802a1f4ebfaacfe1eb4d8a7d8297164414263a1e1' \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_id": "vci_8cc023a0_08da_4189_9c20_d5f5e0950ebe", "topic_name": "origin_avro_pg_001.public.origin_customuser", "soft_delete": false}'

curl https://api.warpstream.com/api/v1/delete_topic \
-H 'warpstream-api-key: aks_914247dc092c5efd69196cc802a1f4ebfaacfe1eb4d8a7d8297164414263a1e1' \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_id": "vci_8cc023a0_08da_4189_9c20_d5f5e0950ebe", "topic_name": "origin_avro_pg_001.public.origin_dmmaster", "soft_delete": false}'

curl https://api.warpstream.com/api/v1/delete_topic \
-H 'warpstream-api-key: aks_914247dc092c5efd69196cc802a1f4ebfaacfe1eb4d8a7d8297164414263a1e1' \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_id": "vci_8cc023a0_08da_4189_9c20_d5f5e0950ebe", "topic_name": "origin_avro_pg_001.public.origin_dmmessages", "soft_delete": false}'

curl https://api.warpstream.com/api/v1/delete_topic \
-H 'warpstream-api-key: aks_914247dc092c5efd69196cc802a1f4ebfaacfe1eb4d8a7d8297164414263a1e1' \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_id": "vci_8cc023a0_08da_4189_9c20_d5f5e0950ebe", "topic_name": "origin_avro_pg_001.public.origin_dmthreadmessages", "soft_delete": false}'

curl https://api.warpstream.com/api/v1/delete_topic \
-H 'warpstream-api-key: aks_914247dc092c5efd69196cc802a1f4ebfaacfe1eb4d8a7d8297164414263a1e1' \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_id": "vci_8cc023a0_08da_4189_9c20_d5f5e0950ebe", "topic_name": "origin_avro_pg_001.public.origin_gmmaster", "soft_delete": false}'

curl https://api.warpstream.com/api/v1/delete_topic \
-H 'warpstream-api-key: aks_914247dc092c5efd69196cc802a1f4ebfaacfe1eb4d8a7d8297164414263a1e1' \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_id": "vci_8cc023a0_08da_4189_9c20_d5f5e0950ebe", "topic_name": "origin_avro_pg_001.public.origin_gmmembers", "soft_delete": false}'

curl https://api.warpstream.com/api/v1/delete_topic \
-H 'warpstream-api-key: aks_914247dc092c5efd69196cc802a1f4ebfaacfe1eb4d8a7d8297164414263a1e1' \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_id": "vci_8cc023a0_08da_4189_9c20_d5f5e0950ebe", "topic_name": "origin_avro_pg_001.public.origin_gmmessages", "soft_delete": false}'

curl https://api.warpstream.com/api/v1/delete_topic \
-H 'warpstream-api-key: aks_914247dc092c5efd69196cc802a1f4ebfaacfe1eb4d8a7d8297164414263a1e1' \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_id": "vci_8cc023a0_08da_4189_9c20_d5f5e0950ebe", "topic_name": "origin_avro_pg_001.public.origin_gmthreadmessages", "soft_delete": false}'

curl https://api.warpstream.com/api/v1/delete_topic \
-H 'warpstream-api-key: aks_914247dc092c5efd69196cc802a1f4ebfaacfe1eb4d8a7d8297164414263a1e1' \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_id": "vci_8cc023a0_08da_4189_9c20_d5f5e0950ebe", "topic_name": "origin_avro_pg_001.public.origin_pmmessages", "soft_delete": false}'

curl https://api.warpstream.com/api/v1/delete_topic \
-H 'warpstream-api-key: aks_914247dc092c5efd69196cc802a1f4ebfaacfe1eb4d8a7d8297164414263a1e1' \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_id": "vci_8cc023a0_08da_4189_9c20_d5f5e0950ebe", "topic_name": "origin_avro_pg_001.public.origin_pmthreadmessages", "soft_delete": false}'

curl https://api.warpstream.com/api/v1/delete_topic \
-H 'warpstream-api-key: aks_914247dc092c5efd69196cc802a1f4ebfaacfe1eb4d8a7d8297164414263a1e1' \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_id": "vci_8cc023a0_08da_4189_9c20_d5f5e0950ebe", "topic_name": "origin_avro_pg_001.public.origin_projectmaster", "soft_delete": false}'

curl https://api.warpstream.com/api/v1/delete_topic \
-H 'warpstream-api-key: aks_914247dc092c5efd69196cc802a1f4ebfaacfe1eb4d8a7d8297164414263a1e1' \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_id": "vci_8cc023a0_08da_4189_9c20_d5f5e0950ebe", "topic_name": "origin_avro_pg_001.public.origin_projectmembers", "soft_delete": false}'

curl https://api.warpstream.com/api/v1/delete_topic \
-H 'warpstream-api-key: aks_914247dc092c5efd69196cc802a1f4ebfaacfe1eb4d8a7d8297164414263a1e1' \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_id": "vci_8cc023a0_08da_4189_9c20_d5f5e0950ebe", "topic_name": "origin_avro_pg_001.public.origin_projecttags", "soft_delete": false}'

curl https://api.warpstream.com/api/v1/delete_topic \
-H 'warpstream-api-key: aks_914247dc092c5efd69196cc802a1f4ebfaacfe1eb4d8a7d8297164414263a1e1' \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_id": "vci_8cc023a0_08da_4189_9c20_d5f5e0950ebe", "topic_name": "origin_avro_pg_001.public.origin_taskattachments", "soft_delete": false}'

curl https://api.warpstream.com/api/v1/delete_topic \
-H 'warpstream-api-key: aks_914247dc092c5efd69196cc802a1f4ebfaacfe1eb4d8a7d8297164414263a1e1' \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_id": "vci_8cc023a0_08da_4189_9c20_d5f5e0950ebe", "topic_name": "origin_avro_pg_001.public.origin_taskcomments", "soft_delete": false}'

curl https://api.warpstream.com/api/v1/delete_topic \
-H 'warpstream-api-key: aks_914247dc092c5efd69196cc802a1f4ebfaacfe1eb4d8a7d8297164414263a1e1' \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_id": "vci_8cc023a0_08da_4189_9c20_d5f5e0950ebe", "topic_name": "origin_avro_pg_001.public.origin_taskmaster", "soft_delete": false}'

curl https://api.warpstream.com/api/v1/delete_topic \
-H 'warpstream-api-key: aks_914247dc092c5efd69196cc802a1f4ebfaacfe1eb4d8a7d8297164414263a1e1' \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_id": "vci_8cc023a0_08da_4189_9c20_d5f5e0950ebe", "topic_name": "origin_avro_pg_001.public.origin_teammaster", "soft_delete": false}'

curl https://api.warpstream.com/api/v1/delete_topic \
-H 'warpstream-api-key: aks_914247dc092c5efd69196cc802a1f4ebfaacfe1eb4d8a7d8297164414263a1e1' \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_id": "vci_8cc023a0_08da_4189_9c20_d5f5e0950ebe", "topic_name": "origin_avro_pg_001.public.origin_teammembers", "soft_delete": false}'

curl https://api.warpstream.com/api/v1/delete_topic \
-H 'warpstream-api-key: aks_914247dc092c5efd69196cc802a1f4ebfaacfe1eb4d8a7d8297164414263a1e1' \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_id": "vci_8cc023a0_08da_4189_9c20_d5f5e0950ebe", "topic_name": "origin_avro_pg_001.public.origin_userdmmapping", "soft_delete": false}'

curl https://api.warpstream.com/api/v1/delete_topic \
-H 'warpstream-api-key: aks_914247dc092c5efd69196cc802a1f4ebfaacfe1eb4d8a7d8297164414263a1e1' \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_id": "vci_8cc023a0_08da_4189_9c20_d5f5e0950ebe", "topic_name": "debezium-connect-configs", "soft_delete": false}'

curl https://api.warpstream.com/api/v1/delete_topic \
-H 'warpstream-api-key: aks_914247dc092c5efd69196cc802a1f4ebfaacfe1eb4d8a7d8297164414263a1e1' \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_id": "vci_8cc023a0_08da_4189_9c20_d5f5e0950ebe", "topic_name": "debezium-connect-offsets", "soft_delete": false}'

curl https://api.warpstream.com/api/v1/delete_topic \
-H 'warpstream-api-key: aks_914247dc092c5efd69196cc802a1f4ebfaacfe1eb4d8a7d8297164414263a1e1' \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_id": "vci_8cc023a0_08da_4189_9c20_d5f5e0950ebe", "topic_name": "debezium-connect-status", "soft_delete": false}'

curl https://api.warpstream.com/api/v1/delete_topic \
-H 'warpstream-api-key: aks_914247dc092c5efd69196cc802a1f4ebfaacfe1eb4d8a7d8297164414263a1e1' \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_id": "vci_8cc023a0_08da_4189_9c20_d5f5e0950ebe", "topic_name": "s3-sink-connect-configs", "soft_delete": false}'

curl https://api.warpstream.com/api/v1/delete_topic \
-H 'warpstream-api-key: aks_914247dc092c5efd69196cc802a1f4ebfaacfe1eb4d8a7d8297164414263a1e1' \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_id": "vci_8cc023a0_08da_4189_9c20_d5f5e0950ebe", "topic_name": "s3-sink-connect-offsets", "soft_delete": false}'

curl https://api.warpstream.com/api/v1/delete_topic \
-H 'warpstream-api-key: aks_914247dc092c5efd69196cc802a1f4ebfaacfe1eb4d8a7d8297164414263a1e1' \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_id": "vci_8cc023a0_08da_4189_9c20_d5f5e0950ebe", "topic_name": "s3-sink-connect-status", "soft_delete": false}'

curl https://api.warpstream.com/api/v1/delete_topic \
-H 'warpstream-api-key: aks_914247dc092c5efd69196cc802a1f4ebfaacfe1eb4d8a7d8297164414263a1e1' \
-H 'Content-Type: application/json' \
-d '{"virtual_cluster_id": "vci_8cc023a0_08da_4189_9c20_d5f5e0950ebe", "topic_name": "dlq-s3-errors", "soft_delete": false}'