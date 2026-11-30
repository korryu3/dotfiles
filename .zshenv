export LANG=ja_JP.UTF-8
export EDITOR="nvim"

. "$HOME/.cargo/env"
export CTX7_TELEMETRY_DISABLED=1

# Vite+ bin (https://viteplus.dev)
[[ -f "$HOME/.config/vite-plus/env" ]] && . "$HOME/.config/vite-plus/env"
