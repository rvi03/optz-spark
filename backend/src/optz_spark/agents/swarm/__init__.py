"""Modular 4-Agent LangGraph Spark 3.5 diagnostic swarm package."""

from optz_spark.agents.swarm.graph import SparkOptimizationSwarm
from optz_spark.agents.swarm.state import (
    SwarmExecutionResult,
    SwarmState,
    TraceCallback,
)
from optz_spark.llm.gateway import (
    BudgetExceededError,
    LiveLLMUnavailableError,
)

__all__ = [
    "BudgetExceededError",
    "LiveLLMUnavailableError",
    "SparkOptimizationSwarm",
    "SwarmExecutionResult",
    "SwarmState",
    "TraceCallback",
]
