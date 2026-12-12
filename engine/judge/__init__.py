"""Ultimul cuvânt (block AV): a check of the finished clip before it goes on.

Entry: `judge_clip(clip, edit, voice=None, ...)` -> verdict dict, never raises.
"""
from .backend import warm_up
from .judge import GOOD, REDO, UNCHECKED, judge_clip, voice_from_signals

__all__ = ["GOOD", "REDO", "UNCHECKED", "judge_clip", "voice_from_signals", "warm_up"]
