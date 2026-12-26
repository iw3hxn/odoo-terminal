#!/bin/sh
# Start the test server and create a Dutch-language test database with demo data (admin/admin).
#   sh dev/testdata.sh [name]
set -eu
db="${1:-demo}"
cd "$(dirname "$0")"
docker compose up -d
docker compose exec -T odoo odoo -d "$db" --db_host db --db_user odoo --db_password odoo --no-http \
    --with-demo --load-language nl_NL --stop-after-init \
    -i contacts,crm,sale_management,purchase,stock,account,l10n_nl,project
docker compose exec -T odoo odoo shell -d "$db" --db_host db --db_user odoo --db_password odoo --no-http <<'PY'
env.ref("base.user_admin").write({"lang": "nl_NL", "tz": "Europe/Amsterdam"})
# the address at which Odoo reaches itself inside the container; without it reports have no layout
env["ir.config_parameter"].set_param("report.url", "http://127.0.0.1:8069")
env.cr.commit()
PY
echo "Ready: http://127.0.0.1:8919, database $db, admin/admin"
