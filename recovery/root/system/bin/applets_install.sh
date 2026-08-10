#!/system/bin/sh
cd "${1:-/system/bin}" || exit 0
toybox 2>/dev/null | sed '1,/[Ff]unctions:/d' | tr ' ,' '\n\n' | \
    grep -E '^[a-z0-9_.+-]+$' | while read -r app; do
    [ -e "$app" ] || [ -L "$app" ] || toybox ln -s toybox "$app" 2>/dev/null
done
exit 0
