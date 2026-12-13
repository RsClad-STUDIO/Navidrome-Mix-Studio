import unittest

from engine.mix_generator import MixGenerator
from models.mix_preset import MixPreset


class PresetResolutionTests(unittest.TestCase):
    def test_generator_uses_saved_preset_defaults_when_call_options_are_omitted(self):
        preset = MixPreset(
            name="Favorites Mix",
            limit=30,
            album_diversity="High",
            artist_diversity="Low",
            suppress_instrumental=False,
            suppress_live=True,
            suppress_remix=True,
            suppress_demo=True,
            suppress_acoustic=True,
        )

        class Presets:
            @staticmethod
            def get(name):
                return preset if name == preset.name else None

        generator = MixGenerator(preset_service=Presets())
        limit, config = generator._resolve_preset_config(
            "Favorites Mix",
            None,
            {},
        )

        self.assertEqual(limit, 30)
        self.assertEqual(
            config,
            {
                "suppress_instrumental": False,
                "suppress_live": True,
                "suppress_remix": True,
                "suppress_demo": True,
                "suppress_acoustic": True,
                "album_level": "High",
                "artist_level": "Low",
            },
        )

    def test_explicit_call_options_override_saved_preset_defaults(self):
        preset = MixPreset(
            name="Daily Mix",
            limit=25,
            album_diversity="High",
            artist_diversity="High",
            suppress_live=True,
        )

        class Presets:
            @staticmethod
            def get(_name):
                return preset

        generator = MixGenerator(preset_service=Presets())
        limit, config = generator._resolve_preset_config(
            "Daily Mix",
            12,
            {"suppress_live": False, "album_level": "Low"},
        )

        self.assertEqual(limit, 12)
        self.assertFalse(config["suppress_live"])
        self.assertEqual(config["album_level"], "Low")
        self.assertEqual(config["artist_level"], "High")

    def test_missing_preset_service_keeps_safe_defaults(self):
        generator = MixGenerator()
        limit, config = generator._resolve_preset_config(
            "Daily Mix",
            None,
            {},
        )

        self.assertEqual(limit, 25)
        self.assertTrue(config["suppress_instrumental"])
        self.assertFalse(config["suppress_live"])
        self.assertEqual(config["album_level"], "Normal")
        self.assertEqual(config["artist_level"], "Normal")


if __name__ == "__main__":
    unittest.main()
