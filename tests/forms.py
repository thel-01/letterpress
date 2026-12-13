from pathlib import Path
from tempfile import TemporaryDirectory
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from document import process
from pypdf import PdfReader,PdfWriter
from pypdf.generic import (ArrayObject as A, DictionaryObject as D, NameObject as N,
    TextStringObject as T, RectangleObject as R, DecodedStreamObject, NumberObject as I)
import pypdfium2 as pdf

def fixture(path):
    w=PdfWriter()
    p=w.add_blank_page(320,190)
    font=w._add_object(D({N('/Type'):N('/Font'),N('/Subtype'):N('/Type1'),N('/BaseFont'):N('/Helvetica')}))
    resources=D({N('/Font'):D({N('/F'):font})})
    fields=A()
    def appearance(data):
        obj=DecodedStreamObject()
        obj.update({N('/Subtype'):N('/Form'),N('/BBox'):R([0,0,180,30]),N('/Resources'):resources})
        obj.set_data(data)
        return w._add_object(obj)
    for y,kind,val,data in [(135,'Tx',T('Ada'),b'BT /F 20 Tf 5 5 Td (Ada) Tj ET'),
                             (85,'Btn',N('/Yes'),b'5 5 15 15 re f'),
                             (35,'Sig',D({N('/Type'):N('/Sig')}),b'4 w 5 5 m 45 23 l S')]:
        ap=appearance(data)
        if kind=='Btn':
            ap=D({N('/Yes'):ap,N('/Off'):appearance(b'')})
        obj=D({N('/Type'):N('/Annot'),N('/Subtype'):N('/Widget'),N('/FT'):N('/'+kind),
               N('/T'):T(kind),N('/V'):val,N('/Rect'):R([75,y,255,y+30]),N('/F'):I(4),
               N('/AP'):D({N('/N'):ap})})
        if kind=='Btn': obj[N('/AS')]=N('/Yes')
        fields.append(w._add_object(obj))
    link=w._add_object(D({N('/Type'):N('/Annot'),N('/Subtype'):N('/Link'),N('/Rect'):R([145,10,180,20])}))
    p[N('/Annots')]=A([*fields,link])
    w.root_object[N('/AcroForm')]=w._add_object(D({N('/Fields'):fields,N('/DR'):resources,N('/DA'):T('/F 20 Tf 0 g')}))
    w.write(path)

with TemporaryDirectory() as d:
    src,out=Path(d)/'form.pdf',Path(d)/'scan.pdf'
    fixture(src)
    original=src.read_bytes()
    process(src,out)
    assert src.read_bytes()==original
    r=PdfReader(out)
    assert '/AcroForm' not in r.root_object
    assert [a.get_object()['/Subtype'] for a in r.pages[0]['/Annots']]==['/Link']
    with pdf.PdfDocument(out) as doc:
        im=doc[0].render(scale=2,grayscale=True).to_pil().copy()
        for y in (135,85,35):
            n=sum(im.crop((140,2*(155-y),300,2*(195-y))).histogram()[:128])
            assert n>80
print('Passed form flattening and link checks')
