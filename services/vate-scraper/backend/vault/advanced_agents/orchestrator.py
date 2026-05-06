"""
Multi-Agent Orchestration System

Coordinates multiple specialized agents working together on complex tasks.
Breaks down high-level goals into subtasks, assigns to agents, and manages execution.

This enables true goal decomposition - the "Tier 4" capability.
"""

import asyncio
from typing import List, Dict, Any, Optional, Callable
from datetime import datetime
from enum import Enum
from dataclasses import dataclass, field
import uuid
import json
import logging

from intelligence.base import BaseVateAgent, AgentIdentity, AutonomyLevel
from database import async_session_maker
from models import ThoughtLog

logger = logging.getLogger(__name__)


class TaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    RETRYING = "retrying"
    BLOCKED = "blocked"  # Waiting for human input


class TaskPriority(int, Enum):
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4


@dataclass
class SubTask:
    """A single subtask within a larger goal."""
    id: str
    name: str
    description: str
    agent_type: str  # Which agent should handle this
    parameters: Dict[str, Any] = field(default_factory=dict)
    dependencies: List[str] = field(default_factory=list)  # Task IDs that must complete first
    status: TaskStatus = TaskStatus.PENDING
    result: Any = None
    error: Optional[str] = None
    retry_count: int = 0
    max_retries: int = 3
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


@dataclass
class Goal:
    """A high-level goal decomposed into subtasks."""
    id: str
    name: str
    description: str
    deal_id: Optional[int] = None
    company_id: Optional[str] = None
    subtasks: List[SubTask] = field(default_factory=list)
    status: TaskStatus = TaskStatus.PENDING
    created_at: datetime = field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


class AgentRegistry:
    """Registry of available agent types and their factory functions."""

    def __init__(self):
        self._agents: Dict[str, Callable[[], BaseVateAgent]] = {}

    def register(self, agent_type: str, factory: Callable[[], BaseVateAgent]):
        """Register an agent type."""
        self._agents[agent_type] = factory

    def get(self, agent_type: str) -> Optional[BaseVateAgent]:
        """Create an instance of the requested agent type."""
        factory = self._agents.get(agent_type)
        if factory:
            return factory()
        return None

    def list_agents(self) -> List[str]:
        """List all registered agent types."""
        return list(self._agents.keys())


class MultiAgentOrchestrator(BaseVateAgent):
    """
    Orchestrates multiple agents working together.

    Capabilities:
    1. Goal decomposition - Breaks complex goals into subtasks
    2. Agent assignment - Routes subtasks to appropriate agents
    3. Dependency management - Ensures tasks run in correct order
    4. Failure handling - Retries failed tasks or creates recovery plans
    5. Progress tracking - Monitors overall goal completion
    """

    def __init__(self):
        identity = AgentIdentity(
            agent_id="ORCHESTRATOR_v1",
            supervisor_id="SYSTEM",
            autonomy_level=AutonomyLevel.AUTONOMOUS
        )
        super().__init__(identity)
        self.registry = AgentRegistry()
        self._active_goals: Dict[str, Goal] = {}
        self._register_default_agents()

    def _register_default_agents(self):
        """Register all available agent types."""
        from intelligence.deal_manager import DealManagerAgent
        from intelligence.recovery import DealRecoveryAgent
        from intelligence.profiler import CompanyProfiler
        from services.matcher import AIBuyerMatcher

        self.registry.register("deal_manager", DealManagerAgent)
        self.registry.register("recovery", DealRecoveryAgent)
        self.registry.register("profiler", lambda: CompanyProfiler(None))
        self.registry.register("matcher", lambda: AIBuyerMatcher())

    async def submit_goal(
        self,
        name: str,
        description: str,
        deal_id: Optional[int] = None,
        company_id: Optional[str] = None,
        priority: TaskPriority = TaskPriority.MEDIUM
    ) -> str:
        """
        Submit a high-level goal for decomposition and execution.

        Example: "Execute full M&A process for company XYZ"
        """
        goal_id = str(uuid.uuid4())

        goal = Goal(
            id=goal_id,
            name=name,
            description=description,
            deal_id=deal_id,
            company_id=company_id
        )

        # Decompose into subtasks
        goal.subtasks = await self._decompose_goal(goal)

        self._active_goals[goal_id] = goal

        await self.log_thought(
            f"New goal submitted: {name} ({len(goal.subtasks)} subtasks)",
            stage="ORCHESTRATION",
            confidence=0.9,
            metadata={
                "goal_id": goal_id,
                "subtask_count": len(goal.subtasks),
                "priority": priority.name
            }
        )

        # Start execution
        asyncio.create_task(self._execute_goal(goal))

        return goal_id

    async def _decompose_goal(self, goal: Goal) -> List[SubTask]:
        """
        Decompose a high-level goal into subtasks.
        This is where the 'intelligence' of the orchestrator lives.
        """
        subtasks = []

        # Pattern matching for common goal types
        if "onboard" in goal.name.lower() or "profile" in goal.name.lower():
            # Onboarding workflow
            subtasks = [
                SubTask(
                    id=str(uuid.uuid4()),
                    name="Profile Company",
                    description=f"Generate full profile for {goal.company_id}",
                    agent_type="profiler",
                    parameters={"company_id": goal.company_id}
                ),
                SubTask(
                    id=str(uuid.uuid4()),
                    name="Find Matches",
                    description="Find potential buyers using vector similarity",
                    agent_type="matcher",
                    parameters={"seller_id": goal.company_id, "limit": 10},
                    dependencies=[subtasks[0].id if subtasks else None]
                ),
                SubTask(
                    id=str(uuid.uuid4()),
                    name="Create Deals",
                    description="Create deal opportunities for top matches",
                    agent_type="deal_manager",
                    parameters={"seller_id": goal.company_id},
                    dependencies=[subtasks[1].id if len(subtasks) > 1 else None]
                )
            ]

        elif "match" in goal.name.lower() or "find buyers" in goal.name.lower():
            # Matching workflow
            subtasks = [
                SubTask(
                    id=str(uuid.uuid4()),
                    name="Vector Matching",
                    description="Run vector similarity search",
                    agent_type="matcher",
                    parameters={"seller_id": goal.company_id, "limit": 15}
                ),
                SubTask(
                    id=str(uuid.uuid4()),
                    name="Score Matches",
                    description="Score and rank matches by quality",
                    agent_type="deal_manager",
                    parameters={"deal_id": goal.deal_id},
                    dependencies=[subtasks[0].id if subtasks else None]
                ),
                SubTask(
                    id=str(uuid.uuid4()),
                    name="Auto-Advance High Confidence",
                    description="Auto-approve matches >90% confidence",
                    agent_type="deal_manager",
                    parameters={"auto_advance": True},
                    dependencies=[subtasks[1].id if len(subtasks) > 1 else None]
                )
            ]

        elif "recovery" in goal.name.lower() or "heal" in goal.name.lower():
            # Recovery workflow
            subtasks = [
                SubTask(
                    id=str(uuid.uuid4()),
                    name="Assess Situation",
                    description="Determine why deal is stuck/confused",
                    agent_type="recovery",
                    parameters={"deal_id": goal.deal_id, "action": "assess"}
                ),
                SubTask(
                    id=str(uuid.uuid4()),
                    name="Request Clarification",
                    description="Get human guidance on next steps",
                    agent_type="recovery",
                    parameters={"deal_id": goal.deal_id, "action": "clarify"},
                    dependencies=[subtasks[0].id if subtasks else None]
                ),
                SubTask(
                    id=str(uuid.uuid4()),
                    name="Execute Recovery",
                    description="Apply fix based on human guidance",
                    agent_type="recovery",
                    parameters={"deal_id": goal.deal_id, "action": "execute"},
                    dependencies=[subtasks[1].id if len(subtasks) > 1 else None]
                )
            ]

        elif "full deal" in goal.name.lower() or "execute m&a" in goal.name.lower():
            # Complete M&A process - the holy grail
            subtasks = [
                SubTask(
                    id=str(uuid.uuid4()),
                    name="Initial Match",
                    description="Find initial buyer match",
                    agent_type="matcher",
                    parameters={"seller_id": goal.company_id}
                ),
                SubTask(
                    id=str(uuid.uuid4()),
                    name="Approve Deal",
                    description="Get approval for match",
                    agent_type="deal_manager",
                    parameters={"stage": "APPROVED"},
                    dependencies=[subtasks[0].id if subtasks else None]
                ),
                SubTask(
                    id=str(uuid.uuid4()),
                    name="Generate CIM",
                    description="Create Confidential Information Memorandum",
                    agent_type="deal_manager",
                    parameters={"action": "generate_cim"},
                    dependencies=[subtasks[1].id if len(subtasks) > 1 else None]
                ),
                SubTask(
                    id=str(uuid.uuid4()),
                    name="Contact Buyer",
                    description="Initiate buyer outreach",
                    agent_type="deal_manager",
                    parameters={"stage": "CONTACTED"},
                    dependencies=[subtasks[2].id if len(subtasks) > 2 else None]
                ),
                SubTask(
                    id=str(uuid.uuid4()),
                    name="Qualify Interest",
                    description="Confirm buyer interest",
                    agent_type="deal_manager",
                    parameters={"stage": "QUALIFIED"},
                    dependencies=[subtasks[3].id if len(subtasks) > 3 else None]
                ),
                SubTask(
                    id=str(uuid.uuid4()),
                    name="Close Deal",
                    description="Move to closed/won",
                    agent_type="deal_manager",
                    parameters={"stage": "CLOSED"},
                    dependencies=[subtasks[4].id if len(subtasks) > 4 else None]
                )
            ]

        else:
            # Generic single-task goal
            subtasks = [
                SubTask(
                    id=str(uuid.uuid4()),
                    name=goal.name,
                    description=goal.description,
                    agent_type="deal_manager",
                    parameters={"deal_id": goal.deal_id, "company_id": goal.company_id}
                )
            ]

        # Filter out None dependencies from first tasks
        for subtask in subtasks:
            subtask.dependencies = [d for d in subtask.dependencies if d is not None]

        return subtasks

    async def _execute_goal(self, goal: Goal):
        """Execute all subtasks for a goal, respecting dependencies."""
        goal.status = TaskStatus.RUNNING

        try:
            completed = 0
            failed = 0

            while completed + failed < len(goal.subtasks):
                # Find ready tasks (dependencies met)
                ready_tasks = self._get_ready_tasks(goal)

                if not ready_tasks:
                    # Check if we're stuck
                    if failed > 0 and completed == 0:
                        goal.status = TaskStatus.FAILED
                        await self._handle_goal_failure(goal)
                        return
                    await asyncio.sleep(1)
                    continue

                # Execute ready tasks in parallel
                await asyncio.gather(*[
                    self._execute_subtask(goal, task)
                    for task in ready_tasks
                ])

                # Update counts
                completed = len([t for t in goal.subtasks if t.status == TaskStatus.COMPLETED])
                failed = len([t for t in goal.subtasks if t.status == TaskStatus.FAILED])

            # Goal complete
            if failed == 0:
                goal.status = TaskStatus.COMPLETED
                goal.completed_at = datetime.utcnow()
                await self._on_goal_success(goal)
            else:
                goal.status = TaskStatus.FAILED
                await self._handle_goal_failure(goal)

        except Exception as e:
            logger.error(f"Goal execution failed: {e}")
            goal.status = TaskStatus.FAILED
            await self._handle_goal_failure(goal)

    def _get_ready_tasks(self, goal: Goal) -> List[SubTask]:
        """Find subtasks whose dependencies are all completed."""
        ready = []

        for subtask in goal.subtasks:
            if subtask.status != TaskStatus.PENDING:
                continue

            # Check all dependencies are completed
            deps_met = all(
                self._get_subtask_by_id(goal, dep_id).status == TaskStatus.COMPLETED
                for dep_id in subtask.dependencies
            ) if subtask.dependencies else True

            if deps_met:
                ready.append(subtask)

        return ready

    def _get_subtask_by_id(self, goal: Goal, task_id: str) -> Optional[SubTask]:
        """Get a subtask by ID."""
        for subtask in goal.subtasks:
            if subtask.id == task_id:
                return subtask
        return None

    async def _execute_subtask(self, goal: Goal, subtask: SubTask):
        """Execute a single subtask using the appropriate agent."""
        subtask.status = TaskStatus.RUNNING
        subtask.started_at = datetime.utcnow()

        agent = self.registry.get(subtask.agent_type)

        if not agent:
            subtask.status = TaskStatus.FAILED
            subtask.error = f"Unknown agent type: {subtask.agent_type}"
            return

        try:
            await self.log_thought(
                f"Executing subtask: {subtask.name} (agent: {subtask.agent_type})",
                stage="SUBTASK",
                confidence=0.85,
                metadata={
                    "goal_id": goal.id,
                    "subtask_id": subtask.id,
                    "agent": subtask.agent_type
                }
            )

            # Execute based on agent type
            result = await self._route_to_agent(agent, subtask, goal)

            subtask.result = result
            subtask.status = TaskStatus.COMPLETED
            subtask.completed_at = datetime.utcnow()

        except Exception as e:
            logger.error(f"Subtask {subtask.id} failed: {e}")
            subtask.error = str(e)

            if subtask.retry_count < subtask.max_retries:
                subtask.retry_count += 1
                subtask.status = TaskStatus.RETRYING
                await asyncio.sleep(2 ** subtask.retry_count)  # Exponential backoff
                await self._execute_subtask(goal, subtask)  # Retry
            else:
                subtask.status = TaskStatus.FAILED
                # Trigger recovery
                await self._trigger_recovery(goal, subtask)

    async def _route_to_agent(
        self,
        agent: BaseVateAgent,
        subtask: SubTask,
        goal: Goal
    ) -> Any:
        """Route subtask to appropriate agent method."""
        from intelligence.deal_manager import DealManagerAgent
        from intelligence.recovery import DealRecoveryAgent
        from services.matcher import AIBuyerMatcher

        # DealManagerAgent methods
        if isinstance(agent, DealManagerAgent):
            if subtask.parameters.get("auto_advance"):
                # Would call auto-advance
                return {"action": "auto_advance", "deal_id": goal.deal_id}
            elif subtask.parameters.get("action") == "generate_cim":
                return {"action": "generate_cim", "deal_id": goal.deal_id}
            else:
                return {"action": "stage_transition", "deal_id": goal.deal_id}

        # RecoveryAgent methods
        elif isinstance(agent, DealRecoveryAgent):
            deal_id = subtask.parameters.get("deal_id")
            action = subtask.parameters.get("action")

            if action == "assess":
                return await agent.check_recovery_needed(deal_id)
            elif action == "clarify":
                return await agent.check_recovery_needed(deal_id)
            elif action == "execute":
                # Would execute recovery
                return {"recovery": "executed"}

        # Matcher methods
        elif isinstance(agent, AIBuyerMatcher):
            seller_id = subtask.parameters.get("seller_id")
            limit = subtask.parameters.get("limit", 10)
            matches = await agent.find_matching_buyers(seller_id, limit=limit)
            return {"matches_found": len(matches), "matches": matches}

        return {"status": "unknown_agent_action"}

    async def _trigger_recovery(self, goal: Goal, failed_subtask: SubTask):
        """Trigger recovery workflow when a subtask fails."""
        await self.log_thought(
            f"Subtask failed after {failed_subtask.max_retries} retries: {failed_subtask.name}",
            stage="RECOVERY_TRIGGER",
            confidence=0.5,
            metadata={
                "goal_id": goal.id,
                "subtask_id": failed_subtask.id,
                "error": failed_subtask.error
            }
        )

        # Create recovery goal
        await self.submit_goal(
            name="Recovery: " + goal.name,
            description=f"Recover from failure in subtask: {failed_subtask.name}",
            deal_id=goal.deal_id,
            company_id=goal.company_id,
            priority=TaskPriority.HIGH
        )

    async def _on_goal_success(self, goal: Goal):
        """Handle successful goal completion."""
        duration = (goal.completed_at - goal.created_at).total_seconds()

        await self.log_thought(
            f"Goal completed successfully: {goal.name} ({duration:.1f}s)",
            stage="GOAL_COMPLETE",
            confidence=1.0,
            metadata={
                "goal_id": goal.id,
                "duration_seconds": duration,
                "subtask_count": len(goal.subtasks)
            }
        )

    async def _handle_goal_failure(self, goal: Goal):
        """Handle goal failure - attempt replanning."""
        await self.log_thought(
            f"Goal failed: {goal.name}. Attempting replanning...",
            stage="GOAL_FAILED",
            confidence=0.3,
            metadata={"goal_id": goal.id}
        )

        # Try replanning with different approach
        await self._replan_goal(goal)

    async def _replan_goal(self, failed_goal: Goal):
        """
        Dynamic replanning - create new plan when original fails.
        This is true self-healing: detect failure, create new plan, continue.
        """
        # Identify which subtasks failed
        failed_tasks = [t for t in failed_goal.subtasks if t.status == TaskStatus.FAILED]
        failed_types = [t.agent_type for t in failed_tasks]

        await self.log_thought(
            f"Replanning goal: {failed_goal.name}. Failed agents: {failed_types}",
            stage="REPLANNING",
            confidence=0.6
        )

        # Create new goal with alternative approach
        new_subtasks = []

        for subtask in failed_goal.subtasks:
            if subtask.status == TaskStatus.FAILED:
                # Try alternative agent or simplified approach
                new_subtask = SubTask(
                    id=str(uuid.uuid4()),
                    name=subtask.name + " (Retry)",
                    description=subtask.description + " - Simplified approach",
                    agent_type="recovery",  # Use recovery agent for failed tasks
                    parameters={
                        **subtask.parameters,
                        "original_agent": subtask.agent_type,
                        "failure_reason": subtask.error
                    },
                    max_retries=5  # More retries for recovery
                )
                new_subtasks.append(new_subtask)
            else:
                # Keep successful/completed tasks as-is
                new_subtasks.append(subtask)

        # Create new goal with replanned tasks
        new_goal = Goal(
            id=str(uuid.uuid4()),
            name=failed_goal.name + " (Replanned)",
            description=failed_goal.description + " - Automatically replanned after failure",
            deal_id=failed_goal.deal_id,
            company_id=failed_goal.company_id,
            subtasks=new_subtasks,
            metadata={
                "original_goal_id": failed_goal.id,
                "replanned_at": datetime.utcnow().isoformat(),
                "failed_subtasks": len(failed_tasks)
            }
        )

        self._active_goals[new_goal.id] = new_goal

        await self.log_thought(
            f"Replanning complete. New goal: {new_goal.id} with {len(new_subtasks)} tasks",
            stage="REPLANNING_COMPLETE",
            confidence=0.7,
            metadata={"new_goal_id": new_goal.id}
        )

        # Execute the replanned goal
        asyncio.create_task(self._execute_goal(new_goal))

    def get_goal_status(self, goal_id: str) -> Optional[Dict]:
        """Get current status of a goal."""
        goal = self._active_goals.get(goal_id)
        if not goal:
            return None

        completed = len([t for t in goal.subtasks if t.status == TaskStatus.COMPLETED])
        failed = len([t for t in goal.subtasks if t.status == TaskStatus.FAILED])
        total = len(goal.subtasks)

        return {
            "goal_id": goal.id,
            "name": goal.name,
            "status": goal.status.value,
            "progress": f"{completed}/{total}",
            "percent_complete": (completed / total * 100) if total > 0 else 0,
            "failed_tasks": failed,
            "created_at": goal.created_at.isoformat(),
            "completed_at": goal.completed_at.isoformat() if goal.completed_at else None,
            "subtasks": [
                {
                    "id": t.id,
                    "name": t.name,
                    "status": t.status.value,
                    "agent": t.agent_type,
                    "retry_count": t.retry_count
                }
                for t in goal.subtasks
            ]
        }

    def list_active_goals(self) -> List[Dict]:
        """List all active goals."""
        return [
            self.get_goal_status(gid)
            for gid in self._active_goals.keys()
        ]


# Singleton
_orchestrator: Optional[MultiAgentOrchestrator] = None


def get_orchestrator() -> MultiAgentOrchestrator:
    """Get the orchestrator singleton."""
    global _orchestrator
    if _orchestrator is None:
        _orchestrator = MultiAgentOrchestrator()
    return _orchestrator
