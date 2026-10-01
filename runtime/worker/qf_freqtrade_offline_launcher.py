#!/usr/bin/env python3
"""Run the official Freqtrade module only after offline metadata attestation."""

import runpy
import sys

from qf_freqtrade_offline_metadata import install_from_env


def main():
    # Unlike Python's optional sitecustomize hook, an error here terminates the
    # child process before Freqtrade can initialize an exchange object.
    install_from_env()
    sys.argv = ["freqtrade"] + sys.argv[1:]
    runpy.run_module("freqtrade", run_name="__main__")


if __name__ == "__main__":
    main()
