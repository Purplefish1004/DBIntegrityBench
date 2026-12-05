import sys
from pathlib import Path

from archive import pack_tree

pack_tree(Path(sys.argv[1]), Path(sys.argv[2]))
