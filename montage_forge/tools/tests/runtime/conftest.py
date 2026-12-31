import sys
from pathlib import Path
T = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(T / 'runtime'), str(T / 'explore')]
