#!/bin/bash
# Paperless' image runs this at every start, after the database migrations. An
# error is logged and does not stop Paperless.
cd /usr/src/paperless/src || exit 1
exec s6-setuidgid paperless python3 manage.py shell --no-imports \
  -c 'exec(open("/etc/paperless-bootstrap/permissions.py").read(), globals())'
