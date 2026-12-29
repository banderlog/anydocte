# Building and publishing the offline images

Build on Linux x86-64 with Nixpkgs providing `python314` and Tesseract with
`enableLanguages`. Tested with Nixpkgs `39b5f66b5e5b20ccd09f8bb68dfb44126068fe94`.
Select the same Nixpkgs revision for both variants using `-I nixpkgs=/path/to/nixpkgs`
if necessary. The source version comes only from `pyproject.toml`.

## Dependency updates

Use the same Nixpkgs revision for both images. The Python package set provides
all runtime dependencies except `pdf-inspector`, including `firecrawl-anydoc`
and Uvicorn's standard extras. Keep `app.dependencies` in `docker_image.nix`
in sync with `pyproject.toml`; the Nix build checks the application's declared
requirements. Bare Python installs are independent of the Nix build.

The standalone [PDF Inspector derivation](nix/pdf-inspector/default.nix) is
shared by both images. To update it, choose a PyPI source release with
`Cargo.lock` (the GitHub tag omits it).
Update its version and verify the source hash against the PyPI sdist. Set only
`cargoDeps.hash` to `lib.fakeHash`, build once to compute the vendor hash,
then replace the placeholder with the reported SRI value and rebuild.
The Rust extension is compiled with Maturin. No Python wheel manifest is needed.

## Build and verify before publishing

Nix may download missing packages, sources and Cargo dependencies at build
time. Neither image requires pip, PyPI, internet access or a writable root
filesystem at runtime.

```bash
nix-build docker_slim.nix -o result-slim
nix-build docker_full.nix -o result-full
docker load < result-slim
docker load < result-full
./check_images.sh
```

The check needs Bash, Python 3.11+ and Docker on the host. It tests both
loaded images with no network except container loopback, a non-root UID,
read-only root and writable `/tmp`. It verifies the language sets, JSON, CSV,
native PDF extraction, real PNG and scanned PDF OCR, both v1 endpoints and the installed version.
The compressed build results can also be transferred directly to offline
machines for `docker load`; use `--pull=never` there.

## Owner-only publication

After verification, publish new version tags rather than overwriting old ones.
`latest` tracks the full variant. Record the pushed digests for deployments.

```bash
version=$(python3 -c 'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])')
repo=banderlog013/anydocte
for variant in slim full; do
  docker tag "anydocte:$version-$variant" "$repo:$version-$variant"
  docker push "$repo:$version-$variant"
done
docker tag "$repo:$version-full" "$repo:latest"
docker push "$repo:latest"
```
