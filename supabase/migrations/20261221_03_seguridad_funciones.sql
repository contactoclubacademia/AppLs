-- =============================================================================
-- MIGRACIÓN: ENDURECER FUNCIONES SECURITY DEFINER (ADVISOR DE SUPABASE)
-- =============================================================================
-- Descripción: Corrige los avisos del Security Advisor:
--   · 0011 function_search_path_mutable: 6 funciones sin search_path fijo.
--     Una función SECURITY DEFINER sin search_path puede resolver nombres en
--     un esquema controlado por quien la llama.
--   · 0028 anon_security_definer_function_executable: get_user_role,
--     auth_user_role, auth_apoderado_id y handle_new_user eran ejecutables
--     por anon vía /rest/v1/rpc/...
--   · 0029 (authenticated): handle_new_user es una función de trigger y nadie
--     debe llamarla por RPC.
--
-- OJO: get_user_role / auth_user_role / auth_apoderado_id se evalúan dentro
-- de las políticas RLS con el rol del que consulta (authenticated), así que
-- authenticated DEBE conservar EXECUTE. El aviso 0029 sobre ellas es esperado.
-- PostgreSQL concede EXECUTE a PUBLIC por defecto: revocar solo a anon no
-- basta, hay que revocar a PUBLIC y volver a conceder a quien corresponda.
--
-- Las funciones de trigger no comprueban EXECUTE al dispararse, así que
-- revocar a handle_new_user no rompe el alta de usuarios.
--
-- Depende de: 20261221_01 (crea auth_user_role / auth_apoderado_id con
--             search_path) y 20261221_02 (quita las políticas {public} que
--             anon podía evaluar).
-- Idempotente: se puede volver a ejecutar.
-- Fecha: 2026-12-21
-- =============================================================================

SET lock_timeout = '10s';

BEGIN;

-- 1. search_path fijo en las 6 funciones señaladas
ALTER FUNCTION public.get_user_role()          SET search_path = public, pg_temp;
ALTER FUNCTION public.handle_new_user()        SET search_path = public, pg_temp;
ALTER FUNCTION public.auth_user_role()         SET search_path = public, pg_temp;
ALTER FUNCTION public.auth_apoderado_id()      SET search_path = public, pg_temp;
ALTER FUNCTION public.fn_snapshot_categoria()  SET search_path = public, pg_temp;
ALTER FUNCTION public.fn_valida_profesor()     SET search_path = public, pg_temp;

-- 2. Funciones usadas por RLS: fuera anon, dentro authenticated
REVOKE EXECUTE ON FUNCTION public.get_user_role()     FROM PUBLIC, anon;
REVOKE EXECUTE ON FUNCTION public.auth_user_role()    FROM PUBLIC, anon;
REVOKE EXECUTE ON FUNCTION public.auth_apoderado_id() FROM PUBLIC, anon;

GRANT EXECUTE ON FUNCTION public.get_user_role()     TO authenticated, service_role;
GRANT EXECUTE ON FUNCTION public.auth_user_role()    TO authenticated, service_role;
GRANT EXECUTE ON FUNCTION public.auth_apoderado_id() TO authenticated, service_role;

-- 3. Función de trigger: nadie la invoca por RPC
REVOKE EXECUTE ON FUNCTION public.handle_new_user() FROM PUBLIC, anon, authenticated;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'supabase_auth_admin') THEN
        GRANT EXECUTE ON FUNCTION public.handle_new_user() TO supabase_auth_admin;
    END IF;
END $$;

-- 4. Funciones de trigger huérfanas (sin trigger): fuera del API
REVOKE EXECUTE ON FUNCTION public.fn_snapshot_categoria() FROM PUBLIC, anon, authenticated;
REVOKE EXECUTE ON FUNCTION public.fn_valida_profesor()    FROM PUBLIC, anon, authenticated;

COMMIT;

-- Pendiente fuera de SQL: Dashboard > Authentication > Settings >
-- "Leaked password protection" (activar).

-- =============================================================================
-- VERIFICACIÓN
-- =============================================================================
-- SELECT p.proname, p.proconfig,
--        has_function_privilege('anon', p.oid, 'EXECUTE')          AS anon,
--        has_function_privilege('authenticated', p.oid, 'EXECUTE') AS auth
--   FROM pg_proc p WHERE p.pronamespace = 'public'::regnamespace ORDER BY 1;
-- Esperado: anon = false en todas; auth = true solo en get_user_role,
-- auth_user_role y auth_apoderado_id.
