"""NaskoJarvis - a voice AI assistant that can use your PC."""
__version__ = "13.0.0"

import sys as _sys

# Windows sound libraries disagree about COM's threading mode; the first one to load on a thread wins and the other one fails.
# This makes comtypes (volume, audio outputs, Word) use the same mode as soundcard (dictation, meetings).
_sys.coinit_flags = 0
