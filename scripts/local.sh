#!/usr/bin/env bash
# Local-only application environment. No floating downloads, remote shell or public listeners.
set -euo pipefail
cd "$(dirname "$0")/.."
compose=(docker compose --env-file .context/local/compose.env -f local/compose.yaml)
case "${1:-}" in
  setup|setup-ci)
    uv sync --locked --all-groups --no-build
    uv run --no-sync python local/readiness.py
    npm ci --ignore-scripts --prefix web
    npm run build --prefix web
    uv run --no-sync python local/configure.py
    uv run --no-sync python local/mcp_configure.py
    tls=.context/local/tls
    if [[ ! -f "$tls/ca.crt" ]]; then
      openssl req -x509 -newkey rsa:3072 -nodes -sha256 -days 365 \
        -subj '/CN=KeepTabs local development CA' \
        -keyout "$tls/ca.key" -out "$tls/ca.crt" \
        -addext 'basicConstraints=critical,CA:TRUE' \
        -addext 'keyUsage=critical,keyCertSign,cRLSign' 2>/dev/null
    fi
    if [[ ! -f "$tls/server.crt" ]] || ! openssl x509 -checkend 86400 -noout -in "$tls/server.crt" >/dev/null; then
      openssl req -newkey rsa:3072 -nodes -subj '/CN=localhost' \
        -keyout "$tls/server.key" -out "$tls/server.csr" 2>/dev/null
      cat > "$tls/extensions.cnf" <<'EXT'
subjectAltName=DNS:localhost,IP:127.0.0.1
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
EXT
      openssl x509 -req -in "$tls/server.csr" -CA "$tls/ca.crt" -CAkey "$tls/ca.key" \
        -CAserial "$tls/ca.srl" -CAcreateserial -days 30 -sha256 -extfile "$tls/extensions.cnf" -out "$tls/server.crt" 2>/dev/null
      chmod 600 "$tls/ca.key"
      chmod 644 "$tls/server.key" "$tls/server.crt" "$tls/ca.crt"
    fi
    if [[ "$1" == setup ]]; then
      if [[ "$(uname -s)" == Darwin ]]; then
        security add-trusted-cert -r trustRoot -k "$HOME/Library/Keychains/login.keychain-db" "$tls/ca.crt"
      else
        echo 'Trust .context/local/tls/ca.crt in your browser before interactive login.'
      fi
    fi
    docker build --network none --iidfile .context/local/postgres-image.id \
      --file local/Dockerfile.postgres local
    uv run --no-sync python local/image.py
    "${compose[@]}" up -d --wait postgres
    uv run --no-sync python local/database.py
    "${compose[@]}" up -d identity
    uv run --no-sync python local/wait.py
    echo 'Local environment ready. Run scripts/local.sh run.'
    ;;
  setup-mcp)
    uv run --no-sync python local/readiness.py
    uv run --no-sync python local/mcp_configure.py
    uv run --no-sync python local/database.py
    # Offline realm import is limited to the generated synthetic reference realm.
    # This resets reference IdP sessions; it does not use administrative HTTP APIs.
    "${compose[@]}" stop identity
    "${compose[@]}" run --rm --no-deps identity import \
      --file /opt/keycloak/data/import/keeptabs-realm.json --override true
    "${compose[@]}" up -d identity
    uv run --no-sync python local/wait.py
    ;;
  run)
    uv run --no-sync python local/readiness.py
    port="$(uv run --no-sync python -c 'import json; print(json.load(open(".context/local/operator.json"))["app_port"])')"
    exec uv run --no-sync uvicorn keeptabs.app:create_app --factory --app-dir src \
      --host 127.0.0.1 --port "$port" --no-proxy-headers --no-access-log \
      --ssl-keyfile .context/local/tls/server.key --ssl-certfile .context/local/tls/server.crt
    ;;
  client-config)
    shift
    exec env PYTHONPATH=src uv run --no-sync python -m keeptabs.client_setup "$@"
    ;;
  doctor)
    exec uv run --no-sync python local/readiness.py --describe
    ;;
  help|-h|--help)
    echo "Usage: scripts/local.sh setup|setup-ci|setup-mcp|run|stop|doctor|client-config CLIENT [--proposals]"
    ;;
  stop)
    "${compose[@]}" stop
    ;;
  *)
    echo 'Usage: scripts/local.sh setup|setup-ci|setup-mcp|run|stop|doctor|client-config CLIENT [--proposals]' >&2
    exit 2
    ;;
esac
