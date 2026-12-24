#!/bin/sh
# Start a throwaway InvenTree with this plugin installed from the working tree, for testing before deploying.
#   dev/test-server.sh [INVENTREE_VERSION]     (default: 1.3.6; match the production server)
# Then: python3 -I dev/smoke_test.py   Stop with: docker rm -f ist-test
set -e
VER=${1:-1.3.6}
SRC=$(cd "$(dirname "$0")/.." && pwd)
docker rm -f ist-test >/dev/null 2>&1 || true
docker run -d --name ist-test -p 127.0.0.1:18000:8000 \
  -e INVENTREE_DB_ENGINE=sqlite3 -e INVENTREE_DB_NAME=/home/inventree/data/db.sqlite3 \
  -e INVENTREE_PLUGINS_ENABLED=True -e INVENTREE_DEBUG=False \
  -e INVENTREE_ADMIN_USER=admin -e INVENTREE_ADMIN_PASSWORD=localtest123 -e INVENTREE_ADMIN_EMAIL=admin@example.com \
  -e INVENTREE_SITE_URL=http://localhost:18000 \
  -v "$SRC":/plugin-src:ro \
  "inventree/inventree:$VER" sh -c 'rm -rf /tmp/isp && cp -r /plugin-src /tmp/isp && pip install -q --no-deps /tmp/isp 2>/dev/null; invoke update --skip-backup --no-frontend >/tmp/update.log 2>&1; exec gunicorn -c ./gunicorn.conf.py InvenTree.wsgi -b 0.0.0.0:8000 --chdir ${INVENTREE_BACKEND_DIR}/InvenTree' >/dev/null
printf 'waiting for InvenTree %s' "$VER"
for i in $(seq 120); do curl -sf -o /dev/null http://127.0.0.1:18000/api/ && { echo ' ready: http://localhost:18000 (admin / localtest123)'; exit 0; }; printf .; sleep 5; done
echo; docker logs --tail 30 ist-test; exit 1
