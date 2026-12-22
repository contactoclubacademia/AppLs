"""Cliente Supabase falso, en memoria, para probar la lógica sin tocar la BD.

Soporta lo que usa la app: table().select/insert/upsert/update/delete con
filtros eq/neq/gt/gte/lt/lte/in_/is_/not_, order, limit, range y execute.
La "vista" v_estado_cargos se calcula al vuelo desde fact_cargos y fact_pagos,
igual que la definición real (excluye anulados; estado pagado/parcial/pendiente).
"""
import copy
import uuid

UNIQUES = {
    "fact_cargos": [("jugador_id", "concepto_id", "fk_tiempo_periodo")],
    "dim_jugador": [("rut",)],
    "dim_apoderado": [("rut",)],
    "fact_asistencia": [("fk_tiempo", "jugador_id")],
    "fact_entrega_uniforme": [("jugador_id",)],
}


# Valores por defecto de columnas (como los DEFAULT de la base real)
DEFAULTS = {
    "fact_cargos": {"anulado": False, "saldado_fuera_sistema": False},
}


class ErrorDuplicado(Exception):
    pass


class _Res:
    def __init__(self, data):
        self.data = data
        self.count = len(data) if isinstance(data, list) else None


class _Query:
    def __init__(self, db, tabla, op="select", payload=None, **opts):
        self.db, self.tabla, self.op, self.payload, self.opts = db, tabla, op, payload, opts
        self.filtros, self._limit, self._range, self._neg = [], None, None, False

    # ---- filtros ----
    def _f(self, fn):
        neg, self._neg = self._neg, False
        self.filtros.append((lambda r: not fn(r)) if neg else fn)
        return self

    def eq(self, c, v): return self._f(lambda r: r.get(c) == v)
    def neq(self, c, v): return self._f(lambda r: r.get(c) != v)
    def gt(self, c, v): return self._f(lambda r: r.get(c) is not None and r.get(c) > v)
    def gte(self, c, v): return self._f(lambda r: r.get(c) is not None and r.get(c) >= v)
    def lt(self, c, v): return self._f(lambda r: r.get(c) is not None and r.get(c) < v)
    def lte(self, c, v): return self._f(lambda r: r.get(c) is not None and r.get(c) <= v)
    def in_(self, c, vs): return self._f(lambda r: r.get(c) in list(vs))
    def ilike(self, c, v): return self._f(lambda r: str(r.get(c) or '').lower() == str(v).lower())

    def is_(self, c, v):
        return self._f(lambda r: r.get(c) is None if v in ("null", None) else r.get(c) == v)

    @property
    def not_(self):
        self._neg = True
        return self

    def order(self, *a, **k): return self
    def limit(self, n): self._limit = n; return self
    def range(self, a, b): self._range = (a, b); return self
    def select(self, *a, **k): return self

    # ---- ejecución ----
    def _filas(self):
        return self.db.vista_estado() if self.tabla == "v_estado_cargos" else self.db.t(self.tabla)

    def _match(self, r):
        return all(f(r) for f in self.filtros)

    def execute(self):
        db = self.db
        if self.op == "select":
            out = [copy.deepcopy(r) for r in self._filas() if self._match(r)]
            if self._range:
                out = out[self._range[0]: self._range[1] + 1]
            if self._limit is not None:
                out = out[: self._limit]
            return _Res(out)
        if self.op in ("insert", "upsert"):
            filas = self.payload if isinstance(self.payload, list) else [self.payload]
            db.llamadas.append((self.tabla, self.op, len(filas)))
            if self.op == "insert":
                # Atómico como Postgres: si una fila choca (con la tabla o con
                # otra del mismo lote), no se inserta ninguna.
                vistos = []
                for f in filas:
                    if db.choque(self.tabla, f) is not None or any(
                        all(f.get(c) is not None and f.get(c) == v.get(c) for c in cols)
                        for cols in UNIQUES.get(self.tabla, []) for v in vistos
                    ):
                        raise ErrorDuplicado(f"duplicate key value violates unique constraint ({self.tabla})")
                    vistos.append(f)
            out = []
            for f in filas:
                f = dict(f)
                choque = db.choque(self.tabla, f)
                if choque is not None:
                    if self.op == "insert":
                        raise ErrorDuplicado(f"duplicate key value violates unique constraint ({self.tabla})")
                    if self.opts.get("ignore_duplicates"):
                        continue
                    choque.update(f)
                    out.append(copy.deepcopy(choque))
                    continue
                f.setdefault("id", str(uuid.uuid4()))
                for k_def, v_def in DEFAULTS.get(self.tabla, {}).items():
                    f.setdefault(k_def, v_def)
                if self.tabla == "fact_cargos":
                    f.setdefault("anulado", False)
                db.t(self.tabla).append(f)
                out.append(copy.deepcopy(f))
            return _Res(out)
        if self.op == "update":
            db.llamadas.append((self.tabla, "update", None))
            out = []
            for r in db.t(self.tabla):
                if self._match(r):
                    r.update(self.payload)
                    out.append(copy.deepcopy(r))
            return _Res(out)
        if self.op == "delete":
            db.llamadas.append((self.tabla, "delete", None))
            quedan, out = [], []
            for r in db.t(self.tabla):
                (out if self._match(r) else quedan).append(r)
            db.tablas[self.tabla] = quedan
            return _Res(out)
        raise ValueError(self.op)


class _Tabla:
    def __init__(self, db, n): self.db, self.n = db, n
    def select(self, *a, **k): return _Query(self.db, self.n, "select")
    def insert(self, p, **k): return _Query(self.db, self.n, "insert", p)
    def upsert(self, p, on_conflict=None, ignore_duplicates=False, **k):
        return _Query(self.db, self.n, "upsert", p, ignore_duplicates=ignore_duplicates)
    def update(self, p, **k): return _Query(self.db, self.n, "update", p)
    def delete(self, **k): return _Query(self.db, self.n, "delete")


class FakeSupabase:
    def __init__(self):
        self.tablas: dict = {}
        self.llamadas: list = []

    def t(self, n):
        return self.tablas.setdefault(n, [])

    def table(self, n):
        return _Tabla(self, n)

    def choque(self, tabla, fila):
        if tabla == "dim_tiempo":
            return next((r for r in self.t(tabla) if r.get("id_tiempo") == fila.get("id_tiempo")), None)
        for cols in UNIQUES.get(tabla, []):
            if all(fila.get(c) is not None for c in cols):
                for r in self.t(tabla):
                    if all(r.get(c) == fila.get(c) for c in cols):
                        return r
        return None

    def vista_estado(self):
        out = []
        for c in self.t("fact_cargos"):
            if c.get("anulado"):
                continue
            pagado = sum(float(p["monto"]) for p in self.t("fact_pagos")
                         if p["jugador_id"] == c["jugador_id"] and p["concepto_id"] == c["concepto_id"]
                         and p["fk_tiempo_periodo"] == c["fk_tiempo_periodo"])
            monto = float(c["monto"])
            fuera = bool(c.get("saldado_fuera_sistema"))
            estado = "pagado" if (fuera or pagado >= monto) else ("parcial" if pagado > 0 else "pendiente")
            out.append({"cargo_id": c["id"], "jugador_id": c["jugador_id"], "concepto_id": c["concepto_id"],
                        "fk_tiempo_periodo": c["fk_tiempo_periodo"], "monto": monto, "pagado": pagado,
                        "saldo": 0.0 if fuera else monto - pagado, "estado": estado,
                        "saldado_fuera_sistema": fuera})
        return out
