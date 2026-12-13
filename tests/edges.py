from pathlib import Path
import sys
from tempfile import TemporaryDirectory
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from document import process
from pypdf import PdfWriter,PdfReader
from pypdf.generic import DictionaryObject as D, NameObject as N, DecodedStreamObject, RectangleObject
import pypdfium2 as pdf

with TemporaryDirectory() as d:
    root=Path(d)
    source,output=root/'typeset.pdf',root/'printed.pdf'
    doc=PdfWriter()
    for rotation in (0,90,180,270):
        page=doc.add_blank_page(320,220)
        page.cropbox=RectangleObject((30,20,300,190))
        page.rotate(rotation)
        stream=DecodedStreamObject()
        stream.set_data(b'0 g 70 100 52 34 re f .45 g 180 62 36 38 re f BT /F1 12 Tf 70 148 Td (Ink on paper) Tj ET')
        font=D({N('/Type'):N('/Font'),N('/Subtype'):N('/Type1'),N('/BaseFont'):N('/Helvetica')})
        page[N('/Resources')]=D({N('/Font'):D({N('/F1'):doc._add_object(font)})})
        page[N('/Contents')]=doc._add_object(stream)
    doc.add_blank_page(130,190)
    doc.write(source)
    initial=source.read_bytes()
    progress=[]
    try:
        process(source,output,progress=lambda i,n:progress.append(i),cancelled=lambda:len(progress)>0)
    except InterruptedError:
        assert not output.exists() and progress==[1]
    else:
        raise AssertionError('Cancellation failed')
    process(source,output)
    for old,new,err in [(source,source,FileExistsError),(source,output,FileExistsError),
                        (output,root/'again.pdf',ValueError)]:
        try:
            process(old,new)
        except err:
            pass
        else:
            raise AssertionError('Expected refusal')
    assert source.read_bytes()==initial
    with pdf.PdfDocument(source) as a,pdf.PdfDocument(output) as b:
        for i in range(4):
            def ink(doc):
                p=doc[i]
                assert 'Ink on paper' in p.get_textpage().get_text_range()
                bm=p.render(scale=1,grayscale=True)
                im=bm.to_pil().copy()
                bm.close()
                return {(x,y) for x in range(15,im.width-15) for y in range(15,im.height-15) if im.getpixel((x,y))<40}
            x,y=ink(a),ink(b)
            assert len(x&y)/len(x)>.90, i
    assert len(PdfReader(output).pages)==5
    print('Passed clipped and rotated pages, blank page, overwrite and cancellation checks')
