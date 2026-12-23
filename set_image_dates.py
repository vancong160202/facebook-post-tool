"""Set chronological image metadata without re-encoding image pixels."""

from __future__ import annotations

import argparse
import datetime as dt
import os
import struct
import zlib
from pathlib import Path


IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png"}


def tiff_metadata(moment: dt.datetime) -> bytes:
    """Build a small TIFF payload containing common photo-date EXIF tags."""
    value = moment.strftime("%Y:%m:%d %H:%M:%S").encode("ascii") + b"\0"
    if len(value) != 20:
        raise ValueError("EXIF date must be 20 bytes")

    ifd0_offset = 8
    ifd0_size = 2 + 2 * 12 + 4
    datetime_offset = ifd0_offset + ifd0_size
    exif_ifd_offset = datetime_offset + len(value)
    exif_ifd_size = 2 + 2 * 12 + 4
    original_offset = exif_ifd_offset + exif_ifd_size
    digitized_offset = original_offset + len(value)

    header = b"II" + struct.pack("<HI", 42, ifd0_offset)
    ifd0 = struct.pack("<H", 2)
    ifd0 += struct.pack("<HHI I", 0x0132, 2, len(value), datetime_offset)
    ifd0 += struct.pack("<HHI I", 0x8769, 4, 1, exif_ifd_offset)
    ifd0 += struct.pack("<I", 0)
    exif_ifd = struct.pack("<H", 2)
    exif_ifd += struct.pack("<HHI I", 0x9003, 2, len(value), original_offset)
    exif_ifd += struct.pack("<HHI I", 0x9004, 2, len(value), digitized_offset)
    exif_ifd += struct.pack("<I", 0)
    return header + ifd0 + value + exif_ifd + value + value


def jpeg_with_exif(data: bytes, tiff: bytes) -> bytes:
    if not data.startswith(b"\xff\xd8"):
        raise ValueError("not a JPEG file")
    segment = b"\xff\xe1" + struct.pack(">H", len(tiff) + 8) + b"Exif\0\0" + tiff
    out = bytearray(data[:2])
    out.extend(segment)
    pos = 2
    while pos < len(data):
        start = pos
        if data[pos] != 0xFF:
            raise ValueError("invalid JPEG marker")
        while pos < len(data) and data[pos] == 0xFF:
            pos += 1
        if pos >= len(data):
            raise ValueError("truncated JPEG marker")
        marker = data[pos]
        pos += 1
        if marker in {0xD8, 0xD9, 0x01} or 0xD0 <= marker <= 0xD7:
            out.extend(data[start:pos])
            continue
        if marker == 0xDA:  # Start of scan: remaining bytes are compressed image data.
            out.extend(data[start:])
            return bytes(out)
        if pos + 2 > len(data):
            raise ValueError("truncated JPEG segment")
        length = struct.unpack(">H", data[pos : pos + 2])[0]
        end = pos + length
        if length < 2 or end > len(data):
            raise ValueError("invalid JPEG segment length")
        payload = data[pos + 2 : end]
        if marker == 0xE1 and payload.startswith(b"Exif\0\0"):
            pass  # Replace an existing EXIF block with the new one.
        else:
            out.extend(data[start:end])
        pos = end
    return bytes(out)


def png_with_exif(data: bytes, tiff: bytes) -> bytes:
    signature = b"\x89PNG\r\n\x1a\n"
    if not data.startswith(signature):
        raise ValueError("not a PNG file")

    def chunk(kind: bytes, payload: bytes) -> bytes:
        body = kind + payload
        return struct.pack(">I", len(payload)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    out = bytearray(signature)
    pos = len(signature)
    inserted = False
    while pos < len(data):
        if pos + 12 > len(data):
            raise ValueError("truncated PNG chunk")
        length = struct.unpack(">I", data[pos : pos + 4])[0]
        end = pos + 12 + length
        if end > len(data):
            raise ValueError("invalid PNG chunk length")
        kind = data[pos + 4 : pos + 8]
        whole = data[pos:end]
        if kind == b"eXIf":
            pass  # Replace any existing EXIF chunk.
        else:
            out.extend(whole)
        if kind == b"IHDR" and not inserted:
            out.extend(chunk(b"eXIf", tiff))
            inserted = True
        pos = end
    if not inserted:
        raise ValueError("PNG has no IHDR chunk")
    return bytes(out)


def ordered_images(folder: Path) -> list[Path]:
    images = [path for path in folder.iterdir() if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS]
    return sorted(images, key=lambda path: int(path.stem))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--start", default="2020-01-01 12:00:00")
    args = parser.parse_args()

    folder = args.folder
    images = ordered_images(folder)
    numbers = [int(path.stem) for path in images]
    if not numbers or numbers != list(range(numbers[0], numbers[0] + len(numbers))):
        raise SystemExit("Expected a continuous numeric filename sequence; no files were changed.")
    start = dt.datetime.strptime(args.start, "%Y-%m-%d %H:%M:%S")

    for index, path in enumerate(images):
        moment = start + dt.timedelta(minutes=index)
        data = path.read_bytes()
        tiff = tiff_metadata(moment)
        if path.suffix.lower() in {".jpg", ".jpeg"}:
            updated = jpeg_with_exif(data, tiff)
        else:
            updated = png_with_exif(data, tiff)
        temp = path.with_name(path.name + ".exif-tmp")
        temp.write_bytes(updated)
        os.replace(temp, path)
        timestamp = moment.timestamp()
        os.utime(path, (timestamp, timestamp))
        print(f"{path.name}: {moment:%Y:%m:%d %H:%M:%S}")


if __name__ == "__main__":
    main()
