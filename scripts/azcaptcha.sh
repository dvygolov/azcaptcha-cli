#!/bin/sh
# Launch the CLI from the checkout without installing anything.
exec python3 "$(dirname "$0")/azcaptcha.py" "$@"
