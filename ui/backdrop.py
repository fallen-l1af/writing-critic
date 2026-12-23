# -*- coding: utf-8 -*-
"""Живая картинка того, что лежит под облачком ожидания (D-220).

Виджет Tk не умеет просвечивать, поэтому облачко само смешивает себя с тем, что под ним. Взять это с экрана
нельзя: облачко загораживает чат, а в Wayland экран программе не виден. Расширение X11 Composite держит окно
чата целиком в памяти, даже закрытое сверху; оттуда и читаем. Нет X11 или расширения — `grab` вернёт None.
"""

import ctypes as C

from PIL import Image

_AUTOMATIC, _Z_PIXMAP = 0, 2


class _Cookie(C.Structure):
    _fields_ = [("sequence", C.c_uint)]


class _ImageReply(C.Structure):
    _fields_ = [("response_type", C.c_uint8), ("depth", C.c_uint8), ("sequence", C.c_uint16),
                ("length", C.c_uint32), ("visual", C.c_uint32), ("pad", C.c_uint8 * 20)]


def _load():
    """libxcb, а не libX11: ошибка сервера здесь — пустой ответ, а не аварийный выход программы."""
    x, comp, libc = C.CDLL("libxcb.so.1"), C.CDLL("libxcb-composite.so.0"), C.CDLL(None)
    ptr, u32, i16, u16 = C.c_void_p, C.c_uint32, C.c_int16, C.c_uint16
    for lib, name, res, args in (
            (x, "xcb_connect", ptr, [C.c_char_p, ptr]),
            (x, "xcb_connection_has_error", C.c_int, [ptr]),
            (x, "xcb_disconnect", None, [ptr]),
            (x, "xcb_request_check", ptr, [ptr, _Cookie]),
            (x, "xcb_get_image", _Cookie, [ptr, C.c_uint8, u32, i16, i16, u16, u16, u32]),
            (x, "xcb_get_image_reply", C.POINTER(_ImageReply), [ptr, _Cookie, ptr]),
            (x, "xcb_get_image_data", ptr, [C.POINTER(_ImageReply)]),
            (x, "xcb_get_image_data_length", C.c_int, [C.POINTER(_ImageReply)]),
            (comp, "xcb_composite_query_version", _Cookie, [ptr, u32, u32]),
            (comp, "xcb_composite_query_version_reply", ptr, [ptr, _Cookie, ptr]),
            (comp, "xcb_composite_redirect_window_checked", _Cookie, [ptr, u32, C.c_uint8]),
            (libc, "free", None, [ptr])):
        fn = getattr(lib, name)
        fn.restype, fn.argtypes = res, args
    return x, comp, libc


class Backdrop:
    """Содержимое окна `window` (winfo_id). Облачко должно быть ему соседом, а не потомком."""

    def __init__(self, window):
        self.window, self._c = window, None
        try:
            self._x, self._comp, self._libc = _load()
            c = self._x.xcb_connect(None, None)
            self._c = c
            if self._x.xcb_connection_has_error(c):
                raise OSError("нет соединения с X-сервером")
            ver = self._comp.xcb_composite_query_version_reply(
                c, self._comp.xcb_composite_query_version(c, 0, 4), None)
            err = None if not ver else self._x.xcb_request_check(
                c, self._comp.xcb_composite_redirect_window_checked(c, window, _AUTOMATIC))
            self._libc.free(ver)
            if not ver or err:
                self._libc.free(err)
                raise OSError("Composite недоступен")
        except (OSError, AttributeError):
            self.close()

    def grab(self, x, y, w, h):
        """Кусок окна как RGB-картинка; None — прочитать нельзя."""
        if not self._c:
            return None
        r = self._x.xcb_get_image_reply(
            self._c, self._x.xcb_get_image(self._c, _Z_PIXMAP, self.window, x, y, w, h,
                                           0xFFFFFFFF), None)
        if not r:
            return None
        try:
            size = self._x.xcb_get_image_data_length(r)
            if r.contents.depth not in (24, 32) or size != w * h * 4:
                return None
            data = C.string_at(self._x.xcb_get_image_data(r), size)
        finally:
            self._libc.free(C.cast(r, C.c_void_p))
        return Image.frombuffer("RGB", (w, h), data, "raw", "BGRX", 0, 1)

    def close(self):
        """Закрыть соединение: сервер сам вернёт окну обычный режим."""
        if self._c:
            self._x.xcb_disconnect(self._c)
            self._c = None
