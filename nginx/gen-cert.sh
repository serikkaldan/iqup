#!/bin/sh
# lab.local және admin.lab.local үшін self-signed сертификат (SAN өрісімен). Git Bash / WSL / Linux.
set -e
cd "$(dirname "$0")/certs"
openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
  -keyout lab.local.key -out lab.local.crt \
  -subj "/CN=lab.local" \
  -addext "subjectAltName=DNS:lab.local,DNS:admin.lab.local"
openssl x509 -in lab.local.crt -noout -subject -dates -ext subjectAltName
