"""Give a test a real stdin: the owner scripts call sys.stdin.fileno(), which
pytest's capture replaces with a pseudofile that has no descriptor."""
import functools
import os
import sys
from unittest.mock import patch


def real_stdin(test):
    @functools.wraps(test)
    def run(*args, **kwargs):
        with open(os.devnull, 'rb') as stdin, patch.object(sys, 'stdin', stdin):
            return test(*args, **kwargs)
    return run
