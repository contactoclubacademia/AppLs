-- =============================================================================
-- QA 2026-12-22 — Endurecimiento RLS y limpieza de matrículas por temporada
-- Probada dentro de BEGIN ... ROLLBACK.
-- Nota: dim_apoderado.token_registro ya NO guarda el token en claro sino su SHA-256
-- (backend/database.py::_hash_token), por eso un Profesor que lea esa columna no
-- obtiene un token usable. No requiere cambios de SQL (0 tokens guardados hoy).
-- =============================================================================

-- 1) Comprobantes: el apoderado solo puede crear/editar comprobantes PENDIENTES
--    y SOLO de sus propios hijos. Antes podía insertar uno ya 'aprobado' (y así
--    reservar un num_operacion en uq_comprobante_num_operacion_aprobado) o con
--    el jugador_id de otra familia.
DROP POLICY IF EXISTS "Apoderado_Insert_comprobantes" ON public.fact_comprobantes_pendientes;
CREATE POLICY "Apoderado_Insert_comprobantes" ON public.fact_comprobantes_pendientes
  FOR INSERT TO authenticated
  WITH CHECK (
    (SELECT public.get_user_role()) = 'Apoderado'
    AND estado = 'pendiente'
    AND apoderado_id = (SELECT public.auth_apoderado_id())
    AND jugador_id IN (SELECT j.id FROM public.dim_jugador j
                       WHERE j.apoderado_id = (SELECT public.auth_apoderado_id()))
  );

DROP POLICY IF EXISTS "Apoderado_Update_comprobantes" ON public.fact_comprobantes_pendientes;
CREATE POLICY "Apoderado_Update_comprobantes" ON public.fact_comprobantes_pendientes
  FOR UPDATE TO authenticated
  USING (
    (SELECT public.get_user_role()) = 'Apoderado'
    AND estado = 'pendiente'
    AND apoderado_id = (SELECT public.auth_apoderado_id())
  )
  WITH CHECK (
    (SELECT public.get_user_role()) = 'Apoderado'
    AND estado = 'pendiente'
    AND apoderado_id = (SELECT public.auth_apoderado_id())
    AND jugador_id IN (SELECT j.id FROM public.dim_jugador j
                       WHERE j.apoderado_id = (SELECT public.auth_apoderado_id()))
  );

-- 2) dim_usuario: la lista de profesores (nombre, teléfono, permisos) era
--    legible por CUALQUIER autenticado, incluidos los apoderados.
DROP POLICY IF EXISTS "Profesores_Select_Profesores" ON public.dim_usuario;
CREATE POLICY "Profesores_Select_Profesores" ON public.dim_usuario
  FOR SELECT TO authenticated
  USING (rol = 'Profesor' AND (SELECT public.get_user_role()) IN ('Administrador', 'Profesor'));

-- 3) fact_pagos: el apoderado ve los pagos de SUS HIJOS (no solo los que
--    llevan su apoderado_id). Antes, un pago sin apoderado_id (registro manual
--    o carga masiva) o de un apoderado anterior quedaba invisible y
--    v_estado_cargos (security_invoker) mostraba ese mes como impago.
DROP POLICY IF EXISTS "Apoderado_Select_fact_pagos" ON public.fact_pagos;
CREATE POLICY "Apoderado_Select_fact_pagos" ON public.fact_pagos
  FOR SELECT TO authenticated
  USING (
    (SELECT public.get_user_role()) = 'Apoderado'
    AND (
      apoderado_id = (SELECT public.auth_apoderado_id())
      OR jugador_id IN (SELECT j.id FROM public.dim_jugador j
                        WHERE j.apoderado_id = (SELECT public.auth_apoderado_id()))
    )
  );

-- Backfill de los pagos sin apoderado_id
UPDATE public.fact_pagos p
   SET apoderado_id = j.apoderado_id
  FROM public.dim_jugador j
 WHERE j.id = p.jugador_id AND p.apoderado_id IS NULL AND j.apoderado_id IS NOT NULL;

-- 4) El Profesor no usa fact_cargos en ninguna pantalla: no debe leer deudas.
DROP POLICY IF EXISTS "Profesores_Select_fact_cargos" ON public.fact_cargos;

-- 5) Matrícula = un solo cargo de por vida (periodo 19000101). Quedaron cargos
--    de la eliminada "matrícula por temporada" (periodo 20260101) que inflan la
--    deuda por familia. Se borran solo si no tienen pagos asociados.
DELETE FROM public.fact_cargos c
 WHERE c.concepto_id = 2
   AND c.fk_tiempo_periodo <> 19000101
   AND NOT EXISTS (SELECT 1 FROM public.fact_pagos p
                    WHERE p.jugador_id = c.jugador_id AND p.concepto_id = 2
                      AND p.fk_tiempo_periodo = c.fk_tiempo_periodo);

ALTER TABLE public.fact_cargos
  ADD CONSTRAINT chk_matricula_periodo_unico
  CHECK (concepto_id <> 2 OR fk_tiempo_periodo = 19000101);
