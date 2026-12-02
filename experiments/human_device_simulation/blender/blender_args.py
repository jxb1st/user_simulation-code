import sys


def script_argv():
    """Arguments after the first '--' (Blender keeps its own options before it)."""
    return sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def parse_script_args(parser):
    return parser.parse_args(script_argv())
