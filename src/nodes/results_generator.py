"""Results Generator Agent Node - Intelligent Test Verification
Analyzes execution evidence against expected results to produce accurate pass/fail verdicts.
"""

import os
import json
import time
from typing import Dict, List, Optional, Any

from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage
from src.core.workflow_state import WorkflowState

from dotenv import load_dotenv

load_dotenv()


class _ResultsGeneratorHelper:
    """
    Analyzes test execution evidence and compares against expected results.
    
    Responsibilities:
    - Receive execution reports from TestExecutor (actions, snapshots, evidence)
    - Receive expected results from Planner (from test plan)
    - Perform intelligent semantic comparison
    - Generate detailed verification results with reasoning and confidence scores
    - Produce final pass/fail verdicts
    """

    def __init__(self, model: str = "gpt-4o", temperature: float = 0.2):
        self.llm = ChatOpenAI(model=model, temperature=temperature)
        self.results_dir = "output/results"
        os.makedirs(self.results_dir, exist_ok=True)

    def generate_results(
        self,
        execution_report: Dict,
        expected_results: List[str],
        test_plan_context: Optional[Dict] = None
    ) -> Dict:
        """
        Analyze execution report and generate verification results.
        
        Args:
            execution_report: Output from TestExecutor containing:
                - scenario_id
                - execution_trace (list of actions performed)
                - final_snapshot (path to final page state)
                - screenshots (list of screenshot paths)
                - execution_status (COMPLETED/ERROR)
            expected_results: List of expected outcomes from test plan
            test_plan_context: Optional additional context from test plan
        
        Returns:
            Dict with:
                - scenario_id
                - overall_verdict (PASS/FAIL/AMBIGUOUS/ERROR)
                - verifications (detailed list of each expected vs actual comparison)
                - confidence_score
                - summary
        """
        
        print("\n" + "=" * 60)
        print(f"RESULTS GENERATOR - {execution_report.get('scenario_id', 'Unknown')}")
        print("=" * 60)
        
        scenario_id = execution_report.get("scenario_id", "unknown")
        execution_status = execution_report.get("execution_status", "UNKNOWN")
        
        # Initialize result structure
        result = {
            "scenario_id": scenario_id,
            "overall_verdict": "ANALYZING",
            "verifications": [],
            "confidence_score": 0.0,
            "summary": "",
            "analysis_timestamp": time.time()
        }
        
        # If execution itself failed, mark as ERROR
        if execution_status == "ERROR":
            result["overall_verdict"] = "ERROR"
            result["summary"] = f"Execution failed: {execution_report.get('error', 'Unknown error')}"
            result["confidence_score"] = 1.0
            return result
        
        # Load final snapshot for analysis
        final_snapshot_path = execution_report.get("final_snapshot")
        final_snapshot_text = ""
        if final_snapshot_path and os.path.exists(final_snapshot_path):
            with open(final_snapshot_path, "r") as f:
                final_snapshot_text = f.read()
        
        # Analyze each expected result
        print(f"\n🔍 Analyzing {len(expected_results)} expected results...\n")
        
        for idx, expected in enumerate(expected_results, 1):
            print(f"[Verification {idx}/{len(expected_results)}] {expected}")
            
            verification = self._verify_expectation(
                expected=expected,
                execution_trace=execution_report.get("execution_trace", []),
                final_snapshot=final_snapshot_text,
                screenshots=execution_report.get("screenshots", []),
                scenario_id=scenario_id,
                verification_num=idx
            )
            
            result["verifications"].append(verification)
            
            # Print verification outcome
            outcome_symbol = {
                "PASS": "✓",
                "FAIL": "✗",
                "AMBIGUOUS": "?",
                "ERROR": "⚠"
            }.get(verification["outcome"], "?")
            
            print(f"  {outcome_symbol} {verification['outcome']} (confidence: {verification['confidence']:.2f})")
            print(f"     Reasoning: {verification['reasoning'][:100]}...")
        
        # Calculate overall verdict
        result = self._calculate_overall_verdict(result)
        
        # Save results
        result_path = os.path.join(self.results_dir, f"{scenario_id}_results.json")
        with open(result_path, "w") as f:
            json.dump(result, f, indent=2)
        
        print(f"\n📊 Overall Verdict: {result['overall_verdict']}")
        print(f"   Confidence: {result['confidence_score']:.2f}")
        print(f"   Results saved: {result_path}\n")
        
        return result

    def _verify_expectation(
        self,
        expected: str,
        execution_trace: List[Dict],
        final_snapshot: str,
        screenshots: List[str],
        scenario_id: str,
        verification_num: int
    ) -> Dict:
        """
        Perform intelligent verification of a single expected result.
        
        Uses LLM to semantically compare expected outcome with actual evidence.
        """
        
        verification = {
            "expected": expected,
            "actual": None,
            "outcome": "ANALYZING",
            "confidence": 0.0,
            "reasoning": "",
            "evidence": [],
            "error": None
        }
        
        try:
            # Build context from execution trace
            trace_summary = self._summarize_execution_trace(execution_trace)
            
            # Prepare prompt for LLM analysis
            prompt = f"""You are an expert test results analyzer for automated testing.

Your task: Determine if the expected test result was achieved based on the execution evidence.

**Expected Result:**
{expected}

**Execution Trace Summary:**
{trace_summary}

**Final Page State (last 4000 chars):**
{final_snapshot[-4000:] if final_snapshot else "(No snapshot available)"}

**Instructions:**
1. Act like a manual tester collecting proof for test execution reports
2. Search for EXACT PROOF in the page state:
   - Find the specific UI text/message that confirms the expected result
   - Quote the exact text you found (copy it verbatim from the snapshot)
   - Note the location (e.g., "in success toast", "in status field", "in list item")
   - If using screenshots, reference the screenshot path

3. For each expected result, extract concrete evidence:
   - **Success messages**: Quote the exact success/confirmation message text
   - **Status fields**: Quote "Status: New" or "Status: Qualified" with exact formatting
   - **Created records**: Quote the record title/name showing it exists
   - **Error messages**: If found, quote the exact error text

4. Return a JSON object with:
{{
  "outcome": "PASS" | "FAIL" | "AMBIGUOUS",
  "confidence": 0.0-1.0,
  "actual": "<exact text/value found in UI>",
  "reasoning": "<detailed explanation with specific location>",
  "evidence_items": [
    "Exact quote: 'Lead was created successfully'",
    "Location: Success toast message at top of page",
    "Exact quote: 'Status: New'",
    "Location: Status field in lead detail section"
  ],
  "proof_snippets": ["<direct text excerpts from snapshot showing the proof>"]
}}

**Important:**
- PASS: You found exact text/value matching expected result
- FAIL: You found contradictory evidence (error message, wrong value)
- AMBIGUOUS: Cannot find clear evidence either way
- Confidence 1.0 = exact match found, 0.5 = indirect/partial evidence, 0.0 = no evidence

**Be specific and quote actual UI text as proof!**

Return ONLY valid JSON, no markdown formatting."""

            response = self.llm.invoke([HumanMessage(content=prompt)])
            content = response.content.strip()
            
            # Clean JSON from markdown if present
            if content.startswith("```"):
                content = content.split("```")[1]
                if content.startswith("json"):
                    content = content[4:]
                content = content.strip()
            
            analysis = json.loads(content)
            
            # Extract proof snippets for display
            proof_snippets = analysis.get("proof_snippets", [])
            
            # Update verification with LLM analysis
            verification["outcome"] = analysis.get("outcome", "AMBIGUOUS")
            verification["confidence"] = float(analysis.get("confidence", 0.5))
            verification["actual"] = analysis.get("actual", "Unable to determine")
            verification["reasoning"] = analysis.get("reasoning", "No reasoning provided")
            verification["evidence"] = analysis.get("evidence_items", [])
            verification["proof_snippets"] = proof_snippets  # NEW: Exact text excerpts as proof
            
        except Exception as e:
            verification["outcome"] = "ERROR"
            verification["error"] = str(e)
            verification["reasoning"] = f"Analysis error: {str(e)}"
            verification["confidence"] = 0.0
        
        return verification

    def _summarize_execution_trace(self, execution_trace: List[Dict]) -> str:
        """Create a concise summary of execution steps."""
        if not execution_trace:
            return "(No execution trace available)"
        
        summary_lines = []
        for step in execution_trace:
            step_num = step.get("step", "?")
            action = step.get("action", "unknown")
            element = step.get("element", "")
            status = step.get("status", "unknown")
            
            summary_lines.append(f"Step {step_num}: {action} '{element}' → {status}")
        
        return "\n".join(summary_lines)

    def _calculate_overall_verdict(self, result: Dict) -> Dict:
        """
        Calculate overall verdict based on individual verifications.
        
        Logic:
        - All PASS → PASS
        - Any FAIL → FAIL
        - Any ERROR → ERROR
        - Any AMBIGUOUS → AMBIGUOUS
        """
        
        verifications = result["verifications"]
        
        if not verifications:
            result["overall_verdict"] = "ERROR"
            result["summary"] = "No verifications performed"
            result["confidence_score"] = 0.0
            return result
        
        # Count outcomes
        outcomes = [v["outcome"] for v in verifications]
        confidences = [v["confidence"] for v in verifications]
        
        fail_count = outcomes.count("FAIL")
        error_count = outcomes.count("ERROR")
        ambiguous_count = outcomes.count("AMBIGUOUS")
        pass_count = outcomes.count("PASS")
        
        # Determine overall verdict
        if error_count > 0:
            result["overall_verdict"] = "ERROR"
            result["summary"] = f"{error_count}/{len(verifications)} verification(s) encountered errors"
        elif fail_count > 0:
            result["overall_verdict"] = "FAIL"
            result["summary"] = f"{fail_count}/{len(verifications)} verification(s) failed"
        elif ambiguous_count > 0:
            result["overall_verdict"] = "AMBIGUOUS"
            result["summary"] = f"{ambiguous_count}/{len(verifications)} verification(s) ambiguous"
        else:
            result["overall_verdict"] = "PASS"
            result["summary"] = f"All {pass_count} verification(s) passed"
        
        # Calculate average confidence
        result["confidence_score"] = sum(confidences) / len(confidences) if confidences else 0.0
        
        return result

    def generate_batch_results(
        self,
        execution_reports: List[Dict],
        parsed_scenarios: List[Dict]
    ) -> Dict:
        """
        Generate results for multiple scenarios.
        
        Args:
            execution_reports: List of execution reports from TestExecutor
            parsed_scenarios: List of scenarios with expected_results from Planner
        
        Returns:
            Batch results summary with individual scenario results
        """
        
        print("\n" + "=" * 60)
        print(f"RESULTS GENERATOR - BATCH ANALYSIS ({len(execution_reports)} scenarios)")
        print("=" * 60 + "\n")
        
        batch_results = {
            "total": len(execution_reports),
            "passed": 0,
            "failed": 0,
            "ambiguous": 0,
            "error": 0,
            "scenarios": []
        }
        
        # Create scenario lookup map
        scenario_map = {s["id"]: s for s in parsed_scenarios}
        
        for report in execution_reports:
            scenario_id = report.get("scenario_id")
            scenario = scenario_map.get(scenario_id, {})
            expected_results = scenario.get("expected_results", [])
            
            # Generate results for this scenario
            result = self.generate_results(
                execution_report=report,
                expected_results=expected_results,
                test_plan_context=scenario
            )
            
            batch_results["scenarios"].append(result)
            
            # Update counters
            verdict = result["overall_verdict"]
            if verdict == "PASS":
                batch_results["passed"] += 1
            elif verdict == "FAIL":
                batch_results["failed"] += 1
            elif verdict == "AMBIGUOUS":
                batch_results["ambiguous"] += 1
            else:
                batch_results["error"] += 1
        
        # Save batch summary
        batch_summary_path = os.path.join(self.results_dir, "batch_results_summary.json")
        with open(batch_summary_path, "w") as f:
            json.dump(batch_results, f, indent=2)
        
        # Print summary
        print("\n" + "=" * 60)
        print("📊 BATCH RESULTS SUMMARY")
        print("=" * 60)
        print(f"Total:     {batch_results['total']}")
        print(f"✓ Passed:  {batch_results['passed']}")
        print(f"✗ Failed:  {batch_results['failed']}")
        print(f"? Ambiguous: {batch_results['ambiguous']}")
        print(f"⚠ Error:   {batch_results['error']}")
        print("=" * 60 + "\n")
        
        batch_results["summary_file"] = batch_summary_path
        
        return batch_results


# ==========================================================
# LANGGRAPH NODE FUNCTION
# ==========================================================

def results_generator_node(state: WorkflowState) -> Dict[str, Any]:
    """
    Results Generator node: Analyzes execution results against expectations.
    
    Reads from state:
    - execution_reports
    - parsed_scenarios
    
    Writes to state:
    - results_summary
    - current_step
    - errors (if any)
    """
    print("\n" + "="*60)
    print("📊 RESULTS GENERATOR NODE - Analyzing Test Results")
    print("="*60 + "\n")
    
    try:
        # Extract inputs from state
        execution_reports = state.get('execution_reports', [])
        parsed_scenarios = state.get('parsed_scenarios', [])
        
        # Validate inputs
        if not execution_reports:
            return {
                **state,
                "warnings": state.get("warnings", []) + ["No execution reports to analyze"],
                "results_summary": {},
                "current_step": "code_generation"
            }
        
        # Initialize and run results generator
        generator = _ResultsGeneratorHelper()
        results_summary = generator.generate_batch_results(
            execution_reports=execution_reports,
            parsed_scenarios=parsed_scenarios
        )
        
        return {
            **state,
            "results_summary": results_summary,
            "current_step": "code_generation",
            "errors": state.get("errors", [])
        }
        
    except Exception as e:
        print(f"\n❌ Results Generator node error: {e}")
        import traceback
        traceback.print_exc()
        
        return {
            **state,
            "errors": state.get("errors", []) + [f"Results Generator failed: {str(e)}"],
            "current_step": "results_analysis_failed"
        }
