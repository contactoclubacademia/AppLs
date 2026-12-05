"""Escaner QR en vivo con la camara trasera.

Por que un componente propio y no st.camera_input:
  - st.camera_input abre la camara FRONTAL (la de selfie) y no deja
    elegirla, asi que no sirve para leer la credencial de otra persona.
  - Obliga a pulsar "Take Photo" cada vez; aqui la camara arranca sola y
    lee en cuanto el QR entra en cuadro.
  - La decodificacion ocurre en el navegador (jsQR), asi que no se manda
    una foto por cada fotograma: solo viaja el texto del QR.

Limite que NO depende de este codigo: el navegador solo entrega la camara
en paginas https (o en localhost). Por http en red local la bloquea antes
de pedir permiso, y el componente lo explica en pantalla.
"""
from pathlib import Path

import streamlit.components.v1 as components

_DIR = Path(__file__).parent

_componente = components.declare_component("qr_scanner_trasera", path=str(_DIR))


def escaner_qr(key: str = "qr_scanner", alto: int = 420):
    """Renderiza el escaner y devuelve el texto del ultimo QR leido.

    Retorna None si aun no se ha leido nada, o un dict:
        {"texto": "<contenido del QR>", "ts": <marca de tiempo en ms>}
    El "ts" permite distinguir dos lecturas seguidas del mismo codigo.
    """
    return _componente(key=key, alto=alto, default=None)
