import io

from PIL import Image

from itsumono.images import normalize_image
from tests.helpers import make_heic, make_jpeg


def test_normalize_image_applies_exif_rotation():
    jpg = make_jpeg(400, 200, exif_orientation=6)
    w, h = Image.open(io.BytesIO(normalize_image(jpg, "image/jpeg"))).size
    assert (w, h) == (200, 400)


def test_normalize_image_heic_and_downscale():
    big = make_jpeg(4032, 3024)
    assert max(Image.open(io.BytesIO(normalize_image(big, "image/jpeg"))).size) == 2000
    heic = make_heic(800, 600)
    assert Image.open(io.BytesIO(normalize_image(heic, "image/heic"))).format == "JPEG"
