#!/usr/bin/env python3
"""Parameter tables of the VACASK SPICE devices, from their Verilog-A sources.

ngspice2vacask.py checks every model / instance parameter it writes against
these tables (VACASK stops on an undeclared parameter, option unknownparam).
Run in the tools container, where the distilled sources are installed:

    python3 hacking/vacask/va_params.py /usr/local/src/vacask/devices/spice \
        > hacking/vacask/osdi_params.json

Besides VACASK's own modules (MODULES, from the directory given) the table
has the ones the library ships itself (EXTRA: sp_bsim4v5, distilled from
ngspice's BSIM4v5, hacking/vacask/bsim4v5/).
"""
import json
import os
import re
import sys

MODULES = ['bsim4v8', 'diode', 'bjt', 'capacitor', 'resistor']
EXTRA = [os.path.join(os.path.dirname(os.path.abspath(__file__)), 'bsim4v5', 'bsim4v5.va')]

PARAM_RE = re.compile(
    r'(\(\*(?P<attr>[^*]*)\*\))?\s*parameter\s+(?P<type>real|integer|string)\s+'
    r'(?P<name>[A-Za-z_][A-Za-z0-9_]*)\s*=')
ALIAS_RE = re.compile(r'aliasparam\s+(?P<alias>[A-Za-z_][A-Za-z0-9_]*)\s*=\s*'
                      r'(?P<name>[A-Za-z_][A-Za-z0-9_]*)')
MODULE_RE = re.compile(r'^\s*module\s+(?P<name>[A-Za-z_][A-Za-z0-9_]*)\s*\(', re.M)


def read_module(path):
    text = open(path).read()
    module = MODULE_RE.search(text).group('name')
    params = {}
    for m in PARAM_RE.finditer(text):
        attr = m.group('attr') or ''
        params[m.group('name').lower()] = {
            'type': m.group('type'),
            'instance': 'type = "instance"' in attr or 'type="instance"' in attr,
        }
    for m in ALIAS_RE.finditer(text):
        target = m.group('name').lower()
        if target in params:
            params[m.group('alias').lower()] = dict(params[target], alias_of=target)
    return module, params


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else '/usr/local/src/vacask/devices/spice'
    out = {}
    extra = sys.argv[2:] if len(sys.argv) > 2 else EXTRA
    for path in [os.path.join(src, name + '.va') for name in MODULES] + extra:
        module, params = read_module(path)
        out[module] = dict(sorted(params.items()))
    json.dump(out, sys.stdout, indent=1, sort_keys=True)
    sys.stdout.write('\n')


if __name__ == '__main__':
    main()
