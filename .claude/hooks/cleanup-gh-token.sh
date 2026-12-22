#!/bin/bash
set -u

# inject-gh-token.shが書いたhosts.ymlを、最後にghを使ってから10分で消す。
# 呼び出しごとに消すと、並列に走っている別のghがtokenを失うため、時間で消す
CONFIG_DIR="${GH_CONFIG_DIR:-}"
[ -n "$CONFIG_DIR" ] || exit 0

find "$CONFIG_DIR" -maxdepth 1 -name 'hosts.yml' -mmin +10 -delete 2>/dev/null

exit 0
