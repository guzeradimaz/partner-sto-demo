#!/usr/bin/env bash
# Deploys public/ to https://guzerchuk.site/demo/partner-sto/
# Uses the shared ../deploy.sh when this repo sits inside ~/Desktop/lead-demos.
set -euo pipefail
cd "$(dirname "$0")"
cmp -s bot/config.json public/data/config.json || { echo "public/data/config.json is stale: cd bot && python -m partner_bot.sync_config"; exit 1; }
[[ -x ../deploy.sh ]] && exec ../deploy.sh partner-sto "$@"
rsync -az --delete --exclude '.DS_Store' public/ root@217.77.1.166:/var/www/lead-demos/partner-sto/
ssh root@217.77.1.166 'chown -R www-data:www-data /var/www/lead-demos/partner-sto'
echo "Deployed: https://guzerchuk.site/demo/partner-sto/"
