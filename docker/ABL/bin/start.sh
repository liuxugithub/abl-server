#!/bin/sh
set -eu

APP_HOME=/opt/media/ABLMediaServer
CONFIG_SOURCE=/etc/ablmediaserver/ABLMediaServer.ini
cd "$APP_HOME"

if [ -r "$CONFIG_SOURCE" ]; then
    cp "$CONFIG_SOURCE" "$APP_HOME/ABLMediaServer.ini"
fi
if [ ! -r "$APP_HOME/ABLMediaServer.ini" ]; then
    echo "Missing readable configuration: $APP_HOME/ABLMediaServer.ini" >&2
    exit 1
fi
mkdir -p /data/record /data/picture /data/www /data/debugFile /data/log
export LD_LIBRARY_PATH="$APP_HOME${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
exec /usr/bin/tini -g -- ./ABLMediaServer "$@"
