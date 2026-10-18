#!/bin/bash
# Started by entrypoint.sh in the background, as the opensearch user, once per
# boot. It loads config/opensearch-security into the security index.
#
# Without a volume the plugin has already built the index from those files.
# With one, the index from the previous boot survives and the plugin skips
# the files, so a rotated OPENSEARCH_APP_PASSWORD would never take effect.
# Loading them here makes the files win on every boot.
#
# It authenticates with the admin certificate entrypoint.sh made for this
# boot, then deletes the key. If the load never succeeds it stops the node:
# a node still running on old users and roles mustn't look healthy.
set -uo pipefail

OS_HOME=/usr/share/opensearch
CONF=$OS_HOME/config
keystore=$CONF/certs/boot-admin.p12
attempts=60 # every 5 s: 5 minutes for the node to come up

for _ in $(seq $attempts); do
  sleep 5
  if OPENSEARCH_JAVA_HOME=$OS_HOME/jdk \
    "$OS_HOME/plugins/opensearch-security/tools/securityadmin.sh" \
    -cd "$CONF/opensearch-security" -icl -h localhost -p 9200 \
    -cacert "$CONF/certs/ca.pem" \
    -ks "$keystore" -kst PKCS12 -kspass "$BOOT_ADMIN_KEYSTORE_PASSWORD" \
    > /tmp/load-security-config.log 2>&1; then
    rm -f "$keystore" /tmp/load-security-config.log
    echo "genos-opensearch: security config loaded from config/opensearch-security."
    exit 0
  fi
done

rm -f "$keystore"
echo "genos-opensearch: couldn't load the security config after $attempts tries; stopping the node. securityadmin said:" >&2
tail -20 /tmp/load-security-config.log >&2
kill 1
