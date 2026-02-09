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
        'expected_results': [...]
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
    # PHASE 7: Test Generation (Generator Agent – NOW PURE)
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

        # Explorer
        "explorer_file": "",
        "discovered_pages": [],
        "navigation_steps": [],
        "flow_file": "",

        # Page Modeler (NEW)
        "page_model": {},
        "page_model_files": {},

        # Planning
        "test_plan_markdown": "",
        "test_plan_file_path": "",
        "previous_test_plan": None,
        "parsed_scenarios": [],

        # Review
        "review_status": "pending",
        "revision_feedback": "",
        "revision_count": 0,

        # Selection
        "selected_scenario_ids": [],

        # Test Data (NEW)
        "test_data": {},
        "test_data_files": {},

        # Generation
        "test_scripts": {},
        "fixtures": {},

        # System
        "current_step": "input",
        "generation_phase": None,
        "mcp_session": None,
        "error": None
    }