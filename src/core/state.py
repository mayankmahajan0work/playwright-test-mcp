"""
Workflow State Schema
Defines the data structure that flows through the test automation workflow
"""

from typing import TypedDict, List, Dict, Optional, Literal, Any


class WorkflowState(TypedDict, total=False):
    """
    Complete state for the test automation workflow
    Used by both Streamlit UI and LangGraph agents
    """

    # ═══════════════════════════════════════════════════
    # PHASE 1: User Input
    # ═══════════════════════════════════════════════════
    user_story: str
    application_url: str
    seed_file_path: str
    force_regenerate: bool

    # ═══════════════════════════════════════════════════
    # PHASE 1.5: UI Exploration (Explorer Agent)
    # ═══════════════════════════════════════════════════
    explorer_file: str

    discovered_pages: List[Dict]
    """
    [{
        'page_num': 1,
        'page_name': 'AccountsPage',
        'snapshot_file': 'output/snapshots/AccountsPage.md',
        'locators_file': 'output/locators/AccountsPage.json',
        'elements_count': 12
    }]
    """

    navigation_steps: List[Dict]
    flow_file: str
    final_snapshot_file: str
    final_locators_file: str

    # ═══════════════════════════════════════════════════
    # PHASE 2: Page Modeling (NEW – Page_Modeler Agent)
    # ═══════════════════════════════════════════════════
    page_model: Dict[str, Dict]
    """
    Logical UI model derived from explorer output.

    Format:
    {
        'AccountsPage': {
            'url': '/accounts',
            'selectors': {
                'createAccountButton': 'page.getByRole("button", { name: "Create" })'
            },
            'actions': {
                'createAccount': [
                    'await this.createAccountButton.click()'
                ]
            }
        }
    }
    """

    page_model_files: Dict[str, str]
    """
    Generated Page Object files (raw output from Page_Modeler)

    Format:
    {
        'pages/AccountsPage.ts': 'typescript code...'
    }
    """

    # ═══════════════════════════════════════════════════
    # PHASE 3: Test Planning (Planner Agent)
    # ═══════════════════════════════════════════════════
    test_plan_markdown: str
    test_plan_file_path: str
    previous_test_plan: Optional[str]

    parsed_scenarios: List[Dict]
    """
    [{
        'id': 'scenario_1',
        'suite_name': 'Account Management',
        'scenario_name': 'Create New Account',
        'file_path': 'tests/account-management/create-account.spec.ts',
        'seed_file': 'tests/seed.spec.ts',
        'steps': [...],
        'expected_results': [...]  # Should contain exactly ONE expected result per scenario
    }]
    """

    # ═══════════════════════════════════════════════════
    # PHASE 4: Review & Approval
    # ═══════════════════════════════════════════════════
    review_status: Literal["pending", "approved", "needs_revision"]
    revision_feedback: str
    revision_count: int

    # ═══════════════════════════════════════════════════
    # PHASE 5: Scenario Selection
    # ═══════════════════════════════════════════════════
    selected_scenario_ids: List[str]

    # ═══════════════════════════════════════════════════
    # PHASE 6: Test Data Generation (NEW – Test_Data_Generator Agent)
    # ═══════════════════════════════════════════════════
    test_data: Dict[str, Dict]
    """
    Structured test data per scenario.

    Format:
    {
        'scenario_1': {
            'validUser': { 'username': 'test1', 'password': 'Pass123' },
            'invalidUser': { 'username': 'bad', 'password': 'wrong' }
        }
    }
    """

    test_data_files: Dict[str, str]
    """
    Generated test data files.

    Format:
    {
        'data/account.data.ts': 'export const accountData = {...}'
    }
    """

    # ═══════════════════════════════════════════════════
    # PHASE 6.5: Test Execution (Test_Executor Agent)
    # ═══════════════════════════════════════════════════
    execution_summary: Dict[str, Any]
    """
    Summary of test execution results.

    Format:
    {
        'total': 5,
        'passed': 3,
        'failed': 1,
        'blocked': 1,
        'error': 0
    }
    """

    execution_reports: List[Dict]
    """
    Detailed execution reports from TestExecutor.
    Each report contains steps, verifications, screenshots, proof messages, etc.
    Verification format:
    {
        'expected': str,
        'actual': str,
        'outcome': str,
        'error': str,
        'reason': str,
        'proof_message': str,
        'proof_screenshot_path': str
    }
    """

    selected_for_codegen: List[str]
    """Scenario IDs selected for code generation after execution"""

    # ═══════════════════════════════════════════════════
    # PHASE 6.7: Results Analysis (Results_Generator Agent)
    # ═══════════════════════════════════════════════════
    results_analysis: Dict[str, Any]
    """
    Intelligent analysis of execution results vs expected outcomes.
    
    Format:
    {
        'total': 5,
        'passed': 3,
        'failed': 1,
        'ambiguous': 1,
        'error': 0,
        'scenarios': [
            {
                'scenario_id': 'scenario_1',
                'overall_verdict': 'PASS',
                'confidence_score': 0.95,
                'verifications': [
                    {
                        'expected': 'Lead should be saved successfully',
                        'actual': 'Confirmation: Lead John Doe created',
                        'outcome': 'PASS',
                        'confidence': 0.95,
                        'reasoning': 'Success message matches expected outcome',
                        'evidence': ['screenshot_1.png', 'snapshot_line_45']
                    }
                ]
            }
        ]
    }
    """

    # ═══════════════════════════════════════════════════
    # PHASE 7: Test Generation (Generator Agent)
    # ═══════════════════════════════════════════════════
    test_scripts: Dict[str, str]
    """
    Final test scripts that ONLY:
    - import page objects
    - import test data
    - call page actions
    """

    fixtures: Dict[str, str]


    # ═══════════════════════════════════════════════════
    # PHASE 8: Runtime Discovery (Generator feedback loop)
    # ═══════════════════════════════════════════════════
    runtime_signals: Dict[str, Dict]
    """
    UI signals discovered ONLY at runtime while executing flows.

    Format:
    {
        'Create Lead': {
            'success_messages': [
                'Lead created successfully'
            ],
            'error_messages': [
                'Email is required'
            ],
            'post_submit_elements': [
                {
                    'type': 'text',
                    'value': 'Lead created successfully',
                    'suggested_assertion': 'toBeVisible'
                }
            ]
        }
    }
    """

    # ═══════════════════════════════════════════════════
    # SYSTEM & CONTROL
    # ═══════════════════════════════════════════════════
    current_step: Literal[
        "input",
        "explorer",
        "page_modeling",
        "planning",
        "review",
        "revision_feedback",
        "scenario_selection",
        "test_data_generation",
        "test_execution",
        "results_analysis",
        "execution_results",
        "code_generation",
        "generation",
        "complete"
    ]

    generation_phase: Optional[
        Literal[
            "page_model",
            "test_data",
            "test_scripts"
        ]
    ]

    mcp_session: Any
    error: Optional[str]


def create_initial_state() -> WorkflowState:
    return {
        # Input
        "user_story": "",
        "application_url": "",
        "seed_file_path": "tests/seed.spec.ts",
        "force_regenerate": False,

        # Explorer
        "explorer_file": "",
        "discovered_pages": [],
        "navigation_steps": [],
        "flow_file": "",
        "final_snapshot_file": "",
        "final_locators_file": "",

        # Page Modeler (NEW)
        "page_model": {},
        "page_model_files": {},

        # Planning
        "test_plan_markdown": "",
        "test_plan_file_path": "",
        "previous_test_plan": None,
        "parsed_scenarios": [],
        "expected_results": {},  # scenario_id -> expected_results

        # Review
        "review_status": "pending",
        "revision_feedback": "",
        "revision_count": 0,

        # Selection
        "selected_scenario_ids": [],

        # Test Data (NEW)
        "test_data": {},
        "test_data_files": {},

        # Test Execution (NEW)
        "execution_summary": {},
        "execution_reports": [],
        "selected_for_codegen": [],

        # Results Analysis (NEW)
        "results_analysis": {},

        # Generation
        "test_scripts": {},
        "fixtures": {},

        # System
        "current_step": "input",
        "generation_phase": None,
        "mcp_session": None,
        "error": None
    }