import errno
from io import BytesIO
import os
import re
from pathlib import Path
import tempfile
import zlib

from PIL import Image, ImageOps
import pypdfium2 as pdfium
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (ArrayObject, ContentStream, DecodedStreamObject,
                           DictionaryObject as Dict, FloatObject, NameObject as N,
                           NumberObject as Int, RectangleObject)
from engine import point, render


def plate(image):
    w,h = image.size
    image = image.convert('1',dither=Image.Dither.NONE)
    raw = zlib.compress(image.tobytes(), 5)
    buffer = BytesIO()
    # libtiff encodes zero runs as white. PDF's default fax polarity decodes
    # the white runs as one. Invert the input once to match that convention.
    ImageOps.invert(image).save(buffer,format='TIFF',compression='group4',
                                strip_size=1<<28)
    obj = DecodedStreamObject()
    obj.update({N('/Type'):N('/XObject'), N('/Subtype'):N('/Image'),
                N('/ColorSpace'):N('/DeviceGray'), N('/BitsPerComponent'):Int(1),
                N('/Width'):Int(w), N('/Height'):Int(h)})
    with Image.open(buffer) as tif:
        offsets, lengths = tif.tag_v2[273], tif.tag_v2[279]
        if len(offsets)==1 and lengths[0]<len(raw):
            raw=buffer.getvalue()[offsets[0]:offsets[0]+lengths[0]]
            obj[N('/Filter')]=N('/CCITTFaxDecode')
            obj[N('/DecodeParms')]=Dict({N('/Columns'):Int(w),N('/Rows'):Int(h),N('/K'):Int(-1)})
        else:
            obj[N('/Filter')]=N('/FlateDecode')
    obj.set_data(raw)
    return obj


def matrix(values):
    return (' '.join('%.8f'%v for v in values)+' cm\n').encode()


class Layout:
    def __init__(self, page, number):
        self.number=number
        box=page.cropbox
        media=page.mediabox
        self.x=max(float(box.left),float(media.left))
        self.y=max(float(box.bottom),float(media.bottom))
        w=min(float(box.right),float(media.right))-self.x
        h=min(float(box.top),float(media.top))-self.y
        self.rotation=(page.rotation%360)//90
        self.w,self.h=(h,w) if self.rotation%2 else (w,h)
        self.draw=matrix([(w,0,0,h,self.x,self.y),
                          (0,h,-w,0,self.x+w,self.y),
                          (-w,0,0,-h,self.x+w,self.y+h),
                          (0,-h,w,0,self.x,self.y+h)][self.rotation])
        # Selection spans use the tangent of the flat central text block.
        cx,cy=self.x+w/2,self.y+h/2
        px,py=self.project(cx,cy)
        a,b=self.project(cx+1,cy)
        c,d=self.project(cx,cy+1)
        a,b,c,d=a-px,b-py,c-px,d-py
        self.text=matrix((a,b,c,d,px-a*cx-c*cy,py-b*cx-d*cy))

    def project(self, x, y):
        x,y=x-self.x,y-self.y
        w,h=self.w,self.h
        r=self.rotation
        u,v=[(x,h-y),(y,x),(w-x,y),(w-y,h-x)][r]
        u,v=point(self.number,w,h,u,v)
        a,b=[(u,h-v),(v,u),(w-u,v),(h-v,w-u)][r]
        return a+self.x,b+self.y

    def links(self,page):
        for ref in page.get('/Annots',[]):
            link=ref.get_object()
            if link.get('/Subtype')!='/Link' or '/Rect' not in link:
                continue
            x,y,u,v=map(float,link['/Rect'])
            xs,ys=zip(*(self.project(i,j) for i in (x,u) for j in (y,v)))
            link[N('/Rect')]=RectangleObject((min(xs),min(ys),max(xs),max(ys)))
            if '/QuadPoints' in link:
                q=list(map(float,link['/QuadPoints']))
                link[N('/QuadPoints')]=ArrayObject([FloatObject(k) for x,y in zip(q[::2],q[1::2])
                                                   for k in self.project(x,y)])
            link[N('/Border')]=ArrayObject([Int(0),Int(0),Int(0)])
            for key in ('/BS','/AP','/C'):
                link.pop(key,None)


# Strip path runs only from the search layer to avoid token limits and malformed dash arrays.
_DRAW = re.compile(
    rb'(?m)^(?:[ \t]*(?:[-+.0-9eE]+[ \t]+)*(?:[mlcyv]|re|[wJjM]|[rgkRGK]|rg|RG|h|S|s|[fbB]\*?|n|W\*?)'
    rb'|[ \t]*\[[ \t+.0-9eE-]*\][ \t]+[+.0-9eE-]+[ \t]+d)[ \t]*\r?$')
_BOUNDARY = re.compile(rb'[%(<]|(?<![^\s])BI(?=[\s/])')
_LITERAL = re.compile(rb'[()\\]')
_EOL = re.compile(rb"[\r\n]")


def without_paths(data):
    # Leave inline images to the standard parser, which knows their filters.
    if len(data)<262144 and not re.search(rb'\d[eE][+-]?\d',data):
        return data
    pieces=[]
    start=pos=0
    while m:=_BOUNDARY.search(data,pos):
        pos=m.end()
        if m[0]==b'BI':
            return data
        if m[0]==b'<' and data[pos:pos+1]==b'<':
            pos+=1
            continue
        pieces.append(_DRAW.sub(b'',data[start:m.start()]))
        if m[0]==b'(':
            depth=1
            while depth:
                token=_LITERAL.search(data,pos)
                if not token:
                    return data
                pos=token.end()
                if token[0]==b'\\':
                    pos+=1
                else:
                    depth+=1 if token[0]==b'(' else -1
        else:
            if m[0]==b'%':
                end=_EOL.search(data,pos)
                pos=end.start() if end else len(data)
            else:
                pos=data.find(b'>',pos)+1
                if not pos:
                    return data
        pieces.append(data[m.start():pos])
        start=pos
    pieces.append(_DRAW.sub(b'',data[start:]))
    return b''.join(pieces)


KEEP=set(b'q Q cm BT ET Tc Tw Tz TL Tf Ts Td TD Tm T* Tj TJ \' " BMC BDC EMC MP DP'.split())


def text_only(writer, source, resources, ancestors=()):
    dest=Dict()
    for key in ('/Font','/Properties'):
        if key in resources:
            dest[N(key)]=resources.raw_get(key)
    forms=Dict()
    if source is None:
        return b'',dest
    stream=ContentStream(source,writer)
    stream.set_data(without_paths(stream.get_data()))
    ops=[]
    originals=resources.get('/XObject',Dict()).get_object()
    for args,op in stream.operations:
        if op==b'Do':
            name=args[0]
            if name not in originals:
                continue
            obj=originals[name]
            if obj.get('/Subtype')!='/Form' or id(obj) in ancestors or len(ancestors)>=24:
                continue
            if name not in forms:
                local=obj['/Resources'] if '/Resources' in obj else resources
                data,sub=text_only(writer,obj,local,ancestors+(id(obj),))
                if not data:
                    continue
                form=DecodedStreamObject()
                form.set_data(data)
                for key in ('/Type','/Subtype','/BBox','/Matrix'):
                    if key in obj:
                        form[N(key)]=obj[key]
                form[N('/Resources')]=sub
                forms[name]=writer._add_object(form.flate_encode())
            ops.append((args,op))
        elif op in KEEP:
            ops.append((args,op))
            if op==b'BT':
                ops.append(([Int(3)],b'Tr'))
    if forms:
        dest[N('/XObject')]=forms
    if not forms and not any(op==b'BT' for _,op in ops):
        return b'',Dict()
    stream.operations=ops
    return stream.get_data(),dest


def compose(writer,page,number,image):
    layout=Layout(page,number)
    layout.links(page)
    data,res=text_only(writer,page.get('/Contents'),page['/Resources'] if '/Resources' in page else Dict())
    objects=res.setdefault(N('/XObject'),Dict())
    name=N('/Letterpress')
    while name in objects:
        name=N(name+'X')
    objects[name]=writer._add_object(plate(image))
    page[N('/Resources')]=res
    stream=DecodedStreamObject()
    stream.set_data(b'q\n'+layout.draw+name.encode()+b' Do\nQ\nq\n'+layout.text+data+b'\nQ\n')
    page.replace_contents(stream.flate_encode())


def process(source, destination, *, progress=None, cancelled=None):
    source,destination=Path(source),Path(destination)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f'Output already exists: {destination}')
    reader=PdfReader(source)
    if reader.is_encrypted:
        raise ValueError('Please export an unlocked PDF first.')
    if '/LetterpressScan' in reader.root_object or '/LetterpressBound' in reader.root_object:
        raise ValueError('Already processed. Use the original PDF.')
    form=reader.root_object.get('/AcroForm')
    if form and '/XFA' in form.get_object():
        raise ValueError('Export this XFA form as a static PDF first.')
    count=len(reader.pages)
    if not count:
        raise ValueError('This PDF has no pages.')
    writer=PdfWriter(clone_from=reader)
    writer.root_object[N('/LetterpressScan')]=Int(1)
    writer.root_object.pop('/AcroForm',None)
    writer.root_object.pop('/Perms',None)
    with pdfium.PdfDocument(source) as doc:
        if form:
            doc.init_forms()
            if form.get_object().get('/Fields') and not doc.formenv:
                raise ValueError('Export this form as a static PDF first.')
        if len(doc)!=count:
            raise ValueError('Couldn’t read all pages. Try exporting a fresh copy.')
        for index,target in enumerate(writer.pages):
            if cancelled and cancelled():
                raise InterruptedError('Cancelled')
            page=doc[index]
            try:
                image=render(page,index+1)
                if form and '/Annots' in target:
                    target[N('/Annots')]=ArrayObject(
                        ref for ref in target['/Annots']
                        if ref.get_object().get('/Subtype')!='/Widget')
                compose(writer,target,index+1,image)
            finally:
                page.close()
            if progress:
                progress(index+1,count)
    writer.compress_identical_objects(remove_duplicates=True,remove_unreferenced=True)
    fd,path=tempfile.mkstemp(prefix='.letterpress-',suffix='.pdf',dir=destination.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            writer.write(f)
        with pdfium.PdfDocument(path) as check:
            if len(check)!=count:
                raise ValueError('Output page count mismatch')
        if cancelled and cancelled():
            raise InterruptedError('Cancelled')
        try:
            os.link(path,destination)
        except OSError as exc:
            if exc.errno in (errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOSYS, errno.EPERM):
                raise ValueError("Can’t save here. Copy the PDF to your Desktop and try again.") from exc
            raise
    finally:
        os.unlink(path)
