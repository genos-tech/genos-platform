#!/bin/bash
# Create the TLS material for the OpenSearch node (MIP-721).
#
#   ./make-certs.sh <out-dir> [dns-name ...]
#
# Writes three files to <out-dir>, each one base64 line, for these Railway
# variables on the `opensearch` service:
#   ca.b64        -> OPENSEARCH_TLS_CA    (public: the clients trust it)
#   node.b64      -> OPENSEARCH_TLS_CERT  (public)
#   node-key.b64  -> OPENSEARCH_TLS_KEY   (secret)
# Paste them in the dashboard (Variables -> Raw Editor), then delete
# <out-dir>.
#
# The certificate names opensearch.railway.internal, plus `opensearch` and
# `localhost` for the compose stack, plus any extra names you pass. The
# clients check the name, so the host they connect to must be one of these.
#
# The CA key is thrown away after signing: nobody can issue another cert this
# CA trusts. To rotate, run the script again and replace all three values
# (the clients read the CA through a reference variable, so they follow).
set -euo pipefail

out=${1:?usage: make-certs.sh <out-dir> [dns-name ...]}
shift
days=1825

[ -e "$out" ] && { echo "$out already exists." >&2; exit 1; }
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

san="DNS:opensearch.railway.internal,DNS:opensearch,DNS:localhost"
for name in "$@"; do san="$san,DNS:$name"; done

# Python 3.13 clients verify strictly (VERIFY_X509_STRICT): the CA needs a
# Subject Key Identifier and the node certificate an Authority Key Identifier.
# OpenSSL 3 adds both by itself; LibreSSL (macOS /usr/bin/openssl) adds
# neither, so they are written out. Our own -config, so that the machine's
# openssl.cnf cannot add or repeat extensions.
cat > "$work/req.cnf" <<EOF
[req]
distinguished_name=dn
[dn]
[v3_ca]
basicConstraints=critical,CA:TRUE,pathlen:0
keyUsage=critical,keyCertSign,cRLSign
subjectKeyIdentifier=hash
EOF

openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out "$work/ca-key.pem" 2>/dev/null
openssl req -x509 -new -key "$work/ca-key.pem" -sha256 -days "$days" \
  -subj "/O=Genos/CN=Genos OpenSearch CA" \
  -config "$work/req.cnf" -extensions v3_ca \
  -out "$work/ca.pem"

# genpkey writes PKCS#8 (BEGIN PRIVATE KEY), which the security plugin needs.
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out "$work/node-key.pem" 2>/dev/null
openssl req -new -key "$work/node-key.pem" -subj "/O=Genos/CN=opensearch" \
  -config "$work/req.cnf" -out "$work/node.csr"
cat > "$work/ext" <<EOF
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth,clientAuth
subjectAltName=$san
subjectKeyIdentifier=hash
authorityKeyIdentifier=keyid:always
EOF
openssl x509 -req -in "$work/node.csr" -CA "$work/ca.pem" -CAkey "$work/ca-key.pem" \
  -CAcreateserial -sha256 -days "$days" -extfile "$work/ext" -out "$work/node.pem" 2>"$work/sign.log" \
  || { cat "$work/sign.log" >&2; echo "Signing the node certificate failed; nothing written." >&2; exit 1; }
openssl verify -x509_strict -CAfile "$work/ca.pem" "$work/node.pem" >/dev/null
# LibreSSL's -x509_strict passes a certificate without the identifiers, so
# look for them too.
require_extension() {
  local text
  text=$(openssl x509 -in "$work/$1.pem" -noout -text)
  [[ $text == *"X509v3 $2:"* ]] || { echo "$1.pem has no $2; nothing written." >&2; exit 1; }
}
require_extension ca "Subject Key Identifier"
require_extension node "Subject Key Identifier"
require_extension node "Authority Key Identifier"

# Only now, so a failed run leaves no directory behind to stop the next one.
mkdir -m 700 "$out"
(
  umask 077
  for f in ca node node-key; do
    base64 < "$work/$f.pem" | tr -d '\n' > "$out/$f.b64"
  done
)

echo "Wrote $out/{ca,node,node-key}.b64. Names: $san"
openssl x509 -in "$work/node.pem" -noout -enddate | sed 's/notAfter=/Expires: /'
echo "Record the expiry in genos-docs operations/SECRETS_INVENTORY.md."
