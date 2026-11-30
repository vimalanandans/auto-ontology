#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Run by the official MySQL entrypoint only on a fresh volume.
set -euo pipefail
# Generated values use URL-safe characters, so they are safe SQL literals.
case "${ONTOLOGY_SOURCE_PASSWORD:-}" in
  ''|*[!a-zA-Z0-9_-]*) echo 'Expected a generated URL-safe source password' >&2; exit 1 ;;
esac
MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot ontology_demo < /opt/ontology/sales.sql
MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot <<SQL
CREATE USER 'ontology_reader'@'%' IDENTIFIED BY '$ONTOLOGY_SOURCE_PASSWORD';
GRANT SELECT, SHOW VIEW ON ontology_demo.* TO 'ontology_reader'@'%';
SQL
