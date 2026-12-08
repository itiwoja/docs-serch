#!/usr/bin/env python3
"""互換用の入口：python -m knowledge_center eval と同じ。"""
import sys

from knowledge_center.interfaces.cli import main

if __name__ == "__main__":
    main(["eval", *sys.argv[1:]])
