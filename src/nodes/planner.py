"""Simple Planner Agent Node - Generates Test Plan
"""

import os
import json
import re
from typing import Dict, List, Any
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage
from dotenv import load_dotenv
from src.core.workflow_state import WorkflowState
from src.utils.streamlit_utils import _parse_scenarios_from_markdown

load_dotenv()


class _SimplePlannerHelper:
    """
    Planner agent:
    - Reads navigation flow from Explorer
    - Reads page model from Page_Modeler
    - Generates structured test plan markdown
    """

    def __init__(self, model: str = "gpt-4o-mini", temperature: float = 0.7):
        self.llm = ChatOpenAI(model=model, temperature=temperature)
        self.execution_dir = "output"
        os.makedirs(self.execution_dir, exist_ok=True)

    def generate_test_plan(
        self,
        user_story: str,
        home_url: str,
        seed_file_path: str,
        flow_file: str = "output/snapshots/navigation_flow.json",
        page_model: Dict = None
    ) -> Dict:
        """
        Generate test plan using explorer flow + page models
        """

        print("\n" + "=" * 60)
        print("SIMPLE PLANNER - Test Plan Generation")
        print("=" * 60 + "\n")

        if not os.path.exists(flow_file):
            raise FileNotFoundError(f"Flow file not found at {flow_file}")

        # --------------------------------------------------
        # Read navigation flow
        # --------------------------------------------------
        with open(flow_file, "r") as f:
            flow = json.load(f)

        navigation_steps = flow.get("navigation_steps", [])

        nav_steps_text = "\n".join([
            f"{i + 1}. Click {step.get('element_type', '')} \"{step.get('element', step.get('name', ''))}\""
            for i, step in enumerate(navigation_steps)
        ]) or "(No navigation needed)"

        # --------------------------------------------------
        # Read ALL page models and extract locators
        # --------------------------------------------------
        all_pages_info = []
        
        if page_model:
            for page_name, model in page_model.items():
                page_class = model.get("class_name", page_name)
                locators_list = []
                
                # Extract all locators from the page model
                locators = model.get("locators", [])
                
                # Handle both list and dict formats
                if isinstance(locators, list):
                    for locator_info in locators:
                        element_type = locator_info.get("element_type", "element")
                        name = locator_info.get("name", "unnamed")
                        locators_list.append(f"  - {element_type}: \"{name}\"")
                elif isinstance(locators, dict):
                    for method_name, method_info in locators.items():
                        element_type = method_info.get("element_type", "element")
                        name = method_info.get("name", method_name)
                        locators_list.append(f"  - {element_type}: \"{name}\" → {method_name}()")
                
                page_info = f"""
Page: {page_class}
Available Locators:
{chr(10).join(locators_list) if locators_list else "  (No locators)"}
"""
                all_pages_info.append(page_info)
            
            pages_context = "\n".join(all_pages_info)
        
        else:
            pages_context = "(No page models available)"

        # --------------------------------------------------
        # Prompt - STRICT about using only available locators
        # --------------------------------------------------
        prompt = f"""You are creating a test plan for automated testing with Playwright.

USER STORY:
{user_story}

NAVIGATION STEPS TO REACH THE PAGE(S):
{nav_steps_text}

AVAILABLE PAGE OBJECTS AND THEIR LOCATORS:
{pages_context}

CRITICAL RULES:
1. You MUST ONLY use the locators explicitly listed above from the Available Page Objects
2. DO NOT invent or imagine any elements, buttons, or fields that are not shown in the locators
3. If a required element for the user story is missing from the locators, mark it as "TEST GAP - Required element '[element name]' not found in available locators"
4. When filling forms, use the exact textbox/combobox names shown in the locators
5. When clicking buttons, use the exact button names shown in the locators
6. Each test scenario should:
   - Start with the navigation steps listed above
   - Then interact ONLY with elements from the pages using their locator method names
   - **Steps section**: ACTIONS ONLY (click, fill, select, navigate) - NO verification steps
   - **Expected Results section**: EXACTLY ONE assertion/verification - the PRIMARY outcome to verify
7. Create realistic test scenarios:
   - Positive: Fill all required fields and submit successfully
   - Negative: Missing required fields, invalid data, cancel actions
   - Edge cases: Boundary values, special characters
8. For UPDATE/EDIT scenarios:
   - Keep it simple: Create 1 record, then update it
   - DON'T create multiple records unless specifically testing bulk operations
   - Example: Create Lead → Navigate to it → Update Status (NOT: Create 2 leads → Update 1)
9. Each scenario should test ONE thing:
   - Create scenario: Just test creation
   - Update scenario: Create → Update (minimal)
   - Delete scenario: Create → Delete
   - DON'T combine multiple unrelated operations in one scenario
10. **CRITICAL - Expected Results Format:**
    - Write EXACTLY ONE expected result per scenario
    - Focus on the MAIN outcome (success message OR status change OR record creation - pick ONE)
    - Be specific and verifiable (e.g., "Lead status should be 'New'" NOT "Lead should be created successfully and status should be New")
    - If multiple things happen, choose the most important one to verify

OUTPUT FORMAT (Markdown):

# Test Plan for [Feature Name]

## Application Overview
Brief description of what is being tested based on the user story and available pages.

## Test Scenarios

### 1. [Suite Name]

**Seed:** tests/seed.spec.ts

#### 1.1. [Scenario Name]
**File:** tests/suite-name/scenario-name.spec.ts

**Steps:**
1. [Navigation step from NAVIGATION STEPS above]
2. Fill "[exact field name from locators]" with <placeholder_name>
3. Click "[exact button name from locators]"

**Expected Result:**
[ONE clear, specific, verifiable outcome - e.g., "Success message 'Lead was created' should be displayed" OR "Lead status should be 'New'" - pick the MOST IMPORTANT one]

---

#### 1.2. [Another Scenario]
**File:** tests/suite-name/another-scenario.spec.ts

**Steps:**
1. [Navigation steps]
2. [Interactions with available locators only]

**Expected Result:**
[ONE specific verification - the primary outcome to check]

---

CRITICAL DATA RULES:
1. DO NOT include actual test data values (like "John", "Doe", "john@example.com")
2. Use placeholders wrapped in angle brackets: <first_name>, <last_name>, <email>, <company>
3. Example: Fill "First Name" with <first_name> (NOT "Fill First Name with John")
4. Test data will be generated separately based on these placeholders

Generate at least 4-5 diverse scenarios covering positive, negative, and edge cases. Use ONLY the locators shown above."""

        try:
            response = self.llm.invoke([HumanMessage(content=prompt)])
            test_plan = response.content.strip()

            # Save test plan
            from datetime import datetime
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            plan_file = f"output/test_plans/plan_{timestamp}.md"
            os.makedirs("output/test_plans", exist_ok=True)

            with open(plan_file, "w") as f:
                f.write(test_plan)

            print(f"✓ Saved: {plan_file}\n")
            print("=" * 60)
            print("✅ PLANNER COMPLETE")
            print("=" * 60 + "\n")

            return {
                "markdown": test_plan,
                "file_path": plan_file,
                "flow_file": flow_file
            }

        except Exception as e:
            print(f"\n❌ Error: {e}")
            return {"error": str(e)}

    def revise_test_plan(
        self,
        user_story: str,
        home_url: str,
        seed_file_path: str,
        flow_file: str,
        page_model: Dict,
        current_plan: str,
        revision_feedback: str
    ) -> Dict:
        """
        Revise existing test plan based on user feedback
        """

        print("\n" + "=" * 60)
        print("SIMPLE PLANNER - Test Plan Revision")
        print("=" * 60 + "\n")

        if not os.path.exists(flow_file):
            raise FileNotFoundError(f"Flow file not found at {flow_file}")

        # Read navigation flow
        with open(flow_file, "r") as f:
            flow = json.load(f)

        navigation_steps = flow.get("navigation_steps", [])
        discovered_pages = flow.get("discovered_pages", [])

        # Build page model context
        page_model_text = "NO PAGE MODEL AVAILABLE"
        if page_model:
            page_parts = []
            for page_name, model in page_model.items():
                locators = model.get('locators', [])
                
                # Handle both list and dict formats
                if isinstance(locators, list):
                    elements_text = "\n".join([f"- {loc['name']} ({loc['element_type']})" for loc in locators])
                elif isinstance(locators, dict):
                    elements_text = "\n".join([f"- {loc['name']} ({loc['element_type']})" for loc in locators.values()])
                else:
                    elements_text = "No elements"
                
                page_parts.append(f"### Page: {page_name}\nAvailable Elements:\n{elements_text}")
            
            page_model_text = "\n\n".join(page_parts)

        prompt = f"""You are revising a test plan based on user feedback.

USER STORY:
{user_story}

APPLICATION INFO:
- Home URL: {home_url}
- Seed File: {seed_file_path}

DISCOVERED PAGES:
{json.dumps(discovered_pages, indent=2)}

NAVIGATION FLOW:
{json.dumps(navigation_steps, indent=2)}

PAGE MODELS & AVAILABLE ELEMENTS:
{page_model_text}

CURRENT TEST PLAN:
{current_plan}

USER FEEDBACK FOR REVISION:
{revision_feedback}

TASK:
Revise the test plan according to the user's feedback. Keep the same markdown structure:

# Test Plan: [Title based on user story]

## Overview
[Brief description]

## Test Suite: [Suite Name]

#### 1.1. [Scenario Name]
**File:** tests/suite-name/scenario-name.spec.ts

**Steps:**
1. [Steps incorporating user feedback]

**Expected Result:**
[ONE specific, verifiable outcome - the primary assertion]

---

CRITICAL REQUIREMENTS:
1. Address ALL points in the user feedback
2. Maintain the markdown structure and format
3. Use placeholders for test data: <field_name> not actual values
4. Only use elements from the PAGE MODELS section
5. Ensure file paths follow pattern: tests/suite-name/scenario-name.spec.ts
6. Keep navigation steps consistent with discovered flow
7. **EXACTLY ONE expected result per scenario** - focus on the main verification point

Generate the COMPLETE revised test plan."""

        try:
            response = self.llm.invoke([HumanMessage(content=prompt)])
            revised_plan = response.content.strip()

            # Save revised plan
            from datetime import datetime
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            plan_file = f"output/test_plans/plan_revised_{timestamp}.md"
            os.makedirs("output/test_plans", exist_ok=True)

            with open(plan_file, "w") as f:
                f.write(revised_plan)

            print(f"✓ Saved revised plan: {plan_file}\n")
            print("=" * 60)
            print("✅ PLANNER REVISION COMPLETE")
            print("=" * 60 + "\n")

            return {
                "markdown": revised_plan,
                "file_path": plan_file,
                "flow_file": flow_file
            }

        except Exception as e:
            print(f"\n❌ Revision error: {e}")
            return {"error": str(e)}


# ==========================================================
# LANGGRAPH NODE FUNCTION
# ==========================================================

def planner_node(state: WorkflowState) -> Dict[str, Any]:
    """
    Planner node: Generates test plan from user story and page models.
    
    Reads from state:
    - user_story
    - application_url
    - seed_file_path
    - flow_file
    - page_model
    
    Writes to state:
    - test_plan_markdown
    - parsed_scenarios
    - current_step
    - errors (if any)
    """
    print("\n" + "="*60)
    print("🧠 PLANNER NODE - Generating Test Plan")
    print("="*60 + "\n")
    
    try:
        # Extract inputs from state
        user_story = state.get('user_story', '')
        application_url = state.get('application_url', '')
        seed_file_path = state.get('seed_file_path', 'tests/seed.spec.ts')
        flow_file = state.get('flow_file', '')
        page_model = state.get('page_model', {})
        
        # Validate inputs
        if not user_story:
            return {
                **state,
                "errors": state.get("errors", []) + ["Missing user_story"],
                "current_step": "planning_failed"
            }
        
        # Initialize and run planner
        planner = _SimplePlannerHelper()
        result = planner.generate_test_plan(
            user_story=user_story,
            home_url=application_url,
            seed_file_path=seed_file_path,
            flow_file=flow_file,
            page_model=page_model if page_model else {}
        )
        
        # Parse scenarios from markdown
        markdown = result.get('markdown', '')
        parsed_scenarios = _parse_scenarios_from_markdown(markdown)
        
        print(f"\n📊 Planner output:")
        print(f"  - markdown length: {len(markdown)} chars")
        print(f"  - parsed_scenarios type: {type(parsed_scenarios)}")
        print(f"  - parsed_scenarios count: {len(parsed_scenarios)}")
        print(f"  - parsed_scenarios: {parsed_scenarios}")
        
        return {
            **state,
            "test_plan_markdown": markdown,
            "parsed_scenarios": parsed_scenarios,
            "current_step": "test_data_generation",
            "errors": state.get("errors", [])
        }
        
    except Exception as e:
        print(f"\n❌ Planner node error: {e}")
        import traceback
        traceback.print_exc()
        
        return {
            **state,
            "errors": state.get("errors", []) + [f"Planner failed: {str(e)}"],
            "current_step": "planning_failed"
        }

