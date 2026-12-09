"""Componente reutilizable (Streamlit Components v2) para mostrar un enlace
y copiarlo al portapapeles en 1 clic sin provocar rerun de Streamlit.
"""

from __future__ import annotations

import streamlit as st

_COPY_HTML = """
<div class="copy-wrap">
    <div class="copy-box">
        <input id="copyInput" class="copy-input" type="text" readonly aria-label="Enlace de invitación" />
        <button id="copyBtn" class="copy-btn" type="button">
            <svg id="copyIco" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1"
                 stroke-linecap="round" stroke-linejoin="round">
                <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
            </svg>
            <svg id="okIco" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6"
                 stroke-linecap="round" stroke-linejoin="round" hidden>
                <polyline points="20 6 9 17 4 12"></polyline>
            </svg>
            <span id="copyLbl">Copiar link</span>
        </button>
    </div>
</div>
"""

_COPY_CSS = """
:host {
    display: block;
    width: 100%;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
}
.copy-wrap {
    width: 100%;
}
.copy-box {
    display: flex;
    align-items: stretch;
    gap: 8px;
    width: 100%;
    box-sizing: border-box;
}
.copy-input {
    flex: 1 1 auto;
    min-width: 0;
    background: #F9FAFB;
    border: 1.5px solid #D9DCE3;
    border-radius: 10px;
    padding: 9px 12px;
    font-size: 12.5px;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    color: #1F2937;
    outline: none;
    text-overflow: ellipsis;
}
.copy-input:focus {
    border-color: #C8102E;
    background: #FFFFFF;
}
.copy-btn {
    flex: 0 0 auto;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    padding: 0 14px;
    min-height: 40px;
    border-radius: 10px;
    border: 1.5px solid #C8102E;
    background: #C8102E;
    color: #FFFFFF;
    font-size: 13px;
    font-weight: 700;
    cursor: pointer;
    white-space: nowrap;
    transition: background-color 0.16s ease, border-color 0.16s ease, transform 0.12s ease;
}
.copy-btn:hover {
    background: #A00D25;
    border-color: #A00D25;
}
.copy-btn:active {
    transform: scale(0.98);
}
.copy-btn.is-copied {
    background: #15803D;
    border-color: #15803D;
}
.copy-btn svg {
    width: 15px;
    height: 15px;
    flex-shrink: 0;
}
@media (max-width: 480px) {
    .copy-box {
        flex-direction: column;
    }
    .copy-btn {
        width: 100%;
        min-height: 42px;
    }
}
"""

_COPY_JS = """
export default function(component) {
    const { parentElement, data } = component;
    const input = parentElement.querySelector("#copyInput");
    const btn = parentElement.querySelector("#copyBtn");
    const lbl = parentElement.querySelector("#copyLbl");
    const copyIco = parentElement.querySelector("#copyIco");
    const okIco = parentElement.querySelector("#okIco");
    if (!input || !btn || !lbl) return;

    const texto = String((data && data.texto) || "");
    const etiqueta = String((data && data.etiqueta) || "Copiar link");
    input.value = texto;
    lbl.textContent = etiqueta;

    let timer = null;
    const marcarCopiado = () => {
        clearTimeout(timer);
        btn.classList.add("is-copied");
        if (copyIco) copyIco.setAttribute("hidden", "");
        if (okIco) okIco.removeAttribute("hidden");
        lbl.textContent = "¡Copiado!";
        timer = setTimeout(() => {
            btn.classList.remove("is-copied");
            if (okIco) okIco.setAttribute("hidden", "");
            if (copyIco) copyIco.removeAttribute("hidden");
            lbl.textContent = etiqueta;
        }, 2200);
    };

    const copiarFallback = (val) => {
        const ta = document.createElement("textarea");
        ta.value = val;
        ta.setAttribute("readonly", "");
        ta.style.position = "fixed";
        ta.style.top = "-9999px";
        document.body.appendChild(ta);
        ta.select();
        ta.setSelectionRange(0, val.length);
        let ok = false;
        try { ok = document.execCommand("copy"); } catch (_) { ok = false; }
        document.body.removeChild(ta);
        return ok;
    };

    input.onclick = () => {
        input.focus();
        input.select();
    };

    btn.onclick = async () => {
        if (!texto) return;
        let copiado = false;
        if (navigator.clipboard && window.isSecureContext) {
            try {
                await navigator.clipboard.writeText(texto);
                copiado = true;
            } catch (_) {
                copiado = false;
            }
        }
        if (!copiado) {
            copiado = copiarFallback(texto);
        }
        if (copiado) {
            marcarCopiado();
        } else {
            input.focus();
            input.select();
        }
    };

    return () => clearTimeout(timer);
}
"""

_copy_component = st.components.v2.component(
    "als_copiar_link_v2",
    html=_COPY_HTML,
    css=_COPY_CSS,
    js=_COPY_JS,
    isolate_styles=True,
)


def boton_copiar_link(url: str, etiqueta: str = "Copiar link", key: str = "copy_link") -> None:
    """Muestra una caja de solo lectura con la URL y un botón para copiarla en 1 clic."""
    _copy_component(
        data={"texto": url, "etiqueta": etiqueta},
        key=key,
    )
