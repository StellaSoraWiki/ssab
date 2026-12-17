# SPDX-License-Identifier: CC0-1.0

"""Silhouette counterpart matching tests."""

from pathlib import Path
import tempfile
import unittest

from PIL import Image, ImageDraw

from pipelines.stickers import silhouette


def _sticker(path, size, box, color, shape="ellipse"):
    """Write one synthetic sticker: a shape on transparency."""
    image = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    getattr(draw, shape)(box, fill=(*color, 255))
    image.save(path)
    return path


class SilhouetteMatchTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        root = Path(self.directory.name)
        # English stickers fill a large canvas; counterparts
        # carry the same art smaller, with margins, shuffled
        self.en = [
            _sticker(root / "en1.png", (400, 400),
                     (10, 40, 390, 390), (220, 60, 60)),
            _sticker(root / "en2.png", (400, 400),
                     (60, 10, 340, 390), (60, 60, 220),
                     shape="rectangle"),
            _sticker(root / "en3.png", (400, 400),
                     (30, 90, 370, 330), (60, 200, 90),
                     shape="polygon"),
        ]
        # Polygon needs a point list, redraw it properly
        image = Image.new("RGBA", (400, 400), (0, 0, 0, 0))
        ImageDraw.Draw(image).polygon(
            [(200, 30), (380, 370), (20, 370)], fill=(60, 200, 90, 255)
        )
        image.save(self.en[2])
        self.counterparts = [
            _sticker(root / "cp2.png", (160, 160),
                     (45, 25, 115, 140), (60, 60, 220),
                     shape="rectangle"),
            _sticker(root / "cp3.png", (160, 160),
                     (20, 20, 140, 140), (60, 200, 90),
                     shape="polygon"),
            _sticker(root / "cp1.png", (160, 160),
                     (25, 35, 140, 145), (220, 60, 60)),
        ]
        image = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
        ImageDraw.Draw(image).polygon(
            [(80, 25), (140, 140), (20, 140)], fill=(60, 200, 90, 255)
        )
        image.save(self.counterparts[1])

    def test_reframed_shuffled_counterparts_pair_by_artwork(self):
        matches, exceptions = silhouette.match_silhouettes(
            self.en, self.counterparts
        )
        self.assertEqual(exceptions, [])
        self.assertEqual(
            {en: match["index"] for en, match in matches.items()},
            {0: 2, 1: 0, 2: 1},
        )
        for match in matches.values():
            self.assertEqual(match["method"], "silhouette")
            self.assertGreater(match["iou"], 0.8)

    def test_order_does_not_change_pairing(self):
        forward, _ = silhouette.match_silhouettes(
            self.en, self.counterparts
        )
        reversed_files = list(reversed(self.counterparts))
        backward, exceptions = silhouette.match_silhouettes(
            self.en, reversed_files
        )
        self.assertEqual(exceptions, [])
        for en_index, match in forward.items():
            paired = self.counterparts[match["index"]]
            self.assertEqual(
                reversed_files[backward[en_index]["index"]], paired
            )

    def test_ambiguous_near_duplicates_exception_out(self):
        root = Path(self.directory.name)
        twin = _sticker(root / "twin.png", (400, 400),
                        (12, 42, 388, 388), (220, 60, 60))
        matches, exceptions = silhouette.match_silhouettes(
            [self.en[0], twin], [self.counterparts[2]]
        )
        self.assertEqual(matches, {})
        self.assertEqual(len(exceptions), 1)
        self.assertIn("ambiguous", exceptions[0])

    def test_unrelated_artwork_exceptions_out(self):
        root = Path(self.directory.name)
        other = _sticker(root / "other.png", (160, 160),
                         (10, 70, 150, 90), (240, 220, 40),
                         shape="rectangle")
        matches, exceptions = silhouette.match_silhouettes(
            self.en, [other]
        )
        self.assertEqual(matches, {})
        self.assertEqual(len(exceptions), 1)

    def test_one_to_one_conflict_exceptions_out(self):
        root = Path(self.directory.name)
        copy = _sticker(root / "cp1-copy.png", (160, 160),
                        (25, 35, 140, 145), (220, 60, 60))
        matches, exceptions = silhouette.match_silhouettes(
            self.en, [self.counterparts[2], copy]
        )
        self.assertEqual(len(matches), 1)
        self.assertEqual(len(exceptions), 1)
        self.assertIn("already claimed", exceptions[0])


if __name__ == "__main__":
    unittest.main()
