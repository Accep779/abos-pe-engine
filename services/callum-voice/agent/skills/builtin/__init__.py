"""
Built-in skills for the LiveKit AI Sales Agent.

These skills are implemented as Python classes and can be registered
directly with the skill engine.
"""
from .greeting import GreetingSkill
from .qualification import QualificationSkill
from .closing import ClosingSkill
from .setter import SetterSkill

__all__ = ["GreetingSkill", "QualificationSkill", "ClosingSkill", "SetterSkill"]
