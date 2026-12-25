#!/bin/bash
#
# Example Certbot deploy hook for py-proxy-server.
#
# It copies the certificate chain and private key from a Certbot lineage into
# a directory readable by the unprivileged "proxy" user, then restarts the
# proxy service.
#
# Install:
#   sudo install -m 755 deploy/certbot-deploy-hook.sh /usr/local/sbin/py-proxy-deploy-cert.sh
#   sudo certbot certonly --standalone -d proxy.example.com \
#       --deploy-hook /usr/local/sbin/py-proxy-deploy-cert.sh
#
# If you already have a wildcard certificate (for example issued with DNS-01),
# add the copy/restart block below to your existing renewal script instead.
# Adjust DOMAIN / LIVE_DIR / target paths for your setup.

set -euo pipefail

DOMAIN="${DOMAIN:-example.com}"
LIVE_DIR="${LIVE_DIR:-/etc/letsencrypt/live/${DOMAIN}}"
PROXY_USER="${PROXY_USER:-proxy}"
PROXY_GROUP="${PROXY_GROUP:-proxy}"
PROXY_SERVICE="${PROXY_SERVICE:-py-proxy-server}"
PROXY_TARGET_DIR="${PROXY_TARGET_DIR:-/opt/py-proxy-server/certs}"

if [ ! -f "${LIVE_DIR}/fullchain.pem" ] || [ ! -f "${LIVE_DIR}/privkey.pem" ]; then
    echo "certificate files not found in ${LIVE_DIR}" >&2
    exit 1
fi

# Copy the certificate for py-proxy-server.
install -d -m 750 -o "${PROXY_USER}" -g "${PROXY_GROUP}" "${PROXY_TARGET_DIR}"
cp -L "${LIVE_DIR}/fullchain.pem" "${PROXY_TARGET_DIR}/fullchain.pem"
cp -L "${LIVE_DIR}/privkey.pem" "${PROXY_TARGET_DIR}/privkey.pem"
chown "${PROXY_USER}:${PROXY_GROUP}" \
    "${PROXY_TARGET_DIR}/fullchain.pem" "${PROXY_TARGET_DIR}/privkey.pem"
chmod 644 "${PROXY_TARGET_DIR}/fullchain.pem"
chmod 600 "${PROXY_TARGET_DIR}/privkey.pem"
chown "${PROXY_USER}:${PROXY_GROUP}" "${PROXY_TARGET_DIR}"
chmod 750 "${PROXY_TARGET_DIR}"

# Restart the proxy so it picks up the renewed certificate.
systemctl try-restart "${PROXY_SERVICE}" || true

echo "py-proxy-server certificate updated from ${LIVE_DIR}"

# If you also use the same certificate for Redis, add something like this:
#
# REDIS_TARGET_DIR="${REDIS_TARGET_DIR:-/etc/redis/tls}"
# install -d -m 700 -o redis -g redis "${REDIS_TARGET_DIR}"
# cp -L "${LIVE_DIR}/fullchain.pem" "${REDIS_TARGET_DIR}/fullchain.pem"
# cp -L "${LIVE_DIR}/privkey.pem" "${REDIS_TARGET_DIR}/privkey.pem"
# chown -R redis:redis "${REDIS_TARGET_DIR}"
# chmod 600 "${REDIS_TARGET_DIR}/fullchain.pem" "${REDIS_TARGET_DIR}/privkey.pem"
# systemctl restart redis-server
#
# And reload nginx if it also uses the certificate:
# nginx -s reload
