#!/usr/bin/env bash
# Source this file before building.
#   source scripts/env.sh

export PSPDEV="${PSPDEV:-$HOME/pspdev}"
export PATH="$PSPDEV/bin:$PATH"

# Project root (directory containing README.md, patches/, external/, ...)
PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PROJECT_ROOT

# pspdev installs its PSP libraries here.
export PSP_PREFIX="$PSPDEV/psp"
