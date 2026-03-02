"""
LangGraph Workflow State Definition
Defines the shared state structure for all agents in the workflow
"""

from typing import TypedDict, List, Dict, Optional, Any


class WorkflowState(TypedDict, total=False):
    """
    Shared state for the test automation workflow.
    Each agent reads from and writes to this state.
    """
    # User inputs
    user_story: str
    application_url: str
    seed_file_path: str
    force_regenerate: bool
    
    # Explorer outputs
    navigation_steps: List[Dict[str, Any]]
    discovered_pages: List[str]
    flow_file: str
    final_snapshot_file: str
    final_locators_file: str
    
    # Page Modeler outputs
    page_model: Dict[str, Any]
    page_model_files: Dict[str, str]  # file_path -> code
    
    # Planner outputs
    test_plan_markdown: str
    parsed_scenarios: List[Dict[str, Any]]
    
    # Test Data Generator outputs
    test_data_files: Dict[str, str]  # file_path -> code
    
    # Test Executor outputs
    execution_reports: List[Dict[str, Any]]
    
    # Results Generator outputs
    results_summary: Dict[str, Any]
    
    # Code Generator outputs
    generated_tests: Dict[str, Any]
    
    # Workflow control
    current_step: str
    errors: List[str]
    warnings: List[str]
    awaiting_human_review: bool
    review_decision: Optional[str]  # 'continue' or 'revise'
    revision_feedback: Optional[str]  # User feedback for revision
