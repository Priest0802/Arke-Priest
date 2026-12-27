// SPDX-License-Identifier: AGPL-3.0-only

//! Explicit Greyhaven appearance choices. There is no new setting or startup migration:
//! each choice applies only existing appearance fields through the normal Settings store.

use super::{Accent, DarkShade, Material, Settings, ThemeMode, Tint};

const SEA_GLASS: Accent = Accent::Color(0x5de2dd);
const NAVY: Tint = Tint::Color(0x315b82);

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum GreyhavenProfile {
    Solid,
    MicaAlt,
    Acrylic,
}

impl GreyhavenProfile {
    pub(crate) const ALL: [Self; 3] = [Self::Solid, Self::MicaAlt, Self::Acrylic];

    const fn material(self) -> Material {
        match self {
            Self::Solid => Material::Solid,
            Self::MicaAlt => Material::MicaAlt,
            Self::Acrylic => Material::Acrylic,
        }
    }

    /// Solid is always available; glass is offered only with native material support.
    pub(crate) const fn available(self, native_glass: bool) -> bool {
        matches!(self, Self::Solid) || native_glass
    }

    /// Nothing is applied by merely opening Appearance. On explicit choice, the existing
    /// store saves these fields in one update; unavailable glass falls back to Solid.
    pub(crate) fn apply(self, settings: &mut Settings, native_glass: bool) {
        settings.theme = ThemeMode::Dark;
        settings.dark_shade = DarkShade::Black;
        settings.accent = SEA_GLASS;
        settings.tint = NAVY;
        settings.material = if self.available(native_glass) {
            self.material()
        } else {
            Material::Solid
        };
        // Clear the background *selection*, not the image file. No wallpaper or other files
        // are deleted; background opacity and every unrelated setting are preserved.
        settings.background_image = None;
    }

    /// Derive the displayed selection from settings instead of persisting a second state.
    /// Manual changes to the theme's fields naturally become Custom.
    pub(crate) fn current(settings: &Settings, native_glass: bool) -> Option<Self> {
        if settings.theme != ThemeMode::Dark
            || settings.dark_shade != DarkShade::Black
            || settings.accent != SEA_GLASS
            || settings.tint != NAVY
            || settings.background_image.is_some()
        {
            return None;
        }
        Self::ALL
            .into_iter()
            .find(|p| p.available(native_glass) && settings.material == p.material())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::{Path, PathBuf};

    #[test]
    fn only_explicit_appearance_fields_change() {
        let original = Settings {
            theme: ThemeMode::Light,
            dark_shade: DarkShade::Gray,
            accent: Accent::Windows,
            tint: Tint::Paper,
            background_image: Some(PathBuf::from("synthetic-wallpaper.png")),
            background_opacity: 47,
            show_extensions: false,
            open_folders_in_arke: false,
            pinned: vec![PathBuf::from("synthetic-favorite")],
            ..Settings::default()
        };
        assert_eq!(GreyhavenProfile::current(&original, true), None);
        for profile in GreyhavenProfile::ALL {
            let mut actual = original.clone();
            profile.apply(&mut actual, true);
            let mut expected = original.clone();
            expected.theme = ThemeMode::Dark;
            expected.dark_shade = DarkShade::Black;
            expected.accent = Accent::Color(0x5de2dd);
            expected.tint = Tint::Color(0x315b82);
            expected.material = profile.material();
            expected.background_image = None;
            assert_eq!(actual, expected);
            assert_eq!(GreyhavenProfile::current(&actual, true), Some(profile));
            actual.tint = Tint::None;
            assert_eq!(GreyhavenProfile::current(&actual, true), None);
        }
    }

    #[test]
    fn no_native_glass_uses_solid() {
        for profile in GreyhavenProfile::ALL {
            let mut settings = Settings::default();
            profile.apply(&mut settings, false);
            assert_eq!(settings.material, Material::Solid);
            assert_eq!(
                GreyhavenProfile::current(&settings, false),
                Some(GreyhavenProfile::Solid)
            );
        }
    }

    #[test]
    fn profile_values_round_trip_as_existing_settings() {
        let profile_manifest: serde_json::Value = serde_json::from_str(include_str!(
            "../../../../tools/greyhaven-theme/profiles.json"
        ))
        .unwrap();
        for (profile, name) in [
            (GreyhavenProfile::Solid, "solid"),
            (GreyhavenProfile::MicaAlt, "mica-alt"),
            (GreyhavenProfile::Acrylic, "acrylic"),
        ] {
            let mut settings = Settings::default();
            profile.apply(&mut settings, true);
            let mut value = serde_json::to_value(&settings).unwrap();
            super::super::downgrade_material(&mut value);
            for (key, expected) in profile_manifest["base"].as_object().unwrap() {
                assert_eq!(&value[key], expected, "manifest base {key}");
            }
            for (key, expected) in profile_manifest["materials"][name].as_object().unwrap() {
                assert_eq!(&value[key], expected, "manifest material {key}");
            }
            if name != "acrylic" {
                assert!(value.get("backdrop").is_none());
            }
            let bytes = serde_json::to_vec(&value).unwrap();
            let read = super::super::parse_settings(&bytes, Path::new("settings.json")).unwrap();
            assert_eq!(GreyhavenProfile::current(&read, true), Some(profile));
        }
    }
}
