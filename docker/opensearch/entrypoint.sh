#!/bin/bash
# Boot wrapper for the Genos OpenSearch image. It starts as root, prepares
# the node, then drops to the opensearch user (uid 1000) and hands off to the
# stock entrypoint.
#
# Security on (the default, and the only mode Railway accepts) needs:
#   OPENSEARCH_APP_PASSWORD  password of the one user, genos_app
#   OPENSEARCH_TLS_CA        base64 of the CA certificate (PEM)
#   OPENSEARCH_TLS_CERT      base64 of the node certificate (PEM)
#   OPENSEARCH_TLS_KEY       base64 of the node's private key (PKCS#8 PEM)
# make-certs.sh in this directory creates the three TLS values.
#
# Production has no volume, so every boot starts with an empty data dir and
# the security plugin builds its index from the files written here.
set -euo pipefail

OS_HOME=/usr/share/opensearch
CONF=$OS_HOME/config

die() {
  echo "genos-opensearch: $*" >&2
  exit 1
}

# Railway mounts volumes owned by root; the node runs as 1000.
chown -R opensearch:opensearch "$OS_HOME/data"

# Rebuild opensearch.yml from the image's copy on every boot, so a restarted
# container doesn't get the security block twice.
cp "$CONF/opensearch.yml.image" "$CONF/opensearch.yml"

if [ "${DISABLE_SECURITY_PLUGIN:-}" = "true" ]; then
  if [ -n "${RAILWAY_ENVIRONMENT_ID:-}" ]; then
    die "DISABLE_SECURITY_PLUGIN=true on Railway. Remove it and set OPENSEARCH_APP_PASSWORD and OPENSEARCH_TLS_* (see RAILWAY_DEPLOY.md §4.4)."
  fi
  echo "genos-opensearch: security plugin disabled. Local development only."
else
  # The node holds every tenant's searchable text. Railway sets these only
  # when the service has a public domain or TCP proxy.
  if [ -n "${RAILWAY_PUBLIC_DOMAIN:-}${RAILWAY_TCP_PROXY_DOMAIN:-}" ]; then
    die "this service has a public domain or TCP proxy. Remove it under Settings -> Networking; OpenSearch must be reachable only on the private network."
  fi

  password=${OPENSEARCH_APP_PASSWORD:-}
  if [ ${#password} -lt 16 ]; then
    die "OPENSEARCH_APP_PASSWORD must be set, 16 characters or more."
  fi
  # bcrypt ignores everything past 72 bytes.
  if [ "$(printf %s "$password" | wc -c)" -gt 72 ]; then
    die "OPENSEARCH_APP_PASSWORD must be 72 bytes or fewer."
  fi
  for name in OPENSEARCH_TLS_CA OPENSEARCH_TLS_CERT OPENSEARCH_TLS_KEY; do
    if [ -z "${!name:-}" ]; then
      die "$name is not set (base64 PEM, from docker/opensearch/make-certs.sh)."
    fi
  done

  # Each step checks its own status: `set -e` doesn't apply inside a
  # `( ... ) || die` list, so a grouped check would only see the last one.
  decode() { # <variable> <file> <PEM header it must contain>
    printf %s "${!1}" | base64 -d > "$2" 2>/dev/null \
      || die "$1 isn't valid base64."
    grep -q -- "-----BEGIN $3-----" "$2" \
      || die "$1 must be base64 of a PEM file with a BEGIN $3 block."
  }
  certs=$CONF/certs
  umask 077
  mkdir -p "$certs"
  decode OPENSEARCH_TLS_CA "$certs/ca.pem" CERTIFICATE
  decode OPENSEARCH_TLS_CERT "$certs/node.pem" CERTIFICATE
  # PKCS#8; the plugin can't read a "BEGIN RSA PRIVATE KEY" (PKCS#1) file.
  decode OPENSEARCH_TLS_KEY "$certs/node-key.pem" "PRIVATE KEY"

  # A throwaway admin certificate for load-security-config.sh. Only this
  # boot's node trusts it (its own cert is added to the truststore below, and
  # its random DN is the only admin_dn), and the key is deleted after use.
  admin_dn="CN=genos-boot-admin-$(head -c 12 /dev/urandom | od -An -tx1 | tr -d ' \n')"
  BOOT_ADMIN_KEYSTORE_PASSWORD=$(head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')
  "$OS_HOME/jdk/bin/keytool" -genkeypair -alias admin -keyalg RSA -keysize 2048 \
    -dname "$admin_dn" -validity 1 -storetype PKCS12 \
    -keystore "$certs/boot-admin.p12" -storepass "$BOOT_ADMIN_KEYSTORE_PASSWORD" \
    -noprompt >/dev/null 2>&1 || die "keytool couldn't create the boot admin key."
  "$OS_HOME/jdk/bin/keytool" -exportcert -rfc -alias admin -keystore "$certs/boot-admin.p12" \
    -storepass "$BOOT_ADMIN_KEYSTORE_PASSWORD" > "$certs/boot-admin.pem" 2>/dev/null \
    || die "keytool couldn't export the boot admin certificate."
  # The HTTP layer trusts our CA (for nothing: clients log in with a password)
  # plus this boot's admin certificate.
  cat "$certs/ca.pem" "$certs/boot-admin.pem" > "$certs/http-trust.pem"

  hash=$(OPENSEARCH_JAVA_HOME=$OS_HOME/jdk \
    "$OS_HOME/plugins/opensearch-security/tools/hash.sh" -env OPENSEARCH_APP_PASSWORD)
  [[ "$hash" =~ ^\$2[aby]\$[0-9]{2}\$[./A-Za-z0-9]{53}$ ]] \
    || die "couldn't hash OPENSEARCH_APP_PASSWORD."
  cat > "$CONF/opensearch-security/internal_users.yml" <<EOF
---
_meta:
  type: "internalusers"
  config_version: 2
genos_app:
  hash: '$hash'
  reserved: false
  description: "genos-api and its crons"
EOF
  umask 022

  cat >> "$CONF/opensearch.yml" <<EOF

# Written by entrypoint.sh (security on).
plugins.security.authcz.admin_dn:
  - "$admin_dn"
plugins.security.ssl.transport.pemcert_filepath: certs/node.pem
plugins.security.ssl.transport.pemkey_filepath: certs/node-key.pem
plugins.security.ssl.transport.pemtrustedcas_filepath: certs/ca.pem
plugins.security.ssl.transport.enforce_hostname_verification: false
plugins.security.ssl.http.enabled: true
plugins.security.ssl.http.pemcert_filepath: certs/node.pem
plugins.security.ssl.http.pemkey_filepath: certs/node-key.pem
plugins.security.ssl.http.pemtrustedcas_filepath: certs/http-trust.pem
# OPTIONAL: a client may present a certificate (only the boot admin does).
# Without one it must log in with a password.
plugins.security.ssl.http.clientauth_mode: OPTIONAL
# Build the security index from config/opensearch-security when it's missing,
# which is every boot without a volume.
plugins.security.allow_default_init_securityindex: true
# Nobody can change users or roles over REST: the files are the only source.
plugins.security.restapi.roles_enabled: []
# Audit events (failed logins, refused requests) go to the service log, not
# to an index that a boot without a volume would wipe.
plugins.security.audit.type: log4j
plugins.security.audit.config.log4j.logger_name: audit
plugins.security.audit.config.log4j.level: INFO
EOF

  chown -R opensearch:opensearch "$certs" "$CONF/opensearch-security"
  unset password hash OPENSEARCH_APP_PASSWORD OPENSEARCH_TLS_CA OPENSEARCH_TLS_CERT OPENSEARCH_TLS_KEY
  BOOT_ADMIN_KEYSTORE_PASSWORD=$BOOT_ADMIN_KEYSTORE_PASSWORD \
    /usr/sbin/chroot --userspec=opensearch:opensearch / /genos-load-security-config.sh &
  unset BOOT_ADMIN_KEYSTORE_PASSWORD
fi

# The stock entrypoint would otherwise install the demo users and certs.
export DISABLE_INSTALL_DEMO_CONFIG=true
exec /usr/sbin/chroot --userspec=opensearch:opensearch / \
  "$OS_HOME/opensearch-docker-entrypoint.sh" "$@"
