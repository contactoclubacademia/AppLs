-- Crear tabla para los horarios semanales de cada categoría
CREATE TABLE public.dim_horario_categoria (
    id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
    categoria_id uuid REFERENCES public.dim_categoria(id) ON DELETE CASCADE,
    dia_semana integer NOT NULL CHECK (dia_semana >= 1 AND dia_semana <= 7), -- 1=Lunes, 7=Domingo
    hora_inicio time NOT NULL,
    hora_fin time NOT NULL,
    UNIQUE(categoria_id, dia_semana, hora_inicio)
);

-- Habilitar Row Level Security (RLS)
ALTER TABLE public.dim_horario_categoria ENABLE ROW LEVEL SECURITY;

-- Políticas de Seguridad
-- Administradores pueden hacer todo
CREATE POLICY "Admins_All_dim_horario_categoria" ON public.dim_horario_categoria 
TO authenticated 
USING (public.get_user_role() = 'Administrador');

-- Profesores (y otros autenticados) pueden leer los horarios
CREATE POLICY "Select_dim_horario_categoria" ON public.dim_horario_categoria 
FOR SELECT TO authenticated 
USING (true);
