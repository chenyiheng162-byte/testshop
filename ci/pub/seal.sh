#!/bin/bash
# Evidence is stored encrypted: seal.sh DIRECTORY FILE
set -eu
tar -C "$1" -czf "$2.tgz" .
openssl smime -encrypt -binary -aes-256-cbc -outform DER -in "$2.tgz" -out "$2" "$(dirname "$0")/evidence.crt"
rm "$2.tgz"
