#!/usr/bin/env python3
"""Picasso desktop installer. The default action is an offline, read-only plan."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent/"src"))
from picasso.cli import main

if __name__=="__main__":
    sys.exit(main())
