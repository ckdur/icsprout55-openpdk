#!/usr/bin/env python3
"""Shim: the implementation is shipped with the PDK (LibreLane plugin, used by its step
ICS55.SpiceExtraction), icsprout55/libs.tech/librelane/librelane_plugin_ics55/reduce_split_gates.py.
Same command line and functions."""
import importlib.util
import os

_SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'icsprout55', 'libs.tech',
                    'librelane', 'librelane_plugin_ics55', 'reduce_split_gates.py')
_spec = importlib.util.spec_from_file_location('_ics55_reduce_split_gates', _SRC)
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
globals().update({k: v for k, v in vars(_mod).items() if not k.startswith('__')})

if __name__ == '__main__':
    _mod.main()
