import re
from typing import List, Dict
from langchain_core.output_parsers import PydanticOutputParser
from pydantic import BaseModel

class Scenario(BaseModel):
    id: str
    scenario_name: str
    steps: List[str]
    expected_results: List[str]

parser = PydanticOutputParser(pydantic_object=Scenario)

def _parse_scenarios_from_markdown(markdown_text: str) -> List[Dict]:
    scenarios = []
    # Split markdown into scenario blocks at each '####'
    blocks = re.split(r'(?=^####)', markdown_text, flags=re.MULTILINE)
    for block in blocks:
        block = block.strip()
        if not block or not block.startswith('####'):
            continue
        lines = block.splitlines()
        header = lines[0].replace('####', '').strip() if lines else ''
        # Extract scenario ID from header (e.g., "1.1. Create..." -> "scenario_1_1")
        id_match = re.match(r'^(\d+\.\d+)\.\s+(.+)$', header)
        if id_match:
            raw_id = id_match.group(1).replace('.', '_')  # "1.1" -> "1_1"
            scenario_id = f"scenario_{raw_id}"
            scenario_name = id_match.group(2).strip()
        else:
            scenario_id = f"scenario_{len(scenarios) + 1}"
            scenario_name = header if header else f'Unnamed Scenario {len(scenarios) + 1}'
        steps = []
        expected_results = []
        in_steps = False
        in_expected = False
        for line in lines:
            if line.strip().startswith('**Steps:**'):
                in_steps = True
                in_expected = False
                continue
            # Handle both singular and plural for backward compatibility
            if line.strip().startswith('**Expected Result:**') or line.strip().startswith('**Expected Results:**'):
                in_steps = False
                in_expected = True
                # If it's singular format (**Expected Result:**), grab the text directly on the same line
                if line.strip().startswith('**Expected Result:**'):
                    result_text = line.strip().replace('**Expected Result:**', '').strip()
                    if result_text:
                        expected_results.append(result_text)
                continue
            if in_steps:
                m = re.match(r'\d+\.\s+(.*)', line.strip())
                if m:
                    steps.append(m.group(1))
            if in_expected:
                # Handle both bulleted lists (-) and direct text
                # Skip dividers and empty lines
                if line.strip() in ['---', '===', '']:
                    in_expected = False
                    continue
                m = re.match(r'-\s+(.*)', line.strip())
                if m:
                    expected_results.append(m.group(1))
                elif line.strip() and not line.strip().startswith('**') and not line.strip().startswith('#'):
                    # If it's non-empty text and not a markdown header/divider, treat it as expected result
                    expected_results.append(line.strip())
        # Use Pydantic validation for each scenario
        scenario_obj = Scenario(
            id=scenario_id,
            scenario_name=scenario_name,
            steps=steps,
            expected_results=expected_results
        )
        scenarios.append(scenario_obj.dict())
    return scenarios