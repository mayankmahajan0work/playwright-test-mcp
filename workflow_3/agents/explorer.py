"""
Simple Explorer Agent
- Navigates to target page based on user story
- Discovers navigation steps, page structure, and outcome placeholders
- DOES NOT execute business actions (submit/save)
"""

import os
import json
from typing import Dict, List
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage
from tools.mcp_playwright_test_client import MCPSession
from tools.snapshot_converter import parse_snapshot
from dotenv import load_dotenv
import time

load_dotenv()


class SimpleExplorer:
    def __init__(self, model: str = "gpt-4o-mini", temperature: float = 0.7):
        self.llm = ChatOpenAI(model=model, temperature=temperature)
        self.snapshots_dir = "output/snapshots"
        self.locators_dir = "output/locators"
        os.makedirs(self.snapshots_dir, exist_ok=True)
        os.makedirs(self.locators_dir, exist_ok=True)
    
    def _detect_page_type(self, snapshot_text: str, nav_label: str = None) -> str:
        """Detect page type from snapshot content - simplified version"""
        import re
        snapshot_lower = snapshot_text.lower()
        
        # Check for form/dialog titles: "New Lead", "Edit Account"
        form_match = re.search(r'(?:heading|dialog).*["\'](?:new|edit)\s+(\w+)["\']', snapshot_lower)
        if form_match:
            entity = form_match.group(1)
            action = "edit" if "edit" in snapshot_lower else "create"
            return f"{entity}_{action}_form"
        
        # Check for list views: "Leads Recently Viewed", or object-specific pages
        if "recently viewed" in snapshot_lower or "list view" in snapshot_lower:
            list_match = re.search(r'(\w+)\s+(?:recently viewed|list)', snapshot_lower)
            if list_match:
                return f"{list_match.group(1)}_list"
            return "list_view"
        
        # Check URL for entity-specific pages (e.g., /lightning/o/Account/home)
        url_entity_match = re.search(r'page url:\s*https?://[^/]+/[^/]+/o/(\w+)/', snapshot_lower)
        if url_entity_match:
            entity = url_entity_match.group(1)
            return f"{entity.lower()}_list"
        
        # Check URL for page type (e.g., /lightning/page/home)
        url_match = re.search(r'page url:\s*https?://[^/]+/[^/]+/page/(\w+)', snapshot_lower)
        if url_match:
            page_type = url_match.group(1)
            if page_type != "page":  # Avoid generic "page"
                return page_type
        
        # Check page title (e.g., "Home | Salesforce")
        title_match = re.search(r'page title:\s*(\w+)\s*\|', snapshot_lower)
        if title_match:
            return title_match.group(1).lower()
        
        # Use navigation label if available (but not action words)
        if nav_label and nav_label.lower() not in ["new", "edit", "save", "cancel", "submit", "search", "home"]:
            return nav_label.lower().replace(" ", "_")
        
        return "page"

    def explore_application(
        self,
        home_url: str,
        seed_file_path: str,
        user_story: str = "",
        force_regenerate: bool = False
    ) -> Dict:
        print("\n" + "=" * 60)
        print("SIMPLE EXPLORER - UI DISCOVERY")
        print("=" * 60 + "\n")

        mcp = MCPSession()
        navigation_steps = []
        error_log = None

        flow_file = f"{self.snapshots_dir}/navigation_flow.json"
        final_snapshot_file = f"{self.snapshots_dir}/final_page.md"
        final_locators_file = f"{self.locators_dir}/final_page.json"

        try:
            # --- Setup
            mcp.call_tool("planner_setup_page", {
                "plan": "Explorer: discover UI and navigation",
                "seedFile": seed_file_path
            })

            # --- Navigate to home
            mcp.call_tool("browser_navigate", {
                "url": home_url,
                "intent": "Navigate to application home"
            })
            time.sleep(2)

            # --- LLM-guided navigation
            max_steps = 10
            recent_clicks = []
            previous_page_type = None
            same_page_count = 0
            max_same_page_retries = 3

            for step in range(1, max_steps + 1):
                snapshot = mcp.call_tool("browser_snapshot", {})
                snapshot_text = self._extract_text(snapshot)

                # Detect page type and generate appropriate filename
                nav_label = None
                if navigation_steps:
                    nav_label = navigation_steps[-1].get("name")
                else:
                    nav_label = "home"
                
                filename_base = self._detect_page_type(snapshot_text, nav_label)
                
                # Check if we're still on the same page (but don't skip - still need to try different elements)
                is_same_page = (previous_page_type == filename_base and step > 1)
                if is_same_page:
                    same_page_count += 1
                    print(f"\n⚠️  Step {step}: Still on '{filename_base}' (retry {same_page_count}/{max_same_page_retries})...")
                    if same_page_count >= max_same_page_retries:
                        error_log = f"Stuck on '{filename_base}' after {max_same_page_retries} retries"
                        print(f"❌ {error_log}")
                        break
                else:
                    same_page_count = 0
                
                previous_page_type = filename_base
                
                # Check if page already exists
                snapshot_path = f"{self.snapshots_dir}/{filename_base}.md"
                locators_path = f"{self.locators_dir}/{filename_base}.json"
                
                # Always parse current snapshot for fresh locators (don't reuse old cached data)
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
                
                # Only skip saving if page exists AND not forcing regeneration AND not stuck
                if not force_regenerate and os.path.exists(snapshot_path) and not is_same_page:
                    print(f"\n📄 Step {step}: Page '{filename_base}' already saved, using fresh snapshot for navigation...")
                else:
                    # Save snapshot if it's new, regenerating, or we're stuck on same page
                    action_text = "Regenerating" if force_regenerate else ("Retrying on" if is_same_page else "Capturing new")
                    print(f"\n📄 Step {step}: {action_text} page '{filename_base}'")
                    with open(snapshot_path, "w") as f:
                        f.write(snapshot_text)

                    with open(locators_path, "w") as f:
                        json.dump(locators_data, f, indent=2)

                decision = self._ask_llm_navigation(
                    user_story=user_story,
                    locators=locators_data,
                    navigation_history=navigation_steps,
                    snapshot_text=snapshot_text,
                    current_page_type=filename_base
                )
                
                print(f"🤖 LLM Decision: {decision.get('action')} - {decision.get('reason', '')}")

                if decision["action"] == "done":
                    print(f"✓ Exploration complete: {decision.get('reason')}")
                    break

                if decision["action"] != "navigate":
                    error_log = decision.get("reason")
                    print(f"⚠ Stopped: {error_log}")
                    break

                element_name = decision.get("element_name")
                match = next(
                    (l for l in locators_data if l["name"].lower() == element_name.lower()),
                    None
                )

                if not match:
                    print(f"❌ Element not found: '{element_name}'")
                    print(f"Available elements: {[l['name'] for l in locators_data[:20]]}")
                    error_log = f"Element '{element_name}' not found in locators"
                    break

                # Prevent clicking same element twice (loop detection)
                if element_name in recent_clicks:
                    print(f"⚠ Loop detected: '{element_name}' already clicked. Stopping navigation.")
                    error_log = f"Attempted to click '{element_name}' again - potential navigation loop"
                    break
                
                recent_clicks.append(element_name)
                print(f"👆 Clicking: {match['name']}")

                mcp.call_tool("browser_click", {
                    "element": match["name"],
                    "ref": match["ref"],
                    "intent": f"Navigate via {match['name']}"
                })
                
                # Wait for page to load/change after clicking
                time.sleep(3)
                
                # Capture the resulting page after click
                post_click_snapshot = mcp.call_tool("browser_snapshot", {})
                post_click_text = self._extract_text(post_click_snapshot)
                resulting_page_type = self._detect_page_type(post_click_text, match["name"])
                
                # Only add to navigation_steps if not a duplicate by name
                if not any(step.get("name") == match["name"] for step in navigation_steps):
                    nav_step = match.copy()
                    nav_step["resulting_page"] = resulting_page_type
                    navigation_steps.append(nav_step)
                    print(f"  → Landed on page: {resulting_page_type}")

            # --- Final snapshot
            final_snapshot = mcp.call_tool("browser_snapshot", {})
            final_text = self._extract_text(final_snapshot)

            # Detect final page type
            if navigation_steps:
                final_nav_label = navigation_steps[-1].get("name")
            else:
                final_nav_label = None
            
            final_page_type = self._detect_page_type(final_text, final_nav_label)
            print(f"\n📄 Final page detected as: {final_page_type}")

            final_snapshot_file = f"{self.snapshots_dir}/{final_page_type}.md"
            with open(final_snapshot_file, "w") as f:
                f.write(final_text)

            final_locators = parse_snapshot(final_text)
            final_locators_data = [
                {
                    "element_type": loc.element_type,
                    "name": loc.name,
                    "ref": loc.ref,
                    "locator": loc.get_best_locator()
                }
                for loc in final_locators
                if loc.name
            ]

            final_locators_file = f"{self.locators_dir}/{final_page_type}.json"
            with open(final_locators_file, "w") as f:
                json.dump(final_locators_data, f, indent=2)

            # --- Save flow
            with open(flow_file, "w") as f:
                json.dump({
                    "user_story": user_story,
                    "home_url": home_url,
                    "navigation_steps": navigation_steps,
                    "final_page": {
                        "snapshot": final_snapshot_file,
                        "locators": final_locators_file
                    }
                }, f, indent=2)

        finally:
            mcp.close()

        # Collect all discovered pages from navigation
        discovered_pages = []
        for i, step in enumerate(navigation_steps):
            page_info = {
                "step": i + 1,
                "element": step.get("name"),
                "element_type": step.get("element_type"),
                "page_type": step.get("page_type", "unknown")
            }
            discovered_pages.append(page_info)
        
        print(f"\n✅ Exploration Complete!")
        print(f"   - Navigation steps: {len(navigation_steps)}")
        print(f"   - Pages discovered: {len(discovered_pages) + 1}")
        print(f"   - Final page: {final_snapshot_file}")
        if error_log:
            print(f"   - Note: {error_log}")
        
        return {
            "navigation_steps": navigation_steps,
            "discovered_pages": discovered_pages,
            "final_snapshot_file": final_snapshot_file,
            "final_locators_file": final_locators_file,
            "flow_file": flow_file,
            "error": error_log
        }

    # -------------------------
    # Helpers
    # -------------------------

    def _extract_text(self, result) -> str:
        if isinstance(result, dict) and "content" in result:
            return "\n".join(
                item.get("text", "")
                for item in result["content"]
                if item.get("type") == "text"
            )
        return str(result)

    def _ask_llm_navigation(
        self,
        user_story: str,
        locators: List[Dict],
        navigation_history: List[Dict],
        snapshot_text: str,
        current_page_type: str = "unknown"
    ) -> Dict:
        elements_text = "\n".join(
            f"- {l['element_type']}: \"{l['name']}\""
            for l in locators[:150]
        )

        history_text = "\n".join(
            f"{i+1}. {h['element_type']} \"{h['name']}\""
            for i, h in enumerate(navigation_history)
        ) or "(Start)"

        preview = "\n".join(snapshot_text.split("\n")[:25])
        
        # Detect if we're on a form page (indicates we might be done navigating)
        has_form_inputs = any(loc['element_type'] in ['textbox', 'combobox', 'checkbox'] for loc in locators)
        has_action_buttons = any(loc['element_type'] == 'button' and any(word in loc['name'].lower() for word in ['save', 'submit', 'create', 'update']) for loc in locators)
        is_form_page = '_create_form' in current_page_type or '_edit_form' in current_page_type or '_form' in current_page_type
        
        page_context = ""
        if is_form_page and has_form_inputs and has_action_buttons:
            page_context = "\nNOTE: Current page appears to be a form with input fields and action buttons."

        prompt = f"""
Return ONLY valid JSON.

USER STORY:
{user_story}

NAVIGATION HISTORY:
{history_text}

CURRENT PAGE TYPE: {current_page_type}{page_context}

CURRENT PAGE PREVIEW:
{preview}

AVAILABLE ELEMENTS:
{elements_text}

YOUR TASK:
You are navigating to find the page where the user story action can be performed. Continue navigating until you reach a page with the actual form/interface for the action.

DECISION LOGIC:
1. Identify the PRIMARY action in the user story (e.g., "create account", "view leads")
2. Check if current page has:
   - Input fields specifically for that action (textboxes, dropdowns, etc.)
   - Action buttons to complete that action (Save, Submit, Create)
3. Mark "done" ONLY if BOTH conditions above are met
4. Otherwise, look for navigation elements that lead closer to the target:
   - Entity links (Accounts, Contacts, Leads, Opportunities)
   - Action buttons (New, Edit, Create)
5. AVOID these elements: Back, Cancel, Close, Help, Settings, Search, heading links
6. If no relevant navigation option exists, mark "stuck"

EXAMPLES:
- User story: "create account" + Current page: home → Navigate to "Accounts"
- User story: "create account" + Current page: accounts_list → Navigate to "New" button
- User story: "create account" + Current page: account_create_form (has fields + Save button) → "done"

RETURN ONE OF:
{{"action": "navigate", "element_name": "<exact element name from list>", "reason": "<why this gets closer to goal>"}}
{{"action": "done", "reason": "<confirm page has input fields AND action buttons for the user story>"}}
{{"action": "stuck", "reason": "<why cannot find relevant navigation>"}}
"""

        response = self.llm.invoke([HumanMessage(content=prompt)])
        content = response.content.strip()

        if content.startswith("```"):
            content = content.split("```")[1]

        return json.loads(content)