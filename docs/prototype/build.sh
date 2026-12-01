#!/usr/bin/env bash
# Render runs this on every deploy. Migrations run here rather than by hand,
# so a schema change can never ship without its migration.
set -o errexit

pip install -r requirements.txt
python manage.py collectstatic --no-input
python manage.py migrate

# Demonstration data, only when SEED_DEFENSE=1 is set on Render. Remove the
# variable after one deploy: while it is set, every deploy replaces the
# content and resets the demo accounts.
if [ "${SEED_DEFENSE:-0}" = "1" ]; then
  python manage.py seed_defense
fi
