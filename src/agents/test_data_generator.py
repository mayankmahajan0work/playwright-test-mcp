"""
Test Data Generator Agent
Generates structured, reusable test data based on parsed test scenarios
"""

import os
import re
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


        import random
        import string
        def fake_value(placeholder):
          # Simple fake value generator based on placeholder
          if 'name' in placeholder:
            if 'special' in placeholder:
              return 'Acme@#&*!'
            return 'Test ' + placeholder.replace('_', ' ').title()
          if 'website' in placeholder:
            return 'www.example.com'
          if 'type' in placeholder:
            return 'Customer'
          if 'description' in placeholder:
            return 'Test description'
          if 'phone' in placeholder:
            if 'invalid' in placeholder:
              return 'invalid_phone'
            return '1234567890'
          if 'billing' in placeholder:
            return '123 Main St'
          if 'country' in placeholder:
            return 'USA'
          if 'zip' in placeholder:
            return '12345'
          return 'TestValue'

        for scenario in parsed_scenarios:
          scenario_id = scenario["id"]
          scenario_name = scenario["scenario_name"]
          steps = scenario.get("steps", [])
          expected = scenario.get("expected_results", [])

          print(f"Generating data: {scenario_name}")

          # Extract all placeholders from steps
          placeholders = set()
          for step in steps:
            matches = re.findall(r'<([^>]+)>', step)
            for m in matches:
              placeholders.add(m)

          # Generate valid, invalid, and edge data
          valid_data = {ph: fake_value(ph) for ph in placeholders}
          invalid_data = {ph: '' if 'invalid' not in ph else fake_value(ph) for ph in placeholders}
          # For edge, use short/long/special values
          edge_data = {ph: ('A' if 'name' in ph else '99999') for ph in placeholders}

          scenario_data = {
            'valid': {
              'description': 'Valid data for successful scenario execution',
              'data': valid_data
            },
            'invalid': {
              'description': 'Invalid data to test validation',
              'data': invalid_data
            },
            'edge': {
              'description': 'Edge case values',
              'data': edge_data
            }
          }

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