"""Check the physical pitch, angle and ink coverage of a uniform tint."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

from PIL import ImageChops, ImageStat
import pypdfium2 as pdf
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from engine import render


def difference(image, dx, dy):
    shifted = ImageChops.offset(image, dx, dy)
    delta = ImageChops.difference(image, shifted)
    return ImageStat.Stat(delta.crop((10, 10, image.width-10, image.height-10))).mean[0]/255


with TemporaryDirectory() as folder:
    path = Path(folder)/'tint.pdf'
    doc = PdfWriter()
    page = doc.add_blank_page(180, 180)
    stream = DecodedStreamObject()
    stream.set_data(b'.5 g 0 0 180 180 re f')
    page[NameObject('/Contents')] = doc._add_object(stream)
    doc.write(path)
    with pdf.PdfDocument(path) as source:
        for dpi in (324, 432):
            image = render(source[0], 1, dpi=dpi)
            center = image.crop((dpi, dpi, 2*dpi, 2*dpi))
            assert .48 < 1-ImageStat.Stat(center).mean[0]/255 < .56
            # Adjacent dots lie one screen period apart on either diagonal.
            pitch = round(dpi/(75*2**.5))
            for direction in (-1, 1):
                errors = [difference(center, d, direction*d) for d in range(1, 6)]
                assert errors.index(min(errors))+1 == pitch, (dpi, errors)
                assert min(errors) < .24, errors
            assert difference(center, pitch, 0) > .7
print('Passed 75 lpi screen angle, pitch and ink coverage checks')
