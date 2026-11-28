#!/usr/bin/env bash
# Crea medired_perf (esquema + seed + volumen), corre EXPLAIN ANALYZE sin y
# con índices y guarda la salida en docs/evidencia/explain_postgres.txt.
# Ejecutar como superusuario local (en Docker: docker compose exec postgres ...).
set -euo pipefail
cd "$(dirname "$0")/.."
SALIDA="${1:-../../docs/evidencia/explain_postgres.txt}"
dropdb --if-exists medired_perf
createdb medired_perf
for f in init/01_schema.sql init/02_objetos.sql init/04_seed.sql pruebas/carga_volumen.sql; do
  psql -X -q -d medired_perf -f "$f" > /dev/null
done
psql -X -d medired_perf -f pruebas/explain_analyze.sql > "$SALIDA" 2>&1
echo "Evidencia guardada en $SALIDA"
grep -E '^---|Execution Time|Scan' "$SALIDA" | grep -vE '^\s+(Filter|Index Cond)' | head -80
