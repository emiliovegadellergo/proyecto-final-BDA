-- Genera el diccionario de datos en Markdown a partir del catálogo
-- (tipos, nulidad, valores por omisión, llaves, restricciones y COMMENT).
-- Uso: psql -X -q -At -d medired -f diccionario_datos.sql > docs/diccionario_datos_postgres.md
WITH tablas AS (
  SELECT c.oid, c.relname, obj_description(c.oid, 'pg_class') AS descr
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname = 'public' AND c.relkind = 'r'
), cols AS (
  SELECT t.relname, a.attnum, a.attname,
         format_type(a.atttypid, a.atttypmod) AS tipo,
         CASE WHEN a.attnotnull THEN 'NO' ELSE 'SÍ' END AS nulo,
         CASE WHEN a.attidentity <> '' THEN 'IDENTITY'
              WHEN a.attgenerated = 's' THEN 'GENERADA: ' || pg_get_expr(d.adbin, d.adrelid)
              ELSE coalesce(pg_get_expr(d.adbin, d.adrelid), '') END AS defecto,
         (SELECT string_agg(CASE con.contype WHEN 'p' THEN 'PK' WHEN 'f' THEN 'FK→' || confrelid::regclass WHEN 'u' THEN 'UQ' END, ', ')
            FROM pg_constraint con
           WHERE con.conrelid = t.oid AND a.attnum = ANY (con.conkey) AND con.contype IN ('p','f','u')) AS llaves,
         coalesce(col_description(t.oid, a.attnum), '') AS descr
    FROM tablas t
    JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum > 0 AND NOT a.attisdropped
    LEFT JOIN pg_attrdef d ON d.adrelid = t.oid AND d.adnum = a.attnum
)
SELECT '# Diccionario de datos · PostgreSQL (base medired)' || E'\n\n' ||
       'Generado desde el catálogo con `db/postgres/herramientas/diccionario_datos.sql`. ' ||
       'Zona horaria de la base: America/Mexico_City. Tipos propios: ' ||
       (SELECT string_agg(format('`%s` (%s)', t.typname,
                CASE t.typtype WHEN 'e' THEN (SELECT string_agg(e.enumlabel, ', ' ORDER BY e.enumsortorder) FROM pg_enum e WHERE e.enumtypid = t.oid)
                               WHEN 'r' THEN 'rango de time' END), '; ')
          FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace
         WHERE n.nspname = 'public' AND t.typtype IN ('e', 'r')) || '.' || E'\n\n' ||
       string_agg(sec, E'\n\n' ORDER BY orden)
FROM (
  SELECT t.relname AS orden,
         '## ' || t.relname || E'\n\n' || coalesce(t.descr, '') || E'\n\n' ||
         '| # | Columna | Tipo | Nulo | Por omisión | Llave | Descripción |' || E'\n' ||
         '|---|---|---|---|---|---|---|' || E'\n' ||
         (SELECT string_agg(format('| %s | %s | %s | %s | %s | %s | %s |', c.attnum, c.attname, c.tipo, c.nulo,
                   replace(c.defecto, '|', '\|'), coalesce(c.llaves, ''), c.descr), E'\n' ORDER BY c.attnum)
            FROM cols c WHERE c.relname = t.relname) || E'\n\n' ||
         coalesce('**Restricciones:**' || E'\n' ||
           (SELECT string_agg('- `' || con.conname || '`: ' || replace(pg_get_constraintdef(con.oid), '|', '\|'), E'\n' ORDER BY con.conname)
              FROM pg_constraint con WHERE con.conrelid = t.oid AND con.contype IN ('c', 'x', 'u', 'f')), '') ||
         coalesce(E'\n\n**Índices adicionales:**\n' ||
           (SELECT string_agg('- `' || i.relname || '`: ' || pg_get_indexdef(i.oid), E'\n' ORDER BY i.relname)
              FROM pg_index x JOIN pg_class i ON i.oid = x.indexrelid
             WHERE x.indrelid = t.oid AND NOT EXISTS (SELECT 1 FROM pg_constraint k WHERE k.conindid = i.oid)), '') ||
         coalesce(E'\n\n**Triggers:** ' ||
           (SELECT string_agg('`' || tg.tgname || '`', ', ' ORDER BY tg.tgname) FROM pg_trigger tg WHERE tg.tgrelid = t.oid AND NOT tg.tgisinternal), '') ||
         coalesce(E'\n\n**Políticas RLS:** ' ||
           (SELECT string_agg(format('`%s` (%s para %s)', p.polname,
                     CASE p.polcmd WHEN '*' THEN 'ALL' WHEN 'r' THEN 'SELECT' WHEN 'w' THEN 'UPDATE' WHEN 'a' THEN 'INSERT' WHEN 'd' THEN 'DELETE' END,
                     (SELECT string_agg(r.rolname, ', ') FROM pg_roles r WHERE r.oid = ANY (p.polroles))), '; ' ORDER BY p.polname)
              FROM pg_policy p WHERE p.polrelid = t.oid), '') AS sec
    FROM tablas t
) s;
