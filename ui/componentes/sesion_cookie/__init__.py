"""Componente invisible (Streamlit Components v2) para sincronizar cookies
de sesión en el mismo origen (funciona en localhost HTTP y Streamlit Cloud HTTPS).

A diferencia de iframes v1, Components v2 corre en Shadow DOM sobre el documento
principal, por lo que `document.cookie` escribe y borra cookies reales que luego
Streamlit lee de forma síncrona al refrescar la página vía `st.context.cookies`.
"""

from __future__ import annotations

import streamlit as st

_COOKIE_CSS = """
:host {
    display: none !important;
    width: 0 !important;
    height: 0 !important;
    margin: 0 !important;
    padding: 0 !important;
    overflow: hidden !important;
    position: absolute !important;
    pointer-events: none !important;
}
"""

_COOKIE_JS = """
export default function(component) {
    const { data } = component;
    if (!data || !Array.isArray(data.ops)) return;

    const secure = window.location.protocol === "https:" ? "; Secure" : "";
    for (const op of data.ops) {
        if (!op || !op.name) continue;
        const name = encodeURIComponent(String(op.name));
        if (op.action === "set") {
            const val = encodeURIComponent(String(op.value || ""));
            const maxAge = Math.max(0, Number(op.max_age || 604800));
            document.cookie = `${name}=${val}; Path=/; Max-Age=${maxAge}; SameSite=Lax${secure}`;
        } else if (op.action === "clear") {
            document.cookie = `${name}=; Path=/; Max-Age=0; Expires=Thu, 01 Jan 1970 00:00:00 GMT; SameSite=Lax${secure}`;
        }
    }
}
"""

_cookie_component = st.components.v2.component(
    "als_cookie_sync_v2",
    html="",
    css=_COOKIE_CSS,
    js=_COOKIE_JS,
    isolate_styles=True,
)


def aplicar_ops_cookies(ops: list[dict], nonce: int = 0) -> None:
    """Ejecuta una lista de operaciones de cookie ('set' / 'clear') en el navegador."""
    if not ops:
        return
    _cookie_component(
        data={"ops": ops, "nonce": nonce},
        key="als_cookie_sync",
    )
