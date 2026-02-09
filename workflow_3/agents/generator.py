"""
Simple Generator Agent - File-based Test Generation
Clean flow: setup → navigate → snapshot → save → convert → LLM decides → repeat → verify → generate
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
    """Simplified generator with file-based execution"""
    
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
        Generate test with page objects and test data:
        1. Setup → 2. Navigate (from flow) → 3. Execute steps → 4. Verify → 5. Generate code with page objects
        """
        print("\n" + "="*60)
        print(f"GENERATOR - {scenario['scenario_name']}")
        print("="*60 + "\n")

        scenario_id = scenario.get("id", "unknown")
        mcp = MCPSession()
        execution_log = []

        try:
            steps = scenario.get('steps', [])
            filename = scenario.get('file_path', f"tests/{scenario_id}.spec.ts")
            
            # Ensure tests/ prefix
            if not filename.startswith("tests/"):
                filename = f"tests/{filename}" if not filename.startswith("/") else f"tests{filename}"

            # Create execution directory for this scenario
            scenario_dir = f"{self.execution_dir}/{scenario_id}"
            os.makedirs(scenario_dir, exist_ok=True)

            print("📋 Step 1: Setup page")
            mcp.call_tool("generator_setup_page", {
                "plan": f"Test: {scenario['scenario_name']}",
                "seedFile": seed_file_path
            })
            print("✓ Setup complete\n")

            current_page = "home"  # Track which page we're on
            if flow_file and os.path.exists(flow_file):
                print("🏠 Step 2: Navigate using saved flow")
                with open(flow_file, 'r') as f:
                    flow = json.load(f)
                for i, nav_step in enumerate(flow.get('navigation_steps', []), 1):
                    element_name = nav_step.get('name', nav_step.get('element', ''))
                    resulting_page = nav_step.get('resulting_page', 'unknown')
                    print(f"  [{i}] From {current_page}: Click {nav_step['element_type']} \"{element_name}\" → {resulting_page}")
                    mcp.call_tool("browser_click", {
                        "element": element_name,
                        "ref": nav_step['ref'],
                        "intent": f"Navigate: {element_name}"
                    })
                    execution_log.append({
                        "step_num": i,
                        "action": "navigate",
                        "element": element_name,
                        "ref": nav_step['ref'],
                        "locator": nav_step['locator'],
                        "from_page": current_page,
                        "to_page": resulting_page
                    })
                    current_page = resulting_page  # Update current page
                    import time
                    time.sleep(1)
                print("✓ Navigation complete\n")

            print(f"🎯 Step 3: Execute {len(steps)} test steps")
            print("-" * 60)

            for step_idx, step_description in enumerate(steps, 1):
                print(f"\n[Step {step_idx}/{len(steps)}] {step_description}")

                print("  → Snapshot...")
                snapshot_result = mcp.call_tool("browser_snapshot", {})
                snapshot_text = self._extract_text(snapshot_result)

                snapshot_file = f"{scenario_dir}/step_{step_idx}_snapshot.md"
                with open(snapshot_file, 'w') as f:
                    f.write(snapshot_text)

                print("  → Convert...")
                locators = parse_snapshot(snapshot_text)
                locators_data = [
                    {
                        "element_type": loc.element_type,
                        "name": loc.name,
                        "ref": loc.ref,
                        "locator": loc.get_best_locator()
                    }
                    for loc in locators
                ]
                locators_file = f"{scenario_dir}/step_{step_idx}_locators.json"
                with open(locators_file, 'w') as f:
                    json.dump(locators_data, f, indent=2)

                print("  → LLM decides action...")
                action = self._ask_llm_action(
                    step_description=step_description,
                    locators_file=locators_file
                )

                if action and action.get('action') != 'skip':
                    print(f"  → Execute: {action['action']}")
                    self._execute_action(
                        mcp=mcp,
                        action=action,
                        locators_data=locators_data,
                        step_description=step_description
                    )

                    execution_log.append({
                        "step_num": step_idx,
                        "description": step_description,
                        "action": action['action'],
                        "element": action.get('element_name'),
                        "text": action.get('text'),
                        "ref": action.get('ref'),
                        "locator": action.get('locator')
                    })
                    print("  ✓ Success")
                else:
                    print("  → Skip (informational)")

            print(f"\n✓ All steps executed\n")

            print("✅ Step 4: Deep verification")
            print("-" * 60)

            final_snapshot = mcp.call_tool("browser_snapshot", {})
            final_snapshot_text = self._extract_text(final_snapshot)
            final_file = f"{scenario_dir}/final_snapshot.md"
            with open(final_file, 'w') as f:
                f.write(final_snapshot_text)

            print("  → Extracting success/error indicators...")
            messages = self._extract_verification_messages(final_snapshot_text)

            verification_log = []
            for msg in messages:
                print(f"  → Verify: \"{msg}\"")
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

            print(f"✓ Verification complete\n")

            with open(f"{scenario_dir}/verification.json", 'w') as f:
                json.dump(verification_log, f, indent=2)

            print("📝 Step 5: Read execution log")
            log_result = mcp.call_tool("generator_read_log", {})
            mcp_log = self._extract_text(log_result)

            with open(f"{scenario_dir}/mcp_log.txt", 'w') as f:
                f.write(mcp_log)
            print(f"✓ Saved MCP log\n")

            print("🔧 Step 6: Generate TypeScript code")

            if flow_file and os.path.exists(flow_file):
                with open(flow_file, 'r') as f:
                    flow = json.load(f)
                    if not home_url:
                        home_url = flow.get('home_url')

            code = self._generate_code(
                scenario=scenario,
                execution_log=execution_log,
                verification_log=verification_log,
                mcp_log=mcp_log,
                page_models=page_models,
                page_model_files=page_model_files,
                test_data_files=test_data_files,
                filename=filename,
                home_url=home_url
            )

            with open(f"{scenario_dir}/generated_code.ts", 'w') as f:
                f.write(code)
            print(f"✓ Code generated\n")

            print("💾 Step 7: Write test file")
            print(f"  File: {filename}")
            mcp.call_tool("generator_write_test", {
                "fileName": filename,
                "code": code
            })
            print("✓ Test file written\n")

            print("="*60)
            print("✅ GENERATOR COMPLETE")
            print("="*60 + "\n")

            return {
                "filename": filename,
                "code": code,
                "execution_dir": scenario_dir
            }

        except Exception as e:
            print(f"\n❌ Error: {e}")
            raise
        finally:
            mcp.close()
    
    def _extract_text(self, result) -> str:
        """Extract text from result"""
        if isinstance(result, dict) and "content" in result:
            content = result["content"]
            if isinstance(content, list):
                return '\n'.join([
                    item.get('text', '') 
                    for item in content 
                    if item.get('type') == 'text'
                ])
        return str(result)
    
    def _to_camel_case(self, text: str) -> str:
        """Convert text to camelCase for matching method names"""
        import re
        text = re.sub(r'[^\w\s-]', '', text)
        words = re.split(r'[\s\-_/]+', text)
        words = [w for w in words if w]
        if not words:
            return 'field'
        result = words[0].lower()
        for word in words[1:]:
            if word:
                result += word[0].upper() + word[1:].lower()
        if result and result[0].isdigit():
            result = '_' + result
        return result
    
    def _ask_llm_action(self, step_description: str, locators_file: str) -> Dict:
        """Ask LLM what action to take for this step"""
        
        # Read locators
        with open(locators_file, 'r') as f:
            locators = json.load(f)
        
        # Format ALL elements (don't limit to 50)
        elements_text = "\n".join([
            f"- {loc['element_type']}: \"{loc['name']}\""
            for loc in locators
            if loc.get('name')
        ])
        
        prompt = f"""Analyze the current page and determine the best action to accomplish this step.

STEP TO ACCOMPLISH: {step_description}

ALL AVAILABLE ELEMENTS ON CURRENT PAGE:
{elements_text}

CRITICAL MATCHING RULES:
1. Match element names case-INSENSITIVELY: "Sales" matches "sales", "SALES", etc.
2. Match PARTIAL names: "First Name" matches element named "First Name*" or "* First Name"
3. Return exact element name from the list, not lowercase/modified version
4. For "Fill X with <placeholder>" steps:
   - action: "type"
   - element_name: exact field name from list
   - text: REALISTIC VALUE (NOT the placeholder!)
   - Examples:
     * <first_name> → use "John", "Alice", "Bob"
     * <last_name> → use "Doe", "Smith", "Johnson"
     * <company> → use "Acme Corp", "Tech Innovations", "Global Solutions"
     * <email> → use "john.doe@example.com", "test@company.com"
     * <phone> → use "555-123-4567", "123-456-7890"
     * <lead_status> → use "Qualified", "Working", "Closed"
   - NEVER use the literal placeholder text like "<first_name>"
5. For "Click X" steps:
   - action: "click"
   - element_name: exact element name from list
6. For "Select X" or step mentions selecting option:
   - action: "select"
   - element_name: exact field name from list
   - value: realistic option (e.g., "Qualified", "Working")
7. For "Verify X" steps:
   - action: "skip" (verification handled separately)
8. If element truly not found on page:
   - action: "skip"
   - reason: "Element not available on current page"

STEP PARSING EXAMPLES:
- "Fill 'First Name' with <first_name>" → {{"action": "type", "element_name": "First Name", "text": "John"}}
- "Fill 'Last Name' with <last_name>" → {{"action": "type", "element_name": "Last Name", "text": "Smith"}}
- "Fill 'Company' with <company>" → {{"action": "type", "element_name": "Company", "text": "Acme Corp"}}
- "Click button 'Save'" → {{"action": "click", "element_name": "Save", "element_type": "button"}}
- "Select 'Qualified'" → {{"action": "select", "element_name": "Lead Status", "value": "Qualified"}}
- "Verify heading 'New Lead'" → {{"action": "skip", "reason": "Verification step"}}

Return JSON with your chosen action - use EXACT element names from the available elements list:

{{"action": "click", "element_name": "exact element name from list", "element_type": "button|link|menuitem"}}
{{"action": "type", "element_name": "exact field name from list", "element_type": "textbox", "text": "realistic value like John or Acme Corp"}}
{{"action": "select", "element_name": "exact field name from list", "element_type": "combobox", "value": "option like Qualified"}}
{{"action": "skip", "reason": "explanation"}}

Return ONLY valid JSON.
"""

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
            print(f"    ⚠ LLM error: {e}")
            return {"action": "skip", "reason": str(e)}
    
    def _execute_action(
        self,
        mcp: MCPSession,
        action: Dict,
        locators_data: List[Dict],
        step_description: str
    ):
        """Execute the action using MCP tools"""
        
        action_type = action['action']
        element_name = action.get('element_name', '')
        
        # Find matching locator (case-insensitive, exact match first)
        matching = next(
            (loc for loc in locators_data if loc['name'].lower() == element_name.lower()),
            None
        )
        
        if not matching:
            # Try partial match (case-insensitive)
            matching = next(
                (loc for loc in locators_data if element_name.lower() in loc['name'].lower() or loc['name'].lower() in element_name.lower()),
                None
            )
        
        if not matching:
            print(f"    ⚠ Element not found: {element_name}")
            return
        
        # Store for code generation
        action['ref'] = matching['ref']
        action['locator'] = matching['locator']
        
        # Execute
        if action_type == 'click':
            mcp.call_tool("browser_click", {
                "element": matching['name'],
                "ref": matching['ref'],
                "intent": step_description
            })
        elif action_type == 'type':
            mcp.call_tool("browser_type", {
                "element": matching['name'],
                "ref": matching['ref'],
                "text": action.get('text', ''),
                "intent": step_description
            })
        elif action_type == 'select':
            mcp.call_tool("browser_select_option", {
                "element": matching['name'],
                "ref": matching['ref'],
                "values": [action.get('value', '')],
                "intent": step_description
            })
    
    def _extract_verification_messages(self, snapshot: str) -> List[str]:
        """Extract success/error messages from snapshot"""
        
        patterns = [
            r'- text:\s*([^:\n]*(?:saved|created|updated|deleted|success|completed|error|failed|invalid|required)[^:\n]*)',
            r'- alert[^:]*:\s*([^\n]+)',
            r'- status[^:]*:\s*([^\n]+)',
        ]
        
        messages = []
        for pattern in patterns:
            matches = re.finditer(pattern, snapshot, re.IGNORECASE)
            for match in matches:
                msg = match.group(1).strip()
                if len(msg) > 5 and msg not in messages:
                    messages.append(msg)
        
        return messages[:10]  # Limit
    
    def _generate_code(
        self,
        scenario: Dict,
        execution_log: List[Dict],
        verification_log: List[Dict],
        mcp_log: str,
        page_models: Dict,
        page_model_files: Dict[str, str],
        test_data_files: Dict[str, str],
        filename: str,
        home_url: str = None
    ) -> str:
        """Generate TypeScript test code using page objects and test data"""
        
        scenario_id = scenario.get("id", "unknown")
        scenario_name = scenario["scenario_name"]
        
        # Calculate relative paths
        test_dir_depth = filename.count('/')
        relative_prefix = '../' * test_dir_depth
        
        # Build page object imports
        page_imports = []
        page_instances = []
        available_methods = []
        
        for class_name, page_model in page_models.items():
            # Find matching file
            for page_file_path, page_code in page_model_files.items():
                file_name = os.path.basename(page_file_path).replace('.ts', '')
                expected_file = class_name.replace('Page', '')
                expected_file = ''.join(['-' + c.lower() if c.isupper() else c for c in expected_file]).lstrip('-')
                
                if file_name == expected_file:
                    import_path = f"{relative_prefix}output/pages/{file_name}"
                    page_imports.append(f"import {{ {class_name} }} from '{import_path}';")
                    instance_name = class_name[0].lower() + class_name[1:]
                    page_instances.append(f"let {instance_name}: {class_name};")
                    
                    # Extract action methods from the generated TypeScript file
                    action_pattern = r'async (click|fill|select)(\w+)\([^)]*\)'
                    import re
                    for match in re.finditer(action_pattern, page_code):
                        action_type = match.group(1)
                        method_name = match.group(1) + match.group(2)
                        element_name = match.group(2)
                        available_methods.append(
                            f"  {instance_name}.{method_name}() → {element_name} [{action_type}]"
                        )
                    break
        
        page_imports_str = "\n".join(page_imports)
        page_instances_str = "\n    ".join(page_instances)
        available_methods_str = "\n".join(available_methods[:60])
        
        # Build test data import (matching scenario ID)
        test_data_import = ""
        test_data_var = ""
        for data_file_path in test_data_files.keys():
            data_file_name = os.path.basename(data_file_path).replace('.data.ts', '')
            if data_file_name == scenario_id:
                test_data_import = f"import {{ {data_file_name}Data }} from '{relative_prefix}output/test_data/{data_file_name}.data';"
                test_data_var = f"{data_file_name}Data"
                break
        
        if not test_data_var and test_data_files:
            # Fallback to first available
            data_file_path = next(iter(test_data_files.keys()))
            data_file_name = os.path.basename(data_file_path).replace('.data.ts', '')
            test_data_import = f"import {{ {data_file_name}Data }} from '{relative_prefix}output/test_data/{data_file_name}.data';"
            test_data_var = f"{data_file_name}Data"
        
        # Format execution steps
        steps_text = ""
        for log in execution_log:
            step_num = log.get('step_num', '')
            if log.get('action') == 'navigate':
                from_page = log.get('from_page', 'unknown')
                to_page = log.get('to_page', 'unknown')
                steps_text += f"\n[Navigation] From page '{from_page}': Click {log.get('element', '')} → Arrives at '{to_page}' page"
            else:
                steps_text += f"\n\n[Step {step_num}] {log.get('description', '')}"
                steps_text += f"\n  Action: {log.get('action', '')}"
                steps_text += f"\n  Element: {log.get('element', '')}"
                if log.get('text'):
                    steps_text += f"\n  Value: {log['text']}"
            steps_text += f"\n  Locator: {log.get('locator', 'N/A')}"        
            steps_text += f"\n  Page Context: {log.get('from_page', log.get('to_page', 'unknown'))}"
        
        # Format verifications
        verify_text = "\n".join([
            f"- {v['message']} {'✓ VERIFIED' if v['verified'] else '✗ NOT FOUND'}"
            for v in verification_log
        ])
        
        prompt = f"""Generate a COMPLETE, PRODUCTION-READY Playwright TypeScript test using page objects.

SCENARIO: {scenario_name}
HOME URL: {home_url or 'Application URL'}
TEST DATA VARIABLE: {test_data_var}

===== EXECUTION LOG (What was actually done) =====
{steps_text}

===== MCP LOG (Actual Playwright interactions) =====
{mcp_log[:4000] if len(mcp_log) > 4000 else mcp_log}

===== VERIFICATIONS (Success/Error messages found) =====
{verify_text}

===== AVAILABLE PAGE OBJECT METHODS =====
{available_methods_str}

===== REQUIRED IMPORTS =====
{page_imports_str}
{test_data_import}

===== PAGE INSTANCES TO DECLARE =====
{page_instances_str}

CRITICAL GENERATION RULES:

1. STRUCTURE:
   - Import: import {{ test, expect }} from '@playwright/test';
   - Add: test.use({{ storageState: 'auth_state.json' }});
   - Use: test.describe('{scenario_name}', () => {{ ... }})
   - **CRITICAL**: test() function signature:
     * ALWAYS include {{ page }} parameter: test('test name', async ({{ page }}) => {{ ... }})
     * This is required even if only using page objects
     * WRONG: test('test name', async () => {{ ... }})
     * CORRECT: test('test name', async ({{ page }}) => {{ ... }})
   - Declare page instances as shown above
   - Initialize in beforeEach: instance = new ClassName(page);

2. NAVIGATION:
   - FIRST LINE in test(): await page.goto('{home_url}');
   - Then use page object methods for all interactions

3. STRICT PAGE OBJECT USAGE - USE ACTION METHODS:
   - NEVER use: page.click(), page.getByRole(), page.locator(), page.getByText()
   - NEVER use: locator methods + .click(): homePage.catalog().click() ✗ WRONG
   - ALWAYS use: action methods from page objects: homePage.clickCatalog() ✓ CORRECT
   - Page objects have ACTION METHODS listed in "AVAILABLE PAGE OBJECT METHODS"
   - Action method naming pattern:
     * Click actions: clickXxx() - e.g., clickSubmit(), clickSave(), clickNext()
     * Fill actions: fillXxx(value) - e.g., fillName(value), fillEmail(value), fillDescription(value)
     * Select actions: selectXxx(value) - e.g., selectCategory(value), selectStatus(value), selectPriority(value)
   
   CORRECT EXAMPLES:
   ```typescript
   // ✓ Clicking a button/link
   await mainPage.clickSubmit();
   await listPage.clickNext();
   await detailPage.clickSave();
   
   // ✓ Filling a text field
   await formPage.fillName(testData.valid.data.name);
   await formPage.fillEmail(testData.valid.data.email);
   
   // ✓ Selecting from dropdown
   await formPage.selectCategory(testData.valid.data.category);
   await formPage.selectStatus(testData.valid.data.status);
   ```
   
   WRONG EXAMPLES (DO NOT USE):
   ```typescript
   // ✗ WRONG - using locator method + .click()
   await mainPage.submit().click();
   await formPage.saveButton().click();
   
   // ✗ WRONG - using raw page methods
   await page.getByRole('button', {{ name: 'Submit' }}).click();
   await page.getByText('Save').click();
   ```
   
   - ONLY use locator methods (xxx()) for custom assertions with expect()
   - Example: await expect(mainPage.pageHeading()).toBeVisible();

4. TEST DATA USAGE - CRITICAL FIELD NAMING:
   - Test data uses camelCase for field names
   - ALWAYS use: {test_data_var}.valid.data.fieldName (NOT field_name, not Field_Name)
   - Examples:
     * .fill({test_data_var}.valid.data.firstName) ✓ CORRECT
     * .fill({test_data_var}.valid.data.first_name) ✗ WRONG
     * .selectOption({test_data_var}.valid.data.status) ✓ CORRECT
   - NEVER hardcode values - always use test data variables
   - If field doesn't exist in test data, use sensible default: 'Test Value'

5. DROPDOWN/COMBOBOX PATTERNS:
   - Standard dropdowns: Use selectXxx() action methods when available
   - Custom dropdowns: May require clicking field first, then selecting option
     Example: await formPage.clickStatus(); await page.getByRole('option', {{ name: data.status }}).click();
   - Follow the execution log pattern for the specific application

6. METHOD MAPPING (Execution Log → Page Object Action Methods):
   - **CRITICAL**: Use the page context from execution log to determine which page object to use
   - Each navigation step shows "From page 'X': Click Y → Arrives at 'Z' page"
   - Each action step shows "Page Context: X"
   - Map page context to page object instance:
     * 'home' → homePage
     * 'leads_list' → leadsListPage
     * 'lead_edit_form' → leadEditFormPage
     * 'accounts_list' → accountsListPage
     * 'account_edit_form' → accountEditFormPage
   - Example: If execution log shows "Page Context: leads_list" and action is "Click New"
     → Use leadsListPage.clickNew() (NOT accountsListPage.clickNew())
   - **METHOD NAME MATCHING**: Match element names to methods case-insensitively, then use EXACT method name from page object:
     * Execution log: "Fill Last Name" → Search for method containing "lastname" (case-insensitive)
     * Found method: "fillLastname" → Use fillLastname() (NOT fillLastName)
     * Execution log: "Fill First Name" → Found: "fillFirstname" → Use fillFirstname()
     * Execution log: "Select Lead Status" → Found: "selectLeadstatus" → Use selectLeadstatus()
   - The available methods list shows EXACT method names - use them as-is
   - Action method patterns: click*, fill*, select*
   - Examples:
     * Execution log "From page 'home': Click Sales → Arrives at 'leads_list'" → homePage.clickSales()
     * Execution log "From page 'leads_list': Click New → Arrives at 'lead_edit_form'" → leadsListPage.clickNew()
     * Execution log "Page Context: lead_edit_form" + "Fill Email" → leadEditFormPage.fillEmail(data.email)
   - Use the exact method names from "AVAILABLE PAGE OBJECT METHODS" section

7. ASSERTIONS:
   - Use partial text matching for success/error messages
   - Example: await expect(page.getByText('success', {{ exact: false }})).toBeVisible();
   - Example: await expect(page.getByText('error', {{ exact: false }})).toBeVisible();
   - Use locator methods for element visibility: await expect(mainPage.heading()).toBeVisible();
   - Keep verification simple and focused on the key message

8. MISSING METHODS - CRITICAL:
   - **NEVER invent methods that don't exist in "AVAILABLE PAGE OBJECT METHODS"**
   - If a required action has no corresponding page object method:
     
     Option 1: Use raw Playwright locator from execution log
     ```typescript
     // TODO: Add method to LeadsListPage for clicking lead by name
     await page.getByRole('link', {{ name: scenario_1_4Data.valid.data.firstName + ' ' + scenario_1_4Data.valid.data.lastName }}).click();
     ```
     
     Option 2: Use page object locator method + .click()
     ```typescript
     // TODO: Add clickLead() action method to LeadsListPage
     await leadsListPage.shawnJoe().click();  // if locator method exists
     ```
     
     Option 3: Comment what's needed
     ```typescript
     // TODO: Add clickLead(name: string) method to LeadsListPage to handle dynamic lead names
     // For now, skipping this step
     ```
   
   - Examples of WRONG (hallucinated methods):
     * ✗ await leadsListPage.clickLead(name);  // Method doesn't exist!
     * ✗ await formPage.clickEditLeadStatus();  // Method doesn't exist!
   
   - Correct alternatives:
     * ✓ await page.getByRole('link', {{ name: leadName }}).click();
     * ✓ await formPage.leadStatus().click();  // Use locator method if it exists
     * ✓ // TODO: Add method - for now use: await page.getByRole(...).click();

9. CLEAN CODE:
   - Add clear step comments
   - Remove redundant actions
   - Follow execution log flow

Return ONLY the complete TypeScript code, no markdown fences, no explanations."""

        try:
            response = self.llm.invoke([HumanMessage(content=prompt)])
            code = response.content.strip()
            
            if code.startswith("```"):
                parts = code.split("```")
                code = parts[1] if len(parts) > 1 else code
                if code.startswith("typescript") or code.startswith("ts"):
                    code = code[10:] if code.startswith("typescript") else code[2:]
                code = code.strip()
            
            return code
        except Exception as e:
            return f"// Error generating code: {e}"
