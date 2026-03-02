"""Page Modeler Agent Node

Responsibilities:
- Convert Explorer output into logical UI page models
- Group locators into selectors, actions, inputs, and assertions
- Generate Playwright Page Object files
- NO navigation, NO test logic
"""

import os
import json
import re
from typing import Dict, List, Any
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage
from dotenv import load_dotenv
from src.core.workflow_state import WorkflowState

load_dotenv()


class _PageModelerHelper:
    def __init__(
        self,
        model: str = "gpt-4o-mini",
        temperature: float = 0.3,
        pages_dir: str = "output/pages"
    ):
        self.llm = ChatOpenAI(model=model, temperature=temperature)
        self.pages_dir = pages_dir
        os.makedirs(self.pages_dir, exist_ok=True)
        self.total_tokens = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0

    # =========================================================
    # Public API
    # =========================================================

    def build_page_models_from_explorer(
        self,
        snapshots_dir: str = "output/snapshots",
        locators_dir: str = "output/locators",
        force_regenerate: bool = False
    ) -> Dict:
        """
        Build page models for all pages discovered by explorer.
        """
        print("\n" + "=" * 60)
        print("PAGE MODELER - Building Page Objects")
        print("=" * 60 + "\n")
        
        all_page_models = {}
        all_page_files = {}
        
        # Find all snapshot/locator pairs
        if not os.path.exists(snapshots_dir) or not os.path.exists(locators_dir):
            print("⚠️ No snapshots or locators found")
            return {"page_model": {}, "page_model_files": {}}
        
        snapshot_files = {f.replace('.md', ''): os.path.join(snapshots_dir, f) 
                         for f in os.listdir(snapshots_dir) if f.endswith('.md')}
        locator_files = {f.replace('.json', ''): os.path.join(locators_dir, f) 
                        for f in os.listdir(locators_dir) if f.endswith('.json')}
        
        # Find matching pairs
        page_names = set(snapshot_files.keys()) & set(locator_files.keys())
        
        for page_key in sorted(page_names):
            # Convert page_key to PascalCase class name
            class_name = self._to_class_name(page_key)
            
            # Use kebab-case for file names
            file_name = page_key.replace('_', '-')
            page_file_path = os.path.join(self.pages_dir, f"{file_name}.ts")
            
            # Load locators
            with open(locator_files[page_key], "r") as f:
                locators = json.load(f)
            
            # Check if page object already exists
            if not force_regenerate and os.path.exists(page_file_path):
                print(f"📄 Page object {class_name} already exists, reusing...")
                # Load existing page object
                with open(page_file_path, "r") as f:
                    page_object_code = f.read()
                page_model = {
                    "exists": True,
                    "file": page_file_path,
                    "class_name": class_name,
                    "locators": {}
                }
                for loc in locators:
                    method_name = self._to_camel_case(loc["name"])
                    page_model["locators"][method_name] = {
                        "element_type": loc["element_type"],
                        "name": loc["name"],
                        "locator": loc["locator"]
                    }
                all_page_models[class_name] = page_model
                all_page_files[page_file_path] = page_object_code
                continue
            
            action_text = "Regenerating" if force_regenerate else "Building new"
            print(f"📄 {action_text} page object: {class_name}")
            
            # Generate page object directly from ALL locators (no LLM filtering)
            page_model = {
                "class_name": class_name,
                "locators": {}
            }
            for loc in locators:
                method_name = self._to_camel_case(loc["name"])
                page_model["locators"][method_name] = {
                    "element_type": loc["element_type"],
                    "name": loc["name"],
                    "locator": loc["locator"]
                }
            
            page_object_code = self._generate_page_object_direct(
                page_name=class_name,
                locators=locators
            )
            
            with open(page_file_path, "w") as f:
                f.write(page_object_code)
            
            all_page_models[class_name] = page_model
            all_page_files[page_file_path] = page_object_code
            print(f"✓ Saved: {page_file_path}\n")
        
        print("=" * 60)
        print(f"✅ PAGE MODELER COMPLETE - Generated {len(all_page_models)} page objects")
        print("=" * 60 + "\n")
        
        return {
            "page_model": all_page_models,
            "page_model_files": all_page_files
        }

    def build_page_model(
        self,
        final_snapshot_file: str,
        final_locators_file: str,
        page_name: str = "MainPage"
    ) -> Dict:
        """
        Build a single page model using direct generation.
        """
        with open(final_locators_file, "r") as f:
            locators = json.load(f)

        page_model = {
            "class_name": self._to_class_name(page_name),
            "file_name": page_name,
            "locators": locators
        }

        page_object_code = self._generate_page_object_direct(
            page_name=page_name,
            locators=locators
        )

        page_file_path = os.path.join(self.pages_dir, f"{page_name}.ts")
        with open(page_file_path, "w") as f:
            f.write(page_object_code)

        return {
            "page_model": {
                page_name: page_model
            },
            "page_model_files": {
                page_file_path: page_object_code
            }
        }
    
    def _to_class_name(self, page_key: str) -> str:
        """Convert page key to PascalCase class name."""
        # home -> HomePage, products_list -> ProductsListPage, etc.
        words = page_key.split('_')
        return ''.join(word.capitalize() for word in words) + 'Page'

    def _filter_static_elements(self, locators: List[Dict]) -> List[Dict]:
        """
        Filter locators to keep only static UI elements, exclude dynamic data values.
        Excludes:
        - Links with person names (First Last pattern)
        - Email addresses
        - Phone numbers
        - Elements with placeholder text
        - Checkboxes for selecting specific items
        """
        import re
        
        filtered = []
        for loc in locators:
            name = loc.get("name", "")
            element_type = loc.get("element_type", "")
            
            # Skip empty names
            if not name or name.strip() == "":
                continue
            
            # Patterns to exclude
            # Email pattern
            if re.search(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}', name):
                continue
            
            # Phone number pattern
            if re.search(r'\d{3}[-.]?\d{3}[-.]?\d{4}', name):
                continue
            
            # Placeholder text pattern
            if '<' in name and '>' in name:
                continue
            
            # Item selection checkboxes (data-specific)
            if element_type == "checkbox" and "Select item" in name:
                continue
            
            # Person name pattern (First Last, case insensitive common names)
            # But allow navigation items like "John Doe" if they're buttons/headings
            if element_type == "link":
                # Pattern: Two words, both capitalized, likely a name
                if re.match(r'^[A-Z][a-z]+ [A-Z][a-z]+$', name):
                    # Check if it's not a known UI element
                    known_ui = ["Home Page", "Your Account", "User Profile"]
                    if name not in known_ui:
                        continue
            
            # Include this element
            filtered.append(loc)
        
        return filtered

    # =========================================================
    # Page Object Code Generation
    # =========================================================

    def _generate_page_object_direct(
        self,
        page_name: str,
        locators: List[Dict]
    ) -> str:
        """
        Generate Page Object TypeScript code directly from locators, filtering out dynamic data.
        Excludes links/buttons with person names, emails, phone numbers, and other data values.
        """
        lines: List[str] = []
        
        # Import statement
        lines.append("import { Page, Locator, expect } from '@playwright/test';\n")
        lines.append(f"export class {page_name} {{")
        lines.append("  readonly page: Page;\n")
        lines.append("  constructor(page: Page) {")
        lines.append("    this.page = page;")
        lines.append("  }\n")
        
        # Filter locators to exclude dynamic data
        filtered_locators = self._filter_static_elements(locators)
        
        # Generate locator methods for filtered elements
        # Track method names to avoid duplicates
        lines.append("  // Locators")
        seen_methods = {}
        for loc in filtered_locators:
            method_name = self._to_camel_case(loc["name"])
            
            # Handle duplicates by appending element type
            if method_name in seen_methods:
                method_name = f"{method_name}{loc['element_type'].capitalize()}"
            seen_methods[method_name] = True
            
            locator_code = loc["locator"].replace('page.', 'this.page.')
            lines.append(f"  {method_name}(): Locator {{")
            lines.append(f"    return {locator_code};")
            lines.append("  }\n")
        
        # Generate action methods for interactive elements
        lines.append("  // Actions")
        seen_actions = {}
        for loc in filtered_locators:
            element_type = loc["element_type"]
            base_method_name = self._to_camel_case(loc["name"])
            
            # Generate appropriate action based on element type
            if element_type in ["button", "link"]:
                action_name = f"click{base_method_name.capitalize()}"
                if action_name in seen_actions:
                    continue
                seen_actions[action_name] = True
                
                # Find the corresponding locator method name (might have type suffix)
                locator_method = base_method_name
                if base_method_name in seen_methods and f"{base_method_name}{element_type.capitalize()}" in seen_methods:
                    locator_method = f"{base_method_name}{element_type.capitalize()}"
                
                lines.append(f"  async {action_name}() {{")
                lines.append(f"    await this.{locator_method}().click();")
                lines.append("  }\n")
            elif element_type == "textbox":
                action_name = f"fill{base_method_name.capitalize()}"
                if action_name in seen_actions:
                    continue
                seen_actions[action_name] = True
                
                locator_method = base_method_name
                if base_method_name in seen_methods and f"{base_method_name}{element_type.capitalize()}" in seen_methods:
                    locator_method = f"{base_method_name}{element_type.capitalize()}"
                
                lines.append(f"  async {action_name}(value: string) {{")
                lines.append(f"    await this.{locator_method}().fill(value);")
                lines.append("  }\n")
            elif element_type == "combobox":
                action_name = f"select{base_method_name.capitalize()}"
                if action_name in seen_actions:
                    continue
                seen_actions[action_name] = True
                
                locator_method = base_method_name
                if base_method_name in seen_methods and f"{base_method_name}{element_type.capitalize()}" in seen_methods:
                    locator_method = f"{base_method_name}{element_type.capitalize()}"
                
                lines.append(f"  async {action_name}(value: string) {{")
                lines.append(f"    await this.{locator_method}().selectOption(value);")
                lines.append("  }\n")
        
        lines.append("}")
        return "\n".join(lines)

    def _to_camel_case(self, text: str) -> str:
        """Convert text to camelCase, handling spaces, slashes, and special characters."""
        import re
        # Remove special characters and split by spaces, hyphens, underscores, slashes
        text = re.sub(r'[^\w\s-]', '', text)  # Remove special chars except word chars, spaces, hyphens
        words = re.split(r'[\s\-_/]+', text)  # Split by space, hyphen, underscore, slash
        words = [w for w in words if w]  # Remove empty strings
        if not words:
            return 'field'
        # First word lowercase, rest with first letter capitalized (preserve camelCase)
        result = words[0].lower()
        for word in words[1:]:
            if word:
                # Capitalize only first letter, keep rest as-is for proper camelCase
                result += word[0].upper() + word[1:].lower()
        
        # If result starts with a digit, prefix with underscore
        if result and result[0].isdigit():
            result = '_' + result
        
        return result


# ==========================================================
# LANGGRAPH NODE FUNCTION
# ==========================================================

def page_modeler_node(state: WorkflowState) -> Dict[str, Any]:
    """
    Page Modeler node: Builds page object models from discovered pages.
    
    Reads from state:
    - flow_file
    - discovered_pages
    
    Writes to state:
    - page_model
    - page_model_files
    - current_step
    - errors (if any)
    """
    print("\n" + "="*60)
    print("🧩 PAGE MODELER NODE - Building Page Object Models")
    print("="*60 + "\n")
    
    # Force flush to ensure output is visible
    import sys
    sys.stdout.flush()
    
    try:
        # Extract inputs from state
        flow_file = state.get('flow_file', '')
        discovered_pages = state.get('discovered_pages', [])
        
        print(f"DEBUG: flow_file = '{flow_file}'")
        print(f"DEBUG: discovered_pages count = {len(discovered_pages)}")
        print(f"DEBUG: discovered_pages type = {type(discovered_pages)}")
        if discovered_pages:
            print(f"DEBUG: First page = {discovered_pages[0] if discovered_pages else None}")
        sys.stdout.flush()
        
        # Validate inputs
        if not flow_file or not discovered_pages:
            print(f"⚠️ Validation failed: flow_file={bool(flow_file)}, discovered_pages={bool(discovered_pages)}")
            return {
                **state,
                "warnings": state.get("warnings", []) + ["No pages to model"],
                "page_model": {},
                "page_model_files": {},
                "current_step": "planning"
            }
        
        # Load navigation flow to find snapshots
        print(f"Loading flow file: {flow_file}")
        with open(flow_file, 'r') as f:
            flow_data = json.load(f)
        
        print(f"Found {len(flow_data.get('pages', []))} pages in flow data")
        
        page_model = {}
        page_model_files = {}
        
        modeler = _PageModelerHelper()
        
        # Build model for each discovered page
        for page_info in flow_data.get('pages', []):
            snapshot_file = page_info.get('snapshot_file', '')
            locators_file = page_info.get('locators_file', '')
            page_name = page_info.get('page_name', 'UnknownPage')
            
            if snapshot_file and locators_file and os.path.exists(snapshot_file) and os.path.exists(locators_file):
                print(f"Building page model for: {page_name}")
                result = modeler.build_page_model(
                    final_snapshot_file=snapshot_file,
                    final_locators_file=locators_file,
                    page_name=page_name
                )
                page_model.update(result.get('page_model', {}))
                page_model_files.update(result.get('page_model_files', {}))
                print(f"✓ Completed page model for: {page_name}")
            else:
                print(f"⚠ Skipping {page_name}: missing files or files don't exist")
                print(f"  Snapshot: {snapshot_file} (exists: {os.path.exists(snapshot_file) if snapshot_file else False})")
                print(f"  Locators: {locators_file} (exists: {os.path.exists(locators_file) if locators_file else False})")
        
        print(f"\n✅ Page modeling complete: {len(page_model)} models built\n")
        
        return {
            **state,
            "page_model": page_model,
            "page_model_files": page_model_files,
            "current_step": "planning",
            "errors": state.get("errors", [])
        }
        
    except Exception as e:
        print(f"\n❌ Page Modeler node error: {e}")
        import traceback
        traceback.print_exc()
        
        return {
            **state,
            "errors": state.get("errors", []) + [f"Page Modeler failed: {str(e)}"],
            "current_step": "page_modeling_failed"
        }
