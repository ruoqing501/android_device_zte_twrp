#!/system/bin/sh
# 按 toybox 实际支持的 applet 自动补齐符号链接:
# 刷机脚本按裸命令名调用工具时,只要 toybox 内置了该 applet 就不会
# "not found"。已存在的文件(真实二进制/脚本/已有链接)一律不动,
# 真实实现优先,toybox 只补缺。
cd "${1:-/system/bin}" || exit 0
toybox 2>/dev/null | sed '1,/[Ff]unctions:/d' | tr ' ,' '\n\n' | \
    grep -E '^[a-z0-9_.+-]+$' | while read -r app; do
    [ -e "$app" ] || [ -L "$app" ] || toybox ln -s toybox "$app" 2>/dev/null
done
exit 0
