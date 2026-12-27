# Greyhaven appearance pilot (Arke 0.15.1)

This is a configuration-only appearance prototype for Greyhaven Explorer, based on Arke.
It is not an official Arke build. It does not change file operations, existing settings, default application
behavior, shell integration, branding of published binaries, or dependencies.
No new renderer, shader, background task, or blur implementation is added.

## Palette and profiles

The intended look is deep slate/navy, sea-glass teal, and native contrast-adjusted
foregrounds. Light mode uses a pale slate tint and dark text; dark mode uses deep navy/slate and silver-white text. The existing OKLCH tint engine retains the theme's
surface lightness and caps tint chroma; the native accent engine adjusts contrast.
The tint and accent inputs are `#315b82` and `#5de2dd`, not exact final render colors.

| Profile | Material | Intended use |
| --- | --- | --- |
| Solid (default) | Solid | Low-resource, opaque navy/slate; no live blur or backdrop. |
| Mica Alt | Mica Alt | Restrained wallpaper-derived native glass on supported Windows 11. |
| Acrylic (optional) | Acrylic | Blur behind the window; test GPU cost, contrast, battery and RDP first. |

The profile is deliberately not claiming Apple's Liquid Glass rendering. Native
Arke material fallback is opaque when unavailable; its translucent grain tile
is cached and there is no added animation. The existing motion implementation
respects Windows Animation effects. Keep that setting off if reduced motion is
preferred. No system setting is changed by the preview tool. Use Solid for
accessibility, remote sessions, and weaker hardware when translucency is distracting.
Do not set `ARKE_THEME` when testing Mica; that environment override disables it.

Background images are disabled in these profiles so the file list remains readable
and no image needs loading. Font, DPI, density, sidebar width, favorites, file
visibility, extensions, shortcuts, session and all unrelated settings are preserved.
The profile tool changes only the five appearance keys listed in its source,
including native Acrylic compatibility marker `backdrop`.

## Native Appearance selector

The fork adds a Greyhaven appearance action row above the native theme settings.
Open **Settings → Appearance → Greyhaven appearance**, then choose **Solid**
(recommended), or **Mica Alt** / **Acrylic** if the native window material is available.
No preset is applied at startup or merely by opening Appearance. The selected
profile is inferred from the current fields; changing an affected field manually
shows Custom. Select **Light**, **Dark**, or **System** independently in the
existing Theme row. All materials preserve that choice and the preferred dark
shade, and changing theme mode does not clear the material profile.

System uses native GPUI Windows appearance detection: Windows theme changes
broadcast `WM_SETTINGCHANGE` / `ImmersiveColorSet`; the existing appearance
observer refreshes the workspace and re-runs the contrast engine. Windows
activation also rechecks the look. For a different desktop account, its theme
is read when available. Light and Dark stay explicit. Pure Black deliberately
keeps native opaque black rather than tinted glass. These code paths are
verified in source; actual Windows theme switching is still a runtime test. Existing settings are saved through the normal application settings
store, and individual controls keep their native reset behavior. Choosing a
profile clears only the background image selection; the image file is not removed.

Native profile logic was compiled with Rust 1.100.0 in an isolated settings
type harness (all 54 material/mode/shade/native support combinations passed); this is
not a full application build. The full-app Settings/serialization and GPUI
interaction regression tests are included but not executed here: offline app
compilation stopped at an uncached dependency. The exact native color math also passed in a standalone Rust harness: accent
contrast on the tinted frame was 4.58:1 (Light), 8.96:1 (Dark), 8.03:1 (Gray),
and 9.91:1 (Pure Black). Native UI compilation, Windows visual acceptance and
performance benchmarking remain pending. The offline
preview below remains useful for an isolated portable copy.

## Preview without modifying an installation

1. Close a disposable/portable test copy of the app; never edit its live settings.
2. Make a separate copy of its actual `settings.json` (normal installed location
   is `%APPDATA%\Arke\settings.json`; portable uses its own data directory).
3. With Python 3, run from the repository root:

   ```text
   python tools/greyhaven-theme/preview.py --base copied-settings.json --output preview-settings.json --material solid
   ```

   Select `mica-alt` or `acrylic` to create a *different new output*.
   Existing output files are refused; no application is located, launched or installed.
   The input is unchanged. Review the diff, then optionally place the generated
   settings in a **new isolated portable test directory** while the app is closed.
   Keep its original settings for rollback. Do not use full-settings import
   to apply a partial profile or copy this preview into another user's installation.

Acrylic uses the actual v0.15.1 serialization `"material":"mica","backdrop":"acrylic"`
for backwards compatibility. Non-Acrylic profiles remove the legacy override
so that an old Acrylic selection cannot silently reappear.

## Finder-like workflow

The current app already supports columns, icon/list/details/Photos views,
Quick Look via Space, favorites/places, tabs above or in the sidebar,
a preview pane, split browsing, per-folder view memory and editable toolbar.
Prefer these existing controls over rewriting navigation. Keep file extensions
visible and existing confirmation/undo behavior; don't replace Windows Explorer
or register shell hooks for this pilot. Design a compact sidebar and single top
toolbar with visible Back/Forward, path, Search and view switch controls; start
with columns as an optional per-folder view, not an imposed global default.
Avoid using Apple icons or branding as product identity.

## Acceptance before use

- Verify native UI on Windows, including Light/Dark/System, changing Windows
  app appearance while the window is open and reactivation, keyboard navigation, focus contrast,
  brightness/palette in Solid and both optional materials, high DPI, resize,
  Quick Look, and restored opaque fallback on unsupported systems/RDP.
- Compare idle CPU, GPU and RAM after warm-up, then folder scroll and preview,
  against the unmodified portable baseline. Keep Solid if there is a measurable
  resource penalty or reduced legibility; Mica/Acrylic are optional.
- Test with synthetic folders only, including copy/rename/undo and recovery.
  This profile provides no evidence about file-operation correctness itself.
- Revert with the saved original settings or delete only the disposable copy.

Developer probes: `python -m unittest discover -s tools/greyhaven-theme -v`.
They test profile generation and serialization only, not Windows rendering or
Rust builds. Existing native implementation: `crates/ui/src/theme.rs`,
`crates/app/src/workspace/look.rs`, `crates/app/src/settings.rs`,
`crates/app/src/workspace/settings_panel/appearance.rs`,
`crates/app/src/workspace/grain.rs`, and `crates/ui/src/motion.rs`.

See [LICENSE](../LICENSE), [NOTICE](../NOTICE), and [TRADEMARK](../TRADEMARK.md).
Any distributed modified executable needs its own name, logo, application IDs,
updates and support links, as described by the upstream trademark guidance.
