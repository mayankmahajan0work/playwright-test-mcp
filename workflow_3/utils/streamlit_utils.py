import re
from typing import List, Dict

def _parse_scenarios_from_markdown(markdown_text: str) -> List[Dict]:
    scenarios = []
    lines = markdown_text.split("\n")

    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith("####"):
            header = line.lstrip("#").strip()
            
            # Extract scenario ID from header (e.g., "1.1. Create..." -> "scenario_1_1")
            id_match = re.match(r'^(\d+\.\d+)\.\s+(.+)$', header)
            if id_match:
                raw_id = id_match.group(1).replace('.', '_')  # "1.1" -> "1_1"
                scenario_id = f"scenario_{raw_id}"  # "scenario_1_1" (valid TS variable name)
                scenario_name = id_match.group(2).strip()
            else:
                # Fallback if format doesn't match
                scenario_id = f"scenario_{len(scenarios) + 1}"
                scenario_name = header
            
            scenario = {
                "id": scenario_id,
                "scenario_name": scenario_name,
                "suite_name": "Test Suite",
                "file_path": f"tests/{scenario_id}.spec.ts",  # Will be overwritten if **File:** found
                "steps": [],
                "expected_results": []
            }
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("####"):
                step_line = lines[i].strip()
                
                # Extract file path from **File:** line
                if step_line.startswith("**File:**"):
                    file_path = step_line.replace("**File:**", "").strip()
                    scenario["file_path"] = file_path
                    i += 1
                    continue
                
                if step_line.startswith("**Steps:**"):
                    i += 1
                    while i < len(lines) and not lines[i].strip().startswith("**Expected Result"):
                        if lines[i].strip():
                            scenario["steps"].append(lines[i].strip())
                        i += 1
                if step_line.startswith("**Expected Result"):
                    i += 1
                    while i < len(lines) and lines[i].strip():
                        scenario["expected_results"].append(lines[i].strip())
                        i += 1
                i += 1
            scenarios.append(scenario)
        else:
            i += 1
    return scenarios