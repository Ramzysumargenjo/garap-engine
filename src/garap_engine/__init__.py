"""Garap engine.

Hard rules baked into the code:
- Private keys / mnemonics never enter this process or an LLM prompt.
- Bug-bounty targets outside parsed scope are hard-blocked.
- Money-moving actions require a manual approval record.
- Social/content output stays in draft until a human reviews it.
- Bug-bounty report submission is manual.
"""

__all__ = ["__version__"]
__version__ = "0.1.0"
