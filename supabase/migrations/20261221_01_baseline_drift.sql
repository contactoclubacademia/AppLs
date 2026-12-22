-- =============================================================================
-- MIGRACIÓN: LÍNEA BASE DEL DRIFT DE ESQUEMA (PRODUCCIÓN vs REPOSITORIO)
-- =============================================================================
-- Descripción: La auditoría del 2026-12-21 comparó la base de producción con
--              supabase/migrations/ y encontró objetos que existían en la base
--              pero en ningún archivo del repositorio (se crearon a mano en el
--              SQL Editor). Esta migración los deja documentados para que el
--              esquema se pueda reconstruir desde el repo.
--
-- Qué NO estaba en el repo:
--   1. Funciones auth_user_role(), auth_apoderado_id() (SECURITY DEFINER),
--      fn_snapshot_categoria() y fn_valida_profesor() (trigger functions).
--   2. Rol de base de datos "revisor" (solo lectura, usado por herramientas
--      externas como Looker Studio) y sus políticas "revisor_lectura".
--   3. Un juego completo de políticas antiguas con rol {public} (admin_all_*,
--      apo_*, prof_*). Se documentan aquí y se ELIMINAN en
--      20261221_02_rls_limpieza_legacy.sql porque abren más de lo debido.
--   4. Políticas de Storage del bucket "comprobantes".
--
-- Qué estaba en el repo pero NO en producción (pendiente de aplicar):
--   · 20261116_asistencia_justificado_obs.sql: falta la columna
--     fact_asistencia.observacion y la política Profesores_Update_fact_asistencia
--     (el enum 'Justificado' sí existe porque lo agregó 20261201).
--   · 20261209_notificaciones.sql: la tabla notificaciones no existe.
--   Ambas son idempotentes: aplicarlas ANTES de esta.
--
-- Observaciones:
--   · fn_snapshot_categoria y fn_valida_profesor NO están asociadas a ningún
--     trigger. fn_valida_profesor además lee public.usuarios, tabla que ya no
--     existe (resto del esquema antiguo). Se conservan para no romper nada,
--     pero son código muerto: candidatas a DROP FUNCTION.
--   · Las funciones se recrean con search_path fijo (lint 0011 del advisor).
--
-- Idempotente: se puede volver a ejecutar.
-- Fecha: 2026-12-21
-- =============================================================================

SET lock_timeout = '10s';

BEGIN;

-- -----------------------------------------------------------------------------
-- 1. FUNCIONES QUE SOLO EXISTÍAN EN PRODUCCIÓN
-- -----------------------------------------------------------------------------

-- Rol del usuario autenticado (variante antigua de get_user_role)
CREATE OR REPLACE FUNCTION public.auth_user_role()
RETURNS text
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
  SELECT rol FROM public.dim_usuario WHERE id = auth.uid();
$$;

-- apoderado_id vinculado al usuario autenticado
CREATE OR REPLACE FUNCTION public.auth_apoderado_id()
RETURNS uuid
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
  SELECT apoderado_id FROM public.dim_usuario WHERE id = auth.uid();
$$;

-- Trigger function (sin trigger asociado): copiaba la categoría del jugador
-- en la fila de asistencia si venía vacía.
CREATE OR REPLACE FUNCTION public.fn_snapshot_categoria()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
BEGIN
  IF NEW.categoria_id IS NULL THEN
    SELECT categoria_id INTO NEW.categoria_id
    FROM public.dim_jugador
    WHERE id = NEW.jugador_id;
  END IF;
  RETURN NEW;
END;
$$;

-- Trigger function (sin trigger asociado, referencia la tabla inexistente
-- public.usuarios). Se conserva tal cual estaba en producción.
CREATE OR REPLACE FUNCTION public.fn_valida_profesor()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
DECLARE
    v_rol text;
BEGIN
    IF NEW.profesor_id IS NOT NULL THEN
        SELECT rol INTO v_rol
        FROM public.usuarios
        WHERE id = NEW.profesor_id;

        IF v_rol IS NULL THEN
            RAISE EXCEPTION 'El profesor_id especificado no existe en la tabla usuarios.';
        END IF;

        IF v_rol NOT IN ('Profesor', 'Profesor/Entrenador') THEN
            RAISE EXCEPTION 'El usuario asignado no tiene rol de Profesor. Rol actual: %', v_rol;
        END IF;
    END IF;

    RETURN NEW;
END;
$$;

-- -----------------------------------------------------------------------------
-- 2. ROL "revisor" (solo lectura) Y SUS POLÍTICAS
-- -----------------------------------------------------------------------------
-- El rol existe en producción. Sus atributos (LOGIN, contraseña) no se
-- versionan aquí a propósito: se crea sin LOGIN si falta y la credencial se
-- gestiona fuera del repositorio.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'revisor') THEN
        CREATE ROLE revisor NOLOGIN;
    END IF;
END $$;

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'dim_apoderado', 'dim_categoria', 'dim_horario_categoria', 'dim_jugador',
        'dim_tiempo', 'dim_usuario', 'fact_asistencia',
        'fact_comprobantes_pendientes', 'fact_pagos'
    ] LOOP
        IF NOT EXISTS (
            SELECT 1 FROM pg_policies
            WHERE schemaname = 'public' AND tablename = t AND policyname = 'revisor_lectura'
        ) THEN
            EXECUTE format(
                'CREATE POLICY revisor_lectura ON public.%I FOR SELECT TO revisor USING (true)', t
            );
        END IF;
    END LOOP;
END $$;

-- -----------------------------------------------------------------------------
-- 3. POLÍTICAS ANTIGUAS CON ROL {public} (SOLO DOCUMENTACIÓN)
-- -----------------------------------------------------------------------------
-- Existían así en producción. NO se recrean: 20261221_02 las elimina.
--   dim_apoderado:   admin_all_apo (ALL, auth_user_role()='Administrador'),
--                    apo_sel_apo (SELECT, id = auth_apoderado_id()),
--                    prof_sel_apo (SELECT, auth_user_role()='Profesor')  <- TODOS los apoderados
--   dim_categoria:   admin_all_cat, apo_sel_cat, prof_sel_cat
--   dim_horario_categoria: admin_all_hor, apo_sel_hor, prof_sel_hor
--   dim_jugador:     admin_all_jug, apo_sel_jug,
--                    prof_sel_jug (SELECT, auth_user_role()='Profesor')  <- TODOS los jugadores
--   dim_tiempo:      admin_all_tie, apo_sel_tie, prof_sel_tie
--   dim_usuario:     admin_all_usr, apo_sel_usr (id = auth.uid()),
--                    prof_sel_usr (SELECT, auth_user_role()='Profesor')  <- TODOS los usuarios
--   fact_asistencia: admin_all_asi, apo_sel_asi,
--                    prof_all_asi (ALL, auth_user_role()='Profesor')     <- cualquier profesor
--                                                                         edita/borra TODA la asistencia
--   fact_comprobantes_pendientes: admin_all_com, apo_ins_com, apo_sel_com
--   fact_pagos:      admin_all_pag, apo_sel_pag
-- Las políticas RLS permisivas se combinan con OR: estas anulaban las
-- restricciones por categoría de las políticas "Profesores_*".

-- -----------------------------------------------------------------------------
-- 4. STORAGE: BUCKET "comprobantes"
-- -----------------------------------------------------------------------------
-- Existían en producción (creadas desde el Dashboard). Se documentan de forma
-- idempotente. Nota: SELECT permite a cualquier autenticado leer cualquier
-- comprobante si conoce la ruta; endurecerlo por carpeta de apoderado queda
-- fuera de esta migración.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = 'storage') THEN
        IF NOT EXISTS (
            SELECT 1 FROM pg_policies
            WHERE schemaname = 'storage' AND tablename = 'objects'
              AND policyname = 'Permitir leer comprobantes k8lwzj_0'
        ) THEN
            CREATE POLICY "Permitir leer comprobantes k8lwzj_0" ON storage.objects
                FOR SELECT TO authenticated USING (bucket_id = 'comprobantes');
        END IF;
        IF NOT EXISTS (
            SELECT 1 FROM pg_policies
            WHERE schemaname = 'storage' AND tablename = 'objects'
              AND policyname = 'Permitir subir comprobantes k8lwzj_0'
        ) THEN
            CREATE POLICY "Permitir subir comprobantes k8lwzj_0" ON storage.objects
                FOR INSERT TO authenticated WITH CHECK (bucket_id = 'comprobantes');
        END IF;
    END IF;
END $$;

COMMIT;

-- =============================================================================
-- VERIFICACIÓN
-- =============================================================================
-- SELECT proname, prosecdef, proconfig FROM pg_proc
--  WHERE pronamespace = 'public'::regnamespace ORDER BY 1;   -- proconfig con search_path
-- SELECT tablename, policyname FROM pg_policies
--  WHERE policyname = 'revisor_lectura' ORDER BY 1;
