from contextlib import redirect_stderr
import errno
import io
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from letterpress import scan
from pypdf import PdfWriter

def check(path,message):
    with redirect_stderr(io.StringIO()) as log:
        try:
            scan(path)
        except ValueError as exc:
            assert message in str(exc),exc
        else:
            raise AssertionError(path)
    assert log.getvalue().strip() in ('','Scanning 1/1'),log.getvalue()

with TemporaryDirectory() as folder:
    root=Path(folder)
    check(root,'folder')
    pdf=root/'sample.pdf'
    pdf.write_bytes(b'bad header')
    check(pdf,'fresh copy')
    w=PdfWriter()
    w.add_blank_page(150,180)
    w.write(pdf)
    original=pdf.read_bytes()
    with patch('document.os.link',side_effect=OSError(errno.ENOTSUP,'unsupported')):
        check(pdf,'Copy the PDF to your Desktop')
    assert list(root.iterdir())==[pdf] and pdf.read_bytes()==original
print('Passed input error and failed save checks')
