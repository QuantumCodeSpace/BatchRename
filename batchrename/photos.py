"""Read the camera's wall time without changing the image or its time zone."""

from datetime import datetime
from functools import lru_cache
from struct import error as StructError

from PIL import ExifTags, Image


@lru_cache(maxsize=2048)
def taken_at(source):
    # Source includes the file signature, so a re-import after modification
    # cannot reuse the previous metadata.
    try:
        with Image.open(source.path, formats=("JPEG", "TIFF", "PNG", "WEBP")) as image:
            if image.format == "PNG" and "exif" not in image.info:
                # Pillow would otherwise decode all pixels looking for trailing chunks.
                return None
            exif = image.getexif()
            tag = ExifTags.Base.DateTimeOriginal
            for value in (exif.get_ifd(ExifTags.IFD.Exif).get(tag), exif.get(tag)):
                if isinstance(value, bytes):
                    value = value.decode("ascii", errors="replace")
                if isinstance(value, str):
                    try:
                        return datetime.strptime(
                            value.strip(" \0"), "%Y:%m:%d %H:%M:%S"
                        )
                    except ValueError:
                        continue
    except (
        OSError,
        ValueError,
        SyntaxError,
        TypeError,
        LookupError,
        OverflowError,
        StructError,
        Image.DecompressionBombError,
    ):
        # Unrecognized files and damaged metadata use the modification time.
        pass
    return None
