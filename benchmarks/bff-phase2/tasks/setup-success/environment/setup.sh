#!/bin/sh
set -eu
printf 'setup stdout\n'
printf 'setup stderr\n' >&2
printf 'ready\n' > setup-ready.txt
