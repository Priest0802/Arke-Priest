# Greyhaven Explorer — proposed product mark

This is a **design-only** asset package for a proposed modified version based on Arke.
It is not wired into the app, installer, desktop integration or update feed.
The existing Arke assets and copyright/NOTICE files remain untouched.

The original mark combines a slate/navy folder, a silver lighthouse and a sea-glass
teal beacon. It represents a file browser that guides the user safely to a destination.
The compact SVG uses fewer shapes, solid fills and a 32px grid to keep the core
symbol visible at 16–40px. Both variants have transparent backgrounds and have
been inspected on light and dark desktop colors.

| Role | Color |
| --- | --- |
| Folder / slate | `#31546a` |
| Deep harbor navy | `#142c3d` |
| Silver lighthouse | `#e5edf0` |
| Sea-glass signal | `#5de2dd` |

- `greyhaven-explorer.svg`: scalable original detailed mark (64-unit grid).
- `greyhaven-explorer-small.svg`: compact original mark (32-unit grid).
- `greyhaven-explorer.ico`: verified RGBA frames 16, 20, 24, 32, 40, 48,
  64, 96, 128, 256 pixels. Each frame is independently rendered at its native
  size, not a downsample of the large icon.
- PNGs: native 16, 32, 48, 96, 128 and 256 pixel previews.

The two SVGs are source of truth. Raster previews were exported with installed
Inkscape, using the small SVG for sizes ≤40 and the detailed SVG above 40.
Examples, to a temporary directory only:

```sh
inkscape greyhaven-explorer-small.svg --export-type=png --export-filename=/tmp/greyhaven-32.png --export-width=32 --export-height=32 --export-background-opacity=0
inkscape greyhaven-explorer.svg --export-type=png --export-filename=/tmp/greyhaven-256.png --export-width=256 --export-height=256 --export-background-opacity=0
```

The existing project's `genicon preview <svg> <out dir>` subcommand can provide
an additional native renderer check once its Rust dependencies are available.
Do not run the original generator's default command here: it writes the upstream
app's active Arke resources. Doing that would violate the isolation of this branch.
Installer images and package resources will be produced in the separate identity
implementation after the recovery and namespace gates pass.

See [product identity migration plan](../../docs/greyhaven-product-identity.md),
[LICENSE](../../LICENSE), [NOTICE](../../NOTICE) and [TRADEMARK](../../TRADEMARK.md).
Original Arke attribution and third-party notices are preserved. No claim of an
official upstream build is made.
