from services.skill_loader import skill_tool
import pandas as pd

@skill_tool
def parse_temenos_narrative(narrative: str) -> dict:
    """Extractions business entities from Temenos narrative strings."""
    # Simplified parsing logic
    return {"entity": narrative.split('/')[0], "reference": narrative}
