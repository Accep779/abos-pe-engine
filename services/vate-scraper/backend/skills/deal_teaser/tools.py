from services.skill_loader import skill_tool
from execution.teaser import TeaserGenerator

@skill_tool
async def create_deal_teaser(opportunity_id: int) -> str:
    """Invokes the PDF factory to generate a deal teaser."""
    # In prod, this would fetch opportunity data from DB and call TeaserGenerator
    generator = TeaserGenerator()
    # Mock behavior for logic demonstration
    return f"/app/uploads/teasers/DEAL_{opportunity_id}.pdf"
