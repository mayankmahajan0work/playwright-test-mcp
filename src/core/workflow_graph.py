"""
LangGraph Workflow Definition
Builds the agent workflow graph using LangGraph
"""

from typing import Dict, Any
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver
from src.core.workflow_state import WorkflowState

# Import agent node functions
from src.nodes.explorer import explorer_node
from src.nodes.page_modeler import page_modeler_node
from src.nodes.planner import planner_node
from src.nodes.test_data_generator import test_data_generator_node
from src.nodes.test_executor import test_executor_node
from src.nodes.results_generator import results_generator_node
from src.nodes.code_generator import code_generator_node


def create_workflow() -> StateGraph:
    """
    Complete workflow with human-in-the-loop checkpoints.
    Interrupts AFTER each node for manual review and approval.
    """
    workflow = StateGraph(WorkflowState)
    
    # Add all nodes
    workflow.add_node("explorer", explorer_node)
    workflow.add_node("page_modeler", page_modeler_node)
    workflow.add_node("planner", planner_node)
    workflow.add_node("test_data_generator", test_data_generator_node)
    workflow.add_node("test_executor", test_executor_node)
    workflow.add_node("results_generator", results_generator_node)
    workflow.add_node("code_generator", code_generator_node)
    
    # Define linear flow
    workflow.set_entry_point("explorer")
    workflow.add_edge("explorer", "page_modeler")
    workflow.add_edge("page_modeler", "planner")
    workflow.add_edge("planner", "test_data_generator")
    workflow.add_edge("test_data_generator", "test_executor")
    workflow.add_edge("test_executor", "results_generator")
    workflow.add_edge("results_generator", "code_generator")
    workflow.add_edge("code_generator", END)
    
    return workflow


def compile_workflow() -> Any:
    """
    Compile workflow with interrupts AFTER specific nodes.
    Uses MemorySaver checkpointer to persist state between interrupts.
    Workflow pauses after: planner, test_data_generator, test_executor, results_generator
    """
    workflow = create_workflow()
    checkpointer = MemorySaver()
    
    # NOTE: Agent nodes (including code_generator_node) are executed automatically by LangGraph.
    # Ensure workflow state contains all required fields for code generation (execution_reports, page_model_files, etc).
    return workflow.compile(
        checkpointer=checkpointer,
        interrupt_after=[
            "planner",              # Review test plan
            "test_data_generator",  # Review test data
            "test_executor",        # Review execution results
            "results_generator"     # Review analysis before code gen
        ]
    )
