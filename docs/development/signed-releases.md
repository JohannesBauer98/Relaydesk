# Signed desktop releases

Build on trusted local machines from the same reviewed commit. No GitHub
Actions credentials or publication permissions are needed. The scripts do
not push, tag, upload to GitHub or deploy the website. Apple notarization
and the Windows timestamp service require network access.

## Prepare the release

Follow [release checks](checks.md#release-checks) first. Fetch tags, confirm
the intended version is available, commit the version and documentation
changes and use clean checkouts. The commands reject a locally known version
tag pointing elsewhere, tracked changes and untracked files outside Git's
ignore rules. Use fresh build environments. Never build unreviewed code
with access to signing keys.

Use Python 3.12 and install `apps/agent/requirements/gui.txt` on each build
host. Use one architecture per OS for each set of packages. Record each
architecture, commit ID and SHA-256 from the trusted build output in the
release review. The console selects packages by OS only.

## Build the three candidates

- **macOS** — Configure [Developer ID and the notary profile](../../apps/agent/native/README.md#local-developer-id-releases).
  Run `make release-native PYTHON=.venv-macos-release/bin/python`. This calls
  the production Apple workflow including submission, stapling, extraction,
  signature checks and Gatekeeper. For a test without submission use the
  existing `release.sh --test` instead.
- **Windows x64** — Use the [Windows build environment](../../apps/agent/native/windows/README.md)
  with the Windows SDK's [SignTool](https://learn.microsoft.com/en-us/windows/win32/seccrypto/signtool)
  on PATH. Set `WINDOWS_CERT_SHA1` to the 40 hex digits of the code signing
  certificate thumbprint in the current user's Personal store and
  `WINDOWS_TIMESTAMP_URL` to the issuer's RFC 3161 endpoint. Keep the
  private key in its provider. Run
  `.venv-agent\Scripts\python.exe scripts/release/native.py build`.
  The thumbprint selects the certificate. Authenticode uses SHA-256 for
  both the file and timestamp. SignTool signs and verifies Relaydesk.exe,
  Relaydesk.dll and worker/relaydesk-worker.exe. Warnings fail the build.
- **Linux** — Install binutils and use a distribution compatible with the
  target machines. Run `make release-native PYTHON=.venv-agent/bin/python`.
  This packages the GTK launcher, login support, branding and frozen worker.
  The signing host signs the entire ZIP with OpenPGP in the next step.

Collect `macos.zip`, `windows.zip` and `linux.zip` under
`dist/candidates/<full-commit-id>/` on the signing host. Transfer the build
hashes independently through an authenticated channel. Export the reported
`MACOS_SHA256`, `WINDOWS_SHA256` and `LINUX_SHA256` there. Do not derive
these values from the incoming ZIPs. The signing host checks the hashes
and package structure. It relies on the native build hosts for Apple and
Authenticode checks.

## Sign and verify locally

Use a protected signing host with Git, Node, GnuPG and Python 3.12.
Install `requirements-dev.txt` in `.venv-dev`. Configure these environment
variables outside the checkout.

| Variable | Value |
| --- | --- |
| `LINUX_GPG_FINGERPRINT` | Full 40-digit fingerprint of the exact OpenPGP signing key or signing subkey in GnuPG |
| `RELAYDESK_SIGNING_PUBLIC` | Trusted raw Ed25519 public key as 64 hex digits, matching the server's `signing_key` |
| `RELAYDESK_SIGNING_KEY` | Absolute path to the password-encrypted Ed25519 PKCS#8 PEM outside the repository, readable only by the signer |

Keep the Ed25519 private key on this host. Enter its password at the
terminal prompt. GnuPG uses its own agent. Use separate keys for OpenPGP,
Ed25519 package signing and the platform certificates.

On a trusted Mac, optionally install `keyring==25.6.0` into the signing
environment and set `RELAYDESK_MACOS_KEYCHAIN=1` in the release shell.
The macOS Keychain service `Relaydesk Release Signing` must hold two
separate generic passwords for accounts `packages-ed25519` and
`linux-openpgp`. The latter is passed to GnuPG over stdin in loopback
mode. Missing entries stop signing. Verification uses neither entry.
Restrict access to the signing account and interpreter. Keep encrypted
offline backups of both keys, the OpenPGP revocation certificate and
separate recovery copies of the passwords.

```sh
make release-sign PYTHON=.venv-dev/bin/python
make release-verify PYTHON=.venv-dev/bin/python
```

The signing step builds the seven source assets, creates and checks
`linux.zip.asc`, and signs each of the three ZIPs using the
[server's Ed25519 format](../operations/controls.md). The complete set of
14 files appears in `dist/signed/<version>/` only after successful checks.
Verification needs the three trusted hashes, the GnuPG public key and its
fingerprint, and the Ed25519 public key. It uses no private keys.
`sync.py --verify` alone checks the inventory and source files only.

Verify a downloaded copy in a fresh checkout under the same output path.
Check the Linux archive before extracting with `gpg --verify linux.zip.asc linux.zip`
and compare the signer against the independently trusted fingerprint.
Test each application on a clean target machine. For console distribution
mount the three ZIPs and adjacent `.zip.sig` files read-only, with
`signing_key` enabled. Keep the matching server, packages and signatures
together for rollback.

Existing candidates and completed releases are never overwritten. After
interruption inspect Apple submission history before resubmitting. Retain
successful candidates, investigate failures and rerun the signing step
with the same approved hashes. Do not distribute temporary staging files.
