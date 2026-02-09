"""
Test Data Generator Agent
Generates structured, reusable test data based on parsed test scenarios
"""

import os
from typing import Dict, List
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage
from dotenv import load_dotenv

load_dotenv()


class TestDataGenerator:
    """
    Test Data Generator Agent:
    - Reads parsed_scenarios from Planner
    - Generates scenario-specific test data
    - Outputs strongly structured TS data files
    """

    def __init__(self, model: str = "gpt-4o-mini", temperature: float = 0.3):
        self.llm = ChatOpenAI(model=model, temperature=temperature)
        self.output_dir = "output/test_data"
        os.makedirs(self.output_dir, exist_ok=True)

    def generate_test_data(
        self,
        parsed_scenarios: List[Dict],
        user_story: str,
        page_models: Dict = None
    ) -> Dict:
        """
        Generate test data per scenario using actual page model fields
        """

        print("\n" + "=" * 60)
        print("TEST DATA GENERATOR")
        print("=" * 60 + "\n")

        all_test_data = {}
        data_files = {}

        # Extract input fields from page models
        available_fields = []
        if page_models:
            for page_name, page_model in page_models.items():
                locators = page_model.get("locators", {})
                for method_name, loc_info in locators.items():
                    element_type = loc_info.get("element_type", "")
                    field_name = loc_info.get("name", "")
                    if element_type in ["textbox", "combobox"]:
                        available_fields.append({
                            "method": method_name,
                            "name": field_name,
                            "type": element_type
                        })

        fields_text = "\n".join(
            f"- {f['name']} (method: {f['method']}, type: {f['type']})"
            for f in available_fields
        ) if available_fields else "No input fields detected"

        for scenario in parsed_scenarios:
            scenario_id = scenario["id"]
            scenario_name = scenario["scenario_name"]
            steps = scenario.get("steps", [])
            expected = scenario.get("expected_results", [])

            print(f"Generating data: {scenario_name}")

            prompt = f"""You are a QA Test Data Generator.

USER STORY:
{user_story}

SCENARIO:
{scenario_name}

STEPS:
{chr(10).join(steps)}

EXPECTED RESULTS:
{chr(10).join(expected)}

AVAILABLE INPUT FIELDS FROM PAGE OBJECTS:
{fields_text}

RULES:
1. Determine PRIMARY OPERATION from scenario name and steps:
   - Look at scenario name: "Update...", "Edit...", "Delete...", "Search...", "Create..."
   - The PRIMARY operation is what's being TESTED, not setup steps
   
2. Operation types and data to generate:
   
   a) CREATE scenarios (name includes "Create", "Add", "New"):
      - Generate ALL fields needed to create the record
      - Include mandatory + common optional fields
      - Example: firstName, lastName, company, email, phone
   
   b) UPDATE/EDIT scenarios (name includes "Update", "Edit", "Modify"):
      - Analyze steps to find what fields are ACTUALLY FILLED
      - If steps create a record first (setup), extract ONLY those creation fields
      - Then extract ONLY the field(s) being updated/changed
      - Example for "Update Lead Status": 
        * If setup creates lead with firstName, lastName, company → include those
        * If update changes leadStatus → include leadStatus
        * Result: {{firstName, lastName, company, leadStatus}}
      - DO NOT include ALL available fields, ONLY what's used in steps
   
   c) SEARCH scenarios:
      - Generate ONLY search criteria fields
   
   d) DELETE scenarios:
      - Generate ONLY identifier fields

3. Parse steps carefully to extract placeholder names:
   - Step: Fill "First Name" with <first_name> → include firstName
   - Step: Fill "Company" with <company> → include company
   - Step: Select "Lead Status" <lead_status> → include leadStatus
   - ONLY include fields that appear in the steps

4. For scenarios with multiple record creation (like 2 leads):
   - Use numbered suffixes: firstName, firstName_2, lastName, lastName_2
   - Match the placeholders from steps exactly

5. Use exact field method names (camelCase) from available fields as keys
6. Use realistic but fake values
7. Return STRICT JSON only

EXAMPLES:

CREATE scenario - fill new form with many fields:
{{
  "valid": {{"data": {{"firstName": "John", "lastName": "Doe", "company": "Acme", "email": "john@test.com"}}}},
  "invalid": {{"data": {{"firstName": "", "lastName": ""}}}},
  "edge": {{"data": {{"firstName": "A", "lastName": "VeryLongName"}}}}
}}

UPDATE scenario - change one field on existing record:
{{
  "valid": {{"data": {{"leadName": "John Doe", "leadStatus": "Qualified"}}}},
  "invalid": {{"data": {{"leadName": "John Doe", "leadStatus": "InvalidStatus"}}}},
  "edge": {{"data": {{"leadName": "Long Name", "leadStatus": "Qualified"}}}}
}}

OUTPUT FORMAT:
{{
  "valid": {{
    "description": "Valid data for successful scenario execution",
    "data": {{
      "firstName": "John",
      "lastName": "Doe",
      "email": "john.doe@example.com"
    }}
  }},
  "invalid": {{
    "description": "Invalid data to test validation",
    "data": {{
      "firstName": "",
      "email": "invalid-email"
    }}
  }},
  "edge": {{
    "description": "Edge case values",
    "data": {{
      "firstName": "A",
      "lastName": "VeryLongLastNameThatExceedsNormalLimits"
    }}
  }}
}}
"""

            response = self.llm.invoke([HumanMessage(content=prompt)])
            content = response.content.strip()

            # Strip markdown if needed
            if content.startswith("```"):
                content = content.split("```")[1]
                if content.startswith("json"):
                    content = content[4:]
                content = content.strip()

            try:
                import json
                scenario_data = json.loads(content) if content.startswith("{") else {}
            except Exception as e:
                print(f"⚠️ Failed to parse JSON for {scenario_id}: {e}")
                scenario_data = {}

            all_test_data[scenario_id] = scenario_data

            # Create TS file
            file_name = f"{scenario_id}.data.ts"
            file_path = os.path.join(self.output_dir, file_name)

            ts_content = self._to_typescript(scenario_id, scenario_data)

            with open(file_path, "w") as f:
                f.write(ts_content)

            data_files[file_path] = ts_content
            print(f"✓ Saved data: {file_path}\n")

        print("=" * 60)
        print("✅ TEST DATA GENERATION COMPLETE")
        print("=" * 60 + "\n")

        return {
            "test_data": all_test_data,
            "test_data_files": data_files
        }

    def _to_typescript(self, scenario_id: str, data: Dict) -> str:
        """
        Convert JSON data to TypeScript export
        """
        def format_block(block):
            return "\n".join(
                f"    {k}: {repr(v)},"
                for k, v in block.items()
            )

        return f"""// Auto-generated test data for {scenario_id}

export const {scenario_id}Data = {{
  valid: {{
    description: "{data.get('valid', {}).get('description', '')}",
    data: {{
{format_block(data.get('valid', {}).get('data', {}))}
    }}
  }},
  invalid: {{
    description: "{data.get('invalid', {}).get('description', '')}",
    data: {{
{format_block(data.get('invalid', {}).get('data', {}))}
    }}
  }},
  edge: {{
    description: "{data.get('edge', {}).get('description', '')}",
    data: {{
{format_block(data.get('edge', {}).get('data', {}))}
    }}
  }}
}};
"""