-- =============================================================================
-- MIGRACIÓN: ELIMINAR POLÍTICAS RLS ANTIGUAS CON ROL {public}
-- =============================================================================
-- Descripción: Producción tenía, además de las políticas del repositorio, un
--              juego antiguo (admin_all_*, apo_*, prof_*) creado a mano. Como
--              las políticas permisivas se combinan con OR, esas políticas
--              anulaban las restricciones nuevas:
--                · prof_all_asi: cualquier profesor podía modificar o BORRAR la
--                  asistencia de cualquier categoría.
--                · prof_sel_jug / prof_sel_apo / prof_sel_usr: cualquier
--                  profesor leía todos los jugadores, apoderados (RUT,
--                  teléfonos, correos) y usuarios.
--
-- Cobertura tras el borrado (verificada contra pages/ y backend/):
--   · Administrador -> "Admins_All_*" en todas las tablas.
--   · Apoderado     -> "Apoderado_*" + Usuarios_Select_Self +
--                      Select_dim_horario_categoria / Profesores_Select_dim_* (true).
--   · Profesor      -> "Profesores_*" (solo su categoría). Faltaba UPDATE en
--                      fact_asistencia (el upsert diario lo necesita): se crea
--                      aquí si 20261116 no se aplicó.
--   · revisor       -> "revisor_lectura" (se conserva).
--
-- Depende de: 20261221_01_baseline_drift.sql
-- RIESGO: probar con una cuenta de Profesor (tomar asistencia, Inicio) y una
--         de Apoderado (portal, subir comprobante) después de aplicar.
-- Idempotente: se puede volver a ejecutar.
-- Fecha: 2026-12-21
-- =============================================================================

SET lock_timeout = '10s';

BEGIN;

-- 1. Política UPDATE para profesores (antes la cubría prof_all_asi)
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'public'
          AND tablename = 'fact_asistencia'
          AND policyname = 'Profesores_Update_fact_asistencia'
    ) THEN
        CREATE POLICY "Profesores_Update_fact_asistencia"
            ON public.fact_asistencia
            FOR UPDATE TO authenticated
            USING (
                public.get_user_role() = 'Profesor' AND
                categoria_id IN (SELECT id FROM public.dim_categoria WHERE profesor_id = auth.uid())
            )
            WITH CHECK (
                public.get_user_role() = 'Profesor' AND
                profesor_id = auth.uid() AND
                categoria_id IN (SELECT id FROM public.dim_categoria WHERE profesor_id = auth.uid())
            );
    END IF;
END $$;

-- 2. Borrar las políticas antiguas
DROP POLICY IF EXISTS admin_all_apo ON public.dim_apoderado;
DROP POLICY IF EXISTS apo_sel_apo   ON public.dim_apoderado;
DROP POLICY IF EXISTS prof_sel_apo  ON public.dim_apoderado;

DROP POLICY IF EXISTS admin_all_cat ON public.dim_categoria;
DROP POLICY IF EXISTS apo_sel_cat   ON public.dim_categoria;
DROP POLICY IF EXISTS prof_sel_cat  ON public.dim_categoria;

DROP POLICY IF EXISTS admin_all_hor ON public.dim_horario_categoria;
DROP POLICY IF EXISTS apo_sel_hor   ON public.dim_horario_categoria;
DROP POLICY IF EXISTS prof_sel_hor  ON public.dim_horario_categoria;

DROP POLICY IF EXISTS admin_all_jug ON public.dim_jugador;
DROP POLICY IF EXISTS apo_sel_jug   ON public.dim_jugador;
DROP POLICY IF EXISTS prof_sel_jug  ON public.dim_jugador;

DROP POLICY IF EXISTS admin_all_tie ON public.dim_tiempo;
DROP POLICY IF EXISTS apo_sel_tie   ON public.dim_tiempo;
DROP POLICY IF EXISTS prof_sel_tie  ON public.dim_tiempo;

DROP POLICY IF EXISTS admin_all_usr ON public.dim_usuario;
DROP POLICY IF EXISTS apo_sel_usr   ON public.dim_usuario;
DROP POLICY IF EXISTS prof_sel_usr  ON public.dim_usuario;

DROP POLICY IF EXISTS admin_all_asi ON public.fact_asistencia;
DROP POLICY IF EXISTS apo_sel_asi   ON public.fact_asistencia;
DROP POLICY IF EXISTS prof_all_asi  ON public.fact_asistencia;

DROP POLICY IF EXISTS admin_all_com ON public.fact_comprobantes_pendientes;
DROP POLICY IF EXISTS apo_ins_com   ON public.fact_comprobantes_pendientes;
DROP POLICY IF EXISTS apo_sel_com   ON public.fact_comprobantes_pendientes;

DROP POLICY IF EXISTS admin_all_pag ON public.fact_pagos;
DROP POLICY IF EXISTS apo_sel_pag   ON public.fact_pagos;

COMMIT;

-- =============================================================================
-- VERIFICACIÓN (no debe quedar ninguna política con rol {public} en public)
-- =============================================================================
-- SELECT tablename, policyname, roles FROM pg_policies
--  WHERE schemaname = 'public' AND 'public' = ANY (roles);
-- SELECT policyname FROM pg_policies
--  WHERE tablename = 'fact_asistencia' ORDER BY 1;
