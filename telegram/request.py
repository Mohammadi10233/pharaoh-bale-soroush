# -*- coding: utf-8 -*-
"""telegram.request.HTTPXRequest — در این شیم فقط تنظیمات را نگه می‌دارد."""


class HTTPXRequest:
    def __init__(self, **kwargs):
        self.kwargs = dict(kwargs)

    def __repr__(self):
        return "HTTPXRequest(%r)" % (self.kwargs,)
