# -*- coding: utf-8 -*-
"""Tests deterministicos del parche de descarga del chromedriver en macOS.

`_usar_requests_en_patcher` reemplaza urlopen/urlretrieve dentro de
`undetected_chromedriver.patcher` por wrappers con `requests` (certifi +
timeout), para que la app empaquetada de macOS no falle con
CERTIFICATE_VERIFY_FAILED ni se cuelgue en redes lentas.
"""
from __future__ import annotations


def run(check):
    import plataformas.chrome_driver as cd
    import undetected_chromedriver.patcher as pmod

    orig_open = getattr(pmod, "urlopen", None)
    orig_ret = getattr(pmod, "urlretrieve", None)
    had_flag = hasattr(pmod, "_mwx_requests_patch")
    old_flag = getattr(pmod, "_mwx_requests_patch", None)
    try:
        if had_flag:
            delattr(pmod, "_mwx_requests_patch")
        check(
            "chrome_driver expone _usar_requests_en_patcher",
            callable(getattr(cd, "_usar_requests_en_patcher", None)),
        )
        check(
            "chrome_driver llama al parche en _bootstrap_driver",
            "_usar_requests_en_patcher()" in open(
                cd.__file__, encoding="utf-8"
            ).read(),
        )
        cd._usar_requests_en_patcher()
        check(
            "patcher.urlopen reemplazado por wrapper requests",
            pmod.urlopen is not orig_open
            and getattr(pmod, "_mwx_requests_patch", False) is True,
        )
        check(
            "patcher.urlretrieve reemplazado por wrapper requests",
            pmod.urlretrieve is not orig_ret,
        )
        fn = pmod.urlopen
        fn_ret = pmod.urlretrieve
        cd._usar_requests_en_patcher()
        check(
            "parche idempotente (no reemplaza dos veces)",
            pmod.urlopen is fn and pmod.urlretrieve is fn_ret,
        )
        import io

        class _R:
            content = b"hola"

            def raise_for_status(self):
                return None

        import requests

        orig_get = requests.get
        try:
            requests.get = lambda *a, **k: _R()  # type: ignore
            data = pmod.urlopen("https://example.test/x.json")
            check(
                "wrapper urlopen devuelve BytesIO con el contenido",
                isinstance(data, io.BytesIO) and data.read() == b"hola",
            )
        finally:
            requests.get = orig_get  # type: ignore
    finally:
        if orig_open is not None:
            pmod.urlopen = orig_open
        if orig_ret is not None:
            pmod.urlretrieve = orig_ret
        if had_flag:
            pmod._mwx_requests_patch = old_flag
        elif hasattr(pmod, "_mwx_requests_patch"):
            delattr(pmod, "_mwx_requests_patch")
