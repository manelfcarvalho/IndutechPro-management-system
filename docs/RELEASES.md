# Signed Windows updates

## Trust model

The Windows app checks the public GitHub repository named in `updater.py` at startup and through **Atualizações**. It uses anonymous requests. A private repository would require a different distribution channel or a change to the installed updater.

GitHub controls who can [manage releases](https://docs.github.com/en/repositories/releasing-projects-on-github/managing-releases-in-a-repository). The installed client separately checks an Ed25519 signature with the public key embedded in `version.py`. The signed payload binds the Windows x64 application identifier, version and SHA-256 digest of the executable. Changing the public key in a repository cannot change the key in an installed client.

Release titles and notes are outside the signature. Never follow instructions in release notes to disable verification, enter credentials or run a replacement installer. A manual download needs independent verification against a trusted key. The app's signature is separate from Windows Authenticode. Windows may show an unknown publisher warning.

## Maintainer safeguards

- Restrict write access and deployment credentials. Protect the owner account with a passkey or hardware security key and keep recovery codes offline.
- The [Protect main ruleset](https://github.com/manelfcarvalho/IndutechPro-management-system/rules/29920864) requires a pull request, resolved review threads and an up-to-date branch with passing GitHub Actions checks (`test (3.11)`, `test (3.12)` and `windows`). It blocks force pushes and deletion. No second reviewer is required for the single-maintainer workflow. Keep build permissions read-only.
- Enable immutable releases to prevent later changes to published assets and tags. Upload both files to a draft before publishing. Release immutability cannot prevent someone with write access from creating a different release.
- Keep the private key on a trusted signing machine and maintain a separate encrypted backup. Keep it outside CI, release archives, shared drives and source control. Never run unreviewed code in a checkout with access to the key.
- Review workflow, dependency and signing code changes before signing. A valid signature authenticates the selected build. It cannot detect a mistake or harmful change already present in that build.

## Release checklist

1. Obtain approval for the release. Set the same higher `X.Y.Z` version in `version.py` and `pyproject.toml`. Merge the reviewed changes and record the exact commit SHA.
2. Confirm successful [CI](../.github/workflows/ci.yml) for that commit, including the isolated Windows executable test. Check the artifact digest against GitHub's reported digest. Test the build on disposable data and a copy of the previous schema. Check upgrade, payment, stock and PDF reprinting.
3. On the trusted signing machine, check out the approved commit. Place the verified `Indutechpro.exe` from the `Indutechpro-windows-x64` artifact in an otherwise empty `dist/` directory. The local signer expects the private key at `.signing/release.key`. Run `python -m scripts.sign_release`. It verifies the signature before writing `dist/Indutechpro.exe.sig`.
4. Confirm the previous client's verifier accepts the new version and matching signature. Check rejection of a modified file, wrong key and different version. Stop if verification fails.
5. Create a draft release tagged `vX.Y.Z` targeting the approved commit. Write release notes in English. Attach only `Indutechpro.exe` and `Indutechpro.exe.sig`. Check the tag and both assets before publishing as the latest stable release.
6. Confirm anonymous access, download both assets using the previous updater in a temporary directory, verify the signature and compare the executable with the approved build. Keep the signing key private throughout.

## Installation and recovery

The client only offers a newer stable version with both expected assets. Download and installation require user confirmation. The updater verifies the downloaded file before staging it. It saves any open new-repair draft and creates a full backup before launching the installer. The installer verifies the executable and its staged copy before replacement.

The app needs write access to its installation directory. The previous binary is kept at `.update/previous.exe`. If the new process exits before signalling readiness, the installer attempts to restore the previous executable. A slow startup may require manual checks. Database recovery is separate. Follow the [restore procedure](OPERATIONS.md#restore).

If a signing key or publishing credential may be compromised, stop releases, preserve the evidence, revoke affected access and assess published artifacts from a trusted device. Plan a trusted client transition before changing keys. Existing installations rely on the embedded key.
