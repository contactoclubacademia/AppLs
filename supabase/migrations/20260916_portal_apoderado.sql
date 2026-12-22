-- =============================================================================
-- MIGRACIÓN: PORTAL DEL APODERADO
-- =============================================================================
-- Descripción: Agrega soporte para cuentas de apoderado, tokens de invitación
--              vía WhatsApp y tabla de comprobantes pendientes de aprobación.
-- Fecha: 2026-09-16
-- =============================================================================


-- 1. Agregar columnas de token de invitación en dim_apoderado
ALTER TABLE public.dim_apoderado
    ADD COLUMN IF NOT EXISTS token_registro  text UNIQUE,
    ADD COLUMN IF NOT EXISTS token_expira    timestamptz,
    ADD COLUMN IF NOT EXISTS usuario_id      uuid REFERENCES auth.users(id) ON DELETE SET NULL;

-- 2. Agregar columna apoderado_id en dim_usuario (vincula cuenta con perfil apoderado)
ALTER TABLE public.dim_usuario
    ADD COLUMN IF NOT EXISTS apoderado_id uuid REFERENCES public.dim_apoderado(id) ON DELETE SET NULL;

-- Índice para búsquedas rápidas por token
CREATE INDEX IF NOT EXISTS idx_dim_apoderado_token ON public.dim_apoderado(token_registro);

-- 3. Tabla de comprobantes de pago pendientes
CREATE TABLE IF NOT EXISTS public.fact_comprobantes_pendientes (
    id                  uuid DEFAULT gen_random_uuid() PRIMARY KEY,
    apoderado_id        uuid NOT NULL REFERENCES public.dim_apoderado(id) ON DELETE CASCADE,
    jugador_id          uuid NOT NULL REFERENCES public.dim_jugador(id) ON DELETE CASCADE,
    mes                 integer NOT NULL CHECK (mes BETWEEN 1 AND 12),
    anio                integer NOT NULL CHECK (anio BETWEEN 2020 AND 2050),
    -- Datos extraídos por OCR (pueden ser editados por el apoderado antes de enviar)
    monto_extraido      numeric,
    banco_extraido      text,
    fecha_extraido      date,
    num_operacion       text,
    -- Imagen del comprobante
    imagen_url          text,
    imagen_path         text,   -- ruta interna en Supabase Storage
    -- Estado del comprobante
    estado              text NOT NULL DEFAULT 'pendiente'
                            CHECK (estado IN ('pendiente', 'aprobado', 'rechazado')),
    motivo_rechazo      text,
    -- Auditoría
    creado_en           timestamptz DEFAULT now(),
    revisado_por        uuid REFERENCES auth.users(id),
    revisado_en         timestamptz,
    -- Una solicitud por jugador/mes (puede re-enviarse si fue rechazada)
    UNIQUE NULLS NOT DISTINCT (apoderado_id, jugador_id, mes, anio)
        DEFERRABLE INITIALLY DEFERRED
);

CREATE INDEX IF NOT EXISTS idx_comprobantes_estado    ON public.fact_comprobantes_pendientes(estado);
CREATE INDEX IF NOT EXISTS idx_comprobantes_apoderado ON public.fact_comprobantes_pendientes(apoderado_id);

-- 4. Habilitar RLS en la nueva tabla
ALTER TABLE public.fact_comprobantes_pendientes ENABLE ROW LEVEL SECURITY;

-- 5. Policies RLS

-- 5.1 Administrador: acceso total
CREATE POLICY "Admins_All_comprobantes"
    ON public.fact_comprobantes_pendientes
    TO authenticated
    USING (public.get_user_role() = 'Administrador');

-- 5.2 Apoderado: solo ve y crea sus propios comprobantes
CREATE POLICY "Apoderado_Select_comprobantes"
    ON public.fact_comprobantes_pendientes
    FOR SELECT TO authenticated
    USING (
        public.get_user_role() = 'Apoderado' AND
        apoderado_id = (
            SELECT apoderado_id FROM public.dim_usuario WHERE id = auth.uid()
        )
    );

CREATE POLICY "Apoderado_Insert_comprobantes"
    ON public.fact_comprobantes_pendientes
    FOR INSERT TO authenticated
    WITH CHECK (
        public.get_user_role() = 'Apoderado' AND
        apoderado_id = (
            SELECT apoderado_id FROM public.dim_usuario WHERE id = auth.uid()
        )
    );

-- Apoderado puede actualizar (corregir datos) solo sus comprobantes en estado 'pendiente'
CREATE POLICY "Apoderado_Update_comprobantes"
    ON public.fact_comprobantes_pendientes
    FOR UPDATE TO authenticated
    USING (
        public.get_user_role() = 'Apoderado' AND
        estado = 'pendiente' AND
        apoderado_id = (
            SELECT apoderado_id FROM public.dim_usuario WHERE id = auth.uid()
        )
    );

-- 5.3 Políticas para el nuevo rol Apoderado en tablas existentes
-- Apoderado puede leer sus propios datos
CREATE POLICY "Apoderado_Select_dim_apoderado"
    ON public.dim_apoderado
    FOR SELECT TO authenticated
    USING (
        public.get_user_role() = 'Apoderado' AND
        id = (SELECT apoderado_id FROM public.dim_usuario WHERE id = auth.uid())
    );

-- Apoderado puede leer sus jugadores
CREATE POLICY "Apoderado_Select_dim_jugador"
    ON public.dim_jugador
    FOR SELECT TO authenticated
    USING (
        public.get_user_role() = 'Apoderado' AND
        apoderado_id = (SELECT apoderado_id FROM public.dim_usuario WHERE id = auth.uid())
    );

-- Apoderado puede leer su categoría
CREATE POLICY "Apoderado_Select_dim_categoria"
    ON public.dim_categoria
    FOR SELECT TO authenticated
    USING (public.get_user_role() = 'Apoderado');

-- Apoderado puede ver asistencia de sus hijos
CREATE POLICY "Apoderado_Select_fact_asistencia"
    ON public.fact_asistencia
    FOR SELECT TO authenticated
    USING (
        public.get_user_role() = 'Apoderado' AND
        jugador_id IN (
            SELECT id FROM public.dim_jugador
            WHERE apoderado_id = (
                SELECT apoderado_id FROM public.dim_usuario WHERE id = auth.uid()
            )
        )
    );

-- Apoderado puede ver sus pagos aprobados
CREATE POLICY "Apoderado_Select_fact_pagos"
    ON public.fact_pagos
    FOR SELECT TO authenticated
    USING (
        public.get_user_role() = 'Apoderado' AND
        apoderado_id = (SELECT apoderado_id FROM public.dim_usuario WHERE id = auth.uid())
    );

-- Apoderado puede leer dim_tiempo (para cruzar fechas de asistencia)
CREATE POLICY "Apoderado_Select_dim_tiempo"
    ON public.dim_tiempo
    FOR SELECT TO authenticated
    USING (public.get_user_role() = 'Apoderado');

-- =============================================================================
-- STORAGE: Instrucciones para crear el bucket 'comprobantes'
-- =============================================================================
-- Ejecutar en Supabase Dashboard > Storage > New Bucket:
--   Nombre: comprobantes
--   Público: NO (privado)
--   Allowed MIME types: image/jpeg, image/png, image/webp
--   Max file size: 5 MB
--
-- Luego crear policy de Storage:
--   INSERT: authenticated con (bucket_id = 'comprobantes' AND auth.role() = 'authenticated')
--   SELECT: authenticated con (bucket_id = 'comprobantes')
-- =============================================================================
