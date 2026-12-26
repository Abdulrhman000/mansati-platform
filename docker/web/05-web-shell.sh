#!/bin/sh
# هيكل الواجهة (T-430): classic أو diwan وحدهما. غيرهما يوقف الإقلاع بسببه، فلا يصل نص حر إلى إعداد nginx.
set -e
case "${WEB_SHELL:-}" in
    classic | diwan) ;;
    *)
        echo "WEB_SHELL must be classic or diwan" >&2
        exit 1
        ;;
esac
