"""Test Executor Agent Node
Execute planner-created test scenarios via Playwright MCP.
"""

import os
import json
import time
from typing import Dict, List, Optional, Any

from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage

from src.utils.mcp_playwright_test_client import MCPSession
from src.utils.snapshot_converter import parse_snapshot
from src.core.workflow_state import WorkflowState

from dotenv import load_dotenv

load_dotenv()


class _TestExecutorHelper:
    """
    Execute planner-created test scenarios via Playwright MCP.
    
    Responsibilities:
    - Execute test steps (click, fill, navigate)
    - Capture execution evidence (snapshots, screenshots, DOM states)
    - Record execution trace (what actions were performed)
    - Report execution status (COMPLETED/ERROR)
    
    """

    def __init__(self, model: str = "gpt-4o-mini", temperature: float = 0.2):
        self.llm = ChatOpenAI(model=model, temperature=temperature)
        self.execution_dir = "output/execution"
        os.makedirs(self.execution_dir, exist_ok=True)

    # ------------------------- PUBLIC API -------------------------

    def execute_scenario(
        self,
        scenario: Dict,
        seed_file_path: str,
        home_url: Optional[str] = None,
        flow_file: Optional[str] = None,
        test_data: Optional[Dict] = None,
    ) -> Dict:
        """
        Execute a single test scenario created by the planner.

        scenario expected keys:
          - id
          - scenario_name
          - steps: List[str]
        
        Returns execution report (NOT pass/fail verdict - that's for ResultsGenerator)
        """
        print("\n" + "=" * 60)
        print(f"TEST EXECUTOR - {scenario.get('scenario_name', 'Unknown')}")
        print("=" * 60)

        scenario_id = scenario.get("id", "unknown")
        scenario_name = scenario.get("scenario_name", "Unknown")
        steps: List[str] = scenario.get("steps", [])

        scenario_dir = os.path.join(self.execution_dir, str(scenario_id))
        os.makedirs(scenario_dir, exist_ok=True)

        report: Dict = {
            "scenario_id": scenario_id,
            "scenario_name": scenario_name,
            "execution_status": "RUNNING",
            "start_time": time.time(),
            "execution_trace": [],
            "screenshots": [],
            "final_snapshot": None,
            "error": None,
        }

        # Prepare MCP session once
        mcp = MCPSession()

        try:
            # --------------------- LOAD FLOW / LOCATORS (optional) ---------------------
            navigation_map, page_locators = self._load_flow_and_locators(flow_file, home_url)
            print(f"  Available pages: {list(page_locators.keys())}\n")

            # --------------------- SETUP PHASE ---------------------
            print("📋 Phase 1: Setup")
            mcp.call_tool(
                "generator_setup_page",
                {
                    "plan": f"Test Execution: {scenario_name}",
                    "seedFile": seed_file_path,
                },
            )
            print("✓ Setup complete\n")

            # Optional navigation to home if available
            if home_url:
                print(f"🌐 Navigating to home: {home_url}")
                mcp.call_tool("browser_navigate", {"url": home_url, "intent": "Navigate to home page"})
                mcp.call_tool("browser_wait_for", {"time": 2, "intent": "Wait for page to fully load"})

            # --------------------- EXECUTION PHASE ---------------------
            print(f"🎯 Phase: Execute {len(steps)} test steps")
            print("-" * 60)

            for step_idx, step_description in enumerate(steps, 1):
                print(f"\n[Step {step_idx}/{len(steps)}] {step_description}")
                trace_entry = {
                    "step": step_idx,
                    "description": step_description,
                    "action": None,
                    "element": None,
                    "status": "RUNNING",
                    "error": None
                }

                try:
                    # --- Fresh snapshot & locators ---
                    print("  → Taking fresh snapshot...")
                    snapshot_result = mcp.call_tool("browser_snapshot", {})
                    snapshot_text = self._extract_text(snapshot_result)
                    locators_data = self._build_locators(snapshot_text)

                    print(f"    Found {len(locators_data)} elements on current page")

                    # --- Determine action (heuristics + LLM fallback) ---
                    print("  → Determine action...")
                    action = self._determine_action(step_description, locators_data, test_data)

                    if not action or action.get("action") == "skip":
                        trace_entry["status"] = "SKIPPED"
                        trace_entry["action"] = "skip"
                        print("  ↷ Skipping (verification or unsupported step)")
                    else:
                        self._execute_action(mcp, action, locators_data, step_description)
                        trace_entry["status"] = "SUCCESS"
                        trace_entry["action"] = action.get("action")
                        trace_entry["element"] = action.get("element")
                        print("  ✓ Step completed")

                except Exception as step_error:
                    print(f"  ✗ Step failed: {step_error}")
                    trace_entry["status"] = "FAILED"
                    trace_entry["error"] = str(step_error)
                    report["execution_status"] = "ERROR"
                    report["error"] = str(step_error)
                    # Continue to capture remaining evidence
                    # break  # Uncomment for fail-fast

                report["execution_trace"].append(trace_entry)

            # --------------------- EVIDENCE CAPTURE PHASE ---------------------
            print(f"\n📸 Phase: Capture final evidence")
            print("-" * 60)
            
            # Take final snapshot for analysis
            try:
                final_snapshot = mcp.call_tool("browser_snapshot", {})
                final_snapshot_text = self._extract_text(final_snapshot)
                
                # Save final snapshot
                final_snapshot_path = os.path.join(scenario_dir, "final_snapshot.md")
                with open(final_snapshot_path, "w") as f:
                    f.write(final_snapshot_text)
                report["final_snapshot"] = final_snapshot_path
                print(f"  ✓ Final snapshot saved: {final_snapshot_path}")
                
                # Take final screenshot
                final_screenshot_path = os.path.join(scenario_dir, "final_screenshot.png")
                mcp.call_tool("browser_take_screenshot", {
                    "filename": final_screenshot_path,
                    "type": "png",
                    "fullPage": True,
                    "intent": "Final state screenshot"
                })
                report["screenshots"].append(final_screenshot_path)
                print(f"  ✓ Final screenshot saved: {final_screenshot_path}")
                
            except Exception as capture_err:
                print(f"  ⚠ Evidence capture error: {capture_err}")
            
            # Mark execution as completed if no errors occurred
            if report["execution_status"] == "RUNNING":
                report["execution_status"] = "COMPLETED"

        except Exception as e:
            print(f"✗ Scenario execution failed: {e}")
            report["execution_status"] = "ERROR"
            report["error"] = str(e)

        finally:
            # Always attempt to close the browser page after scenario execution
            try:
                print(f"\n🔒 Closing browser after scenario '{scenario_name}'...")
                mcp.call_tool("browser_close", {"intent": f"Close browser after scenario {scenario_name}"})
                # Give it a moment to process the close
                time.sleep(0.5)
                print("✓ Browser page closed.")
                
                # Also close the MCP session to fully cleanup
                mcp.close()
                print("✓ MCP session closed.")
            except Exception as close_err:
                print(f"⚠️ Could not close browser/session: {close_err}")

            report["end_time"] = time.time()
            report["duration_ms"] = int((report["end_time"] - report["start_time"]) * 1000)

            report_path = os.path.join(scenario_dir, "execution_report.json")
            with open(report_path, "w") as f:
                json.dump(report, f, indent=2)
            print(f"\n📑 Execution report saved: {report_path}")
            print(f"   Status: {report['execution_status']}")
            print(f"   Duration: {report['duration_ms']}ms")

        return report

    def execute_multiple_scenarios(
        self,
        scenarios: List[Dict],
        seed_file_path: str,
        home_url: Optional[str] = None,
        flow_file: Optional[str] = None,
        test_data: Optional[Dict] = None,
    ) -> List[Dict]:
        """
        Execute multiple test scenarios and return list of execution reports.
        
        Note: This returns execution reports only, NOT pass/fail verdicts.
        Use ResultsGenerator to analyze these reports.
        """
        
        print("\n" + "="*60)
        print(f"TEST EXECUTOR - BATCH EXECUTION ({len(scenarios)} scenarios)")
        print("="*60 + "\n")
        
        execution_reports = []
        
        for idx, scenario in enumerate(scenarios, 1):
            print(f"\n{'='*60}")
            print(f"Scenario {idx}/{len(scenarios)}: {scenario.get('scenario_name', 'Unknown')}")
            print(f"{'='*60}")


            # Extract test data for this specific scenario
            scenario_id = scenario.get("id", "unknown")
            scenario_name = scenario.get('scenario_name', '').lower()
            scenario_test_data = {}
            data_block = 'valid'
            if 'negative' in scenario_name or 'invalid' in scenario_name:
                data_block = 'invalid'
            elif 'edge' in scenario_name:
                data_block = 'edge'

            if test_data and isinstance(test_data, dict):
                # Try scenario ID first
                if scenario_id in test_data:
                    scenario_data = test_data[scenario_id]
                # Try scenario name as key (for more robust matching)
                elif scenario_name in test_data:
                    scenario_data = test_data[scenario_name]
                else:
                    scenario_data = None

                if scenario_data:
                    # Extract correct data block if structured, otherwise use as-is
                    if isinstance(scenario_data, dict) and data_block in scenario_data:
                        scenario_test_data = scenario_data.get(data_block, {}).get('data', {})
                    elif isinstance(scenario_data, dict) and 'valid' in scenario_data:
                        scenario_test_data = scenario_data.get('valid', {}).get('data', {})
                    else:
                        scenario_test_data = scenario_data
                # If test_data looks like flat data (has firstName, lastName, etc), use it directly
                elif any(key in test_data for key in ['firstName', 'lastName', 'first_name', 'last_name']):
                    scenario_test_data = test_data

            if not scenario_test_data:
                print(f"  ⚠️ No test data found for scenario {scenario_id} ({scenario_name}) - using empty dict.")
            else:
                print(f"  Test data for {scenario_id} (block: {data_block}): {scenario_test_data}")

            report = self.execute_scenario(
                scenario=scenario,
                seed_file_path=seed_file_path,
                home_url=home_url,
                flow_file=flow_file,
                test_data=scenario_test_data
            )
            
            execution_reports.append(report)
        
        # Print execution summary (not pass/fail, just execution stats)
        completed = sum(1 for r in execution_reports if r["execution_status"] == "COMPLETED")
        errored = sum(1 for r in execution_reports if r["execution_status"] == "ERROR")
        
        print("\n" + "="*60)
        print("📊 BATCH EXECUTION SUMMARY")
        print("="*60)
        print(f"Total:     {len(execution_reports)}")
        print(f"✓ Completed: {completed}")
        print(f"⚠ Error:    {errored}")
        print("="*60)
        print("\n💡 Note: Use ResultsGenerator to analyze pass/fail\n")
        
        return execution_reports

    # ------------------------- FLOW / LOCATORS -------------------------

    def _load_flow_and_locators(
        self, flow_file: Optional[str], home_url: Optional[str]
    ):
        """Load navigation and locators once per scenario; keep logic minimal."""
        navigation_map: Dict[str, str] = {}
        page_locators: Dict[str, Dict] = {}

        if not flow_file or not os.path.exists(flow_file):
            print("  ✗ Flow file not provided or doesn't exist!")
            return navigation_map, page_locators

        print("📦 Loading pre-discovered resources...")
        print(f"  Flow file: {flow_file}")

        with open(flow_file, "r") as f:
            flow_data = json.load(f)

        # Use home_url from flow if not provided
        if not home_url:
            home_url = flow_data.get("home_url")

        # Navigation map (element name → resulting page)
        for nav_step in flow_data.get("navigation_steps", []):
            element_name = (nav_step.get("name") or "").lower()
            if not element_name:
                continue
            navigation_map[element_name] = nav_step.get("resulting_page", "unknown")
            print(f"    Navigation: '{element_name}' → {navigation_map[element_name]}")

        # Locators live in output/locators
        flow_dir = os.path.dirname(flow_file)
        output_dir = os.path.dirname(flow_dir)
        locators_dir = os.path.join(output_dir, "locators")
        print(f"  Locators dir: {locators_dir}")

        if not os.path.exists(locators_dir):
            print("  ✗ Locators directory not found!")
            return navigation_map, page_locators

        print("  ✓ Locators directory exists")
        for locator_file in os.listdir(locators_dir):
            if not locator_file.endswith(".json"):
                continue
            page_name = locator_file.replace(".json", "")
            locator_path = os.path.join(locators_dir, locator_file)
            with open(locator_path, "r") as f:
                page_locators[page_name] = json.load(f)
            print(f"    Loaded {page_name}: {len(page_locators[page_name])} elements")

        print(f"  ✓ Loaded locators for {len(page_locators)} pages")
        print(f"  ✓ Loaded navigation map with {len(navigation_map)} routes")
        return navigation_map, page_locators

    # ------------------------- SNAPSHOT HELPERS -------------------------

    @staticmethod
    def _extract_text(snapshot_result) -> str:
        """Extract plain text from MCP snapshot result."""
        if isinstance(snapshot_result, str):
            return snapshot_result
        if isinstance(snapshot_result, dict) and "content" in snapshot_result:
            content = snapshot_result["content"]
            # Content is a list of items like [{"type": "text", "text": "..."}]
            if isinstance(content, list):
                return '\n'.join([
                    item.get('text', '') 
                    for item in content 
                    if item.get('type') == 'text'
                ])
            # If content is already a string
            if isinstance(content, str):
                return content
        return str(snapshot_result)

    @staticmethod
    def _build_locators(snapshot_text: str) -> List[Dict]:
        """Convert snapshot text into a list of locator dicts consumable by MCP."""
        locators = parse_snapshot(snapshot_text)
        return [
            {
                "element_type": loc.element_type,
                "name": loc.name,
                "ref": loc.ref,
                "locator": loc.get_best_locator(),
            }
            for loc in locators
            if loc.name
        ]

    # ------------------------- ACTION DETERMINATION -------------------------

    def _determine_action(
        self,
        step_description: str,
        locators_data: List[Dict],
        test_data: Optional[Dict],
    ) -> Dict:
        """
        Decide the MCP action:
          - click / type / select / navigate / skip
        Fast heuristics first; LLM fallback if no clear mapping.
        """
        text = step_description.lower()

        # Verification-only steps → skip (handled in Expected Results phase)
        if text.startswith("verify") or "verify that" in text:
            return {"action": "skip", "reason": "verification step"}

        # Simple heuristics
        # "Click X" / "click the 'Sales' tab" / "Click link 'Sales'" / "Click button 'New'"
        if "click" in text:
            target = self._extract_element_name(step_description)
            print(f"    Click heuristic: extracted target='{target}'")
            element_name = self._find_matching_element(target, locators_data)
            if element_name:
                print(f"    → Matched element: '{element_name}'")
                return {"action": "click", "element_name": element_name}
            else:
                print(f"    → No match found for '{target}', falling back to LLM")
                return self._determine_action_llm(step_description, locators_data)

        # "Fill X with <placeholder>" or "Enter X"
        if any(k in text for k in ["fill", "enter", "type"]):
            placeholder = self._extract_placeholder(step_description)
            target = self._extract_element_name(step_description)
            print(f"    Fill heuristic: target='{target}', placeholder='{placeholder}'")

            # Get value from test_data, handling both structure and naming conventions
            value = ""
            attempted_keys = []
            if placeholder and test_data:
                # Try direct lookup
                if placeholder in test_data:
                    value = test_data[placeholder]
                    attempted_keys.append(placeholder)
                else:
                    # Try camelCase: first_name -> firstName
                    camel = ''.join(word.capitalize() if i > 0 else word for i, word in enumerate(placeholder.split('_')))
                    if camel in test_data:
                        value = test_data[camel]
                        attempted_keys.append(camel)
                    # Try snake_case: firstName -> first_name
                    snake = ''.join(['_' + c.lower() if c.isupper() else c for c in placeholder]).lstrip('_')
                    if snake in test_data:
                        value = test_data[snake]
                        attempted_keys.append(snake)
                    # Try fuzzy substring match
                    for key in test_data:
                        key_lower = key.lower()
                        if placeholder.lower() in key_lower or camel.lower() in key_lower or snake.lower() in key_lower:
                            value = test_data[key]
                            attempted_keys.append(key)
                            print(f"    → Fuzzy matched placeholder '{placeholder}' to key '{key}'")
                            break
                if not value:
                    print(f"    ⚠ Could not resolve value for placeholder '{placeholder}'. Attempted: {attempted_keys}")
                    print(f"    Available keys: {list(test_data.keys())}")

            element_name = self._find_matching_element(target, locators_data)
            if element_name:
                print(f"    → Matched field: '{element_name}' = '{value}'")
                return {
                    "action": "type",
                    "element_name": element_name,
                    "text": str(value) if value else "",
                    "placeholder": placeholder,
                }
            else:
                print(f"    → No match found for field '{target}', falling back to LLM")
                return self._determine_action_llm(step_description, locators_data)

        # "Select X" (dropdown)
        if "select" in text:
            target = self._extract_element_name(step_description)
            element_name = self._find_matching_element(target, locators_data)
            if element_name:
                return {
                    "action": "select",
                    "element_name": element_name,
                    "value": "",  # could be enhanced via test_data
                }
            else:
                print(f"    → No match found for select '{target}', falling back to LLM")
                return self._determine_action_llm(step_description, locators_data)

        # If heuristics fail, ask LLM using full element list
        return self._determine_action_llm(step_description, locators_data)

    def _determine_action_llm(self, step_description: str, locators_data: List[Dict]) -> Dict:
        """LLM fallback for complex action determination; mirrors Generator behavior."""
        elements_text = "\n".join(
            f"- {loc['element_type']}: \"{loc['name']}\""
            for loc in locators_data
            if loc.get("name")
        )

        prompt = f"""Analyze the current page and determine the best action to accomplish this step.

STEP TO ACCOMPLISH: {step_description}

ALL AVAILABLE ELEMENTS ON CURRENT PAGE:
{elements_text}

Return a JSON object with keys:
- action: "click" | "type" | "select" | "navigate" | "skip"
- element_name: exact element name from the list (if applicable)
- text: text to type (for type)
- value: value to select (for select)
- reason: brief rationale.

If the step is purely verification (no UI action needed), set action to "skip".
"""

        response = self.llm.invoke([HumanMessage(content=prompt)])
        text = response.content.strip()
        try:
            json_str = text[text.index("{") : text.rindex("}") + 1]
            action = json.loads(json_str)
            return action
        except Exception as e:
            print(f"  ⚠ LLM parsing failed: {e} | raw: {text}")
            return {"action": "skip", "reason": str(e)}

    # ------------------------- ACTION EXECUTION -------------------------

    def _execute_action(
        self,
        mcp: MCPSession,
        action: Dict,
        locators_data: List[Dict],
        step_description: str,
    ):
        """Execute action via MCP, mirroring the generator's working pattern."""
        action_type = action["action"]
        element_name = action.get("element_name", "")

        # Find matching locator (exact, then partial, case-insensitive)
        matching = next(
            (
                loc
                for loc in locators_data
                if loc["name"].lower() == element_name.lower()
            ),
            None,
        )

        if not matching:
            matching = next(
                (
                    loc
                    for loc in locators_data
                    if element_name.lower() in loc["name"].lower()
                ),
                None,
            )

        if not matching:
            raise RuntimeError(f"No matching element found for '{element_name}' in: {step_description}")

        locator = matching["locator"]
        ref = matching["ref"]

        print(f"  → Executing {action_type} on '{matching['name']}'")

        if action_type == "click":
            mcp.call_tool("browser_click", {"element": matching['name'], "ref": ref, "intent": step_description})

        elif action_type == "type":
            text = action.get("text", "")
            mcp.call_tool(
                "browser_type",
                {"element": matching['name'], "ref": ref, "text": text, "intent": step_description},
            )

        elif action_type == "select":
            value = action.get("value", "")
            mcp.call_tool(
                "browser_select_option",
                {"element": matching['name'], "ref": ref, "values": [value], "intent": step_description},
            )

        elif action_type == "navigate":
            url = action.get("url")
            if not url:
                raise RuntimeError("navigate action requires 'url'")
            mcp.call_tool("browser_navigate", {"url": url, "intent": step_description})

        else:
            # For skip or unknown, do nothing
            print(f"  ↷ No-op for action '{action_type}'")

    # ------------------------- TEXT UTILITIES -------------------------

    @staticmethod
    def _extract_element_name(step: str) -> str:
        """Extract element name from step, handling quotes and various formats.
        
        Examples:
            'Click link "Sales"' → 'Sales'
            'Click button "New"' → 'New'
            'Fill "First Name" with <first_name>' → 'First Name'
            'Click Sales tab' → 'Sales'
        """
        import re
        
        # Try to extract text in quotes (single or double)
        quoted = re.search(r'["\']([^"\'\n]+)["\']', step)
        if quoted:
            return quoted.group(1).strip()
        
        # Fallback: extract after action verbs
        text = step.lower()
        for verb in ['click link', 'click button', 'click', 'fill', 'enter', 'type', 'select']:
            if verb in text:
                idx = text.index(verb) + len(verb)
                remaining = step[idx:].strip()
                # Remove common words
                for word in [' with ', ' on ', ' in ', ' at ', ' to ', ' the ']:
                    if word in remaining.lower():
                        remaining = remaining[:remaining.lower().index(word)]
                return remaining.strip(' "\'*:')
        
        return step.strip()

    @staticmethod
    def _extract_placeholder(step: str) -> Optional[str]:
        """Extract <placeholder> token from step text, if present."""
        start = step.find("<")
        end = step.find(">", start + 1)
        if start != -1 and end != -1 and end > start + 1:
            return step[start + 1 : end].strip()
        return None

    @staticmethod
    def _find_matching_element(target: str, locators_data: List[Dict]) -> Optional[str]:
        """Match element name using exact and partial, case-insensitive."""
        if not target:
            return None
        t = target.lower()

        exact = next(
            (loc["name"] for loc in locators_data if loc["name"].lower() == t),
            None,
        )
        if exact:
            return exact

        partial = next(
            (loc["name"] for loc in locators_data if t in loc["name"].lower()),
            None,
        )
        return partial

    from langchain_core.messages import HumanMessage  # already imported

    def _decide_action_with_llm(self, step_description: str, elements: list) -> dict:
        """
        Use the LLM to decide which MCP action to take for a planner step.

        Returns JSON like:
        {
          "action": "click" | "type" | "select" | "navigate" | "skip",
          "element_name": "<exact element name from list, if any>",
          "text": "<text to type, if action == 'type'>",
          "value": "<value to select, if action == 'select'>",
          "url": "<url, if action == 'navigate'>",
          "reason": "<short rationale>"
        }
        """
        elements_text = "\n".join(
            f"- {el['element_type']}: \"{el['name']}\""
            for el in elements
            if el.get("name")
        )

        prompt = f"""
You are a UI test executor agent. Your job is to take concrete UI actions in a browser (via tools)
to satisfy a test step written by a planner. You do NOT invent new steps; you only interpret the given one.

TEST STEP:
{step_description}

AVAILABLE PAGE ELEMENTS (from the current snapshot):
{elements_text}

VALID ACTIONS:
- "click": click on a button, link, tab, or similar element.
- "type": type text into an input field or textarea.
- "select": choose an option in a dropdown or select element.
- "navigate": go to a specific URL.
- "skip": when the step is purely verification (assert/expect) and no UI action is needed.

RULES:
- If the step is purely verification (e.g. starts with 'Verify', 'Then'), set action to "skip".
- When an element is mentioned (by label, name, or visible text), map it to one of the AVAILABLE PAGE ELEMENTS.
- Always pick ONE most appropriate action.
- If action is "type" or "select" and the step includes a value (or obvious test data placeholder),
  include it in "text" or "value" respectively.
- If you cannot confidently map to any element, use action "skip" and explain in "reason".

Return ONLY a single JSON object with these keys:
- action
- element_name
- text
- value
- url
- reason
"""

        response = self.llm.invoke([HumanMessage(content=prompt)])
        raw = response.content.strip()

        # Robust JSON extraction
        try:
            start = raw.index("{")
            end = raw.rindex("}") + 1
            json_str = raw[start:end]
            decision = json.loads(json_str)
        except Exception as e:
            print(f"[LLM decision error] {e} | raw: {raw}")
            decision = {"action": "skip", "reason": f"parse_error: {e}"}

        return decision


# ==========================================================
# LANGGRAPH NODE FUNCTION
# ==========================================================

def test_executor_node(state: WorkflowState) -> Dict[str, Any]:
    """
    Test Executor node: Executes test scenarios and collects logs.
    
    Reads from state:
    - parsed_scenarios
    - page_model
    - test_data_files
    - seed_file_path
    - application_url
    
    Writes to state:
    - execution_reports
    - current_step
    - errors (if any)
    """
    print("\n" + "="*60)
    print("🧪 TEST EXECUTOR NODE - Running Test Scenarios")
    print("="*60 + "\n")
    
    try:
        # Extract inputs from state

        parsed_scenarios = state.get('parsed_scenarios', [])
        page_model = state.get('page_model', {})
        test_data_files = state.get('test_data_files', {})
        seed_file_path = state.get('seed_file_path', 'tests/seed.spec.ts')
        application_url = state.get('application_url', '')

        # Use selected scenario indices from session if present
        import streamlit as st
        selected_indices = getattr(st.session_state, 'selected_scenario_indices', None)
        if selected_indices is not None and isinstance(selected_indices, list) and selected_indices:
            scenarios_to_run = [parsed_scenarios[i] for i in selected_indices if i < len(parsed_scenarios)]
        else:
            scenarios_to_run = parsed_scenarios

        # Validate inputs
        if not scenarios_to_run:
            return {
                **state,
                "warnings": state.get("warnings", []) + ["No scenarios to execute"],
                "execution_reports": [],
                "current_step": "results_analysis"
            }

        # Initialize and run test executor
        executor = _TestExecutorHelper()
        execution_reports = executor.execute_multiple_scenarios(
            scenarios=scenarios_to_run,
            seed_file_path=seed_file_path,
            home_url=application_url,
            flow_file=state.get('flow_file'),
            test_data=test_data_files
        )

        # Update state with results
        return {
            **state,
            "execution_reports": execution_reports,
            "current_step": "results_analysis",
            "warnings": state.get("warnings", [])
        }
        
    except Exception as e:
        print(f"\n❌ Test Executor node error: {e}")
        import traceback
        traceback.print_exc()
        
        return {
            **state,
            "errors": state.get("errors", []) + [f"Test Executor failed: {str(e)}"],
            "current_step": "test_execution_failed"
        }
