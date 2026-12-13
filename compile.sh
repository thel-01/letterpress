#!/bin/sh
set -eu
cd "$(dirname "$0")"
clang++ -std=c++17 -O3 -Wall -Wextra -fvisibility-inlines-hidden -dynamiclib -mmacosx-version-min=13.0 src/press.cpp -o src/press.dylib
