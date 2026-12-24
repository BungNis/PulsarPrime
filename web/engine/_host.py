"""H — late lookup of a name on web.app, for modules split out of it (docs/plans/SPLIT-1221).

A function finds its globals in the module that DEFINES it. Tests replace names on web.app (`A.campaigns_root = tmp`), and the
split groups call each other in circles, so moved code reads every name it does not own as `H.name`: resolved on web.app at the
moment of use. A bare `campaigns_root()` in a moved file would ignore the test's replacement and write to the real saves —
tests/split_patch_guard_test.py fails on that.
"""
import sys


class _Host:
    __slots__ = ("_mod",)

    def __init__(self, mod):
        object.__setattr__(self, "_mod", mod)

    def __getattr__(self, name):
        m = sys.modules.get(self._mod)
        if m is None:                        # loud: guessing another copy could reach the real saves
            raise RuntimeError(f"H.{name}: {self._mod} is not loaded (use a normal import, not a file path)")
        try:
            return getattr(m, name)
        except AttributeError:
            # Only while the big file is still loading: a moved file that runs its own function at import time
            # (@_register_migrator) asks for a name the big file has not re-imported yet — it is in that file.
            own = sys._getframe(1).f_globals
            if name in own:
                return own[name]
            raise


H = _Host("web.app")
TURN = _Host("web.v2.turn")
BUILD = _Host("web.v2.prompt.build")
SETTLE = _Host("web.v2.cosmos.settle")
