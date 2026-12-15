#!/usr/bin/env python3
"""Build an offline local-install ZIP from one committed VLP-UtS tree."""
from argparse import ArgumentParser
import hashlib
from pathlib import Path, PurePosixPath
import re
import struct
import subprocess
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo
import zlib

SLUG = "VLP-UtS-Test-Local"
DISPLAY_NAME = "VLP-UtS - Local Compatibility Test"
ARCHIVE_NAME = "VLP-UtS-test.zip"
LEGACY_SCRIPTS = {
    "common/on_actions/VRPUtS_initiate",
    "events/VRPUtS_events_00_initialize",
}
THUMB = "thumbnail.png"
PORTRAIT_PREFIX = "gfx/models/portraits/"
REGULAR = {"100644", "100755"}
MAX_BLOB = 1024 * 1024
MAX_ARCHIVE_INPUT = 16 * 1024 * 1024
EPOCH = (1980, 1, 1, 0, 0, 0)
SAFE_COMPONENT = re.compile(r"[A-Za-z0-9._-]+\Z")
WINDOWS_DEVICE = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])\Z", re.I)


def git(repo, *args):
    result = subprocess.run(
        ("git", "-C", str(repo), *args),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )
    if result.returncode:
        raise ValueError(result.stderr.decode("utf-8", "replace").strip())
    return result.stdout


def safe_path(name):
    parts = name.split("/")
    if len(name) > 200 or any(
        not SAFE_COMPONENT.fullmatch(part)
        or part.startswith(".")
        or part.endswith(".")
        or WINDOWS_DEVICE.fullmatch(part.split(".", 1)[0])
        for part in parts
    ):
        raise ValueError(f"Unsafe archive path: {name!r}")
    return name


def read_tree(repo, revision):
    commit = git(repo, "rev-parse", "--verify", "--end-of-options", revision + "^{commit}").decode().strip()
    entries = {}
    for row in git(repo, "ls-tree", "-r", "-z", commit).split(b"\0"):
        if not row:
            continue
        metadata, name = row.split(b"\t", 1)
        mode, kind, object_id = metadata.decode("ascii").split(" ")
        name = name.decode("utf-8", "strict")
        entries[name] = mode, kind, object_id
    return commit, entries


def allow_script(name):
    if name in LEGACY_SCRIPTS:
        return True
    if name.startswith(("common/", "events/", "gfx/portraits/")):
        return name.endswith(".txt")
    return name.startswith("localisation/") and name.endswith(".yml")


def text_blob(repo, record, name):
    mode, kind, object_id = record
    if kind != "blob" or mode not in REGULAR:
        raise ValueError(f"Only regular files may be packaged: {name}")
    if int(git(repo, "cat-file", "-s", object_id)) > MAX_BLOB:
        raise ValueError(f"Script or credits exceeds size limit: {name}")
    data = git(repo, "cat-file", "blob", object_id)
    data.decode("utf-8-sig")
    if b"\x00" in data:
        raise ValueError(f"Not a text file: {name}")
    return data


def metadata(source, short_sha):
    # Do not silently drop new dependencies, replace_path, or other load-affecting fields.
    allowed = {"name", "picture", "remote_file_id", "supported_version", "tags", "version"}
    source = source.decode("utf-8-sig")
    rows = re.findall(r"(?m)^\s*([A-Za-z_][A-Za-z_0-9]*)\s*=", source)
    if set(rows) - allowed or len(rows) != len(set(rows)):
        raise ValueError("Unrecognized or duplicate descriptor fields; review packaging explicitly.")
    version = re.search(r'(?m)^\s*version\s*=\s*"([A-Za-z0-9 .*/+_-]{1,80})"', source)
    supported = re.search(r'(?m)^\s*supported_version\s*=\s*"(v?\d+(?:\.\d+)+(?:\.\*)?)"', source)
    if not version or not supported:
        raise ValueError("Unable to preserve source version/support metadata safely.")
    return (
        f'name="{DISPLAY_NAME}"\n'
        f'version="{version[1]} / test {short_sha}"\n'
        f'supported_version="{supported[1]}"\n'
        f'picture="{THUMB}"\n'
        'tags={\n\t"Leaders"\n\t"Gameplay"\n}\n'
    ).encode("utf-8")


def texture_references(name, data):
    # Remove comments only outside quoted strings; commented-out assets are not packaged.
    text = re.sub(
        r'"(?:\\.|[^"\\])*"|\#[^\n]*',
        lambda hit: hit[0] if hit[0].startswith('"') else "",
        data.decode("utf-8-sig"),
    )
    refs = set()
    for hit in re.finditer(r'\btexturefile\s*=\s*(?:"([^"\n]*)"|([^\s{}]+))', text):
        texture = hit[1] or hit[2]
        if not texture or not texture.startswith(PORTRAIT_PREFIX) or not texture.endswith(".dds"):
            raise ValueError(f"Unsupported portrait texture in {name}: {texture!r}")
        refs.add(safe_path(texture))
    return refs


def neutral_rgba(size, key):
    """Original geometric placeholder, independent of all source-image bytes."""
    accent = hashlib.sha256(key.encode("utf-8")).digest()
    r, g, b = (105 + accent[0] % 80, 145 + accent[1] % 65, 170 + accent[2] % 65)
    colors = [(0, 0, 0, 0), (24, 34, 46, 255), (r, g, b, 255),
              (45, 58, 76, 255), (195, 213, 223, 255)]
    palette = [bytes(color) for color in colors]
    result = bytearray()
    for y in range(size):
        v = (y + 0.5) / size
        for x in range(size):
            u = (x + 0.5) / size
            radius = ((u - 0.5) ** 2 + (v - 0.5) ** 2) ** 0.5
            if radius > 0.46:
                color = 0
            elif radius > 0.443:
                color = 2
            elif radius > 0.405:
                color = 3
            elif ((u - 0.5) ** 2 + (v - 0.36) ** 2) < 0.102 ** 2:
                color = 4
            elif (0.52 < v < 0.72) and (
                ((u - 0.5) / 0.24) ** 2 + ((v - 0.73) / 0.23) ** 2 < 1
            ):
                color = 2
            elif 0.23 < u < 0.77 and 0.74 < v < 0.765:
                color = 3
            else:
                color = 1
            result.extend(palette[color])
    return result


def neutral_dds(key):
    """128px legacy BGRA DDS with the full 8-level mip chain."""
    size = 128
    mip_sizes = [size >> level for level in range(8)]
    dds = bytearray(b"DDS " + struct.pack(
        "<31I",
        124, 0x2100F, size, size, size * 4, 0, len(mip_sizes),
        *([0] * 11),
        32, 0x41, 0, 32, 0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000,
        0x00401008, 0, 0, 0, 0,
    ))
    for mip in mip_sizes:
        pixels = neutral_rgba(mip, key)
        pixels[0::4], pixels[2::4] = pixels[2::4], pixels[0::4]
        dds.extend(pixels)
    return bytes(dds)


def neutral_png():
    size = 256
    image = neutral_rgba(size, SLUG)
    stride = 4 * size
    rows = b''.join(b"\0" + image[i:i+stride] for i in range(0, len(image), stride))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, level=9)) + chunk(b"IEND", b""))


def instructions(commit, supported):
    return rf"""VLP-UtS / ローカル検証版
Source commit: {commit}
ランチャー対応表記（元の descriptor.mod から継承）: {supported}
元のポートレートとサムネイルは同梱していません。簡易画像で置き換えています。
既存のWorkshop版とは別のID・フォルダです。テスト用プレイセットで、この版だけを有効にしてください。

1. Stellaris を終了します。ゲームのユーザーデータ側の mod フォルダーに、このZIPの中身を展開します。
   Windows: Documents\Paradox Interactive\Stellaris\mod
   Mac: ~/Documents/Paradox Interactive/Stellaris/mod
   Linux: ~/.local/share/Paradox Interactive/Stellaris/mod
   DocumentsがOneDrive等に移動されている場合や起動先変更をしている場合は、実際のユーザーデータ側を選んでください。
2. {SLUG}.mod と {SLUG}/descriptor.mod の位置を確認します。
   ZIP全体をさらに1階層深いフォルダーに入れないでください。
3. ランチャーの新しいプレイセットで「{DISPLAY_NAME}」だけを有効にし、
   日本語設定の新規ゲームを開始します。既存のセーブは上書きしないでください。

4.6.2での動作やロード時の互換性警告は実機で別途確認してください。
ランチャーが相対パスを解決できない場合は {SLUG}.mod（外側）の path だけを
実際の {SLUG} フォルダーの絶対パス（/ 区切り）に修正します。
同名の検証版が既にある場合はバックアップして差し替えます。Steam Workshop版は移動・削除しません。
""".encode("utf-8")


def package(repo, revision, output):
    commit, tree = read_tree(repo, revision)
    if "descriptor.mod" not in tree or "README.md" not in tree:
        raise ValueError("The chosen commit is not a recognized VLP-UtS source tree.")
    desc = metadata(text_blob(repo, tree["descriptor.mod"], "descriptor.mod"), commit[:12])
    supported = re.search(rb'supported_version="([^"]+)"', desc)[1].decode("ascii")
    members = {
        "INSTALL.txt": instructions(commit, supported),
        f"{SLUG}.mod": desc + f'path="mod/{SLUG}"\n'.encode(),
        f"{SLUG}/descriptor.mod": desc,
        f"{SLUG}/CREDITS.md": text_blob(repo, tree["README.md"], "README.md"),
        f"{SLUG}/{THUMB}": neutral_png(),
    }
    if not any(name.startswith("events/") and allow_script(name) for name in tree):
        raise ValueError("No event scripts in input commit.")
    for name, entry in tree.items():
        if not allow_script(name):
            continue
        name = safe_path(name)
        data = text_blob(repo, entry, name)
        members[f"{SLUG}/{name}"] = data
        if name.startswith("gfx/portraits/"):
            for texture in texture_references(name, data):
                record = tree.get(texture)
                if not record or record[0] not in REGULAR or record[1] != "blob":
                    raise ValueError(f"Missing or invalid source portrait reference: {texture}")
                new_name = f"{SLUG}/{texture}"
                if new_name not in members:
                    members[new_name] = neutral_dds(texture)
    if len({name.casefold() for name in members}) != len(members):
        raise ValueError("Case-insensitive archive path collision.")
    if sum(map(len, members.values())) > MAX_ARCHIVE_INPUT:
        raise ValueError("Test archive exceeds its uncompressed size limit.")

    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    # Validate before replacing an existing local artifact.
    with tempfile.NamedTemporaryFile(dir=output.parent, prefix=".test-mod-", delete=False) as partial:
        pending = Path(partial.name)
    try:
        with ZipFile(pending, "w", ZIP_DEFLATED, compresslevel=9) as z:
            for name, data in sorted(members.items()):
                safe_path(name)
                assert not PurePosixPath(name).is_absolute()
                entry = ZipInfo(name, date_time=EPOCH)
                entry.create_system = 3
                entry.external_attr = 0o100644 << 16
                z.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=9)
        with ZipFile(pending) as z:
            if z.testzip() is not None:
                raise ValueError("Archive CRC verification failed.")
        pending.replace(output)
    finally:
        pending.unlink(missing_ok=True)
    return commit, len(members), output


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--ref", default="HEAD",
                        help="Local commit/ref to package; default: HEAD (uncommitted edits are ignored)")
    parser.add_argument("--output", type=Path, default=Path("dist") / ARCHIVE_NAME)
    args = parser.parse_args()
    try:
        commit, count, path = package(args.repo, args.ref, args.output)
    except (ValueError, OSError) as error:
        parser.exit(1, f"Packaging failed: {error}\n")
    print(f"{path}: {count} files, {path.stat().st_size:,} bytes, source {commit}")


if __name__ == "__main__":
    main()
