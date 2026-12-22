"""
Despertador automático de la app (lo ejecuta GitHub Actions cada 6 horas).

1. Streamlit Community Cloud duerme la app tras 12 h sin visitas. Este
   script la abre en un navegador sin ventana y, si está dormida, aprieta
   el botón "Yes, get this app back up!" y espera a que vuelva a cargar.
2. Supabase (plan gratuito) pausa el proyecto tras días sin actividad.
   Se hace una consulta mínima con la clave pública (la RLS sigue
   aplicando: solo sirve para registrar actividad).

Variables de entorno:
  APP_URL            URL pública de la app (obligatoria)
  SUPABASE_URL       opcional: si falta, se omite el paso 2
  SUPABASE_ANON_KEY  opcional: clave pública (anon/publishable)
  NAVEGADOR_CANAL    opcional: "msedge" o "chrome" para pruebas locales

Termina con código 1 si la app no responde, para que GitHub avise.
"""

from __future__ import annotations

import os
import sys
import time
import urllib.error
import urllib.request

from playwright.sync_api import TimeoutError as PWTimeout
from playwright.sync_api import sync_playwright

TEXTOS_DORMIDA = ("get this app back up", "this app has gone to sleep")
ESPERA_MAX_SEG = 240


def _app_cargada(page) -> bool:
    """La app corre dentro de un iframe en *.streamlit.app; se busca en todos."""
    for frame in page.frames:
        try:
            if frame.locator('[data-testid="stApp"]').count() > 0:
                return True
        except Exception:
            continue
    return False


def despertar_app(url: str) -> bool:
    canal = os.environ.get("NAVEGADOR_CANAL") or None
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, channel=canal)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.goto(url, wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(8_000)

        texto = (page.inner_text("body") or "").lower()
        if any(t in texto for t in TEXTOS_DORMIDA):
            print("La app estaba dormida: apretando el botón para despertarla…")
            try:
                page.get_by_role("button", name="Yes, get this app back up!").click(timeout=20_000)
            except PWTimeout:
                page.get_by_text("get this app back up", exact=False).first.click(timeout=20_000)
        else:
            print("La app no estaba dormida.")

        inicio = time.time()
        while time.time() - inicio < ESPERA_MAX_SEG:
            if _app_cargada(page):
                print(f"App en línea ({int(time.time() - inicio)} s).")
                browser.close()
                return True
            page.wait_for_timeout(5_000)

        print("La app no terminó de cargar a tiempo.")
        browser.close()
        return False


def tocar_supabase(url: str, clave: str) -> bool:
    req = urllib.request.Request(
        f"{url.rstrip('/')}/rest/v1/dim_categoria?select=id&limit=1",
        headers={"apikey": clave, "Authorization": f"Bearer {clave}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            print(f"Supabase respondió {r.status}.")
            return True
    except urllib.error.HTTPError as e:
        # Cualquier respuesta HTTP indica que el proyecto recibió la consulta.
        print(f"Supabase respondió {e.code}.")
        return e.code < 500
    except Exception as e:
        print(f"No se pudo contactar a Supabase: {e}")
        return False


def main() -> int:
    app_url = os.environ.get("APP_URL", "").strip()
    if not app_url:
        print("Falta APP_URL.")
        return 1

    ok_app = despertar_app(app_url)

    sb_url = os.environ.get("SUPABASE_URL", "").strip()
    sb_key = os.environ.get("SUPABASE_ANON_KEY", "").strip()
    ok_sb = True
    if sb_url and sb_key:
        ok_sb = tocar_supabase(sb_url, sb_key)
    else:
        print("Sin SUPABASE_URL / SUPABASE_ANON_KEY: se omite la consulta a Supabase.")

    return 0 if (ok_app and ok_sb) else 1


if __name__ == "__main__":
    sys.exit(main())
