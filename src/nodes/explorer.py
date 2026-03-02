"""
GENERIC SIMPLE EXPLORER NODE
Fully application-agnostic UI discovery agent as a LangGraph node.

- Uses planner_setup_page
- Handles LLM formatting variations
- Normalizes element matching
- Prevents infinite loops
- No business logic assumptions
"""

import os
import json
import time
import hashlib
from typing import Dict, List, Optional, Any
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage
from src.utils.mcp_playwright_test_client import MCPSession
from src.utils.snapshot_converter import parse_snapshot
from src.core.workflow_state import WorkflowState

load_dotenv()


class _SimpleExplorerHelper:
    def _generate_page_name(self, page_summary: str, page_url: str, page_type: str, entity: str) -> str:
        """Generate a semantic page name from summary, URL, type, and entity"""
        # Prefer entity and page type
        if entity and page_type:
            base = f"{entity.capitalize()}{page_type.capitalize()}Page"
        else:
            base = "GenericPage"
        # Add context from summary or URL
        if page_summary:
            summary = page_summary.split('|')[0].strip().replace(' ', '').replace('-', '').replace(':', '')
            base = f"{summary}{page_type.capitalize()}Page"
        elif page_url:
            url_part = page_url.split('/')[-1].split('?')[0].replace('-', '').replace('_', '').capitalize()
            base = f"{url_part}{page_type.capitalize()}Page"
        return base

    def __init__(self, model: str = "gpt-4o-mini", temperature: float = 0.3):
        self.llm = ChatOpenAI(model=model, temperature=temperature)

        self.snapshots_dir = "output/snapshots"
        self.locators_dir = "output/locators"

        os.makedirs(self.snapshots_dir, exist_ok=True)
        os.makedirs(self.locators_dir, exist_ok=True)

    # ==========================================================
    # PUBLIC ENTRY
    # ==========================================================

    def explore_application(
        self,
        home_url: str,
        seed_file_path: str,
        user_story: str = "",
        max_steps: int = 15,
        force_regenerate: bool = False  # 👈 add this
    ) -> Dict:

        print("\n" + "=" * 60)
        print("SIMPLE EXPLORER - UI DISCOVERY")
        print("=" * 60 + "\n")

        mcp = MCPSession()

        navigation_history = []
        visited_pages = set()
        pages_data = []  # Store actual page information
        recent_actions = []  # Track last N actions to detect loops
        target_entity = self._extract_target_entity(user_story)
        
        print(f"🎯 Target entity: '{target_entity}'")

        try:
            # ---------------------------
            # Planner setup
            # ---------------------------
            print("🧠 Setting up planner page...")
            # Set BASE_URL environment variable for seed file
            os.environ['BASE_URL'] = home_url
            
            mcp.call_tool("planner_setup_page", {
                "plan": "Generic UI exploration",
                "seedFile": seed_file_path
            })

            # ---------------------------
            # Navigate to home
            # ---------------------------
            print("🌐 Opening home URL...")
            mcp.call_tool("browser_navigate", {
                "url": home_url,
                "intent": "Navigate to application home"
            })

            time.sleep(2)

            for step in range(1, max_steps + 1):

                print(f"\n📄 Step {step}")

                snapshot = mcp.call_tool("browser_snapshot", {})
                snapshot_text = self._extract_text(snapshot)

                if not snapshot_text.strip():
                    print("⚠ Empty snapshot. Stopping.")
                    break

                # Page context
                page_summary = self._get_page_summary(snapshot_text)

                page_url = ""
                for line in snapshot_text.split('\n')[:30]:
                    if 'page url:' in line.lower():
                        page_url = line.split(':', 1)[1].strip()
                        break

                # Classify page type
                page_type = self._classify_page(snapshot_text)
                # Generate semantic page name
                semantic_page_name = self._generate_page_name(page_summary, page_url, page_type, target_entity)
                print(f"📍 {page_summary} | Type: {page_type} | Name: {semantic_page_name}")

                # Page fingerprint (loop prevention)
                page_hash = hashlib.md5(snapshot_text.encode()).hexdigest()
                visited_pages.add(page_hash)

                # Save snapshot
                snapshot_file = f"{self.snapshots_dir}/{semantic_page_name}.md"
                with open(snapshot_file, "w") as f:
                    f.write(snapshot_text)

                # Extract locators
                raw_locators = parse_snapshot(snapshot_text)

                locators_data = []
                for loc in raw_locators:
                    if not loc.name:
                        continue

                    locators_data.append({
                        "element_type": loc.element_type,
                        "name": loc.name.strip(),
                        "ref": loc.ref,
                        "locator": loc.get_best_locator()
                    })

                if not locators_data:
                    print("⚠ No interactable elements found.")
                    break

                # Save locators
                locators_file = f"{self.locators_dir}/{semantic_page_name}.json"
                with open(locators_file, "w") as f:
                    json.dump(locators_data, f, indent=2)
                
                # Store page data for page modeler (after files are created)
                pages_data.append({
                    "page_name": semantic_page_name,
                    "snapshot_file": snapshot_file,
                    "locators_file": locators_file,
                    "page_type": page_type,
                    "page_summary": page_summary
                })

                # ---------------------------
                # LLM decision
                # ---------------------------
                decision = self._ask_llm_navigation(
                    user_story=user_story,
                    locators=locators_data,
                    navigation_history=navigation_history,
                    page_summary=page_summary,
                    page_type=page_type,
                    target_entity=target_entity,
                    recent_actions=recent_actions[-3:]  # Last 3 actions
                )

                print(f"🤖 LLM Decision: {decision}")

                if decision["action"] == "done":
                    print("✅ Exploration complete.")
                    break

                if decision["action"] != "navigate":
                    print("⚠ Stopping:", decision.get("reason"))
                    break

                target_name = decision.get("element_name", "")

                match = self._resolve_element(target_name, locators_data)

                if not match:
                    print(f"❌ Element not found: '{target_name}'")
                    print("Available elements:",
                          [l["name"] for l in locators_data])
                    break

                # Check for action loop (same element clicked recently)
                action_key = match["name"].lower()
                recent_actions.append(action_key)
                
                # If last 3 actions are identical, we're stuck
                if len(recent_actions) >= 3 and len(set(recent_actions[-3:])) == 1:
                    print("🛑 Same action repeated 3 times. Breaking loop.")
                    break

                print(f"👆 Clicking: {match['name']}")

                mcp.call_tool("browser_click", {
                    "element": match["name"],
                    "ref": match["ref"],
                    "intent": f"Explore via {match['name']}"
                })

                navigation_history.append(match)

                time.sleep(2)

        finally:
            mcp.close()

        # Save navigation flow to file
        flow_file = "output/snapshots/navigation_flow.json"
        os.makedirs(os.path.dirname(flow_file), exist_ok=True)
        
        with open(flow_file, "w") as f:
            json.dump({
                "navigation_steps": navigation_history,
                "pages": pages_data,
                "pages_discovered": len(visited_pages)
            }, f, indent=2)

        print("\n✅ Exploration Complete")
        print(f"   - Navigation steps: {len(navigation_history)}")
        print(f"   - Pages discovered: {len(visited_pages)}")
        print(f"   - Flow saved to: {flow_file}")
        print("=" * 60 + "\n")

        return {
            "navigation_steps": navigation_history,
            "discovered_pages": pages_data,
            "pages_discovered": len(visited_pages),
            "flow_file": flow_file
        }

    def _extract_target_entity(self, user_story: str) -> str:
        """Extract main entity/resource from user story"""
        import re
        from collections import Counter
        story_lower = user_story.lower()
        
        # Patterns with word boundaries to avoid partial matches
        patterns = [
            r'\bcreate\s+(?:a|an)\s+new\s+(\w+)',
            r'\bcreate\s+(?:a|an)\s+(\w+)',
            r'\bnew\s+(\w+)',
            r'\badd\s+(?:a|an)\s+new\s+(\w+)',
            r'\badd\s+(?:a|an)\s+(\w+)',
            r'\bedit\s+(?:a|an)\s+(\w+)',
            r'\bupdate\s+(?:a|an)\s+(\w+)',
            r'\bview\s+(?:a|an)\s+(\w+)',
            r'\bmanage\s+(\w+)',
            r'\bqualify\s+(\w+)',
        ]
        
        # Filter words to exclude
        exclude = ['a', 'an', 'the', 'new', 'my', 'their', 'with', 'valid', 'and', 'or', 'be', 'is', 'are', 'was', 'were', 'have', 'has']
        
        # Collect all potential entities
        candidates = []
        for pattern in patterns:
            matches = re.findall(pattern, story_lower)
            for match in matches:
                if match not in exclude and len(match) > 2:  # At least 3 chars
                    candidates.append(match)
        
        # Return most common entity (likely the main one)
        if candidates:
            most_common = Counter(candidates).most_common(1)[0][0]
            return most_common
        
        return "item"

    def _classify_page(self, snapshot_text: str) -> str:
        text_lower = snapshot_text.lower()

        input_count = text_lower.count("textbox")
        button_count = text_lower.count("button")
        table_count = text_lower.count("table")

        if input_count >= 3:
            return "form"

        if table_count >= 1:
            return "list"

        return "navigation"
    
    def _get_page_summary(self, snapshot_text: str) -> str:
        """Extract key info from snapshot for context"""
        lines = snapshot_text.split('\n')[:30]  # First 30 lines
        
        # Extract page title
        title = ""
        for line in lines:
            if 'page title:' in line.lower():
                title = line.split(':', 1)[1].strip()[:50]
                break
        
        # Extract main headings
        headings = []
        for line in lines:
            if 'heading' in line.lower() and '"' in line:
                try:
                    heading = line.split('"')[1][:30]
                    if heading and heading not in headings:
                        headings.append(heading)
                except:
                    pass
        
        summary = f"Page: {title if title else 'Unknown'}"
        if headings:
            summary += f" | Headings: {', '.join(headings[:3])}"
        
        return summary

    # ==========================================================
    # LLM DECISION
    # ==========================================================

    def _ask_llm_navigation(
        self,
        user_story: str,
        locators: List[Dict],
        navigation_history: List[Dict],
        page_summary: str = "",
        page_type: str = "unknown",
        target_entity: str = "item",
        recent_actions: Optional[List[str]] = None
    ) -> Dict:

        elements_text = "\n".join(
            f"- \"{l['name']}\" ({l['element_type']})"
            for l in locators[:150]
        )

        history_text = "\n".join(
            f"{i+1}. \"{h['name']}\""
            for i, h in enumerate(navigation_history)
        ) or "(none)"
        
        recent_text = ", ".join(recent_actions) if recent_actions else "none"

        prompt = f"""
Return ONLY valid JSON.

USER STORY: {user_story}

TARGET ENTITY: {target_entity}

CURRENT PAGE: {page_summary}
PAGE TYPE: {page_type}

RECENT ACTIONS: {recent_text}
(Avoid repeating these)

NAVIGATION HISTORY:
{history_text}

AVAILABLE ELEMENTS:
{elements_text}

TASK: Navigate to reach a page related to "{target_entity}" where the user story action can be performed.

NAVIGATION STRATEGY:
1. If PAGE TYPE is "navigation" and you don't see "{target_entity}" in the page:
   - Look for menu/tab/link containing "{target_entity}" or related terms
   - Click that to get to {target_entity} area

2. If PAGE TYPE is "list" and page is about "{target_entity}":
   - Look for action buttons: "New", "Create", "Add"
   - Click to open form

3. If PAGE TYPE is "form" and page is for "{target_entity}":
   - Verify it has input fields and save/submit button
   - Mark as "done"

4. If stuck or see wrong entity form:
   - Mark as "stuck"

RULES:
- Do NOT click same element repeatedly (check RECENT ACTIONS)
- Avoid: logout, delete, settings, help, back
- Return exact element name without type prefix

Return ONE of:
{{"action":"navigate","element_name":"exact name","reason":"why"}}
{{"action":"done","reason":"reached goal"}}
{{"action":"stuck","reason":"why"}}
"""

        response = self.llm.invoke([HumanMessage(content=prompt)])
        content = response.content if isinstance(response.content, str) else str(response.content)
        content = content.strip()

        if content.startswith("```"):
            content = content.split("```")[1]

        try:
            return json.loads(content)
        except Exception:
            return {"action": "stuck", "reason": "Invalid JSON from LLM"}

    # ==========================================================
    # ROBUST ELEMENT MATCHING
    # ==========================================================

    def _normalize(self, text: str) -> str:
        return (
            text.lower()
            .replace("link:", "")
            .replace("button:", "")
            .replace('"', "")
            .replace("'", "")
            .strip()
        )

    def _resolve_element(self, target_name: str, locators: List[Dict]):

        target_norm = self._normalize(target_name)

        # Exact match
        for loc in locators:
            if self._normalize(loc["name"]) == target_norm:
                return loc

        # Containment fallback
        for loc in locators:
            if target_norm in self._normalize(loc["name"]):
                return loc

        return None

    # ==========================================================
    # SAFE TEXT EXTRACTION
    # ==========================================================

    def _extract_text(self, result) -> str:
        if isinstance(result, dict) and "content" in result:
            return "\n".join(
                item.get("text", "")
                for item in result["content"]
                if item.get("type") == "text"
            )
        return str(result)


# ==========================================================
# LANGGRAPH NODE FUNCTION
# ==========================================================

def explorer_node(state: WorkflowState) -> Dict[str, Any]:
    """
    Explorer node: Discovers UI pages and navigation flow.
    
    Reads from state:
    - user_story
    - application_url
    - seed_file_path
    
    Writes to state:
    - navigation_steps
    - flow_file
    - discovered_pages
    - current_step
    - errors (if any)
    """
    print("\n" + "="*60)
    print("🔍 EXPLORER NODE - Discovering Application Structure")
    print("="*60 + "\n")
    
    try:
        # Extract inputs from state
        user_story = state.get('user_story', '')
        application_url = state.get('application_url', '')
        seed_file_path = state.get('seed_file_path', 'tests/seed.spec.ts')
        
        # Validate inputs
        if not user_story or not application_url:
            return {
                **state,
                "errors": state.get("errors", []) + ["Missing user_story or application_url"],
                "current_step": "explorer_failed"
            }
        
        # Initialize and run explorer
        explorer = _SimpleExplorerHelper()
        result = explorer.explore_application(
            user_story=user_story,
            seed_file_path=seed_file_path,
            home_url=application_url
        )
        
        # Update state with results
        return {
            **state,
            "navigation_steps": result.get('navigation_steps', []),
            "flow_file": result.get('flow_file', ''),
            "discovered_pages": result.get('discovered_pages', []),
            "current_step": "page_modeling",
            "errors": state.get("errors", [])
        }
        
    except Exception as e:
        print(f"\n❌ Explorer node error: {e}")
        import traceback
        traceback.print_exc()
        
        return {
            **state,
            "errors": state.get("errors", []) + [f"Explorer failed: {str(e)}"],
            "current_step": "explorer_failed"
        }
