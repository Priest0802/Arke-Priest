#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Prepare a separate Arke v0.15.1 appearance-profile preview; never overwrite input."""
import argparse
import json
import os
from pathlib import Path

PROFILE_PATH = Path(__file__).with_name("profiles.json")
PROFILE = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
APPEARANCE = frozenset({
    "theme", "dark_shade", "accent", "tint", "material", "backdrop", "background_image",
})


def no_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key; refusing to normalize ambiguous settings")
        result[key] = value
    return result


def reject_nonfinite(value):
    raise ValueError("Invalid nonfinite JSON number")


def apply_profile(settings, material):
    if not isinstance(settings, dict):
        raise ValueError("Expected a settings JSON object")
    if material not in PROFILE["materials"]:
        raise ValueError("Unknown appearance profile")
    overlay = {**PROFILE["base"], **PROFILE["materials"][material]}
    if not set(overlay) <= APPEARANCE:
        raise ValueError("Profile contains a non-appearance setting")
    result = dict(settings)
    # A stale Acrylic marker overrides even a stored Solid selection in v0.15.1.
    # Remove it before applying the requested material, adding it back only for Acrylic.
    result.pop("backdrop", None)
    result.update(overlay)
    return result


def prepare(base, output, material):
    # Exclusive creation prevents overwriting any existing data, including the source.
    with base.open(encoding="utf-8-sig") as source:
        settings = json.load(source, object_pairs_hook=no_duplicate_keys,
                             parse_constant=reject_nonfinite)
    result = apply_profile(settings, material)
    # Serialize fully before creating output; invalid values must not leave a partial file.
    encoded = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as target:
        target.write(encoded)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, type=Path, help="Copied settings.json")
    parser.add_argument("--output", required=True, type=Path, help="New preview JSON path")
    parser.add_argument("--material", default="solid", choices=PROFILE["materials"])
    args = parser.parse_args()
    try:
        prepare(args.base, args.output, args.material)
    except (OSError, UnicodeError, ValueError) as exc:
        parser.exit(1, f"Could not prepare preview: {exc}\n")
    print("Created appearance preview only. No installation or live settings changed.")


if __name__ == "__main__":
    main()
