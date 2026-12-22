-- =============================================================================
-- MIGRACIÓN: COBROS (MATRÍCULA + MENSUALIDAD) Y ENTREGA DE UNIFORME
-- =============================================================================
-- Descripción: Separa la DEUDA del PAGO, que hasta ahora estaban fundidos en
--              fact_pagos. El sistema deducía lo que un jugador debía
--              comparando sus pagos contra un precio global escrito a mano en
--              el código, y eso provocaba que al cambiar el precio se
--              reevaluaran también los meses ya cerrados.
--
--              Con este modelo cada cargo CONGELA su monto al crearse, así que
--              un cambio de precio solo afecta a los cargos posteriores y el
--              histórico queda intacto sin necesidad de tablas de vigencia.
--
-- Decisiones de modelado dimensional (estrella / copo de nieve):
--   · Las dos tablas de hechos NO se referencian entre sí. Se cruzan por sus
--     dimensiones conformadas (jugador + concepto + periodo), que es la técnica
--     de "drill-across". Una FK de hecho a hecho rompería el modelo.
--   · Ninguna FK de hechos admite NULL. La matrícula no tiene periodo mensual,
--     así que apunta al miembro "No aplica" de dim_tiempo en vez de a NULL.
--   · La entrega del uniforme es un EVENTO con fecha, no un atributo del
--     jugador: va como tabla de hechos sin métrica (factless fact table).
--   · dim_concepto_cobro.monto_actual es un atributo tipo 1 (se sobrescribe):
--     sirve únicamente de valor por defecto al crear cargos nuevos. La historia
--     de precios vive congelada en fact_cargos.monto.
--
-- Claves: catálogo estático -> clave entera (mismo criterio que dim_tiempo).
--         Entidades de negocio -> uuid (como el resto del esquema).
--
-- Idempotente: se puede volver a ejecutar sin romper nada.
-- Fecha: 2026-12-05
-- =============================================================================

SET lock_timeout = '10s';

BEGIN;

-- -----------------------------------------------------------------------------
-- 1. DIMENSIÓN: CONCEPTOS COBRABLES
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.dim_concepto_cobro (
    id_concepto  integer PRIMARY KEY,
    clave        text    NOT NULL UNIQUE,     -- clave natural de negocio
    nombre       text    NOT NULL,
    periodicidad text    NOT NULL CHECK (periodicidad IN ('mensual', 'unico')),
    -- Valor por defecto para cargos NUEVOS. No es el histórico: ese se congela
    -- en fact_cargos.monto al momento de generar cada cargo.
    monto_actual numeric NOT NULL CHECK (monto_actual >= 0),
    activo       boolean NOT NULL DEFAULT true
);

COMMENT ON COLUMN public.dim_concepto_cobro.monto_actual IS
    'Atributo tipo 1: valor por defecto al crear cargos. El histórico vive en fact_cargos.monto.';

INSERT INTO public.dim_concepto_cobro (id_concepto, clave, nombre, periodicidad, monto_actual)
VALUES (1, 'mensualidad', 'Mensualidad', 'mensual', 29000),
       (2, 'matricula',   'Matrícula',   'unico',   32000)
ON CONFLICT (id_concepto) DO NOTHING;

-- -----------------------------------------------------------------------------
-- 2. MIEMBRO "NO APLICA" EN dim_tiempo
-- -----------------------------------------------------------------------------
-- Evita FK nulas en los hechos. La matrícula es un cobro único y no pertenece a
-- ningún mes, pero igual necesita apuntar a dim_tiempo. Queda fuera del rango
-- generado (2023-2035), así que no colisiona con ninguna fecha real.
INSERT INTO public.dim_tiempo (id_tiempo, fecha, anio, mes, dia, trimestre, dia_semana)
VALUES (19000101, DATE '1900-01-01', 1900, 1, 1, 1, 1)
ON CONFLICT (id_tiempo) DO NOTHING;

-- -----------------------------------------------------------------------------
-- 3. HECHO: CARGOS (LA DEUDA)
-- -----------------------------------------------------------------------------
-- Grano: una fila por jugador, concepto y periodo.
CREATE TABLE IF NOT EXISTS public.fact_cargos (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    jugador_id        uuid    NOT NULL REFERENCES public.dim_jugador(id) ON DELETE CASCADE,
    concepto_id       integer NOT NULL REFERENCES public.dim_concepto_cobro(id_concepto),
    fk_tiempo_periodo integer NOT NULL REFERENCES public.dim_tiempo(id_tiempo),
    -- Monto congelado: copia de dim_concepto_cobro.monto_actual al crear el
    -- cargo. Puede editarse por jugador para becas o descuentos.
    monto             numeric NOT NULL CHECK (monto >= 0),
    anulado           boolean NOT NULL DEFAULT false,
    motivo_anulacion  text,
    creado_en         timestamptz DEFAULT now(),
    creado_por        uuid REFERENCES auth.users(id),
    -- Una mensualidad por jugador y mes. Y como la matrícula usa siempre el
    -- mismo periodo ("No aplica"), esto impone además UNA SOLA MATRÍCULA por
    -- jugador: la regla de negocio la garantiza la base, no la aplicación.
    CONSTRAINT uq_cargo_jugador_concepto_periodo
        UNIQUE (jugador_id, concepto_id, fk_tiempo_periodo)
);

CREATE INDEX IF NOT EXISTS idx_cargos_jugador  ON public.fact_cargos(jugador_id);
CREATE INDEX IF NOT EXISTS idx_cargos_periodo  ON public.fact_cargos(fk_tiempo_periodo);
CREATE INDEX IF NOT EXISTS idx_cargos_concepto ON public.fact_cargos(concepto_id);

-- -----------------------------------------------------------------------------
-- 4. HECHO: ENTREGA DE UNIFORME (SIN MÉTRICA)
-- -----------------------------------------------------------------------------
-- Factless fact table: registra que el evento ocurrió, con su fecha y su
-- responsable. El derecho al uniforme NO se guarda aquí: se deriva de tener la
-- matrícula pagada, para que no haya dos fuentes de verdad que se contradigan.
CREATE TABLE IF NOT EXISTS public.fact_entrega_uniforme (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    jugador_id  uuid    NOT NULL REFERENCES public.dim_jugador(id) ON DELETE CASCADE,
    fk_tiempo   integer NOT NULL REFERENCES public.dim_tiempo(id_tiempo),
    usuario_id  uuid REFERENCES public.dim_usuario(id),   -- quién lo entregó
    observacion text,
    creado_en   timestamptz DEFAULT now(),
    CONSTRAINT uq_entrega_uniforme_jugador UNIQUE (jugador_id)
);

CREATE INDEX IF NOT EXISTS idx_entrega_uniforme_tiempo ON public.fact_entrega_uniforme(fk_tiempo);

-- -----------------------------------------------------------------------------
-- 5. fact_pagos GANA LA DIMENSIÓN CONCEPTO
-- -----------------------------------------------------------------------------
-- Se añade la FK a la dimensión, NO una FK al cargo: los hechos se cruzan por
-- dimensiones compartidas. El DEFAULT 1 deja correctos los pagos ya existentes,
-- que eran todos mensualidades.
ALTER TABLE public.fact_pagos
    ADD COLUMN IF NOT EXISTS concepto_id integer NOT NULL DEFAULT 1
        REFERENCES public.dim_concepto_cobro(id_concepto);

CREATE INDEX IF NOT EXISTS idx_pagos_concepto ON public.fact_pagos(concepto_id);
CREATE INDEX IF NOT EXISTS idx_pagos_jugador_periodo
    ON public.fact_pagos(jugador_id, concepto_id, fk_tiempo_periodo);

-- -----------------------------------------------------------------------------
-- 6. VISTA DE ESTADO (DRILL-ACROSS)
-- -----------------------------------------------------------------------------
-- Cruza los dos hechos por sus dimensiones conformadas. Es la ÚNICA fuente de
-- verdad del estado de un cobro: antes el panel de administración y el portal
-- del apoderado lo calculaban cada uno por su cuenta, contra constantes
-- distintas escritas a mano, y podían contradecirse.
--
-- security_invoker = true es imprescindible: sin él la vista se ejecuta con los
-- permisos de su dueño y SALTARÍA el RLS de las tablas de abajo, dejando que un
-- apoderado viera los cobros de todos. Requiere PostgreSQL 15+.
CREATE OR REPLACE VIEW public.v_estado_cargos
WITH (security_invoker = true) AS
SELECT
    c.id                                 AS cargo_id,
    c.jugador_id,
    c.concepto_id,
    c.fk_tiempo_periodo,
    c.monto,
    COALESCE(SUM(p.monto), 0)            AS pagado,
    c.monto - COALESCE(SUM(p.monto), 0)  AS saldo,
    CASE
        WHEN COALESCE(SUM(p.monto), 0) >= c.monto THEN 'pagado'
        WHEN COALESCE(SUM(p.monto), 0) >  0       THEN 'parcial'
        ELSE 'pendiente'
    END                                  AS estado
FROM public.fact_cargos c
LEFT JOIN public.fact_pagos p
       ON  p.jugador_id        = c.jugador_id
       AND p.concepto_id       = c.concepto_id
       AND p.fk_tiempo_periodo = c.fk_tiempo_periodo
WHERE NOT c.anulado
GROUP BY c.id, c.jugador_id, c.concepto_id, c.fk_tiempo_periodo, c.monto;

-- -----------------------------------------------------------------------------
-- 7. SEGURIDAD (RLS)
-- -----------------------------------------------------------------------------
ALTER TABLE public.dim_concepto_cobro    ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.fact_cargos           ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.fact_entrega_uniforme ENABLE ROW LEVEL SECURITY;

-- 7.1 Administrador: control total
DROP POLICY IF EXISTS "Admins_All_dim_concepto_cobro" ON public.dim_concepto_cobro;
CREATE POLICY "Admins_All_dim_concepto_cobro" ON public.dim_concepto_cobro
    TO authenticated USING (public.get_user_role() = 'Administrador');

DROP POLICY IF EXISTS "Admins_All_fact_cargos" ON public.fact_cargos;
CREATE POLICY "Admins_All_fact_cargos" ON public.fact_cargos
    TO authenticated USING (public.get_user_role() = 'Administrador');

DROP POLICY IF EXISTS "Admins_All_fact_entrega_uniforme" ON public.fact_entrega_uniforme;
CREATE POLICY "Admins_All_fact_entrega_uniforme" ON public.fact_entrega_uniforme
    TO authenticated USING (public.get_user_role() = 'Administrador');

-- 7.2 El catálogo de conceptos lo lee cualquiera autenticado: el portal del
--     apoderado necesita el nombre y el monto para mostrar lo que debe.
DROP POLICY IF EXISTS "Autenticados_Select_dim_concepto_cobro" ON public.dim_concepto_cobro;
CREATE POLICY "Autenticados_Select_dim_concepto_cobro" ON public.dim_concepto_cobro
    FOR SELECT TO authenticated USING (true);

-- 7.3 Apoderado: solo los cobros de SUS jugadores.
--     fact_cargos no guarda apoderado_id (sería desnormalizar), así que se
--     resuelve atravesando dim_jugador, igual que el resto del copo de nieve.
DROP POLICY IF EXISTS "Apoderado_Select_fact_cargos" ON public.fact_cargos;
CREATE POLICY "Apoderado_Select_fact_cargos" ON public.fact_cargos
    FOR SELECT TO authenticated
    USING (
        public.get_user_role() = 'Apoderado' AND
        jugador_id IN (
            SELECT j.id FROM public.dim_jugador j
            WHERE j.apoderado_id = (
                SELECT apoderado_id FROM public.dim_usuario WHERE id = auth.uid()
            )
        )
    );

DROP POLICY IF EXISTS "Apoderado_Select_fact_entrega_uniforme" ON public.fact_entrega_uniforme;
CREATE POLICY "Apoderado_Select_fact_entrega_uniforme" ON public.fact_entrega_uniforme
    FOR SELECT TO authenticated
    USING (
        public.get_user_role() = 'Apoderado' AND
        jugador_id IN (
            SELECT j.id FROM public.dim_jugador j
            WHERE j.apoderado_id = (
                SELECT apoderado_id FROM public.dim_usuario WHERE id = auth.uid()
            )
        )
    );

-- 7.4 Profesor: lee los cobros de los jugadores de su categoría (solo lectura),
--     coherente con las políticas que ya tiene sobre dim_jugador.
DROP POLICY IF EXISTS "Profesores_Select_fact_cargos" ON public.fact_cargos;
CREATE POLICY "Profesores_Select_fact_cargos" ON public.fact_cargos
    FOR SELECT TO authenticated
    USING (
        public.get_user_role() = 'Profesor' AND
        jugador_id IN (
            SELECT j.id FROM public.dim_jugador j
            WHERE j.categoria_id IN (
                SELECT id FROM public.dim_categoria WHERE profesor_id = auth.uid()
            )
        )
    );

COMMIT;

-- =============================================================================
-- VERIFICACIÓN (ejecutar después, debe devolver todo en orden)
-- =============================================================================
-- SELECT * FROM public.dim_concepto_cobro;
-- SELECT COUNT(*) AS pagos_sin_concepto FROM public.fact_pagos WHERE concepto_id IS NULL;
-- SELECT relname, relrowsecurity FROM pg_class
--  WHERE relname IN ('fact_cargos','fact_entrega_uniforme','dim_concepto_cobro');
-- SELECT table_name, is_insertable_into FROM information_schema.views
--  WHERE table_name = 'v_estado_cargos';
