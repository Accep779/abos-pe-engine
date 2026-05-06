"""
Skills Module
=============

Skills represent capabilities that agents can use.
Each skill is self-contained with its own tools and logic.
"""

from pathlib import Path

SKILLS_DIR = Path(__file__).parent

__all__ = ["SKILLS_DIR"]
