import base64
import io
import re
import sqlite3
from PIL import Image, ImageOps

MAX_IMAGE_BYTES = 20_000_000
MAX_PIXELS = 8_000_000
MAX_PREVIEW_BYTES = 30 * 1024
PREVIEW_TTL = 600
KEY = re.compile(r"[A-Za-z0-9:_-]{1,256}\Z")


def make_preview(data):
    if type(data) is not bytes or not 0 < len(data) <= MAX_IMAGE_BYTES:
        raise ValueError("image_size")
    with Image.open(io.BytesIO(data), formats=["PNG", "JPEG"]) as handle:
        if not 0 < handle.width * handle.height <= (50_000_000 if handle.format=="JPEG" else MAX_PIXELS) or getattr(handle, "n_frames", 1) != 1:
            raise ValueError("image_dimensions")
        handle.verify()
    with Image.open(io.BytesIO(data), formats=["PNG", "JPEG"]) as handle:
        if handle.format == "JPEG":
            handle.draft("RGB", (768, 768))
        handle.load()
        if handle.mode in ("RGBA","LA") and max(handle.size)>1536:
            # Avoid Pillow allocating a second full-resolution premultiplied alpha buffer.
            ratio=1536/max(handle.size)
            handle=handle.resize(tuple(max(1,round(n*ratio)) for n in handle.size),Image.Resampling.NEAREST)
        handle.thumbnail((768, 768),Image.Resampling.LANCZOS)
        thumb = ImageOps.exif_transpose(handle)
        if thumb.mode in ("P", "LA", "RGBA") or "transparency" in thumb.info:
            rgba = thumb.convert("RGBA")
            flattened = Image.new("RGB", rgba.size, "white")
            flattened.paste(rgba, mask=rgba.getchannel("A"))
        else:
            flattened = thumb.convert("RGB")
        clean = Image.new("RGB", flattened.size)
        clean.paste(flattened)
        for edge in (768, 640, 512, 384, 256):
            clean.thumbnail((edge, edge), Image.Resampling.LANCZOS)
            for quality in (86, 72, 58, 45):
                stream = io.BytesIO()
                clean.save(stream, "JPEG", quality=quality)
                if stream.tell() <= MAX_PREVIEW_BYTES:
                    return stream.getvalue()
        raise ValueError("preview_size")

if __name__ == "__main__":
    import resource,sys
    resource.setrlimit(resource.RLIMIT_AS,(105*1024*1024,)*2)
    sys.stdout.buffer.write(make_preview(sys.stdin.buffer.read(MAX_IMAGE_BYTES+1)))
