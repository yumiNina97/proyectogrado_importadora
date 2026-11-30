#!/bin/bash
# Crea la base de datos de n8n con su PROPIO usuario de PostgreSQL.
# Así Odoo no la ve (Odoo solo lista las bases cuyo dueño es su usuario) y no intenta abrirla
# como si fuera una base de Odoo. Se ejecuta solo la primera vez que se crea el volumen de datos.
set -e
psql -v ON_ERROR_STOP=1 -v pw="$POSTGRES_PASSWORD" --username "$POSTGRES_USER" --dbname postgres <<'EOSQL'
CREATE ROLE n8n LOGIN PASSWORD :'pw';
CREATE DATABASE n8n OWNER n8n;
EOSQL
