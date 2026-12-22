"""Short-lived browser captures. Only opaque handles enter task events."""
from collections import OrderedDict
from io import BytesIO
from threading import Lock
from time import monotonic
from uuid import uuid4

from PIL import Image

_lock = Lock()
_images = OrderedDict()


def _expire():
    while _images and next(iter(_images.values()))[0] <= monotonic():
        _images.popitem(last=False)


def nonblank(png):
    with Image.open(BytesIO(png)) as image:
        return any(lo != hi for lo, hi in image.convert("RGB").getextrema())


def store(png):
    key = uuid4().hex
    with _lock:
        _expire()
        _images[key] = (monotonic() + 600, png)
        while len(_images) > 6:
            _images.popitem(last=False)
    return key


def latest():
    with _lock:
        _expire()
        return next(reversed(_images), None)


def read(key):
    with _lock:
        _expire()
        return _images.get(key, (None, None))[1]
