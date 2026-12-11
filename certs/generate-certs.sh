#!/usr/bin/env bash
# Creates a private certificate authority (CA) and one HTTPS certificate per
# container, all signed by that CA. Every container trusts ca.crt, so services
# can check each other's certificates.
#
# Run from the repo root:   bash certs/generate-certs.sh
# Output goes to certs/out/ (ignored by git, never commit keys).
#
# Development only: these are self-signed, as the requirements ask.

set -euo pipefail

# Git Bash otherwise converts OpenSSL subjects such as /CN=gateway into paths.
case "$(uname -s)" in
  MINGW*|MSYS*) export MSYS2_ARG_CONV_EXCL='/CN=' ;;
esac

SERVICES=(
  gateway
  monsters
  account
  historian
  encounter
  ownership
  monsters-db
  ownership-db
  account-db
  encounter-db
  historian-db
)

# one database per service, each gets a random password file
DATABASES=(
  monsters
  ownership
  account
  encounter
  historian
)

DAYS=365
OUT="$(cd "$(dirname "$0")" && pwd)/out"
for name in ca.crt ca.key jwt_private.pem jwt_public.pem "${SERVICES[@]/%/.crt}" "${SERVICES[@]/%/.key}" "${DATABASES[@]/%/_db_password}"; do
  if [[ -d "$OUT/$name" ]]; then
    echo "Expected a file, but found a directory: $OUT/$name. Move that directory aside before generating certificates." >&2
    exit 1
  fi
done
mkdir -p "$OUT"
cd "$OUT"

# 1. The CA: made once, reused on later runs so existing certs stay valid.
if [[ -f ca.crt && ! -s ca.key ]]; then
  echo "Missing private key for the existing development CA" >&2
  exit 1
fi
if [[ ! -s ca.key ]]; then
  echo "Creating CA"
  openssl genrsa -out ca.key 4096 2>/dev/null
fi
if [[ ! -s ca.crt ]]; then
  # The extensions mark it as a real CA. Strict TLS clients (Python 3.13+)
  # reject a CA certificate without them.
  openssl req -config ../openssl-req.cnf -x509 -new -key ca.key -sha256 -days "$DAYS" \
    -subj "/CN=Monster Tamers dev CA" \
    -addext "basicConstraints=critical,CA:TRUE,pathlen:0" \
    -addext "keyUsage=critical,keyCertSign,cRLSign" \
    -addext "subjectKeyIdentifier=hash" \
    -out ca.crt
fi

# 2. One key + certificate per service.
for name in "${SERVICES[@]}"; do
  echo "Creating certificate for $name"
  openssl genrsa -out "$name.key" 2048 2>/dev/null
  openssl req -config ../openssl-req.cnf -new -key "$name.key" -subj "/CN=$name" -out "$name.csr"

  # The certificate is valid for the docker hostname and for localhost
  # (localhost is used by the healthchecks and by the frontend for the gateway).
  cat > "$name.ext" <<EOF
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=DNS:$name,DNS:localhost,IP:127.0.0.1
subjectKeyIdentifier=hash
authorityKeyIdentifier=keyid,issuer
EOF

  openssl x509 -req -in "$name.csr" -CA ca.crt -CAkey ca.key -CAcreateserial \
    -days "$DAYS" -sha256 -extfile "$name.ext" -out "$name.crt" 2>/dev/null
  rm -f "$name.csr" "$name.ext"
done

# 3. Database passwords. Only made once, because postgres keeps the first one
# (if you delete them, also run "docker compose down -v").
for db in "${DATABASES[@]}"; do
  if [[ ! -f "${db}_db_password" ]]; then
    echo "Creating database password for $db"
    openssl rand -hex 32 > "${db}_db_password"
  fi
done

# 4. Key pair for login tokens. Only made once.
# account uses the private key, the other services only the public one.
if [[ ! -f jwt_private.pem ]]; then
  echo "Creating JWT signing key pair"
  openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out jwt_private.pem 2>/dev/null
  openssl pkey -in jwt_private.pem -pubout -out jwt_public.pem
fi

# Containers run as non-root users with a different user id than yours, so they
# need read access to their key. Acceptable for local self-signed dev certs only.
chmod 644 ./*.key ./*.crt ./*_db_password ./jwt_*.pem
chmod 600 ca.key

echo "Done. Certificates and secrets are in certs/out/"
