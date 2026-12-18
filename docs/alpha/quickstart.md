# Personal alpha quickstart

**Local, synthetic data only.** Slice 5 does not lift the deployment/data restriction.
The accepted Java exception ends **2026-12-31 UTC**, or a reviewed patched image
sooner. `doctor` reports its status; local startup refuses after expiry. Stop an
already-running reference environment by expiry. No automatic extension or shutdown
controller is provided.

## Install from the reviewed source

Prerequisites: Python 3.12 via uv, Docker with Compose, Node/npm, OpenSSL. Tested
versions and measured setup conditions are recorded in the readiness report.
Use a clean checkout of the top reviewed branch. Before publication the owner can
also clone the prepared local bundle with `git clone --branch keeptabs/slice-4
<bundle-path> keeptabs-alpha`. The bundle contains the four review boundaries;
creating it does not publish anything.

```sh
cd keeptabs-alpha
scripts/local.sh setup
scripts/local.sh doctor
scripts/local.sh run
```

`setup` installs `uv.lock` and `web/package-lock.json` exactly, disables source
builds/npm install scripts, starts the existing PostgreSQL/Keycloak services,
runs migrations and creates synthetic accounts. It never installs or runs an AI
client/provider. On macOS it adds the generated development CA to the login
keychain; complete the normal OS trust prompt. On Linux, explicitly trust
`.context/local/tls/ca.crt` in the OS/browser. Never bypass certificate verification.
The CA is local development trust, not a production certificate strategy.

The app defaults to `https://localhost:8443` outside Conductor. In Conductor it
uses the workspace's allocated base port; IdP is base+1, DB base+2, Claude callback
base+3 and Codex callback base+4. A fresh checkout can choose an unused base with
`CONDUCTOR_PORT=... scripts/local.sh setup`. Changing the variable later does not
relocate an already-generated configuration. Actual URL and synthetic usernames/
passwords are in `.context/local/operator.json` and `test-accounts.json`. Keep this
0700 directory protected and uncommitted. KeepTabs needs no provider key.

Open the app and sign in as synthetic Alice. Browser capture, search and editing
work immediately without connecting an agent. `scripts/local.sh stop` preserves
volumes. Preserve the matching local configuration when reusing volumes; it holds
the generated DB credentials. This development setup is not a production recovery
or backup procedure. Automatic migration downgrade is unsupported.

## Connect an existing client

Use the reviewed client versions: **Claude Code 2.1.351**, **Codex 0.164.0**.
Check the client's own `--version`; a newer version needs compatibility review.
An auto-updated launcher can drift during verification: invoke the explicit reviewed
version binary and confirm the native session trace/version. The registered public
client ID is not proof of the running executable version.
KeepTabs does not launch clients, inspect their credential stores or manage their
provider authentication. Use each client's normal existing provider login.

1. Enable the synthetic workspace's MCP policy using the existing operator CLI.
   Read the issuer from `operator.json`; the fixed synthetic Alice subject is
   `11111111-1111-4111-8111-111111111111`.

   ```sh
   PYTHONPATH=src uv run python -m keeptabs.manage enable-mcp \
     --issuer <configured-issuer> \
     --subject 11111111-1111-4111-8111-111111111111
   ```

   Only if private submissions are wanted, add `--allow-proposals`.
2. In **Connect your agent**, inspect the configured client and full callback,
   then allow that connection. Consent defaults to read only. Check the separate
   proposal option only when intended. A public registration does not attest the
   executable; other local software can use the same public client ID.
3. Generate the exact public configuration for this checkout:

   ```sh
   scripts/local.sh client-config claude
   scripts/local.sh client-config codex
   ```

   These commands **print only**. Copy the Claude command in the directory where
   that client will be used, or merge the Codex TOML block into its existing
   configuration. Preserve unrelated settings and use a unique alias if `keeptabs`
   is already configured. Run the printed native login command yourself. To
   request proposals, add `--proposals` to the generator and explicitly allow them
   in both tenant policy and browser consent. The flag alone grants nothing.
4. Complete local OIDC consent. Both profiles request bounded `offline_access`
   refresh; it is not record-write permission. Codex uses `required=true` so auth
   failures are visible rather than silently hiding the tools. Restart old client
   sessions after changing their configuration.
5. In the browser, grant an exact current record version to that connection.
   New records and accepted proposals are not exposed automatically. Editing a
   record makes old grants unavailable; grant the new version explicitly.

No DCR/CIMD registration, custom passwords, provider credentials, broad record
permissions or security-control changes are needed. See [workflows](workflows.md)
and [revocation/troubleshooting](troubleshooting.md).

## Verify installation

With the local app running and its CA trusted:

```sh
scripts/check.sh
npm test --prefix web
```

Run backend test processes serially: they share the dedicated synthetic test DB.
Browser tests use the app DB and create/delete only their synthetic fixtures.
Missing configuration/services fail checks; no PostgreSQL isolation mocks or
certificate-error bypass is provided. Browser test dependencies may require the
locked Playwright Chromium installation documented in the local-development guide.
