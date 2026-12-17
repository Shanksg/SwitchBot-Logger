#!/bin/zsh -f
set -eu
cd -- "${0:A:h}"
umask 077
mkdir -p .build
/usr/bin/xcrun swiftc Accessibility.swift Parser.swift Export.swift main.swift -o .build/switchbot-import
exec .build/switchbot-import
