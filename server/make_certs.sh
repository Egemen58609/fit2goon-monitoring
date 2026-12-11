#!/bin/bash
# make_certs.sh - maakt een eigen CA en een HTTPS-certificaat voor de monitoring server.
#
#   ca.crt      certificaat van de eigen CA -> kopieer naar elke agent (en importeer op Windows)
#   ca.key      private key van de CA       -> blijft op de server, nooit delen
#   server.crt  servercertificaat, ondertekend door de CA, met het IP in subjectAltName
#   server.key  private key van de server   -> rechten 600
#
# Gebruik:  sudo bash make_certs.sh 192.168.88.246 [map]     (standaard map: /etc/monitoring)
set -euo pipefail
IP="${1:?Geef het IP-adres van de server op, bijv: sudo bash make_certs.sh 192.168.88.246}"
DIR="${2:-/etc/monitoring}"
mkdir -p "$DIR"
cd "$DIR"

if [ ! -f ca.key ]; then
  openssl req -x509 -newkey rsa:3072 -nodes -keyout ca.key -out ca.crt -days 3650 -sha256 \
    -subj "/O=fit2goon/CN=fit2goon monitoring CA" \
    -addext "basicConstraints=critical,CA:TRUE" \
    -addext "keyUsage=critical,keyCertSign,cRLSign"
fi

openssl req -newkey rsa:2048 -nodes -keyout server.key -out server.csr -sha256 \
  -subj "/O=fit2goon/CN=$IP"

cat > server.ext <<EOF
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=IP:$IP
subjectKeyIdentifier=hash
authorityKeyIdentifier=keyid
EOF

openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial -out server.crt \
  -days 825 -sha256 -extfile server.ext

rm -f server.csr server.ext
chmod 600 ca.key server.key
chmod 644 ca.crt server.crt
echo
echo "Klaar. Controle:"
openssl verify -CAfile ca.crt server.crt
openssl x509 -in server.crt -noout -subject -issuer -enddate -ext subjectAltName
