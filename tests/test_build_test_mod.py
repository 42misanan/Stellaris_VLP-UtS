from pathlib import Path
import hashlib
import struct
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from build_test_mod import SLUG, neutral_dds, neutral_png, package, safe_path

PORTRAIT_SOURCE = b"THIRD-PARTY-PORTRAIT-BYTES"


class PackageTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.repo = self.root / "source"
        self.repo.mkdir()
        self.git("init", "--quiet")
        self.git("config", "user.name", "Packaging test")
        self.git("config", "user.email", "packaging-test@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.write("README.md", b"Sample source asset credit.\n")
        self.write("descriptor.mod",
                   b'name="Production ID"\nversion="1.2"\nsupported_version="v4.3.*"\nremote_file_id="12345"')
        self.write("events/sample.txt", b"# left unchanged\n")
        self.write("gfx/portraits/portraits/sample.txt",
                   b'portrait = { texturefile = "gfx/models/portraits/example.dds" }\n'
                   b'# ignored = { texturefile = "gfx/models/portraits/unused.dds" }\n')
        self.write("gfx/models/portraits/example.dds", PORTRAIT_SOURCE)
        self.write("gfx/models/portraits/unused.dds", PORTRAIT_SOURCE)
        self.write("thumbnail.png", b"THIRD-PARTY-LAUNCHER-IMAGE")
        self.write("gfx/random.jpg", b"THIRD-PARTY-OTHER-IMAGE")
        self.write("settings.local", b"NOT AN ASSET")
        self.commit()

    def git(self, *args):
        return subprocess.check_output(("git", "-C", str(self.repo), *args), stderr=subprocess.PIPE)

    def write(self, name, data):
        path = self.repo / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data)

    def commit(self):
        self.git("add", ".")
        self.git("commit", "--quiet", "-m", "Test fixture")

    def build(self, name):
        file = self.root / name
        package(self.repo, "HEAD", file)
        return file

    def test_install_shape_no_source_images_reproducible_clean_commit(self):
        # Neither dirty tracked texts nor untracked content ever enter the ZIP.
        self.write("events/sample.txt", b"wrong uncommitted content")
        self.write("events/new.txt", b"wrong untracked content")
        one = self.build("one.zip")
        two = self.build("two.zip")
        self.assertEqual(hashlib.sha256(one.read_bytes()).digest(),
                         hashlib.sha256(two.read_bytes()).digest())
        with ZipFile(one) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(set(z.namelist()), {
                "INSTALL.txt", f"{SLUG}.mod", f"{SLUG}/descriptor.mod",
                f"{SLUG}/events/sample.txt", f"{SLUG}/CREDITS.md",
                f"{SLUG}/gfx/portraits/portraits/sample.txt",
                f"{SLUG}/gfx/models/portraits/example.dds", f"{SLUG}/thumbnail.png",
            })
            internal = z.read(f"{SLUG}/descriptor.mod")
            external = z.read(f"{SLUG}.mod")
            self.assertEqual(external, internal + f'path="mod/{SLUG}"\n'.encode())
            self.assertNotIn(b"remote_file_id", external)
            self.assertIn(b'supported_version="v4.3.*"', internal)
            self.assertEqual(z.read(f"{SLUG}/events/sample.txt"), b"# left unchanged\n")
            self.assertEqual(z.read(f"{SLUG}/CREDITS.md"), b"Sample source asset credit.\n")
            self.assertEqual(z.read(f"{SLUG}/gfx/models/portraits/example.dds"),
                             neutral_dds("gfx/models/portraits/example.dds"))
            self.assertEqual(z.read(f"{SLUG}/thumbnail.png"), neutral_png())
            for member in z.namelist():
                self.assertNotIn(b"THIRD-PARTY", z.read(member))

    def test_dds_and_png_dimensions_and_mips(self):
        dds = neutral_dds("test")
        self.assertEqual(dds[:4], b"DDS ")
        header = struct.unpack("<31I", dds[4:128])
        self.assertEqual(header[:7], (124, 0x2100F, 128, 128, 512, 0, 8))
        self.assertEqual(len(dds), 128 + 4 * sum((128 >> m) ** 2 for m in range(8)))
        png = neutral_png()
        self.assertEqual(png[:16], b"\x89PNG\r\n\x1a\n\0\0\0\x0dIHDR")
        self.assertEqual(struct.unpack(">II", png[16:24]), (256, 256))

    def test_unsafe_relpaths_and_missing_source_image_fail_closed(self):
        for name in ("../x", "/b", "events/NUL.txt", "events/a\\b.txt", "events/out."):
            with self.subTest(name=name), self.assertRaises(ValueError):
                safe_path(name)
        self.write("gfx/portraits/portraits/sample.txt",
                   b'portrait = { texturefile = "gfx/models/portraits/missing.dds" }\n')
        self.commit()
        self.assertRaisesRegex(ValueError, "Missing or invalid source portrait", self.build, "bad.zip")

    def test_unknown_metadata_fields_fail_closed(self):
        path = self.repo / "descriptor.mod"
        path.write_bytes(path.read_bytes() + b'\nreplace_path="events"\n')
        self.commit()
        self.assertRaisesRegex(ValueError, "Unrecognized", self.build, "bad.zip")


if __name__ == "__main__":
    unittest.main()
