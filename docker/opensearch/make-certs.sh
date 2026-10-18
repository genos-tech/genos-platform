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
mkdir -m 700 "$out"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

san="DNS:opensearch.railway.internal,DNS:opensearch,DNS:localhost"
for name in "$@"; do san="$san,DNS:$name"; done

openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out "$work/ca-key.pem" 2>/dev/null
openssl req -x509 -new -key "$work/ca-key.pem" -sha256 -days "$days" \
  -subj "/O=Genos/CN=Genos OpenSearch CA" \
  -addext "basicConstraints=critical,CA:TRUE,pathlen:0" \
  -addext "keyUsage=critical,keyCertSign,cRLSign" \
  -out "$work/ca.pem"

# genpkey writes PKCS#8 (BEGIN PRIVATE KEY), which the security plugin needs.
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out "$work/node-key.pem" 2>/dev/null
openssl req -new -key "$work/node-key.pem" -subj "/O=Genos/CN=opensearch" -out "$work/node.csr"
cat > "$work/ext" <<EOF
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth,clientAuth
subjectAltName=$san
EOF
openssl x509 -req -in "$work/node.csr" -CA "$work/ca.pem" -CAkey "$work/ca-key.pem" \
  -CAcreateserial -sha256 -days "$days" -extfile "$work/ext" -out "$work/node.pem" 2>/dev/null
openssl verify -CAfile "$work/ca.pem" "$work/node.pem" >/dev/null

(
  umask 077
  for f in ca node node-key; do
    base64 < "$work/$f.pem" | tr -d '\n' > "$out/$f.b64"
  done
)

echo "Wrote $out/{ca,node,node-key}.b64. Names: $san"
openssl x509 -in "$work/node.pem" -noout -enddate | sed 's/notAfter=/Expires: /'
echo "Record the expiry in genos-docs operations/SECRETS_INVENTORY.md."
