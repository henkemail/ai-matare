#!/bin/bash
exec "$(cd "$(dirname "$0")" && pwd)/stop.sh" "$@"
