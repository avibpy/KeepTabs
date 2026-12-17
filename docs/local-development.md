# Slice 1 local application

Requires Python 3.12+ with uv, Docker Compose, Node >=22.12, npm and OpenSSL.
Setup installs the locked Psycopg binary wheel. Tested on macOS with Docker Desktop.
No public deployment or AI provider account is involved. Ports derive from `CONDUCTOR_PORT` (default 8443),
with +1 for OIDC and +2 for PostgreSQL. Each checkout has a separate Compose project
and database volume. All published listeners bind to 127.0.0.1.

```sh
scripts/local.sh setup
scripts/local.sh run
```

`setup` installs the locked wheels/npm packages without source builds/npm install
scripts, builds the UI, generates local credentials and TLS, imports a Keycloak
realm with registration disabled, migrates both app/test databases and enrolls two
synthetic accounts. On macOS it trusts the workspace CA in the login keychain;
macOS may display its normal certificate-trust prompt. Never bypass browser TLS
warnings. `setup-ci` uses the same services/CA but does not modify an OS trust store.
On other systems explicitly trust `.context/local/tls/ca.crt` in your browser.

The generated `.context/local/operator.json` identifies the app URL. For this
workspace it is **https://localhost:55120**. Local-only sign-in credentials are in
`.context/local/test-accounts.json` (`local-alice`, `local-bob`). These are generated
synthetic credentials, not real user/provider credentials; do not commit them.
The TLS issuer uses 127.0.0.1 while the application uses localhost, separating
host-only app and IdP cookies. The CA key stays in the 0700 local directory.

```sh
scripts/check.sh                          # includes all Phase 0 + real DB/OIDC tests
web/node_modules/.bin/playwright install chromium
npm test --prefix web                     # app must be running; trusted CA required
scripts/local.sh stop                     # preserves local database volumes
```

Missing services/configuration fail tests; there is no SQLite or mock isolation
fallback. Tests use the separate `keeptabs_test` database. Browser tests use the
synthetic app accounts, log out afterwards and save screenshots under `.context/`.
`run` disables access logging and proxy-header trust so callback codes are not
logged and request headers cannot manufacture HTTPS. The UI is built static code;
Vite is not an authenticated production server.

## External OIDC configuration

Set `KEEPTABS_CONFIG` to an operator-owned JSON file matching
`.context/local/settings.json`: HTTPS application origin, runtime-only database
URL, exact issuer, confidential client ID/secret and fixed authorization/token/JWKS
endpoints. Register the exact `/auth/callback` URI at that provider. The supported
profile is authorization code + S256 PKCE, client-secret-basic and RS256-signed ID
tokens. HTTP redirects from configured token/JWKS endpoints are not followed.
Omit `ca_file` to use the normal platform CA bundle for an external provider.
Keep application and IdP hosts distinct. No Keycloak administrative API or
provider-specific identity claim is used by application authentication.

Public enrollment is absent. Provision an account only after independently
establishing its exact issuer/subject; email is never a linking key:

```sh
# Supply operator credentials through KEEPTABS_MIGRATION_URL outside local setup.
PYTHONPATH=src uv run python -m keeptabs.manage enroll --issuer https://idp.example.invalid --subject obviously-fake-subject
PYTHONPATH=src uv run python -m keeptabs.manage disable --issuer https://idp.example.invalid --subject obviously-fake-subject
PYTHONPATH=src uv run python -m keeptabs.manage revoke-sessions --issuer https://idp.example.invalid --subject obviously-fake-subject
```

These are operator CLI actions, not HTTP/agent tools. Disablement and revocation
are atomic and audited under the database operator role with a separate target
user identifier. Runtime credentials cannot disable accounts, modify workspace
ownership or update/delete audit history.

## Session and operating limits

Idle: 60 minutes; absolute: 24 hours; one-use login transaction: 5 minutes.
PostgreSQL time, not a browser clock/cookie, decides expiry. Every authenticated
request checks current session/user/workspace state; `/api/me` checks again at
its response authorization point. Revocation cannot recall delivered bytes.
Logout revokes locally without contacting the IdP and does not end IdP SSO;
subsequent login requests `prompt=login`, which is not a human-presence guarantee.
IdP-only disablement/logout does not revoke an existing app session: disable or
revoke in KeepTabs as well; otherwise the activity-independent sign-in freshness limit is 15 minutes
plus at most 30s provider clock skew. Fresh OIDC sign-in is required after that limit.
No refresh/access/ID token is retained after login, and none enters browser storage.

The reference local environment is for synthetic development data. The PostgreSQL
image is built from a pinned base by removing unused gosu and setting USER postgres;
Compose pins its locally generated image ID. Keycloak 26.8.3 is pinned by digest. Read the
[verification record](security/slice1-verification.md) for known container advisory
findings, scanner limits and controls still specified rather than implemented.
No GitHub settings, merge, public deployment or production recovery is performed.
