-- 1. ENUMERACIONES
CREATE TYPE public.estado_asistencia AS ENUM ('Presente', 'Ausente');

-- 2. DIMENSIONES
-- 2.1 Tiempo
CREATE TABLE public.dim_tiempo (
    id_tiempo integer PRIMARY KEY, -- Formato YYYYMMDD
    fecha date NOT NULL,
    anio integer NOT NULL,
    mes integer NOT NULL,
    dia integer NOT NULL,
    trimestre integer NOT NULL,
    dia_semana integer NOT NULL,
    UNIQUE(fecha)
);

-- Poblar la tabla de tiempo con generate_series (2023 a 2035)
INSERT INTO public.dim_tiempo (id_tiempo, fecha, anio, mes, dia, trimestre, dia_semana)
SELECT 
    (to_char(fecha_serie, 'YYYYMMDD'))::integer,
    fecha_serie::date,
    extract(year from fecha_serie),
    extract(month from fecha_serie),
    extract(day from fecha_serie),
    extract(quarter from fecha_serie),
    extract(isodow from fecha_serie)
FROM generate_series(
    '2023-01-01'::timestamp,
    '2035-12-31'::timestamp,
    '1 day'::interval
) AS fecha_serie;

-- 2.2 Usuario (Vinculado a auth.users)
CREATE TABLE public.dim_usuario (
    id uuid PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    nombre text NOT NULL,
    telefono text,
    rol text NOT NULL DEFAULT 'Profesor', -- 'Administrador' o 'Profesor'
    permisos text[] DEFAULT '{}'::text[]
);

-- Indice para mejorar la velocidad en RLS
CREATE INDEX idx_dim_usuario_rol ON public.dim_usuario(rol);

-- 2.3 Apoderado
CREATE TABLE public.dim_apoderado (
    id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
    rut text UNIQUE NOT NULL,
    nombre text NOT NULL,
    telefono text,
    correo text,
    telefono_emergencia text
);

-- 2.4 Categoria
CREATE TABLE public.dim_categoria (
    id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
    nombre text NOT NULL,
    profesor_id uuid REFERENCES public.dim_usuario(id)
);

-- 2.5 Jugador
CREATE TABLE public.dim_jugador (
    id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
    rut text UNIQUE,
    nombre text NOT NULL,
    fecha_nacimiento date,
    estado text DEFAULT 'Activo',
    apoderado_id uuid REFERENCES public.dim_apoderado(id) ON DELETE SET NULL,
    categoria_id uuid REFERENCES public.dim_categoria(id) ON DELETE SET NULL
);

-- 3. HECHOS (FACTS)
-- 3.1 Asistencia
CREATE TABLE public.fact_asistencia (
    id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
    fk_tiempo integer REFERENCES public.dim_tiempo(id_tiempo),
    jugador_id uuid REFERENCES public.dim_jugador(id) ON DELETE RESTRICT,
    categoria_id uuid REFERENCES public.dim_categoria(id) ON DELETE CASCADE,
    profesor_id uuid REFERENCES public.dim_usuario(id) ON DELETE RESTRICT,
    estado public.estado_asistencia NOT NULL,
    creado_en timestamp with time zone DEFAULT now(),
    actualizado_en timestamp with time zone DEFAULT now(),
    actualizado_por uuid REFERENCES auth.users(id),
    UNIQUE(fk_tiempo, jugador_id) -- Un jugador solo puede tener una asistencia por dia
);

-- 3.2 Pagos
CREATE TABLE public.fact_pagos (
    id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
    fk_tiempo_pago integer REFERENCES public.dim_tiempo(id_tiempo),
    fk_tiempo_periodo integer REFERENCES public.dim_tiempo(id_tiempo),
    jugador_id uuid REFERENCES public.dim_jugador(id) ON DELETE RESTRICT,
    apoderado_id uuid REFERENCES public.dim_apoderado(id) ON DELETE RESTRICT,
    monto numeric NOT NULL,
    metodo_pago text,
    creado_en timestamp with time zone DEFAULT now(),
    actualizado_en timestamp with time zone DEFAULT now(),
    actualizado_por uuid REFERENCES auth.users(id)
);

-- 4. SEGURIDAD (RLS)

-- 4.1 Función de obtención de rol
CREATE OR REPLACE FUNCTION public.get_user_role()
RETURNS text
LANGUAGE sql
SECURITY DEFINER
STABLE
AS $$
    SELECT rol FROM public.dim_usuario WHERE id = auth.uid();
$$;

-- 4.2 Habilitar RLS en todas las tablas
ALTER TABLE public.dim_usuario ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.dim_apoderado ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.dim_categoria ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.dim_jugador ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.fact_asistencia ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.fact_pagos ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.dim_tiempo ENABLE ROW LEVEL SECURITY;

-- 4.3 Políticas base: Administrador puede ver/modificar todo
CREATE POLICY "Admins_All_dim_usuario" ON public.dim_usuario TO authenticated USING (public.get_user_role() = 'Administrador');
CREATE POLICY "Admins_All_dim_apoderado" ON public.dim_apoderado TO authenticated USING (public.get_user_role() = 'Administrador');
CREATE POLICY "Admins_All_dim_categoria" ON public.dim_categoria TO authenticated USING (public.get_user_role() = 'Administrador');
CREATE POLICY "Admins_All_dim_jugador" ON public.dim_jugador TO authenticated USING (public.get_user_role() = 'Administrador');
CREATE POLICY "Admins_All_fact_asistencia" ON public.fact_asistencia TO authenticated USING (public.get_user_role() = 'Administrador');
CREATE POLICY "Admins_All_fact_pagos" ON public.fact_pagos TO authenticated USING (public.get_user_role() = 'Administrador');
CREATE POLICY "Admins_All_dim_tiempo" ON public.dim_tiempo TO authenticated USING (public.get_user_role() = 'Administrador');

-- Los profesores también necesitan leer dim_tiempo y dim_categoria libremente para la app
CREATE POLICY "Profesores_Select_dim_tiempo" ON public.dim_tiempo FOR SELECT TO authenticated USING (true);
CREATE POLICY "Profesores_Select_dim_categoria" ON public.dim_categoria FOR SELECT TO authenticated USING (true);
CREATE POLICY "Usuarios_Select_Self" ON public.dim_usuario FOR SELECT TO authenticated USING (id = auth.uid());
CREATE POLICY "Profesores_Select_Profesores" ON public.dim_usuario FOR SELECT TO authenticated USING (rol = 'Profesor');

-- 4.4 Políticas específicas para Profesores
-- Profesores: dim_jugador (Leer solo de su categoría)
CREATE POLICY "Profesores_Select_dim_jugador" ON public.dim_jugador 
FOR SELECT TO authenticated 
USING (
    public.get_user_role() = 'Profesor' AND 
    categoria_id IN (SELECT id FROM public.dim_categoria WHERE profesor_id = auth.uid())
);

-- Profesores: fact_asistencia (Leer solo de su categoría)
CREATE POLICY "Profesores_Select_fact_asistencia" ON public.fact_asistencia 
FOR SELECT TO authenticated 
USING (
    public.get_user_role() = 'Profesor' AND 
    categoria_id IN (SELECT id FROM public.dim_categoria WHERE profesor_id = auth.uid())
);

-- Profesores: fact_asistencia (Insertar solo para su categoría y registrarse a sí mismos)
CREATE POLICY "Profesores_Insert_fact_asistencia" ON public.fact_asistencia 
FOR INSERT TO authenticated 
WITH CHECK (
    public.get_user_role() = 'Profesor' AND 
    profesor_id = auth.uid() AND
    categoria_id IN (SELECT id FROM public.dim_categoria WHERE profesor_id = auth.uid())
);

-- Profesores: dim_apoderado (Leer si tienen a un jugador de ese apoderado)
CREATE POLICY "Profesores_Select_dim_apoderado" ON public.dim_apoderado
FOR SELECT TO authenticated
USING (
    public.get_user_role() = 'Profesor' AND
    id IN (
        SELECT apoderado_id FROM public.dim_jugador
        WHERE categoria_id IN (
            SELECT id FROM public.dim_categoria WHERE profesor_id = auth.uid()
        )
    )
);

-- 5. TRIGGERS

-- 5.1 Trigger para crear dim_usuario automáticamente
CREATE OR REPLACE FUNCTION public.handle_new_user()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER AS $$
BEGIN
  INSERT INTO public.dim_usuario (id, nombre, rol)
  VALUES (NEW.id, COALESCE(NEW.raw_user_meta_data->>'nombre', NEW.email), 'Profesor');
  RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS on_auth_user_created ON auth.users;
CREATE TRIGGER on_auth_user_created
  AFTER INSERT ON auth.users
  FOR EACH ROW EXECUTE FUNCTION public.handle_new_user();
