"""Pruebas de lógica de cobros, pagos, jugadores y carga masiva SIN tocar la BD.

Usa tests/fake_supabase.py (cliente en memoria). Ejecutar desde la raíz:
    .venv\\Scripts\\python.exe -m pytest tests -q        (si pytest está instalado)
    .venv\\Scripts\\python.exe tests\\test_flujos_backend.py   (sin pytest)
"""
import json
import os
import sys
from datetime import date

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(RAIZ)  # st.secrets se lee de .streamlit/secrets.toml (no se usa la red)

import streamlit as st  # noqa: E402

import backend.carga_lote as carga_lote  # noqa: E402
import backend.cobros as cobros  # noqa: E402
import backend.database as database  # noqa: E402
from fake_supabase import FakeSupabase  # noqa: E402

HOY = date(2026, 12, 21)
DB: FakeSupabase = None
CONFIG = {"raw": None}


class _BucketFalso:
    def download(self, nombre):
        if CONFIG["raw"] is None:
            raise FileNotFoundError(nombre)
        return CONFIG["raw"].encode("utf-8")

    def upload(self, nombre, contenido, file_options=None):
        CONFIG["raw"] = contenido.decode("utf-8")


def _reset(precio_mens=30000, precio_mat=32000):
    global DB
    DB = FakeSupabase()
    f = lambda: DB  # noqa: E731
    for mod in (database, cobros, carga_lote):
        for attr in ("get_supabase", "_get_admin_client"):
            if hasattr(mod, attr):
                setattr(mod, attr, f)
    for mod in (database, cobros):
        mod.hoy_chile = lambda: HOY
    database._bucket_config = lambda: _BucketFalso()
    CONFIG["raw"] = None
    DB.t("dim_concepto_cobro").extend([
        {"id_concepto": 1, "clave": "mensualidad", "nombre": "Mensualidad", "periodicidad": "mensual",
         "monto_actual": precio_mens, "activo": True},
        {"id_concepto": 2, "clave": "matricula", "nombre": "Matrícula", "periodicidad": "unica",
         "monto_actual": precio_mat, "activo": True},
    ])
    st.cache_data.clear()
    cobros.limpiar_cache_cobros()
    cobros.obtener_config_cobro.clear()
    return DB


def _jug(id_, estado="Activo", desc=None, apo="A1", rut=None, cat="C1"):
    DB.t("dim_jugador").append({"id": id_, "rut": rut or f"{id_}-rut", "nombre": f"Jugador {id_}",
                                "estado": estado, "descuento_pct": desc, "apoderado_id": apo,
                                "categoria_id": cat})


def _cargos(jid=None, concepto=None):
    return [c for c in DB.t("fact_cargos")
            if (jid is None or c["jugador_id"] == jid) and (concepto is None or c["concepto_id"] == concepto)]


# ---------------------------------------------------------------------------
def test_generar_cargos_mes_descuento_e_idempotencia():
    _reset()
    DB.t("dim_apoderado").append({"id": "A1", "rut": "1-9", "nombre": "Apo Uno"})
    _jug("J1"); _jug("J2", desc=50); _jug("J3", desc=None); _jug("J4", estado="Inactivo")
    assert cobros.generar_cargos_mes(2026, 12) == 3
    montos = {c["jugador_id"]: c["monto"] for c in _cargos(concepto=1)}
    assert montos == {"J1": 30000.0, "J2": 15000.0, "J3": 30000.0}, montos
    assert cobros.generar_cargos_mes(2026, 12) == 0          # idempotente
    # Un cargo anulado a propósito no se recrea
    for c in _cargos("J1", 1):
        c["anulado"] = True
    assert cobros.generar_cargos_mes(2026, 12) == 0
    assert len(_cargos("J1", 1)) == 1
    # upsert ignore_duplicates: dos "administradores" a la vez no fallan
    _jug("J5")
    DB.t("fact_cargos").append({"id": "x", "jugador_id": "J5", "concepto_id": 1,
                                "fk_tiempo_periodo": 20261201, "monto": 1, "anulado": False})
    assert cobros.generar_cargos_mes(2026, 12) == 0
    assert len(_cargos("J5", 1)) == 1


def test_descuento_bordes():
    assert cobros.aplicar_descuento(30000, 100) == 0
    assert cobros.aplicar_descuento(30000, 150) == 0          # se acota
    assert cobros.aplicar_descuento(30000, -10) == 30000
    assert cobros.aplicar_descuento(29990, 33.3) == 20003     # redondeo al peso
    assert cobros.aplicar_descuento(30000, "abc") == 30000


def test_matricula_unica_y_mensualidad_solo_si_mes_emitido():
    _reset()
    _jug("J1"); _jug("J2", desc=20)
    assert cobros.asegurar_cargo_matricula("J1")
    assert cobros.asegurar_cargo_matricula("J1", 2027)        # el año se ignora
    mats = _cargos("J1", 2)
    assert len(mats) == 1 and mats[0]["fk_tiempo_periodo"] == cobros.PERIODO_NO_APLICA
    # Mes no emitido: no crea nada
    assert cobros.asegurar_cargo_mensualidad("J1") is False
    assert not _cargos("J1", 1)
    cobros.generar_cargos_mes(2026, 12)
    _jug("J9", desc=20)                                         # llega después de la emisión
    assert cobros.asegurar_cargo_mensualidad("J9") is True
    assert _cargos("J9", 1)[0]["monto"] == 24000.0
    assert cobros.asegurar_cargo_mensualidad("J9") is True      # idempotente
    assert len(_cargos("J9", 1)) == 1
    _jug("J10")
    assert cobros.completar_mes_en_curso() == 1


def test_dia_de_cobro_config():
    _reset()
    assert cobros.obtener_dia_cobro() == 1                      # sin archivo
    for dia_fijo, dia, esperado in [(False, 10, 1), (True, 10, 10), (True, 0, 1), (True, 29, 28)]:
        assert cobros.guardar_config_cobro(dia_fijo, dia)
        assert cobros.obtener_dia_cobro() == esperado, (dia_fijo, dia)
    assert cobros.guardar_config_cobro(True, "texto") is False  # int('texto') falla y avisa
    CONFIG["raw"] = json.dumps({"dia_fijo": True, "dia_cobro": "x"})
    cobros.obtener_config_cobro.clear()
    assert cobros.obtener_dia_cobro() == 1                      # archivo corrupto -> defecto


def test_emision_automatica_respeta_dia_de_cobro():
    import app
    _reset()
    _jug("J1")
    st.session_state["user"] = {"id": "U1", "rol": "Administrador"}
    cobros.guardar_config_cobro(True, 25)                       # hoy es 21: aún no
    app._emitir_cargos_mes_en_curso()
    assert not _cargos(concepto=1)
    cobros.guardar_config_cobro(True, 21)                       # hoy = día de cobro
    st.session_state.pop("_cargos_mes_emitidos", None)
    app._emitir_cargos_mes_en_curso()
    assert len(_cargos(concepto=1)) == 1
    st.session_state["user"] = {"id": "U2", "rol": "Profesor"}  # otros roles no emiten
    _jug("J2"); st.session_state.pop("_cargos_mes_emitidos", None)
    app._emitir_cargos_mes_en_curso()
    assert len(_cargos(concepto=1)) == 1


def test_baja_y_reactivacion():
    _reset()
    _jug("J1")
    for per in (20261101, 20261201, 20270101, 20270201):
        DB.t("fact_cargos").append({"id": f"c{per}", "jugador_id": "J1", "concepto_id": 1,
                                    "fk_tiempo_periodo": per, "monto": 30000, "anulado": False})
    DB.t("fact_pagos").append({"id": "p1", "jugador_id": "J1", "concepto_id": 1,
                               "fk_tiempo_periodo": 20270201, "monto": 30000})
    assert cobros.anular_cargos_futuros_jugador("J1") == 1      # solo enero 2027 (feb tiene pago)
    anulados = {c["fk_tiempo_periodo"] for c in _cargos("J1") if c["anulado"]}
    assert anulados == {20270101}
    assert cobros.reactivar_cargos_por_baja("J1") == 1
    assert not any(c["anulado"] for c in _cargos("J1"))


def test_deuda_por_familia_coincide_con_vista():
    _reset()
    DB.t("dim_apoderado").extend([{"id": "A1", "rut": "1-9", "nombre": "Apo Uno"},
                                  {"id": "A2", "rut": "2-7", "nombre": "Apo Dos"}])
    _jug("J1", apo="A1"); _jug("J2", apo="A1"); _jug("J3", apo="A2")
    for j in ("J1", "J2", "J3"):
        cobros.asegurar_cargo_matricula(j)
    cobros.generar_cargos_mes(2026, 11); cobros.generar_cargos_mes(2026, 12)
    cobros.generar_cargos_mes(2027, 1)                          # futuro: no es deuda aún
    DB.t("fact_pagos").append({"id": "p", "jugador_id": "J1", "concepto_id": 1,
                               "fk_tiempo_periodo": 20261101, "monto": 10000})
    fam = cobros.obtener_deuda_por_familia()
    esperado = sum(v["saldo"] for v in DB.vista_estado()
                   if v["saldo"] > 0 and v["fk_tiempo_periodo"] <= 20261201)
    assert sum(f["deuda_total"] for f in fam) == esperado
    assert {f["apoderado_id"] for f in fam} == {"A1", "A2"}
    assert fam[0]["apoderado_id"] == "A1"                       # mayor deuda primero


def test_ajuste_y_descuento():
    _reset()
    _jug("J1")
    cobros.generar_cargos_mes(2026, 12)
    cid = _cargos("J1", 1)[0]["id"]
    assert cobros.ajustar_monto_cargo(cid, -1, "beca") is False
    assert cobros.ajustar_monto_cargo(cid, 1000, "  ") is False
    assert cobros.ajustar_monto_cargo(cid, 1000, "beca hermano")
    c = _cargos("J1", 1)[0]
    assert c["monto"] == 1000.0 and c["nota"] == "beca hermano"
    assert cobros.actualizar_descuento_jugador("J1", 101) is False
    assert cobros.actualizar_descuento_jugador("J1", 25)
    assert DB.t("dim_jugador")[0]["descuento_pct"] == 25.0


def test_guardar_pago_reglas():
    _reset()
    DB.t("dim_apoderado").append({"id": "A1", "rut": "1-9", "nombre": "Apo"})
    _jug("J1", apo="A1")
    base = {"jugador_id": "J1", "monto": 10000, "metodo_pago": "Efectivo"}
    # Fecha futura rechazada
    assert database.guardar_pago(dict(base, concepto_id=1, mes_correspondiente="Diciembre",
                                      anio_correspondiente=2026, fecha_pago="2026-12-22")) is False
    # Matrícula: periodo constante, crea el cargo si falta y lleva apoderado_id
    assert database.guardar_pago(dict(base, concepto_id=2, mes_correspondiente=None,
                                      anio_correspondiente=None, fecha_pago="2026-12-21"))
    p = DB.t("fact_pagos")[-1]
    assert p["fk_tiempo_periodo"] == cobros.PERIODO_NO_APLICA and p["apoderado_id"] == "A1"
    assert len(_cargos("J1", 2)) == 1
    est = {v["concepto_id"]: v["estado"] for v in DB.vista_estado()}
    assert est[2] == "parcial"                                   # 10.000 de 32.000
    # Mensualidad con exceso: queda pagada (saldo negativo)
    cobros.generar_cargos_mes(2026, 12)
    assert database.guardar_pago(dict(base, monto=35000, concepto_id=1, mes_correspondiente="Diciembre",
                                      anio_correspondiente=2026, fecha_pago="2026-12-01"))
    v = next(v for v in DB.vista_estado() if v["concepto_id"] == 1)
    assert v["estado"] == "pagado" and v["saldo"] == -5000


def test_carga_masiva_jugadores_y_pagos():
    _reset()
    _jug("J0", rut="9-9")
    cobros.generar_cargos_mes(2026, 12)                         # mes ya emitido (1 cargo)
    filas = []
    for i, (rut, apo) in enumerate([("11111111-1", "5126663-3"), ("22222222-2", "5126663-3"),
                                    ("33333333-3", "7654321-6")], start=2):
        filas.append({"_fila": i, "rut": rut, "nombre": f"Niño {i}", "fecha_nacimiento": "2015-01-01",
                      "categoria_id": "C1", "apoderado_rut": apo, "apoderado_nombre": "Apo",
                      "apoderado_telefono": "+56 9 1234 5678", "apoderado_correo": "a@b.cl",
                      "telefono_emergencia": ""})
    filas.append(dict(filas[0], _fila=9))                       # RUT repetido -> falla esa fila
    ok, fallidos = carga_lote.guardar_jugadores_lote(filas)
    assert ok == 3 and [f for f, _ in fallidos] == [9], (ok, fallidos)
    assert len(DB.t("dim_apoderado")) == 2                       # hermanos comparten apoderado
    assert len(_cargos(concepto=2)) == 3 and len(_cargos(concepto=1)) == 4
    jid = DB.t("dim_jugador")[1]["id"]
    pagos = [{"_fila": 2, "jugador_id": jid, "concepto_id": 2, "monto": 32000, "metodo_pago": "Efectivo",
              "fecha_pago": "2026-12-01", "mes_correspondiente": None, "anio_correspondiente": None},
             {"_fila": 3, "jugador_id": jid, "concepto_id": 1, "monto": 30000, "metodo_pago": "Efectivo",
              "fecha_pago": "2026-12-01", "mes_correspondiente": "Diciembre", "anio_correspondiente": 2026}]
    ok, fallidos = carga_lote.guardar_pagos_lote(pagos)
    assert ok == 2 and not fallidos
    assert all(p.get("apoderado_id") for p in DB.t("fact_pagos")), DB.t("fact_pagos")
    assert {p["fk_tiempo_periodo"] for p in DB.t("fact_pagos")} == {19000101, 20261201}
    assert len(_cargos(jid, 2)) == 1                             # sigue habiendo UNA matrícula


def test_actualizar_jugador_rut_y_apoderado():
    _reset()
    DB.t("dim_apoderado").extend([{"id": "A1", "rut": "5126663-3", "nombre": "Apo Uno"},
                                  {"id": "A2", "rut": "7654321-6", "nombre": "Apo Dos"}])
    _jug("J1", apo="A1", rut="12345678-0")                     # RUT legado inválido
    # Sin cambiar el RUT inválido, se puede editar el nombre
    assert database.actualizar_jugador("J1", {"rut": "12.345.678-0", "nombre": "Nuevo"})
    assert DB.t("dim_jugador")[0]["rut"] == "12345678-0"
    # Cambiarlo a otro inválido: rechazado
    assert database.actualizar_jugador("J1", {"rut": "12345678-1"}) is False
    # RUT de apoderado que ya existe en otro: se vincula, no se duplica ni se pisa
    assert database.actualizar_jugador("J1", {"apoderado_rut": "7.654.321-6", "apoderado_nombre": "X"})
    assert DB.t("dim_jugador")[0]["apoderado_id"] == "A2"
    assert len(DB.t("dim_apoderado")) == 2 and DB.t("dim_apoderado")[1]["nombre"] == "Apo Dos"
    # Baja: conserva la categoría y anula futuros
    DB.t("fact_cargos").append({"id": "f", "jugador_id": "J1", "concepto_id": 1,
                                "fk_tiempo_periodo": 20270101, "monto": 1, "anulado": False})
    assert database.actualizar_jugador("J1", {"estado": "Inactivo"})
    j = DB.t("dim_jugador")[0]
    assert j["categoria_id"] == "C1" and _cargos("J1", 1)[0]["anulado"] is True


def test_asistencia_fecha_futura_rechazada():
    _reset()
    st.session_state["user"] = {"id": "P1", "rol": "Profesor"}
    regs = [{"jugador_id": "J1", "estado": "Justificado", "observacion": "Lesión"}]
    assert database.guardar_asistencia("2026-12-22", "C1", regs) is False
    assert not DB.t("fact_asistencia")
    database.asistencia_soporta_extendido = lambda: True
    assert database.guardar_asistencia("2026-12-21", "C1", regs)
    fila = DB.t("fact_asistencia")[0]
    assert fila["estado"] == "Justificado" and fila["observacion"] == "Lesión" and fila["profesor_id"] == "P1"


def _inscripciones():
    import backend.inscripciones as ins
    import backend.notificaciones as notif
    f = lambda: DB  # noqa: E731
    for mod in (ins, notif):
        for attr in ("get_supabase", "_get_admin_client"):
            if hasattr(mod, attr):
                setattr(mod, attr, f)
    ins._bucket_config = lambda: _BucketFalso()
    ins.hoy_chile = lambda: HOY
    ins.inscripciones_habilitadas.clear()
    return ins


def test_inscripcion_publica_aprobar_y_rechazar():
    _reset()
    ins = _inscripciones()
    base = {"apoderado_rut": "5.126.663-3", "apoderado_nombre": "María Asdrúbal Soto",
            "apoderado_correo": "Maria@Correo.cl", "apoderado_telefono": "+56 9 1234 5678",
            "telefono_emergencia": "987654321", "privacidad_aceptada": True,
            "jugadores": [{"rut": "22.222.222-2", "nombre": "Marty Soto", "fecha_nacimiento": "2015-03-01"}]}
    malos = [
        dict(base, apoderado_rut="5126663-4"),
        dict(base, apoderado_nombre="asdf qwerty"),
        dict(base, apoderado_correo="x@y"),
        dict(base, apoderado_telefono="22345678"),
        dict(base, privacidad_aceptada=False),
        dict(base, jugadores=[]),
        dict(base, jugadores=[{"rut": "5126663-3", "nombre": "Marty Soto", "fecha_nacimiento": "2015-03-01"}]),
        dict(base, jugadores=[{"rut": "22222222-2", "nombre": "Marty Soto", "fecha_nacimiento": "2026-12-30"}]),
        dict(base, jugadores=[{"rut": "22222222-2", "nombre": "Marty Soto", "fecha_nacimiento": "2015-03-01"}] * 2),
    ]
    for m in malos:
        r = ins.crear_solicitud_inscripcion(m)
        assert not r["ok"], (m, r)
    r = ins.crear_solicitud_inscripcion(base)
    assert r["ok"], r
    assert ins.crear_solicitud_inscripcion(base)["motivo"] == "pendiente_existente"
    sol = DB.t("solicitudes_inscripcion")[0]
    assert sol["apoderado_rut"] == "5126663-3" and sol["apoderado_correo"] == "maria@correo.cl"
    assert any(n.get("titulo") for n in DB.t("notificaciones"))

    cobros.generar_cargos_mes(2026, 12)  # sin activos: mes no emitido aún
    st.session_state["user"] = {"id": "ADM", "rol": "Administrador"}
    datos_apo = {"rut": sol["apoderado_rut"], "nombre": sol["apoderado_nombre"], "correo": sol["apoderado_correo"],
                 "telefono": sol["apoderado_telefono"], "telefono_emergencia": sol["telefono_emergencia"]}
    jug = [dict(sol["jugadores"][0], categoria_id=None)]
    assert not ins.aprobar_solicitud_inscripcion(sol["id"], datos_apo, jug, "https://app")["ok"]  # sin categoría
    jug[0]["categoria_id"] = "C1"
    r = ins.aprobar_solicitud_inscripcion(sol["id"], datos_apo, jug, "https://app", enviar_correo_auto=False)
    assert r["ok"], r
    j = DB.t("dim_jugador")[0]
    assert j["estado"] == "Activo" and j["apoderado_id"] == DB.t("dim_apoderado")[0]["id"]
    assert len(_cargos(j["id"], 2)) == 1                       # matrícula única
    assert DB.t("solicitudes_inscripcion")[0]["estado"] == "Aprobada"
    assert not ins.aprobar_solicitud_inscripcion(sol["id"], datos_apo, jug, "https://app")["ok"]  # ya aprobada
    assert not ins.rechazar_solicitud_inscripcion(sol["id"], "x")["ok"]                         # ya revisada


def test_token_invitacion_se_guarda_hasheado():
    """En la BD solo queda el hash del token: un Profesor que lea dim_apoderado no obtiene un token usable."""
    _reset()
    DB.t("dim_apoderado").append({"id": "A1", "rut": "11111111-1", "nombre": "Ana Pérez", "usuario_id": None})
    token = database.generar_token_registro("A1")
    assert token and len(token) >= 40
    guardado = DB.t("dim_apoderado")[0]["token_registro"]
    assert guardado != token and guardado == database._hash_token(token)
    r = database.validar_token_apoderado_detallado(token)
    assert r["estado"] == "valido", r
    assert database.validar_token_apoderado_detallado(guardado)["estado"] == "invalido"   # el hash NO sirve como token
    assert database.validar_token_apoderado_detallado("otro-token")["estado"] == "invalido"


def test_matricula_pagada_antes_del_sistema():
    """Alumnos antiguos: la matrícula queda saldada SIN crear un pago (la
    recaudación no se infla), es reversible y no toca cargos con abonos."""
    _reset()
    for j in ("J1", "J2", "J3"):
        _jug(j)
    cobros.asegurar_cargo_matricula("J1"); cobros.asegurar_cargo_matricula("J2"); cobros.asegurar_cargo_matricula("J3")
    DB.t("fact_pagos").append({"id": "p", "jugador_id": "J3", "concepto_id": 2,
                               "fk_tiempo_periodo": cobros.periodo_matricula(), "monto": 10000})
    cargo = {c["jugador_id"]: c["id"] for c in _cargos(concepto=2)}
    n = cobros.marcar_saldado_fuera_sistema([cargo["J1"], cargo["J2"], cargo["J3"]])
    assert n == 2                                             # J3 tenía un abono: no se toca
    est = {c["jugador_id"]: c for c in cobros.obtener_estado_cobros(2, cobros.periodo_matricula())}
    assert est["J1"]["estado"] == "pagado" and est["J1"]["saldo"] == 0 and est["J1"]["saldado_fuera"]
    assert est["J1"]["pagado"] == 0                           # sin ingreso inventado
    assert est["J3"]["estado"] == "parcial"
    assert len(DB.t("fact_pagos")) == 1                       # no se creó ningún pago
    assert cobros.registrar_entrega_uniforme_lote(["J1", "J2", "J1"]) == 2
    assert cobros.registrar_entrega_uniforme_lote(["J1"]) == 0   # ya estaba
    assert cobros.revertir_saldado_fuera_sistema([cargo["J1"]]) == 1
    est = {c["jugador_id"]: c for c in cobros.obtener_estado_cobros(2, cobros.periodo_matricula())}
    assert est["J1"]["estado"] == "pendiente" and est["J1"]["saldo"] == 32000


def test_carga_masiva_con_matricula_pagada():
    _reset()
    DB.t("dim_categoria").append({"id": "C1", "nombre": "Sub-10"})
    base = {"nombre": "Ana Pérez", "fecha_nacimiento": "2015-01-01", "categoria_id": "C1", "estado": "Activo",
            "apoderado_nombre": "Luis Pérez", "apoderado_rut": "5126663-3",
            "apoderado_telefono": "+56911111111", "telefono_emergencia": "+56922222222",
            "apoderado_correo": "luis@ejemplo.cl"}
    filas = [dict(base, rut="11111111-1", _fila="2", _matricula_pagada=True, _uniforme_entregado=True),
             dict(base, rut="22222222-2", nombre="Beto Pérez", _fila="3", _matricula_pagada=False,
                  _uniforme_entregado=False)]
    ok, fallidos = carga_lote.guardar_jugadores_lote(filas)
    assert ok == 2 and not fallidos, fallidos
    ids = {j["rut"]: j["id"] for j in DB.t("dim_jugador")}
    est = {c["jugador_id"]: c for c in cobros.obtener_estado_cobros(2, cobros.periodo_matricula())}
    assert est[ids["11111111-1"]]["estado"] == "pagado" and est[ids["11111111-1"]]["saldado_fuera"]
    assert est[ids["22222222-2"]]["estado"] == "pendiente"
    assert [e["jugador_id"] for e in DB.t("fact_entrega_uniforme")] == [ids["11111111-1"]]
    assert not DB.t("fact_pagos")


def test_guardar_jugador_rechaza_rut_invalido():
    _reset()
    DB.t("dim_categoria").append({"id": "C1", "nombre": "Sub-10"})
    base = {"nombre": "Ana Pérez", "fecha_nacimiento": "2015-01-01", "categoria_id": "C1", "estado": "Activo",
            "apoderado_nombre": "Luis Pérez", "apoderado_telefono": "+56 9 1111 1111",
            "telefono_emergencia": "+56 9 2222 2222", "apoderado_correo": "luis@ejemplo.cl"}
    # Dígito verificador malo en el jugador y luego en el apoderado: no se guarda nada
    assert not database.guardar_jugador(dict(base, rut="11111111-2", apoderado_rut="5126663-3"))
    assert not database.guardar_jugador(dict(base, rut="11111111-1", apoderado_rut="5126663-4"))
    assert not DB.t("dim_jugador") and not DB.t("dim_apoderado")
    # Con puntos y DV correcto sí se guarda, normalizado
    assert database.guardar_jugador(dict(base, rut="11.111.111-1", apoderado_rut="5.126.663-3"))
    assert [j["rut"] for j in DB.t("dim_jugador")] == ["11111111-1"]


def test_eliminar_categoria_con_jugadores_activos_se_bloquea():
    _reset()
    DB.t("dim_categoria").extend([{"id": "C1", "nombre": "Sub-10"}, {"id": "C2", "nombre": "Sub-12"}])
    _jug("J1", cat="C1")
    _jug("J2", estado="Inactivo", cat="C2")
    assert not database.eliminar_categoria("C1")          # tiene un activo
    assert database.eliminar_categoria("C2")              # solo inactivos: se permite
    assert [c["id"] for c in DB.t("dim_categoria")] == ["C1"]


if __name__ == "__main__":
    fallas = 0
    for nombre, fn in list(globals().items()):
        if nombre.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"OK    {nombre}")
            except Exception as e:  # noqa: BLE001
                fallas += 1
                import traceback
                print(f"FALLA {nombre}: {type(e).__name__}: {e}")
                traceback.print_exc()
    print("fallas:", fallas)
    sys.exit(1 if fallas else 0)
