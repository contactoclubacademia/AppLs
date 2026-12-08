"""Escáner QR en vivo de detección automática (Streamlit Components v2).

Ventajas frente a st.camera_input y a componentes v1 (iframe):
  - Corre en el documento principal (Shadow DOM, sin iframe sandbox), por lo
    que el acceso a la cámara trasera (facingMode: environment) funciona de
    forma nativa en Chrome, Brave, Edge, Android e iOS Safari.
  - Detección continua automática sin pulsar ningún botón: usa BarcodeDetector
    nativo (acelerado por hardware) con respaldo local de jsQR incluido en el
    repositorio (cero dependencias de CDN externo).
  - Mantiene la cámara encendida sin parpadeos entre un profesor y el siguiente,
    mostrando confirmación visual y sonora inmediata sobre el visor.
"""

from pathlib import Path
from typing import Optional

import streamlit as st

_DIR = Path(__file__).parent
_JSQR_SOURCE = (_DIR / "jsQR.js").read_text(encoding="utf-8")

_QR_HTML = """
<div class="qr-shell">
    <div class="qr-viewport" id="qrViewport">
        <video id="qrVideo" playsinline muted autoplay></video>
        <canvas id="qrCanvas" hidden></canvas>

        <div class="qr-overlay">
            <div class="qr-status-pill" id="qrStatusPill">
                <span class="qr-dot" id="qrDot"></span>
                <span id="qrStatusText">Iniciando cámara…</span>
            </div>

            <div class="qr-reticle" id="qrReticle">
                <span class="qr-c tl"></span>
                <span class="qr-c tr"></span>
                <span class="qr-c bl"></span>
                <span class="qr-c br"></span>
                <span class="qr-scanline" id="qrScanline"></span>
            </div>

            <div class="qr-toast" id="qrToast" hidden></div>
        </div>

        <div class="qr-placeholder" id="qrPlaceholder" hidden>
            <div class="qr-ph-title" id="qrPhTitle">Cámara detenida</div>
            <div class="qr-ph-sub" id="qrPhSub">Pulsa "Activar cámara" para escanear códigos QR en vivo.</div>
        </div>
    </div>

    <div class="qr-controls">
        <button type="button" class="qr-btn qr-btn-primary" id="btnToggleCam">Pausar cámara</button>
        <button type="button" class="qr-btn qr-btn-sec" id="btnSwitchCam">Cambiar cámara</button>
    </div>
</div>
"""

_QR_CSS = """
.qr-shell {
    font-family: 'Poppins', system-ui, -apple-system, 'Segoe UI', sans-serif;
    width: 100%;
    box-sizing: border-box;
}
.qr-viewport {
    position: relative;
    width: 100%;
    aspect-ratio: 4 / 3;
    max-height: 430px;
    background: #0F1115;
    border-radius: 16px;
    overflow: hidden;
    border: 2px solid #262932;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.14);
    transition: border-color 0.2s ease, box-shadow 0.2s ease;
}
.qr-viewport.flash-ok {
    border-color: #22C55E;
    box-shadow: 0 0 0 4px rgba(34, 197, 94, 0.34);
}
.qr-viewport.flash-warn {
    border-color: #F59E0B;
    box-shadow: 0 0 0 4px rgba(245, 158, 11, 0.30);
}
.qr-viewport.flash-err {
    border-color: #EF4444;
    box-shadow: 0 0 0 4px rgba(239, 68, 68, 0.30);
}
#qrVideo {
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
}
.qr-overlay {
    position: absolute;
    inset: 0;
    pointer-events: none;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: space-between;
    padding: 12px;
    background: radial-gradient(circle at center, transparent 42%, rgba(0, 0, 0, 0.40) 100%);
}
.qr-status-pill {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    background: rgba(15, 17, 21, 0.80);
    backdrop-filter: blur(6px);
    color: #F9FAFB;
    font-size: 12px;
    font-weight: 600;
    padding: 5px 12px;
    border-radius: 999px;
    border: 1px solid rgba(255, 255, 255, 0.14);
}
.qr-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: #F59E0B;
}
.qr-dot.live {
    background: #22C55E;
    box-shadow: 0 0 0 3px rgba(34, 197, 94, 0.30);
}
.qr-dot.off {
    background: #9CA3AF;
}
.qr-reticle {
    position: relative;
    width: min(60%, 230px);
    aspect-ratio: 1 / 1;
    border-radius: 12px;
}
.qr-c {
    position: absolute;
    width: 28px;
    height: 28px;
    border-color: #C8102E;
    border-style: solid;
    transition: border-color 0.18s ease, transform 0.18s ease;
}
.qr-reticle.detected .qr-c {
    border-color: #22C55E;
    transform: scale(1.06);
}
.qr-c.tl { top: 0; left: 0; border-width: 4px 0 0 4px; border-top-left-radius: 10px; }
.qr-c.tr { top: 0; right: 0; border-width: 4px 4px 0 0; border-top-right-radius: 10px; }
.qr-c.bl { bottom: 0; left: 0; border-width: 0 0 4px 4px; border-bottom-left-radius: 10px; }
.qr-c.br { bottom: 0; right: 0; border-width: 0 4px 4px 0; border-bottom-right-radius: 10px; }

.qr-scanline {
    position: absolute;
    left: 10px;
    right: 10px;
    height: 2.5px;
    border-radius: 999px;
    background: linear-gradient(90deg, transparent 0%, #EF4444 50%, transparent 100%);
    box-shadow: 0 0 10px rgba(239, 68, 68, 0.85);
    animation: qrSweep 2s ease-in-out infinite;
}
.qr-scanline.paused {
    display: none;
}
@keyframes qrSweep {
    0%   { top: 10%; opacity: 0.35; }
    50%  { top: 86%; opacity: 1; }
    100% { top: 10%; opacity: 0.35; }
}

.qr-toast {
    max-width: 94%;
    padding: 10px 16px;
    border-radius: 12px;
    font-size: 13.5px;
    font-weight: 700;
    color: #FFFFFF;
    text-align: center;
    box-shadow: 0 8px 22px rgba(0, 0, 0, 0.32);
    animation: qrPop 0.2s ease-out;
}
.qr-toast[hidden] { display: none; }
.qr-toast.success { background: rgba(22, 163, 74, 0.96); border: 1.5px solid #86EFAC; }
.qr-toast.info    { background: rgba(37, 99, 235, 0.96); border: 1.5px solid #93C5FD; }
.qr-toast.warning { background: rgba(217, 119, 6, 0.96); border: 1.5px solid #FDE68A; }
.qr-toast.error   { background: rgba(185, 28, 28, 0.96); border: 1.5px solid #FCA5A5; }
@keyframes qrPop {
    from { opacity: 0; transform: translateY(10px) scale(0.95); }
    to   { opacity: 1; transform: translateY(0) scale(1); }
}

.qr-placeholder {
    position: absolute;
    inset: 0;
    background: rgba(15, 17, 21, 0.92);
    color: #F3F4F6;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    text-align: center;
    padding: 20px;
    gap: 6px;
}
.qr-placeholder[hidden] { display: none; }
.qr-ph-title { font-size: 15px; font-weight: 700; }
.qr-ph-sub   { font-size: 12.5px; color: #9CA3AF; max-width: 300px; line-height: 1.45; }

.qr-controls {
    display: flex;
    gap: 8px;
    margin-top: 10px;
}
.qr-btn {
    flex: 1 1 0;
    min-height: 42px;
    border-radius: 10px;
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
    transition: all 0.16s ease;
    font-family: inherit;
}
.qr-btn-primary {
    background: linear-gradient(135deg, #C8102E 0%, #8E0B20 100%);
    color: #FFFFFF;
    border: none;
    box-shadow: 0 3px 10px rgba(200, 16, 46, 0.25);
}
.qr-btn-primary:hover { filter: brightness(1.06); }
.qr-btn-sec {
    background: #FFFFFF;
    color: #1F2937;
    border: 1.5px solid #D1D5DB;
}
.qr-btn-sec:hover {
    border-color: #C8102E;
    color: #C8102E;
    background: #FFF9FA;
}

@media (max-width: 640px) {
    .qr-viewport {
        aspect-ratio: 1 / 1;
        max-height: 360px;
    }
    .qr-reticle {
        width: 68%;
    }
    .qr-btn {
        min-height: 44px;
        font-size: 12.5px;
    }
}
"""

_QR_APP_JS = """
function playBeep() {
    try {
        const AudioCtx = window.AudioContext || window.webkitAudioContext;
        if (!AudioCtx) return;
        const ctx = new AudioCtx();
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = "sine";
        osc.frequency.setValueAtTime(880, ctx.currentTime);
        osc.frequency.setValueAtTime(1174.66, ctx.currentTime + 0.07);
        gain.gain.setValueAtTime(0.09, ctx.currentTime);
        gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.18);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start();
        osc.stop(ctx.currentTime + 0.18);
    } catch (_) {}
}

export default function(component) {
    const { data, parentElement, setTriggerValue } = component;
    let state = parentElement.__alsQrState;

    const showFeedbackToast = (fb) => {
        if (!fb || !fb.text || !state) return;
        if (fb.nonce && state.lastFeedbackNonce === fb.nonce) return;
        state.lastFeedbackNonce = fb.nonce || Date.now();

        const toast = state.toastEl;
        const vp = state.viewportEl;
        if (!toast || !vp) return;

        toast.className = "qr-toast " + (fb.type || "success");
        toast.textContent = fb.text;
        toast.hidden = false;

        vp.classList.remove("flash-ok", "flash-warn", "flash-err");
        if (fb.type === "success" || fb.type === "info") vp.classList.add("flash-ok");
        else if (fb.type === "warning") vp.classList.add("flash-warn");
        else vp.classList.add("flash-err");

        clearTimeout(state.toastTimer);
        state.toastTimer = setTimeout(() => {
            toast.hidden = true;
            vp.classList.remove("flash-ok", "flash-warn", "flash-err");
        }, 4200);
    };

    // Si el escáner ya está montado, solo actualizamos callback y aviso visual sin reiniciar la cámara
    if (state) {
        state.setTriggerValue = setTriggerValue;
        if (data && data.feedback) {
            showFeedbackToast(data.feedback);
        }
        return state.cleanup;
    }

    const viewportEl = parentElement.querySelector("#qrViewport");
    const videoEl = parentElement.querySelector("#qrVideo");
    const canvasEl = parentElement.querySelector("#qrCanvas");
    const statusTextEl = parentElement.querySelector("#qrStatusText");
    const dotEl = parentElement.querySelector("#qrDot");
    const reticleEl = parentElement.querySelector("#qrReticle");
    const scanlineEl = parentElement.querySelector("#qrScanline");
    const toastEl = parentElement.querySelector("#qrToast");
    const phEl = parentElement.querySelector("#qrPlaceholder");
    const phTitleEl = parentElement.querySelector("#qrPhTitle");
    const phSubEl = parentElement.querySelector("#qrPhSub");
    const btnToggle = parentElement.querySelector("#btnToggleCam");
    const btnSwitch = parentElement.querySelector("#btnSwitchCam");

    state = {
        setTriggerValue,
        viewportEl,
        toastEl,
        stream: null,
        running: false,
        destroyed: false,
        facingMode: "environment",
        devices: [],
        deviceIdx: -1,
        detector: null,
        lastCode: "",
        lastCodeTime: 0,
        lastAnyTime: 0,
        lastScanTick: 0,
        frameCount: 0,
        rafId: null,
        toastTimer: null,
        lastFeedbackNonce: null,
        cleanup: () => {}
    };
    parentElement.__alsQrState = state;

    const setStatus = (text, mode) => {
        if (statusTextEl) statusTextEl.textContent = text;
        if (dotEl) dotEl.className = "qr-dot" + (mode ? " " + mode : "");
    };

    const stopCamera = (reasonTitle, reasonSub) => {
        state.running = false;
        if (state.rafId) {
            cancelAnimationFrame(state.rafId);
            state.rafId = null;
        }
        if (state.stream) {
            state.stream.getTracks().forEach((t) => {
                try { t.stop(); } catch (_) {}
            });
            state.stream = null;
        }
        if (videoEl) videoEl.srcObject = null;
        if (scanlineEl) scanlineEl.classList.add("paused");
        if (btnToggle) btnToggle.textContent = "Activar cámara";
        setStatus("Cámara pausada", "off");
        if (phEl) {
            phTitleEl.textContent = reasonTitle || "Cámara pausada";
            phSubEl.textContent = reasonSub || 'Pulsa "Activar cámara" para continuar escaneando.';
            phEl.hidden = false;
        }
    };

    const initDetector = async () => {
        if ("BarcodeDetector" in window) {
            try {
                const fmts = await window.BarcodeDetector.getSupportedFormats();
                if (Array.isArray(fmts) && fmts.includes("qr_code")) {
                    state.detector = new window.BarcodeDetector({ formats: ["qr_code"] });
                }
            } catch (_) {}
        }
    };

    const handleDetectedCode = (raw) => {
        const texto = String(raw || "").trim();
        if (!texto) return;
        const now = Date.now();

        // Guarda para no spamear si el mismo QR sigue frente a la cámara
        if (texto === state.lastCode && now - state.lastCodeTime < 4000) return;
        if (now - state.lastAnyTime < 650) return;

        state.lastCode = texto;
        state.lastCodeTime = now;
        state.lastAnyTime = now;

        playBeep();
        if (navigator.vibrate) {
            try { navigator.vibrate(90); } catch (_) {}
        }
        if (reticleEl) {
            reticleEl.classList.add("detected");
            setTimeout(() => reticleEl.classList.remove("detected"), 750);
        }
        setStatus("QR detectado · Registrando…", "live");
        setTimeout(() => {
            if (state.running) setStatus("Escaneando en vivo…", "live");
        }, 1400);

        state.setTriggerValue("scanned", { texto, ts: now });
    };

    const scanWithJsQR = (ctx, vw, vh, cropCenter) => {
        if (typeof window.jsQR !== "function") return null;
        let sx = 0, sy = 0, sw = vw, sh = vh;
        if (cropCenter) {
            const side = Math.round(Math.min(vw, vh) * 0.72);
            sx = Math.round((vw - side) / 2);
            sy = Math.round((vh - side) / 2);
            sw = side;
            sh = side;
        }
        const scale = Math.min(1, 560 / Math.max(sw, sh));
        const cw = Math.max(1, Math.round(sw * scale));
        const ch = Math.max(1, Math.round(sh * scale));
        if (canvasEl.width !== cw) canvasEl.width = cw;
        if (canvasEl.height !== ch) canvasEl.height = ch;
        ctx.drawImage(videoEl, sx, sy, sw, sh, 0, 0, cw, ch);
        const imgData = ctx.getImageData(0, 0, cw, ch);
        const res = window.jsQR(imgData.data, cw, ch, { inversionAttempts: "attemptBoth" });
        return res && res.data ? res.data : null;
    };

    const scanLoop = async (ts) => {
        if (!state.running || state.destroyed) return;
        state.rafId = requestAnimationFrame(scanLoop);

        // ~7 lecturas por segundo: instantáneo y sin congelar el teléfono
        if (ts - state.lastScanTick < 140) return;
        state.lastScanTick = ts;
        state.frameCount += 1;

        if (!videoEl || videoEl.readyState < 2 || !videoEl.videoWidth) return;

        try {
            if (state.detector) {
                const barcodes = await state.detector.detect(videoEl);
                if (barcodes && barcodes.length > 0 && barcodes[0].rawValue) {
                    handleDetectedCode(barcodes[0].rawValue);
                    return;
                }
            }
            // Respaldo jsQR (siempre activo si no hay BarcodeDetector, y cada 3 cuadros como refuerzo)
            if (canvasEl && (!state.detector || state.frameCount % 3 === 0)) {
                const ctx = canvasEl.getContext("2d", { willReadFrequently: true });
                const cropCenter = (state.frameCount % 2 === 0);
                const found = scanWithJsQR(ctx, videoEl.videoWidth, videoEl.videoHeight, cropCenter);
                if (found) handleDetectedCode(found);
            }
        } catch (_) {}
    };

    const startCamera = async () => {
        if (state.destroyed) return;
        if (!window.isSecureContext) {
            stopCamera(
                "Cámara bloqueada por HTTP",
                "El navegador solo activa la cámara en HTTPS o localhost. Abre la app en Streamlit Cloud (HTTPS) o usa la opción de subir foto abajo."
            );
            return;
        }
        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
            stopCamera(
                "Cámara no disponible",
                "Tu navegador no soporta cámara en vivo. Usa Chrome/Safari actualizado o la opción de subir foto abajo."
            );
            return;
        }

        stopCamera("Iniciando cámara…", "Solicitando acceso a la cámara…");
        setStatus("Iniciando cámara…", "");
        await initDetector();

        let stream = null;
        const attempts = [];
        if (state.deviceIdx >= 0 && state.devices[state.deviceIdx]) {
            attempts.push({ video: { deviceId: { exact: state.devices[state.deviceIdx].deviceId } }, audio: false });
        }
        attempts.push(
            { video: { facingMode: { ideal: state.facingMode }, width: { ideal: 1280 }, height: { ideal: 720 } }, audio: false },
            { video: true, audio: false }
        );

        let lastErr = null;
        for (const c of attempts) {
            try {
                stream = await navigator.mediaDevices.getUserMedia(c);
                break;
            } catch (err) {
                lastErr = err;
            }
        }

        if (!stream || state.destroyed) {
            if (stream) stream.getTracks().forEach((t) => t.stop());
            const msg = lastErr && lastErr.name === "NotAllowedError"
                ? "Permiso de cámara denegado. Habilita la cámara en el candado del navegador y pulsa Activar cámara."
                : "No se pudo abrir la cámara. Verifica que no esté siendo usada por otra aplicación.";
            stopCamera("No se pudo iniciar la cámara", msg);
            return;
        }

        state.stream = stream;
        videoEl.srcObject = stream;
        try { await videoEl.play(); } catch (_) {}

        try {
            const all = await navigator.mediaDevices.enumerateDevices();
            state.devices = all.filter((d) => d.kind === "videoinput");
            if (btnSwitch) btnSwitch.hidden = state.devices.length <= 1;
        } catch (_) {}

        state.running = true;
        if (phEl) phEl.hidden = true;
        if (scanlineEl) scanlineEl.classList.remove("paused");
        if (btnToggle) btnToggle.textContent = "Pausar cámara";
        setStatus("Escaneando en vivo…", "live");
        state.rafId = requestAnimationFrame(scanLoop);
    };

    if (btnToggle) {
        btnToggle.onclick = () => {
            if (state.running) stopCamera();
            else startCamera();
        };
    }

    if (btnSwitch) {
        btnSwitch.onclick = () => {
            if (state.devices.length > 1) {
                state.deviceIdx = (state.deviceIdx + 1) % state.devices.length;
            } else {
                state.facingMode = state.facingMode === "environment" ? "user" : "environment";
                state.deviceIdx = -1;
            }
            startCamera();
        };
    }

    state.cleanup = () => {
        state.destroyed = true;
        clearTimeout(state.toastTimer);
        stopCamera();
        delete parentElement.__alsQrState;
    };

    if (data && data.feedback) {
        showFeedbackToast(data.feedback);
    }

    startCamera();
    return state.cleanup;
}
"""

# Incluir jsQR local (sin CDN) solo si aún no está en window
_QR_FULL_JS = (
    'if (typeof window.jsQR !== "function") {\n'
    + _JSQR_SOURCE
    + "\n}\n"
    + _QR_APP_JS
)

_componente_v2 = st.components.v2.component(
    "qr_scanner_trasera_v2",
    html=_QR_HTML,
    css=_QR_CSS,
    js=_QR_FULL_JS,
    isolate_styles=True,
)


def escaner_qr(key: str = "qr_scanner", feedback: Optional[dict] = None):
    """Renderiza el escáner QR continuo en vivo y devuelve el último QR detectado.

    Retorna None si no hubo una lectura nueva en este ciclo, o un dict:
        {"texto": "<contenido del QR>", "ts": <marca de tiempo en ms>}
    """
    payload = {"feedback": feedback} if feedback else {}
    res = _componente_v2(
        data=payload,
        key=key,
        on_scanned_change=lambda: None,
    )
    if res is not None and getattr(res, "scanned", None):
        return res.scanned
    return None
