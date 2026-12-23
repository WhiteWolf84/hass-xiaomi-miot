#!/bin/bash
# Installs the latest stable Home Assistant and what the tests need on top of it.
#
# The test plugin pins the Home Assistant it was made for, which can be months
# old. The overrides ignore that pin, and take the version of everything else
# from the list Home Assistant itself ships with.
set -euo pipefail

uv pip install --upgrade homeassistant
overrides=$(mktemp)
constraints=$(python -c 'import importlib.util as u; print(u.find_spec("homeassistant").submodule_search_locations[0])')/package_constraints.txt
version=$(python -c 'from homeassistant.const import __version__; print(__version__)')
echo "homeassistant==$version" | cat - "$constraints" > "$overrides"
uv pip install -r requirements_test.txt --override "$overrides"
echo "Testing with Home Assistant $version"
