import ctypes as c
from pathlib import Path
from PIL import Image

lib = c.CDLL(str(Path(__file__).with_name('press.dylib')))
lib.scan.argtypes = [c.c_void_p, c.c_int, c.c_int, c.c_int, c.c_void_p,
                     c.c_int, c.c_int, c.c_int, c.c_float, c.c_float]
lib.scan.restype = c.c_int
lib.point.argtypes = [c.c_int, c.c_float, c.c_float, c.POINTER(c.c_float)]
lib.point.restype = None


def point(page, w, h, x, y):
    xy = (c.c_float*2)(x,y)
    lib.point(page,w,h,xy)
    return tuple(xy)


def render(page, number, *, gain=.365, dpi=432):
    width, height = page.get_size()
    if min(width,height)<=0:
        raise ValueError('Invalid page size')
    scale = min(dpi/72, (24_000_000/(width*height))**.5, 12000/max(width,height))
    source = page.render(scale=scale*2, grayscale=True, draw_annots=False)
    try:
        w,h = source.width//2, source.height//2
        output = (c.c_ubyte*(w*h))()
        status = lib.scan(source.buffer,source.stride,source.width,source.height,
                          output,w,h,number,gain,scale*72)
        if status:
            raise ValueError('Page dimensions unsupported or not enough memory')
        return Image.frombytes('L',(w,h),bytes(output))
    finally:
        source.close()
