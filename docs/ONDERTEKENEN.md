# Signed updates

Every BugOS PC installs its system updates from GitHub Packages (`ghcr.io/253ugursahin/bugos`).
With signing, a PC only installs an update that carries BugOS's signature. If someone gets push access
to GitHub Packages (a leaked token, a hacked account), they still cannot put their own system on every
BugOS PC.

It uses the same method as Universal Blue and Bazzite: [cosign](https://docs.sigstore.dev/) with a key pair.

## How it works

| Part | Where | What it does |
|---|---|---|
| Private key | GitHub secret `SIGNING_SECRET` (and `SIGNING_PASSWORD` if the key has one) | `build.yml` pushes a new BugOS under its version number, signs it, and only then makes it `latest`. Without the secret nothing is published, and in this repository the build fails. |
| Public key | `system_files/etc/pki/containers/bugos.pub` | `build_files/system.sh` (run by `build.sh`) adds a rule to `/etc/containers/policy.json`: images from `ghcr.io/253ugursahin` need this signature. Without the file nothing is checked (as before). |
| Spare public key | `system_files/etc/pki/containers/bugos-spare.pub` (not there yet) | A second key that PCs accept, for when the first one is lost or leaks. See "Another key" below. |
| What GitHub itself accepts | `.github/containers/` | `build.yml` only builds on a base image that Universal Blue signed, and only makes a new BugOS `latest` when its signature fits `bugos.pub`: so a wrong `SIGNING_SECRET` stops the build instead of giving PCs an update that they refuse. `iso.yml` only takes a BugOS with that signature. |
| Switching over | `bugos-ondertekend.service` | Runs once on every installed PC: moves it from "no check" to "check the signature" (`rpm-ostree rebase ostree-image-signed:...`). It takes effect at the next restart, like an update. |

## Turning it on (once)

Do these in this order. If you add the public key before the CI signs, PCs will refuse every update.

1. Make a key pair on your own computer. Never put the private key in the repo or in a chat.
   ```
   cosign generate-key-pair
   ```
   This makes `cosign.key` (private) and `cosign.pub` (public). A password is optional; if you set one, you need it in step 2.
2. In GitHub: **Settings → Secrets and variables → Actions → New repository secret**:
   - `SIGNING_SECRET`: the full contents of `cosign.key`
   - `SIGNING_PASSWORD`: the password from step 1 (skip it if you left it empty)
3. Run **Actions → BugOS bouwen → Run workflow** on `main` and check that the "Ondertekenen" step signs without a warning.
4. Only then: copy `cosign.pub` to `system_files/etc/pki/containers/bugos.pub`, commit it and let it build.
   From that build on, PCs check the signature, and installed PCs switch over by themselves.
5. Keep `cosign.key` safe (a password manager): GitHub never shows a secret again.
6. Make the spare key (below).

## Another key

A PC only accepts the keys of the BugOS that it has now. If the next BugOS is signed with any other key, every PC refuses that
update and all the ones after it, and nothing you publish can help them any more. So a new key has to be on the PCs before you
sign with it. That is what the spare key is for.

**Now, once:** make a second pair (`cosign generate-key-pair --output-key-prefix bugos-spare`). Commit `bugos-spare.pub` as
`system_files/etc/pki/containers/bugos-spare.pub`. Keep `bugos-spare.key` somewhere else than the first key, and not on GitHub: on a
USB stick in a drawer, for example. PCs accept both keys from the next BugOS on.

**The first key is lost or leaked:**

1. Put `bugos-spare.key` in the secret `SIGNING_SECRET` (and its password in `SIGNING_PASSWORD`).
2. Rename `bugos-spare.pub` to `bugos.pub` in `system_files/etc/pki/containers/`, over the old one, and commit a new `bugos-spare.pub`
   next to it.
3. Run **BugOS bouwen**. PCs take this update, because they know the spare key, and stop accepting the old key with it.

`build.yml` compares the key in `SIGNING_SECRET` with the keys of the BugOS that is `latest` now, and stops before anything is
published as `latest` when it is not one of them.

**Without a spare key** PCs that are in use cannot get back by themselves. On each of them somebody has to put the new public key in
place first (moving to `ostree-unverified-registry:` does not help: that is refused too), and then update as usual:

```
sudo curl -fsSL -o /etc/pki/containers/bugos.pub https://raw.githubusercontent.com/253UgurSahin/BugOS/main/system_files/etc/pki/containers/bugos.pub
```

## Checking it

On a BugOS PC, after a restart:
```
rpm-ostree status
```
The line under "Booted" starts with `ostree-image-signed:docker://ghcr.io/253ugursahin/...`.

## Local test builds

`tools/iso-local.sh` builds an unsigned `:lokaal` image. A PC installed from such a stick (with the key
in it) cannot update from GitHub until it gets a signed image. That is only for testing.
