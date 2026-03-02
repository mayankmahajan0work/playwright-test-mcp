"""Code Generator Agent Node - Generate TypeScript test code from execution reports
Purpose: Read test execution reports and produce automation code
Does NOT interact with browser - that's Test Executor's job

This is a SIMPLIFIED version of the old Generator that only handles code generation.
"""

import os
import json
import re
from typing import Dict, List, Any
from typing import Optional
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage
from src.core.workflow_state import WorkflowState

from dotenv import load_dotenv
load_dotenv()


class _CodeGeneratorHelper:
    """Generate TypeScript test code from execution reports"""
    
    def __init__(self, model: str = "gpt-4o-mini", temperature: float = 0.7):
        self.llm = ChatOpenAI(model=model, temperature=temperature)
        self.generated_dir = "tests/generated_tests"
        os.makedirs(self.generated_dir, exist_ok=True)
    
    def generate_from_execution_report(
        self,
        execution_report: Dict,
        page_models: Dict,
        page_model_files: Dict[str, str],
        test_data_files: Dict[str, str],
        home_url: 'Optional[str]' = None,
        mcp=None
    ) -> Dict[str, str]:
        """
        Generate TypeScript test code from execution report using MCP tools
        """
        print("\n" + "="*60)
        print(f"CODE GENERATOR - {execution_report['scenario_name']}")
        print("="*60 + "\n")

        scenario_id = execution_report.get("scenario_id", "unknown")
        scenario_name = execution_report.get("scenario_name", "Unknown")

        # Determine filename from report or generate one
        filename = self._determine_filename(execution_report, scenario_id)

        print(f"📝 Generating code for: {scenario_name}")
        print(f"   Execution Status: {execution_report.get('execution_status', 'UNKNOWN')}")
        print(f"   Steps: {len(execution_report.get('execution_trace', []))}")
        print(f"   Target file: {filename}\n")

        # Only generate code for completed scenarios
        if execution_report.get("execution_status") not in ["COMPLETED"]:
            print(f"⚠️  Skipping code generation - execution status: {execution_report.get('execution_status', 'UNKNOWN')}")
            return {
                "filename": filename,
                "code": "",
                "status": "SKIPPED",
                "reason": f"Execution status is {execution_report.get('execution_status', 'UNKNOWN')}, not COMPLETED"
            }

        try:
            # Retrieve test log using MCP tool
            test_log = None
            if mcp:
                try:
                    test_log = mcp.call_tool("generator_read_log", {})
                    print("📖 Test log retrieved from MCP.")
                except Exception as e:
                    print(f"⚠️ MCP log retrieval failed: {e}")
            else:
                print("⚠️ MCP session not provided, skipping log retrieval.")

            # Calculate relative paths for imports
            # Tests are in tests/generated_tests/, so need ../../ to get to root
            relative_prefix = '../../'

            # Build page object imports
            print("🔧 Building page object imports...")
            page_imports_str, page_instances_str, available_methods_str = self._build_page_object_info(
                page_models,
                page_model_files,
                relative_prefix
            )

            # Build test data import
            print("📦 Building test data imports...")
            test_data_import, test_data_var = self._build_test_data_import(
                test_data_files,
                scenario_id,
                relative_prefix
            )

            # Format execution steps for LLM
            print("📋 Formatting execution log...")
            steps_text = self._format_execution_steps(execution_report.get('execution_trace', []))

            # Format verifications - from expected_results in parsed scenario (if available)
            print("✅ Formatting expected results...")
            verify_text = self._format_verifications(execution_report.get('expected_results', []))

            # Generate code using LLM
            print("🤖 Generating TypeScript code...")
            code = self._generate_typescript_code(
                scenario_name=scenario_name,
                scenario_id=scenario_id,
                home_url=home_url,
                test_data_var=test_data_var,
                page_imports_str=page_imports_str,
                test_data_import=test_data_import,
                page_instances_str=page_instances_str,
                steps_text=steps_text,
                verify_text=verify_text,
                available_methods_str=available_methods_str
            )

            # Prepend only relevant imports to the generated code
            imports = []
            if page_imports_str.strip():
                imports.append(page_imports_str.strip())
            if test_data_import.strip():
                imports.append(test_data_import.strip())
            imports.append("import { test, expect } from '@playwright/test';")
            code = "\n".join(imports) + "\n\n" + code

            # Save using MCP tool if available
            output_file = f"{self.generated_dir}/{scenario_id}.spec.ts"
            os.makedirs(os.path.dirname(output_file), exist_ok=True)
            if mcp:
                try:
                    mcp.call_tool("generator_write_test", {
                        "fileName": output_file,
                        "code": code
                    })
                    print(f"✓ Code written via MCP: {output_file}\n")
                except Exception as e:
                    print(f"⚠️ MCP test write failed: {e}")
                    with open(output_file, 'w') as f:
                        f.write(code)
                    print(f"✓ Code written locally: {output_file}\n")
            else:
                with open(output_file, 'w') as f:
                    f.write(code)
                print(f"✓ Code written locally: {output_file}\n")

            print("="*60)
            print("✅ CODE GENERATION COMPLETE")
            print("="*60 + "\n")

            return {
                "filename": filename,
                "code": code,
                "status": "SUCCESS",
                "output_file": output_file
            }

        except Exception as e:
            print(f"\n❌ Code generation error: {e}")
            import traceback
            traceback.print_exc()

            return {
                "filename": filename,
                "code": "",
                "status": "ERROR",
                "error": str(e)
            }
    
    def generate_multiple(
        self,
        execution_reports: List[Dict],
        page_models: Dict,
        page_model_files: Dict[str, str],
        test_data_files: Dict[str, str],
        home_url: 'Optional[str]' = None
    ) -> Dict:
        """Generate code for multiple execution reports"""
        
        print("\n" + "="*60)
        print(f"CODE GENERATOR - BATCH ({len(execution_reports)} scenarios)")
        print("="*60 + "\n")
        
        results = {
            "total": len(execution_reports),
            "generated": 0,
            "skipped": 0,
            "failed": 0,
            "tests": []
        }
        
        for idx, report in enumerate(execution_reports, 1):
            print(f"\n{'='*60}")
            print(f"Generating {idx}/{len(execution_reports)}: {report.get('scenario_name')}")
            print(f"{'='*60}")
            
            result = self.generate_from_execution_report(
                execution_report=report,
                page_models=page_models,
                page_model_files=page_model_files,
                test_data_files=test_data_files,
                home_url=home_url
            )
            
            results["tests"].append(result)
            
            if result["status"] == "SUCCESS":
                results["generated"] += 1
            elif result["status"] == "SKIPPED":
                results["skipped"] += 1
            else:
                results["failed"] += 1
        
        # Print summary
        print("\n" + "="*60)
        print("📊 CODE GENERATION SUMMARY")
        print("="*60)
        print(f"Total:     {results['total']}")
        print(f"✓ Generated: {results['generated']}")
        print(f"⊘ Skipped:   {results['skipped']}")
        print(f"✗ Failed:    {results['failed']}")
        print("="*60 + "\n")
        
        return results
    
    # ========== Helper Methods ==========
    
    def _determine_filename(self, report: Dict, scenario_id: str) -> str:
        """Determine output filename from report"""
        # Try to get from scenario data if available
        if 'file_path' in report:
            filename = report['file_path']
        else:
            # Generate from scenario name
            filename = f"tests/{scenario_id}.spec.ts"
        
        # Ensure tests/ prefix
        if not filename.startswith("tests/"):
            filename = f"tests/{filename}" if not filename.startswith("/") else f"tests{filename}"
        
        return filename
    
    def _build_page_object_info(
        self, 
        page_models: Dict, 
        page_model_files: Dict[str, str], 
        relative_prefix: str
    ) -> tuple:
        """Build page object imports, instances, and available methods"""
        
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
                    
                    # Extract action methods from TypeScript code
                    action_pattern = r'async (click|fill|select)(\w+)\([^)]*\)'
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
        
        return page_imports_str, page_instances_str, available_methods_str
    
    def _build_test_data_import(
        self,
        test_data_files: Dict[str, str],
        scenario_id: str,
        relative_prefix: str
    ) -> tuple:
        """Build test data import statement"""
        
        test_data_import = ""
        test_data_var = ""
        
        # Try to match scenario ID
        for data_file_path in test_data_files.keys():
            data_file_name = os.path.basename(data_file_path).replace('.data.ts', '')
            if data_file_name == scenario_id:
                test_data_import = f"import {{ {data_file_name}Data }} from '{relative_prefix}output/test_data/{data_file_name}.data';"
                test_data_var = f"{data_file_name}Data"
                break
        
        # Fallback to first available
        if not test_data_var and test_data_files:
            data_file_path = next(iter(test_data_files.keys()))
            data_file_name = os.path.basename(data_file_path).replace('.data.ts', '')
            test_data_import = f"import {{ {data_file_name}Data }} from '{relative_prefix}output/test_data/{data_file_name}.data';"
            test_data_var = f"{data_file_name}Data"
        
        return test_data_import, test_data_var
    
    def _format_execution_steps(self, steps: List[Dict]) -> str:
        """Format execution steps for LLM prompt"""
        
        steps_text = ""
        for step in steps:
            phase = step.get('phase', 'execution')
            step_num = step.get('step_num', '')
            
            if phase == 'navigation':
                from_page = step.get('from_page', 'unknown')
                to_page = step.get('to_page', 'unknown')
                action = step.get('action', 'unknown')
                element = step.get('element', 'unknown')
                steps_text += f"\n[Navigation] On '{from_page}' page: {action} → '{element}' → Navigated to '{to_page}' page"
            else:
                steps_text += f"\n\n[Step {step_num}]"
                steps_text += f"\n  Description: {step.get('description', '')}"
                steps_text += f"\n  Action: {step.get('action', '')}"
                steps_text += f"\n  Target Element: {step.get('element', '')}"
                if step.get('value'):
                    steps_text += f"\n  Input Value: {step['value']}"
                steps_text += f"\n  Page: {step.get('from_page', step.get('to_page', 'unknown'))}"
                steps_text += f"\n  Result: {step.get('status', 'UNKNOWN')}"
                
                # Add suggested page object method if available
                action_type = step.get('action', '').lower()
                element_name = step.get('element', '')
                if 'click' in action_type and element_name:
                    # Convert "About Us" -> "AboutUs"
                    method_suffix = ''.join(word.capitalize() for word in element_name.split())
                    steps_text += f"\n  → Use method: .click{method_suffix}()"
                elif 'fill' in action_type or 'type' in action_type:
                    method_suffix = ''.join(word.capitalize() for word in element_name.split())
                    steps_text += f"\n  → Use method: .fill{method_suffix}(value)"
        
        return steps_text
    
    def _format_verifications(self, verifications: List[Dict]) -> str:
        """Format verifications for LLM prompt"""
        
        return "\n".join([
            f"- {v['expected']} {'✓ VERIFIED' if v.get('found', False) else '✗ NOT FOUND'}"
            for v in verifications
        ])
    
    def _generate_typescript_code(
        self,
        scenario_name: str,
        scenario_id: str,
        home_url: Optional[str],
        test_data_var: str,
        page_imports_str: str,
        test_data_import: str,
        page_instances_str: str,
        steps_text: str,
        verify_text: str,
        available_methods_str: str
    ) -> str:
        """Generate TypeScript code using LLM - OPTIMIZED PROMPT"""
        
        # Extract page class names for instantiation example
        page_classes = []
        for line in page_imports_str.split('\n'):
            if 'import {' in line:
                class_name = line.split('{')[1].split('}')[0].strip()
                page_classes.append(class_name)
        
        # Build beforeEach initialization code
        page_init_code = []
        for class_name in page_classes:
            instance_name = class_name[0].lower() + class_name[1:]
            page_init_code.append(f"    {instance_name} = new {class_name}(page);")
        
        page_init_str = '\n'.join(page_init_code) if page_init_code else "    // Initialize page objects here"
        
        # Compact, focused prompt with better structure
        prompt = f"""Generate a complete, working Playwright TypeScript test from the execution report below.

SCENARIO: {scenario_name}
APPLICATION URL: {home_url or 'https://example.com'}

=== EXECUTION TRACE (what actually happened) ===
{steps_text}

=== EXPECTED RESULTS (assertions to verify) ===
{verify_text}

=== AVAILABLE PAGE OBJECT METHODS ===
{available_methods_str}

REQUIRED STRUCTURE:

```typescript
test.use({{ storageState: 'auth_state.json' }});

test.describe('{scenario_name}', () => {{
{page_instances_str}

  test.beforeEach(async ({{ page }}) => {{
{page_init_str}
    await page.goto('{home_url or 'APPLICATION_URL'}');
  }});

  test('test name', async ({{ page }}) => {{
    // Step 1: Navigate/interact using page object methods
    // Example: await homePage.clickAboutUs();
    
    // Step 2: Add assertions from expected results
    // Example: await expect(page.getByText('specific text')).toBeVisible();
  }});
}});
```

CRITICAL RULES:
1. Use ONLY methods from "AVAILABLE PAGE OBJECT METHODS" list above
2. NEVER write page.click() or page.getByRole() - use page object methods instead
3. Match each step in EXECUTION TRACE to a corresponding page object method call
4. For text visibility assertions use: await expect(page.getByText('exact text', {{exact: false}})).toBeVisible()
5. Include ALL expected results as assertions at the end
6. Page object instance names: lowercase first letter of class name
7. The 'page' parameter is available in the test function - use it for assertions only

Generate ONLY the TypeScript code. NO explanations, NO markdown fences, NO comments except in code."""

        try:
            response = self.llm.invoke([HumanMessage(content=prompt)])
            code = None
            if hasattr(response, 'content'):
                if isinstance(response.content, str):
                    code = response.content.strip()
                elif isinstance(response.content, list):
                    code = '\n'.join([str(part) for part in response.content if isinstance(part, str)])
                else:
                    code = str(response.content)
            elif isinstance(response, list):
                code = '\n'.join([str(part) for part in response if isinstance(part, str)])
            else:
                code = str(response)

            # Clean up markdown fences if present
            if code.startswith("```"):
                parts = code.split("```")
                code = parts[1] if len(parts) > 1 else code
                if code.startswith("typescript") or code.startswith("ts"):
                    code = code[10:] if code.startswith("typescript") else code[2:]
                code = code.strip()

            return code

        except Exception as e:
            return f"// Error generating code: {e}"


# ==========================================================
# LANGGRAPH NODE FUNCTION
# ==========================================================

def code_generator_node(state: WorkflowState) -> Dict[str, Any]:
    """
    Code Generator node: Generates Playwright test code from execution reports.
    
    Reads from state:
    - execution_reports
    - page_model_files
    - test_data_files
    
    Writes to state:
    - generated_tests
    - current_step
    - errors (if any)
    """
    print("\n" + "="*60)
    print("💻 CODE GENERATOR NODE - Creating Test Code")
    print("="*60 + "\n")
    
    try:
        # Extract inputs from state
        execution_reports = state.get('execution_reports', [])
        page_model = state.get('page_model', {})
        page_model_files = state.get('page_model_files', {})
        test_data_files = state.get('test_data_files', {})
        application_url = state.get('application_url', '')
        
        # Debug logging
        print(f"[DEBUG] execution_reports type: {type(execution_reports)}")
        print(f"[DEBUG] execution_reports is list: {isinstance(execution_reports, list)}")
        print(f"[DEBUG] execution_reports length: {len(execution_reports) if isinstance(execution_reports, (list, dict)) else 'N/A'}")
        print(f"[DEBUG] page_model_files present: {bool(page_model_files)}")
        print(f"[DEBUG] test_data_files present: {bool(test_data_files)}")
        
        # Validate inputs
        if not execution_reports:
            print("⚠️ WARNING: No execution reports found - returning early")
            return {
                **state,
                "warnings": state.get("warnings", []) + ["No execution reports to generate code from"],
                "generated_tests": {},
                "current_step": "complete"
            }
        
        if not isinstance(execution_reports, list):
            print(f"⚠️ WARNING: execution_reports is not a list, got {type(execution_reports)}")
            return {
                **state,
                "warnings": state.get("warnings", []) + [f"execution_reports must be a list, got {type(execution_reports)}"],
                "generated_tests": {},
                "current_step": "complete"
            }
        
        print(f"Generating code for {len(execution_reports)} execution reports...")
        
        # Initialize and run code generator
        generator = _CodeGeneratorHelper()
        generated_tests = generator.generate_multiple(
            execution_reports=execution_reports,
            page_models=page_model,
            page_model_files=page_model_files,
            test_data_files=test_data_files,
            home_url=application_url
        )
        
        print(f"\n✅ Code generation complete: {generated_tests.get('generated', 0)} tests generated\n")
        
        return {
            **state,
            "generated_tests": generated_tests,
            "current_step": "complete",
            "errors": state.get("errors", [])
        }
        
    except Exception as e:
        print(f"\n❌ Code Generator node error: {e}")
        import traceback
        traceback.print_exc()
        
        return {
            **state,
            "errors": state.get("errors", []) + [f"Code Generator failed: {str(e)}"],
            "current_step": "code_generation_failed"
        }
