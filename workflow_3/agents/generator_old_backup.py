"""
Test Generator Agent - Executes scenarios via MCP and generates complete tests
Workflow: Setup → Navigate → Execute steps → Verify → Read logs → Generate code with assertions
"""

import os
import json
import re
from typing import Dict, List
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage
from tools.mcp_playwright_test_client import MCPSession
from tools.snapshot_converter import parse_snapshot
from dotenv import load_dotenv

load_dotenv()


class SimpleGenerator:
    """
    Generator that ACTUALLY executes scenarios via MCP:
    1. Reads scenario from test plan
    2. Uses saved navigation flow from explorer
    3. Executes each step via MCP tools (click, type, select)
    4. Captures snapshots and locators at each step
    5. Verifies success/error messages
    6. Reads MCP log to see actual Playwright interactions
    7. Uses page objects and test data files for final code generation
    8. Generates complete tests with proper assertions (no TODOs)
    """

    def __init__(self, model: str = "gpt-4o-mini", temperature: float = 0.7):
        self.llm = ChatOpenAI(model=model, temperature=temperature)
        self.execution_dir = "execution"
        os.makedirs(self.execution_dir, exist_ok=True)

    def generate_test_script(
        self,
        scenario: Dict,
        page_models: Dict,
        page_model_files: Dict[str, str],
        test_data_files: Dict[str, str],
        seed_file_path: str,
        home_url: str = None,
        flow_file: str = None
    ) -> Dict[str, str]:
        """
        Execute scenario via MCP and generate complete test with assertions.
        
        Flow:
        1. Setup page with seed file
        2. Navigate using saved flow from explorer
        3. Execute each test step (with ACTUAL values, not placeholders)
        4. Capture snapshots and locators at each step
        5. Verify success/error messages
        6. Read MCP execution log
        7. Generate TypeScript code using page objects and test data
        """
        
        print("\n" + "=" * 60)
        print(f"GENERATOR - {scenario['scenario_name']}")
        print("=" * 60 + "\n")

        scenario_id = scenario["id"]
        scenario_name = scenario["scenario_name"]
        steps = scenario.get("steps", [])
        expected = scenario.get("expected_results", [])
        file_path = scenario.get("file_path", f"tests/{scenario_id}.spec.ts")
        
        # Ensure file_path is in tests/ directory
        if not file_path.startswith("tests/"):
            file_path = f"tests/{file_path}" if not file_path.startswith("/") else f"tests{file_path}"
        
        print(f"📝 Test file: {file_path}")
        print(f"📋 Steps: {len(steps)}")
        print(f"✓ Expected results: {len(expected)}\n")

        # Create execution directory
        scenario_dir = os.path.join(self.execution_dir, scenario_id)
        os.makedirs(scenario_dir, exist_ok=True)

        mcp = MCPSession()
        execution_log = []
        
        try:
            # ===== STEP 1: Setup =====
            print("📋 Step 1: Setup page")
            mcp.call_tool("generator_setup_page", {
                "plan": f"Test: {scenario_name}",
                "seedFile": seed_file_path
            })
            print("✓ Setup complete\n")

            # ===== STEP 2: Navigate using saved flow =====
            if flow_file and os.path.exists(flow_file):
                print("🏠 Step 2: Navigate using saved flow")
                with open(flow_file, 'r') as f:
                    flow = json.load(f)
                    home_url = flow.get('home_url', home_url)
                    
                for i, nav_step in enumerate(flow.get('navigation_steps', []), 1):
                    element_name = nav_step.get('name', nav_step.get('element', ''))
                    element_type = nav_step.get('element_type', '')
                    ref = nav_step.get('ref', '')
                    
                    print(f"  [{i}] Click {element_type} \"{element_name}\"")
                    
                    mcp.call_tool("browser_click", {
                        "element": element_name,
                        "ref": ref,
                        "intent": f"Navigate: {element_name}"
                    })
                    
                    execution_log.append({
                        "step_num": f"nav_{i}",
                        "action": "navigate",
                        "element": element_name,
                        "element_type": element_type,
                        "ref": ref,
                        "locator": nav_step.get('locator', '')
                    })
                    
                    import time
                    time.sleep(2)
                print("✓ Navigation complete\n")

            # ===== STEP 3: Execute test steps =====
            print(f"🎯 Step 3: Execute {len(steps)} test steps")
            print("-" * 60)

            for step_idx, step_description in enumerate(steps, 1):
                print(f"\n[Step {step_idx}/{len(steps)}] {step_description}")

                # Capture snapshot BEFORE action
                print("  → Snapshot...")
                snapshot_result = mcp.call_tool("browser_snapshot", {})
                snapshot_text = self._extract_text(snapshot_result)

                snapshot_file = os.path.join(scenario_dir, f"step_{step_idx}_snapshot.md")
                with open(snapshot_file, 'w') as f:
                    f.write(snapshot_text)

                # Parse locators
                print("  → Parse locators...")
                locators = parse_snapshot(snapshot_text)
                locators_data = [
                    {
                        "element_type": loc.element_type,
                        "name": loc.name,
                        "ref": loc.ref,
                        "locator": loc.get_best_locator()
                    }
                    for loc in locators
                    if loc.name
                ]
                
                locators_file = os.path.join(scenario_dir, f"step_{step_idx}_locators.json")
                with open(locators_file, 'w') as f:
                    json.dump(locators_data, f, indent=2)

                # Ask LLM what action to take
                print("  → Determine action...")
                action = self._ask_llm_action(
                    step_description=step_description,
                    locators_data=locators_data,
                    scenario_name=scenario_name
                )

                if action and action.get('action') != 'skip':
                    print(f"  → Execute: {action['action']} on '{action.get('element_name', '')}'")
                    
                    result = self._execute_action(
                        mcp=mcp,
                        action=action,
                        locators_data=locators_data,
                        step_description=step_description
                    )
                    
                    if result.get('success'):
                        execution_log.append({
                            "step_num": step_idx,
                            "description": step_description,
                            "action": action['action'],
                            "element": action.get('element_name'),
                            "element_type": action.get('element_type'),
                            "text": action.get('text'),
                            "value": action.get('value'),
                            "ref": result.get('ref'),
                            "locator": result.get('locator')
                        })
                        print("  ✓ Success")
                    else:
                        print(f"  ⚠️ Failed: {result.get('error')}")
                else:
                    print("  → Skip (informational/precondition)")

            print(f"\n✓ All steps executed\n")

            # ===== STEP 4: Verify success/error messages =====
            print("✅ Step 4: Verification")
            print("-" * 60)

            final_snapshot = mcp.call_tool("browser_snapshot", {})
            final_snapshot_text = self._extract_text(final_snapshot)
            final_file = os.path.join(scenario_dir, "final_snapshot.md")
            with open(final_file, 'w') as f:
                f.write(final_snapshot_text)

            print("  → Extracting verification messages...")
            messages = self._extract_verification_messages(final_snapshot_text)

            verification_log = []
            for msg in messages:
                print(f"  → Verify: \"{msg[:60]}...\"" if len(msg) > 60 else f"  → Verify: \"{msg}\"")
                try:
                    mcp.call_tool("browser_verify_text_visible", {
                        "text": msg,
                        "intent": f"Verify: {msg}"
                    })
                    verification_log.append({"message": msg, "verified": True})
                    print(f"    ✓ Found")
                except:
                    verification_log.append({"message": msg, "verified": False})
                    print(f"    ⚠ Not found")

            with open(os.path.join(scenario_dir, "verification.json"), 'w') as f:
                json.dump(verification_log, f, indent=2)

            print(f"✓ Verification complete ({len(verification_log)} checks)\n")

            # ===== STEP 5: Read MCP execution log =====
            print("📝 Step 5: Read MCP execution log")
            log_result = mcp.call_tool("generator_read_log", {})
            mcp_log = self._extract_text(log_result)

            with open(os.path.join(scenario_dir, "mcp_log.txt"), 'w') as f:
                f.write(mcp_log)
            print(f"✓ Saved MCP log ({len(mcp_log)} chars)\n")

            # ===== STEP 6: Generate TypeScript code =====
            print("🔧 Step 6: Generate TypeScript code")
            
            code = self._generate_code(
                scenario=scenario,
                execution_log=execution_log,
                verification_log=verification_log,
                mcp_log=mcp_log,
                page_models=page_models,
                page_model_files=page_model_files,
                test_data_files=test_data_files,
                home_url=home_url,
                file_path=file_path
            )

            with open(os.path.join(scenario_dir, "generated_code.ts"), 'w') as f:
                f.write(code)
            print(f"✓ Code generated ({len(code)} chars)\n")

            # ===== STEP 7: Write test file =====
            print("💾 Step 7: Write test file")
            os.makedirs(os.path.dirname(file_path), exist_ok=True)
            with open(file_path, 'w') as f:
                f.write(code)
            print(f"✓ Test file written: {file_path}\n")

            print("=" * 60)
            print("✅ GENERATOR COMPLETE")
            print("=" * 60 + "\n")

            return {
                "filename": file_path,
                "code": code,
                "execution_dir": scenario_dir,
                "execution_log": execution_log,
                "verification_log": verification_log
            }

        except Exception as e:
            print(f"\n❌ Error: {e}")
            import traceback
            traceback.print_exc()
            raise
        finally:
            mcp.close()

        print("\n" + "=" * 60)
        print(f"GENERATOR WITH EXECUTION - {scenario['scenario_name']}")
        print("=" * 60 + "\n")

        scenario_id = scenario["id"]
        scenario_name = scenario["scenario_name"]
        steps = scenario.get("steps", [])
        expected = scenario.get("expected_results", [])
        file_path = scenario.get("file_path")
        
        # Execute scenario to capture result page
        result_snapshot = None
        result_locators = None
        execution_log = []
        if home_url:
            execution_result = self._execute_scenario(
                scenario=scenario,
                page_models=page_models,
                seed_file_path=seed_file_path,
                home_url=home_url
            )
            result_snapshot = execution_result.get("snapshot")
            result_locators = execution_result.get("locators")
            execution_log = execution_result.get("execution_log", [])
        
        print(f"📋 DEBUG: Received file_path = {file_path}")
        
        # CRITICAL: Ensure file_path is ALWAYS in tests/ directory, never in output/pages/
        if not file_path:
            file_path = f"tests/{scenario_id}.spec.ts"
            print(f"⚠️  WARNING: No file_path provided - using default: {file_path}")
        elif file_path.startswith("output/pages/"):
            # This is wrong - probably a bug. Force it to tests/
            print(f"⚠️  WARNING: file_path was '{file_path}' - correcting to tests/ directory")
            file_path = f"tests/{scenario_id}.spec.ts"
        elif not file_path.startswith("tests/"):
            # Add tests/ prefix if missing
            print(f"⚠️  WARNING: file_path missing tests/ prefix - adding it")
            file_path = f"tests/{file_path}"
        
        print(f"📝 Final file_path = {file_path}")

        # Create page object import statements with correct paths
        page_imports = []
        page_instances = []
        
        # Calculate relative path from test file to output/pages
        # Count directory depth: tests/suite/file.spec.ts -> depth 2, needs ../../
        test_dir_depth = file_path.count('/') if file_path else 1
        relative_prefix = '../' * test_dir_depth
        
        # Use the class names from page_models (which has the correct class names with Page suffix)
        for class_name in page_models.keys():
            # Find the corresponding file path from page_model_files
            page_file_path = None
            for page_obj_file_path in page_model_files.keys():
                # Match by checking if the filename (without .ts) matches the class name pattern
                file_name = os.path.basename(page_obj_file_path).replace('.ts', '')
                # Convert class name to filename: HomePage -> home, LeadCreateFormPage -> lead-create-form
                expected_file = class_name.replace('Page', '')  # Remove Page suffix
                # Convert PascalCase to kebab-case
                expected_file = ''.join(['-' + c.lower() if c.isupper() else c for c in expected_file]).lstrip('-')
                
                if file_name == expected_file:
                    page_file_path = page_obj_file_path
                    break
            
            if page_file_path:
                file_name = os.path.basename(page_file_path).replace('.ts', '')
                import_path = f"{relative_prefix}output/pages/{file_name}"
                page_imports.append(f"import {{ {class_name} }} from '{import_path}';")
                # Create instance variable name: HomePage -> homePage
                instance_name = class_name[0].lower() + class_name[1:]
                page_instances.append(f"let {instance_name}: {class_name};")
        
        # Calculate relative path for test data imports
        # IMPORTANT: Only import the test data file that matches THIS scenario's ID
        test_data_imports = []
        test_data_name = ""
        matching_data_file = None
        
        # Find the data file that matches this scenario's ID
        for test_data_file_path in test_data_files.keys():
            data_file_name = os.path.basename(test_data_file_path).replace('.data.ts', '')
            if data_file_name == scenario_id:
                matching_data_file = test_data_file_path
                test_data_name = f"{data_file_name}Data"
                test_data_import_path = f"{relative_prefix}output/test_data/{data_file_name}.data"
                test_data_imports.append(f"import {{ {data_file_name}Data }} from '{test_data_import_path}';")
                break
        
        if not test_data_imports:
            print(f"⚠️  WARNING: No matching test data file found for scenario_id '{scenario_id}'")
            print(f"   Available data files: {list(test_data_files.keys())}")
            # Fall back to first available data file
            if test_data_files:
                test_data_file_path = next(iter(test_data_files.keys()))
                data_file_name = os.path.basename(test_data_file_path).replace('.data.ts', '')
                test_data_name = f"{data_file_name}Data"
                test_data_import_path = f"{relative_prefix}output/test_data/{data_file_name}.data"
                test_data_imports.append(f"import {{ {data_file_name}Data }} from '{test_data_import_path}';")
        
        page_imports_str = "\n".join(page_imports)
        page_instances_str = "\n    ".join(page_instances)
        test_data_import_str = "\n".join(test_data_imports)
        
        # Format available page objects and methods for prompt (directly from page_models)
        pages_info = []
        for class_name, page_model in page_models.items():
            instance_name = class_name[0].lower() + class_name[1:]
            locators = page_model.get("locators", {})
            methods = []
            for method_name, loc_info in list(locators.items())[:20]:  # Limit to 20 for prompt
                methods.append(f"- {loc_info.get('name', '')}: {instance_name}.{method_name}() (type: {loc_info.get('element_type', '')})")
            pages_info.append(f"\n{class_name} (instance: {instance_name}):\n    " + "\n    ".join(methods))
        
        available_pages_str = "\n".join(pages_info)
        
        # Format result page elements if captured
        result_elements_context = ""
        if result_snapshot and result_locators:
            result_elements = "\n".join([
                f"- {loc.get('element_type', 'element')}: \"{loc.get('name', '')}\""
                for loc in result_locators[:50]  # Limit to 50 elements
            ])
            result_elements_context = f"""

CAPTURED RESULT PAGE ELEMENTS (for accurate assertions):
After executing this scenario, these elements appeared on the result page:
{result_elements}

Use these ACTUAL elements for assertions:
- await expect(page.getByText('...')).toBeVisible();
- await expect(page.getByRole('heading', {{ name: '...' }})).toBeVisible();
"""
        
        # Format execution log if available
        execution_context = ""
        if execution_log:
            exec_steps = "\n".join([
                f"{i+1}. {log.get('action', 'action')} on '{log.get('element_name', '')}' (locator: {log.get('locator', 'N/A')})"
                for i, log in enumerate(execution_log)
            ])
            execution_context = f"""

EXECUTED ACTIONS (what was actually done via MCP):
{exec_steps}

Use this as reference for the test implementation.
"""

        prompt = f"""Generate a professional Playwright TypeScript test.

SCENARIO:
{scenario_name}

STEPS (logical intent):
{chr(10).join(steps)}

EXPECTED RESULTS:
{chr(10).join(expected)}
{execution_context}
{result_elements_context}
AVAILABLE PAGE OBJECTS AND THEIR METHODS:
{available_pages_str}

PAGE OBJECT IMPORTS (use these exact imports):
{page_imports_str}

PAGE INSTANCES (declare these in beforeEach):
{page_instances_str}

TEST DATA IMPORT (use this exact import):
{test_data_import_str}

TEST DATA USAGE:
- Access valid data: {test_data_name}.valid.data.fieldName
- Access invalid data: {test_data_name}.invalid.data.fieldName

CRITICAL RULES - READ CAREFULLY:
1. ALWAYS include authentication and navigation:
   - Add test.use({{ storageState: 'auth_state.json' }}) at the top
   - Add await page.goto('https://computing-ability-8321.lightning.force.com/') as first step in test

2. STRICT PAGE OBJECT USAGE - NO EXCEPTIONS:
   - NEVER use page.click(), page.fill(), page.locator(), page.getByRole(), page.getByText()
   - ONLY use methods from the available page objects list above
   - Example: await leadsListPage.new().click() NOT await page.click('text=New')
   - Example: await formPage.firstName().fill(data.firstName) NOT await page.fill('[name=firstName]', data.firstName)

3. METHOD MATCHING - MUST FOLLOW EXECUTION LOG:
   - If execution log shows "click on 'New' button" → find new() method in available page objects
   - If execution log shows "fill 'First Name'" → find firstName() method in available page objects
   - Use the exact method name shown in "Available Page Objects" section above
   - DO NOT invent method names like leadsList().click() if leadsList is not a clickable button

4. TEST DATA USAGE:
   - ALWAYS use test data from {test_data_name}.valid.data.fieldName
   - NEVER hardcode values like 'Qualified', 'John Doe', 'test@email.com'
   - Example: .fill({test_data_name}.valid.data.firstName) NOT .fill('John')

5. COMMON MISTAKES TO AVOID:
   - ❌ await formPage.newLead().click() // newLead() is a heading/dialog, not a button
   - ✅ await listPage.new().click() // new() is the actual button
   - ❌ await page.locator('text=Save').click() // raw locator
   - ✅ await formPage.save().click() // page object method
   - ❌ .selectOption('Qualified') // hardcoded value
   - ✅ .selectOption(scenario_2_1Data.valid.data.leadStatus) // test data

6. If a method doesn't exist:
   // TODO: Missing page object method for [element name] - add to [PageName]
   // Skipping: [action description]

7. Initialize page objects in beforeEach with: new PageName(page)

EXAMPLE STRUCTURE:
import {{ test, expect }} from '@playwright/test';
{page_imports_str}
{test_data_import_str}

test.use({{ storageState: 'auth_state.json' }});

test.describe('{scenario_name}', () => {{
    {page_instances_str}

    test.beforeEach(async ({{ page }}) => {{
        // Initialize page objects
        homePage = new HomePage(page);
        formPage = new FormPage(page);
    }});

    test('should complete scenario', async ({{ page }}) => {{
        // Navigate to application
        await page.goto('https://computing-ability-8321.lightning.force.com/');
        
        // Execute test steps using page objects
        await homePage.newButton().click();
        await formPage.firstName().fill({test_data_name}.valid.data.firstName);
        await formPage.save().click();
        await expect(formPage.successMessage()).toBeVisible();
        
        // WRONG: Never use raw selectors
        // await page.click('text=New'); ❌
        // await page.getByRole('button', {{ name: 'Save' }}).click(); ❌
        
        // If method doesn't exist, document it:
        // TODO: Missing page object method for "New" button - add to HomePage
        // await homePage.newButton().click(); // This method doesn't exist yet
    }});
}});

OUTPUT:
Return ONLY valid TypeScript code. Use only methods that exist in the available page objects list.
"""

        response = self.llm.invoke([HumanMessage(content=prompt)])
        code = response.content.strip()

        if code.startswith("```"):
            code = code.split("```")[1]
            if code.startswith("ts") or code.startswith("typescript"):
                code = code.split("\n", 1)[1]
            code = code.strip()

        # Write file
        print(f"🔍 DEBUG: About to write to: {file_path}")
        print(f"🔍 DEBUG: Directory: {os.path.dirname(file_path)}")
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        with open(file_path, "w") as f:
            f.write(code)

        print(f"✓ Test generated: {file_path}\n")

        return {
            "filename": file_path,
            "code": code,
            "result_snapshot": result_snapshot,
            "result_locators": result_locators
        }
    
    def _execute_scenario(
        self,
        scenario: Dict,
        page_models: Dict,
        seed_file_path: str,
        home_url: str
    ) -> Dict:
        """
        Execute test scenario via MCP to capture result page for assertions.
        """
        scenario_id = scenario["id"]
        scenario_name = scenario["scenario_name"]
        steps = scenario.get("steps", [])
        
        print(f"\n🎬 Executing scenario via MCP: {scenario_name}")
        
        # Create execution directory for this scenario
        execution_path = os.path.join(self.execution_dir, scenario_id)
        os.makedirs(execution_path, exist_ok=True)
        
        mcp = MCPSession()
        execution_log = []
        try:
            # Setup page using seed file
            print(f"  ⚙️  Setting up page with seed file...")
            mcp.call_tool("generator_setup_page", {
                "seedFile": seed_file_path,
                "plan": f"Execute test: {scenario_name}"
            })
            
            # Execute each step
            for i, step in enumerate(steps, 1):
                print(f"  📍 Step {i}: {step[:80]}...")
                
                # Take snapshot before action
                snapshot_result = mcp.call_tool("browser_snapshot", {})
                snapshot_text = self._extract_text(snapshot_result)
                temp_locators = parse_snapshot(snapshot_text)
                
                # Parse step to determine action using LLM
                action = self._parse_step_to_action(
                    step=step,
                    locators=temp_locators
                )
                
                if action and action.get('action') != 'skip':
                    result = self._execute_mcp_action(
                        mcp=mcp,
                        action=action,
                        step=step
                    )
                    if result.get('success'):
                        execution_log.append({
                            "step_num": i,
                            "description": step,
                            "action": action.get('action'),
                            "element_name": action.get('element_name'),
                            "locator": result.get('locator', 'N/A')
                        })
                else:
                    print(f"    → Skip (informational)")
            
            # Capture final result page
            print(f"  📸 Capturing result page...")
            snapshot_result = mcp.call_tool("browser_snapshot", {})
            snapshot_text = self._extract_text(snapshot_result)
            locators = parse_snapshot(snapshot_text)
                
            # Save snapshot and locators
            snapshot_file = os.path.join(execution_path, "result_snapshot.md")
            locators_file = os.path.join(execution_path, "result_locators.json")
            
            locators_data = [
                {
                    "element_type": loc.element_type,
                    "name": loc.name,
                    "ref": loc.ref,
                    "locator": loc.get_best_locator()
                }
                for loc in locators
            ]
            
            with open(snapshot_file, "w") as f:
                f.write(snapshot_text)
            with open(locators_file, "w") as f:
                json.dump(locators_data, f, indent=2)
            
            print(f"  ✅ Execution complete - captured {len(locators_data)} elements\n")
            
            return {
                "snapshot": snapshot_text,
                "locators": locators_data,
                "snapshot_file": snapshot_file,
                "locators_file": locators_file,
                "execution_log": execution_log
            }
            
        except Exception as e:
            print(f"  ❌ Execution failed: {e}\n")
            return {"snapshot": None, "locators": None, "execution_log": []}
        finally:
            mcp.close()
    
    def _extract_text(self, result) -> str:
        """Extract text from MCP tool result"""
        if isinstance(result, dict) and "content" in result:
            content = result["content"]
            if isinstance(content, list):
                return '\n'.join([
                    item.get('text', '') 
                    for item in content 
                    if item.get('type') == 'text'
                ])
        return str(result)
    
    def _parse_step_to_action(
        self,
        step: str,
        locators: List
    ) -> Dict:
        """
        Use LLM to determine what action to take for this step.
        """
        # Format available elements from current page snapshot
        elements_text = "\n".join([
            f"- {loc.element_type}: \"{loc.name}\""
            for loc in locators
            if loc.name
        ])
        
        prompt = f"""Analyze the current page and determine the best action to accomplish this step.

STEP TO ACCOMPLISH: {step}

ALL AVAILABLE ELEMENTS ON CURRENT PAGE:
{elements_text}

Return JSON with your chosen action:

{{"action": "click", "element_name": "exact element name", "element_type": "button|link|menuitem"}}
{{"action": "type", "element_name": "exact field name", "element_type": "textbox", "text": "Test Value"}}
{{"action": "select", "element_name": "exact field name", "element_type": "combobox", "value": "option"}}
{{"action": "skip", "reason": "explanation"}}

Return ONLY valid JSON."""

        try:
            response = self.llm.invoke([HumanMessage(content=prompt)])
            content = response.content.strip()
            
            if content.startswith("```"):
                content = content.split("```")[1]
                if content.startswith("json"):
                    content = content[4:]
                content = content.strip()
            
            return json.loads(content)
        except Exception as e:
            print(f"    ⚠️ LLM parse error: {e}")
            return {"action": "skip", "reason": str(e)}
    
    def _execute_mcp_action(
        self,
        mcp: MCPSession,
        action: Dict,
        step: str
    ) -> Dict:
        """
        Execute action using correct MCP tools.
        """
        action_type = action.get('action')
        element_name = action.get('element_name', '')
        
        print(f"    → Execute: {action_type} on '{element_name}'")
        
        locator_used = "N/A"
        try:
            if action_type == "click":
                # Use browser_run_code for click actions
                element_type = action.get('element_type', 'button')
                locator_used = f"getByRole('{element_type}', {{ name: '{element_name}' }})"
                code = f"await page.{locator_used}.click();"
                mcp.call_tool("browser_run_code", {
                    "code": code,
                    "intent": f"Click {element_name}"
                })
            elif action_type == "type":
                # Use browser_run_code for filling fields
                text_value = action.get('text', 'Test Data')
                locator_used = f"getByLabel('{element_name}')"
                code = f"await page.{locator_used}.fill('{text_value}');"
                mcp.call_tool("browser_run_code", {
                    "code": code,
                    "intent": f"Fill {element_name}"
                })
            elif action_type == "select":
                value = action.get('value', 'option')
                locator_used = f"getByLabel('{element_name}')"
                code = f"await page.{locator_used}.selectOption('{value}');"
                mcp.call_tool("browser_run_code", {
                    "code": code,
                    "intent": f"Select {value} in {element_name}"
                })
            
            return {"success": True, "locator": locator_used}
        except Exception as e:
            print(f"    ⚠️  Execution error: {e}")
            return {"success": False, "error": str(e), "locator": locator_used}