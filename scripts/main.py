
"""
Streamlit UI for 2-Agent Test Automation Workflow
Adapted for Pure Generator + Page_Modeler architecture
"""

# Ensure src/ is on sys.path for both python and streamlit execution
import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import streamlit as st
import os
import json
import zipfile
from io import BytesIO
from dotenv import load_dotenv

load_dotenv()


from src.core.state import create_initial_state
from src.agents.planner import SimplePlanner
from src.agents.explorer import SimpleExplorer
from src.agents.page_modeler import PageModeler
from src.agents.test_data_generator import TestDataGenerator
from src.agents.test_executor import TestExecutor
from src.agents.results_generator import ResultsGenerator
from src.agents.code_generator import CodeGenerator
from src.utils.streamlit_utils import _parse_scenarios_from_markdown


# -------------------------------
# Utility Functions
# -------------------------------

def reset_workflow():
    st.session_state.workflow_state = create_initial_state()
    st.session_state.current_step = 1

def create_zip_download_tests(test_scripts: dict) -> bytes:
    zip_buffer = BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
        for filename, code in test_scripts.items():
            zip_file.writestr(filename, code)
    zip_buffer.seek(0)
    return zip_buffer.getvalue()

# -------------------------------
# Page Config
# -------------------------------

st.set_page_config(
    page_title="Test Automation Agent",
    page_icon="🤖",
    layout="wide"
)

# -------------------------------
# Initialize Session State
# -------------------------------

if 'workflow_state' not in st.session_state:
    st.session_state.workflow_state = create_initial_state()
    st.session_state.current_step = 1

# -------------------------------
# Main UI
# -------------------------------

st.title("🤖 Test Automation Agent")
st.markdown("*Agent Workflow: Explorer → Page Modeler → Planner → Test Executor → Results Generator → Code Generator*")

# Progress bar
progress_steps = [
    "Input", "Explorer", "Page Modeler", "Planner", "Review", "Test Data", "Execute Tests", "Analyze Results", "Generate Code", "Download"
]
step_map = {
    "input": 1,
    "explorer": 2,
    "page_modeling": 3,
    "planning": 4,
    "review": 5,
    "test_data_generation": 6,
    "test_execution": 7,
    "results_analysis": 8,
    "execution_results": 8,  # Alias for backward compatibility
    "code_generation": 9,
    "complete": 10
}
current_step = st.session_state.workflow_state.get("current_step", "input")
step_idx = step_map.get(current_step, 1)
cols = st.columns(len(progress_steps))
for idx, step_name in enumerate(progress_steps, 1):
    with cols[idx-1]:
        if idx < step_idx:
            st.success(f"✓ {step_name}")
        elif idx == step_idx:
            st.info(f"▶ {step_name}")
        else:
            st.text(f"○ {step_name}")
st.divider()

# -------------------------------
# STEP 1: Input User Story & Settings
# -------------------------------

if current_step == "input":
    st.header("📝 Step 1: Input Requirements")
    col1, col2 = st.columns([2,1])

    with col1:
        user_story = st.text_area(
            "User Story",
            placeholder="As a user, I want to...",
            height=150
        )

        application_url = st.text_input(
            "Application URL",
            placeholder="https://example.com"
        )

        seed_file = st.text_input(
            "Seed File Path (optional)",
            value="tests/seed.spec.ts"
        )
        
        st.markdown("### Advanced Options")
        force_regenerate = st.checkbox(
            "Force regenerate existing pages",
            value=False,
            help="Check this to regenerate page snapshots and models even if they already exist"
        )

    with col2:
        st.info("**Instructions:**\n1. Provide a clear user story\n2. Enter application URL\n3. Upload optional page models and test data\n4. Click Explore App")

    if st.button("🔍 Explore App", disabled=not (user_story and application_url), key="explore_app_btn"):
        state = st.session_state.workflow_state
        state['user_story'] = user_story
        state['application_url'] = application_url
        state['seed_file_path'] = seed_file
        state['force_regenerate'] = force_regenerate

        # Run Explorer agent and show spinner
        with st.spinner("Running Explorer agent..."):
            try:
                explorer = SimpleExplorer()
                explorer_result = explorer.explore_application(
                    home_url=state['application_url'],
                    seed_file_path=state['seed_file_path'],
                    user_story=state['user_story'],
                    force_regenerate=state.get('force_regenerate', False)
                )
                # Save explorer results to state
                state['discovered_pages'] = explorer_result.get('discovered_pages', [])
                state['navigation_steps'] = explorer_result.get('navigation_steps', [])
                state['flow_file'] = explorer_result.get('flow_file', '')
                state['final_snapshot_file'] = explorer_result.get('final_snapshot_file', '')
                state['final_locators_file'] = explorer_result.get('final_locators_file', '')
                
                # Show results
                st.success(f"✅ Explorer agent completed! Discovered {len(state['discovered_pages'])} pages")
                
                # Automatically run page modeler
                with st.spinner("Running Page Modeler agent..."):
                    try:
                        modeler = PageModeler()
                        # Build page models for all discovered pages
                        modeler_result = modeler.build_page_models_from_explorer(
                            snapshots_dir="output/snapshots",
                            locators_dir="output/locators",
                            force_regenerate=state.get('force_regenerate', False)
                        )
                        state['page_model'] = modeler_result.get('page_model', {})
                        state['page_model_files'] = modeler_result.get('page_model_files', {})
                        
                        st.success(f"✅ Page modeling complete! Generated {len(state['page_model'])} page objects")
                        state["current_step"] = "planning"
                        st.rerun()
                    except Exception as e:
                        st.error(f"❌ Page Modeler error: {e}")
                        import traceback
                        st.error(traceback.format_exc())
                        state["current_step"] = "page_modeling"
                        st.rerun()
            except Exception as e:
                st.error(f"❌ Explorer agent error: {e}")

# -------------------------------
# STEP 2: Explorer Agent Results
# -------------------------------
elif current_step == "explorer":
    st.header("🔎 Step 2: Explorer Results")
    state = st.session_state.workflow_state
    st.info("Review the discovered pages and navigation steps.")
    st.markdown("### Discovered Pages:")
    for page in state.get('discovered_pages', []):
        st.write(page)
    st.markdown("### Navigation Steps:")
    for step in state.get('navigation_steps', []):
        st.write(step)
    if st.button("Continue to Page Modeler", key="to_page_modeler_btn"):
        state["current_step"] = "page_modeling"
        st.rerun()

# -------------------------------
# STEP 3: Page Modeler Agent
# -------------------------------
elif current_step == "page_modeling":
    st.header("🧩 Step 3: Page Modeling")
    state = st.session_state.workflow_state
    
    st.success("✅ Page modeling already completed by Explorer agent!")
    
    # Show page model summary
    if state.get('page_model'):
        st.markdown("### Generated Page Models:")
        for page_name, model in state.get('page_model', {}).items():
            with st.expander(f"📄 {page_name}"):
                st.json(model)
    
    # Option to re-run or customize
    with st.expander("🔧 Advanced: Re-run Page Modeler"):
        snapshot_file = st.file_uploader("Upload Final Snapshot File", type=["json", "md", "txt"], key="snapshot_file")
        locators_file = st.file_uploader("Upload Final Locators File", type=["json"], key="locators_file")
        page_name = st.text_input("Page Name", value="MainPage", key="page_name_input")

        if st.button("Re-run Page Modeler", disabled=not (snapshot_file and locators_file and page_name), key="run_page_modeler_btn"):
            try:
                os.makedirs("output/snapshots", exist_ok=True)
                snapshot_path = f"output/snapshots/{page_name}_snapshot.md"
                locators_path = f"output/locators/{page_name}_locators.json"
                
                if snapshot_file is not None:
                    with open(snapshot_path, "wb") as f:
                        f.write(snapshot_file.read())
                if locators_file is not None:
                    with open(locators_path, "wb") as f:
                        f.write(locators_file.read())
                
                modeler = PageModeler()
                result = modeler.build_page_model(
                    final_snapshot_file=snapshot_path,
                    final_locators_file=locators_path,
                    page_name=page_name
                )
                if "page_model" not in state or state["page_model"] is None:
                    state["page_model"] = {}
                if "page_model_files" not in state or state["page_model_files"] is None:
                    state["page_model_files"] = {}
                state["page_model"].update(result.get('page_model', {}))
                state["page_model_files"].update(result.get('page_model_files', {}))
                st.success(f"✅ Page modeling updated for {page_name}.")
                st.rerun()
            except Exception as e:
                st.error(f"❌ Page Modeler error: {e}")
    
    col1, col2 = st.columns(2)
    with col1:
        if st.button("← Back to Input", key="back_to_input_btn"):
            st.session_state.workflow_state["current_step"] = "input"
            st.rerun()
    with col2:
        if st.button("Continue to Planner →", key="continue_to_planner_btn"):
            st.session_state.workflow_state["current_step"] = "planning"
            st.rerun()

# -------------------------------
# STEP 4: Planner Agent
# -------------------------------
elif current_step == "planning":
    st.header("🧠 Step 4: Generating Test Plan (Planner)")
    state = st.session_state.workflow_state

    with st.spinner("Planner agent generating test plan..."):
        try:
            planner = SimplePlanner()
            page_model = state.get('page_model', {})
            if not page_model:
                st.warning("⚠️ No page model found, using raw locators instead")
            
            result = planner.generate_test_plan(
                user_story=state.get('user_story', ''),
                home_url=state.get('application_url', ''),
                seed_file_path=state.get('seed_file_path', ''),
                flow_file=state.get('flow_file', ""),
                page_model=page_model if page_model else {}
            )

            parsed_scenarios = _parse_scenarios_from_markdown(result['markdown'])
            state['test_plan_markdown'] = result['markdown']
            state['parsed_scenarios'] = parsed_scenarios
            
            st.success(f"✅ Test plan generated with {len(parsed_scenarios)} scenarios!")
            st.session_state.workflow_state["current_step"] = "review"
            st.rerun()
        except Exception as e:
            st.error(f"❌ Planner error: {e}")
            import traceback
            st.error(traceback.format_exc())
            col1, col2 = st.columns(2)
            with col1:
                if st.button("← Back to Page Modeler"):
                    st.session_state.workflow_state["current_step"] = "page_modeling"
                    st.rerun()
            with col2:
                if st.button("← Back to Input"):
                    st.session_state.workflow_state["current_step"] = "input"
                    st.rerun()

# -------------------------------
# STEP 5: Review Test Plan
# -------------------------------
elif current_step == "review":
    st.header("📋 Step 5: Review Test Plan")
    state = st.session_state.workflow_state

    tab1, tab2 = st.tabs(["📄 Markdown", "🗂️ Scenarios"])
    with tab1:
        st.markdown(state.get('test_plan_markdown', ''))
    with tab2:
        for s in state.get('parsed_scenarios', []):
            with st.expander(f"{s.get('suite_name', '')} - {s.get('scenario_name', '')}"):
                st.write("Steps:")
                for step in s.get('steps', []):
                    st.write(f"- {step}")
                st.write("Expected Results:")
                for res in s.get('expected_results', []):
                    st.write(f"- {res}")

    col1, col2, col3 = st.columns([1,1,1])
    with col1:
        if st.button("✅ Approve & Continue"):
            state['review_status'] = 'approved'
            st.session_state.workflow_state["current_step"] = "test_data_generation"
            st.rerun()
    with col2:
        if st.button("🔄 Request Revision"):
            state['review_status'] = 'needs_revision'
            st.session_state.show_revision_form = True
            st.rerun()
    with col3:
        if st.button("← Start Over"):
            reset_workflow()
            st.rerun()
    
    # Show revision form if requested
    if st.session_state.get('show_revision_form', False):
        st.markdown("---")
        st.subheader("📝 Provide Revision Feedback")
        
        revision_feedback = st.text_area(
            "What changes would you like to see in the test plan?",
            placeholder="E.g., Add more edge cases, simplify scenario 2, add negative testing for login...",
            height=150,
            key="revision_feedback_input"
        )
        
        col_a, col_b = st.columns(2)
        with col_a:
            if st.button("Submit Feedback & Regenerate", disabled=not revision_feedback, key="submit_revision_btn"):
                with st.spinner("Regenerating test plan with your feedback..."):
                    try:
                        # Store feedback and previous plan in state
                        state['revision_feedback'] = revision_feedback
                        state['previous_test_plan'] = state.get('test_plan_markdown', '')
                        state['revision_count'] = state.get('revision_count', 0) + 1
                        
                        planner = SimplePlanner()
                        result = planner.revise_test_plan(
                            user_story=state.get('user_story', ''),
                            home_url=state.get('application_url', ''),
                            seed_file_path=state.get('seed_file_path', ''),
                            flow_file=state.get('flow_file', ""),
                            page_model=state.get('page_model', {}),
                            current_plan=state.get('test_plan_markdown', ''),
                            revision_feedback=revision_feedback
                        )

                        parsed_scenarios = _parse_scenarios_from_markdown(result['markdown'])
                        state['test_plan_markdown'] = result['markdown']
                        state['parsed_scenarios'] = parsed_scenarios
                        state['test_plan_file_path'] = result.get('file_path', '')
                        st.session_state.show_revision_form = False
                        
                        st.success(f"✅ Test plan revised with {len(parsed_scenarios)} scenarios! (Revision #{state['revision_count']})")
                        st.rerun()
                    except Exception as e:
                        st.error(f"❌ Revision error: {e}")
                        import traceback
                        st.error(traceback.format_exc())
        with col_b:
            if st.button("Cancel", key="cancel_revision_btn"):
                st.session_state.show_revision_form = False
                st.rerun()

# -------------------------------
# STEP 6: Test Data Generation
# -------------------------------
elif current_step == "test_data_generation":
    st.header("🧪 Step 6: Test Data Generation")
    state = st.session_state.workflow_state
    st.info("Generate test data for each scenario in the test plan.")

    if st.button("Generate Test Data", key="generate_test_data_btn"):
        try:
            generator = TestDataGenerator()
            result = generator.generate_test_data(
                parsed_scenarios=state.get('parsed_scenarios', []),
                user_story=state.get('user_story', ''),
                page_models=state.get('page_model', {})
            )
            state['test_data'] = result.get('test_data', {})
            state['test_data_files'] = result.get('test_data_files', {})
            
            st.success(f"✅ Test data generated for {len(result.get('test_data_files', {}))} scenarios.")
            st.session_state.workflow_state["current_step"] = "test_execution"
            st.rerun()
        except Exception as e:
            st.error(f"❌ Test Data Generator error: {e}")
    test_data_files = state.get('test_data_files', {})
    if test_data_files:
        st.markdown("### Generated Test Data Files:")
        for file_path in test_data_files:
            st.write(f"- {file_path}")
    if st.button("← Back to Review", key="back_to_review_btn"):
        st.session_state.workflow_state["current_step"] = "review"
        st.rerun()

# -------------------------------
# STEP 7: Test Execution
# -------------------------------
elif current_step == "test_execution":
    st.header("🧪 Step 7: Execute Test Scenarios")
    state = st.session_state.workflow_state
    
    st.info("📍 Select scenarios to execute on the live application")
    
    # Scenario selection
    selected_ids = []
    for s in state.get('parsed_scenarios', []):
        if st.checkbox(
            f"{s.get('suite_name', '')} - {s.get('scenario_name', '')}", 
            key=f"exec_{s.get('id', '')}",
            value=True  # Pre-select all by default
        ):
            selected_ids.append(s.get('id', ''))
    
    col1, col2 = st.columns([1, 3])
    with col1:
        if st.button("▶ Execute Tests", disabled=not selected_ids, key="execute_tests_btn"):
            with st.spinner(f"Executing {len(selected_ids)} test scenarios..."):
                try:
                    executor = TestExecutor()
                    selected_scenarios = [s for s in state.get('parsed_scenarios', []) if s.get('id', '') in selected_ids]
                    
                    # TestExecutor now returns execution reports (not pass/fail verdicts)
                    execution_reports = executor.execute_multiple_scenarios(
                        scenarios=selected_scenarios,
                        seed_file_path=state.get('seed_file_path', 'tests/seed.spec.ts'),
                        home_url=state.get('application_url', ''),
                        flow_file=state.get('flow_file', ''),
                        test_data=state.get('test_data', {})
                    )
                    
                    state['execution_reports'] = execution_reports
                    
                    st.success(f"✅ Execution complete for {len(execution_reports)} scenarios")
                    st.session_state.workflow_state["current_step"] = "results_analysis"
                    st.rerun()
                    
                except Exception as e:
                    st.error(f"❌ Test execution error: {e}")
                    import traceback
                    st.error(traceback.format_exc())
    
    with col2:
        if st.button("← Back to Test Data", key="back_to_test_data_btn"):
            st.session_state.workflow_state["current_step"] = "test_data_generation"
            st.rerun()

# -------------------------------
# STEP 8: Results Analysis
# -------------------------------
elif current_step == "results_analysis":
    st.header("🔍 Step 8: Analyze Test Results")
    state = st.session_state.workflow_state
    
    st.info("📍 Analyzing execution reports against expected results...")
    
    execution_reports = state.get('execution_reports', [])
    parsed_scenarios = state.get('parsed_scenarios', [])
    
    # Debug: Check if execution_reports is valid
    st.write(f"**Debug Info:**")
    st.write(f"- Execution reports count: {len(execution_reports)}")
    st.write(f"- Execution reports type: {type(execution_reports)}")
    if execution_reports:
        st.write(f"- First report type: {type(execution_reports[0])}")
        if isinstance(execution_reports[0], dict):
            st.write(f"- First report keys: {list(execution_reports[0].keys())}")
        else:
            st.error(f"⚠️ Invalid execution reports format! Expected list of dicts, got list of {type(execution_reports[0])}")
            st.write("Please re-run test execution.")
    
    if st.button("🔍 Analyze Results", key="analyze_results_btn", disabled=not execution_reports or not isinstance(execution_reports[0] if execution_reports else None, dict)):
        with st.spinner(f"Analyzing {len(execution_reports)} execution reports..."):
            try:
                results_gen = ResultsGenerator()
                
                # Generate results analysis
                results_analysis = results_gen.generate_batch_results(
                    execution_reports=execution_reports,
                    parsed_scenarios=parsed_scenarios
                )
                
                state['results_analysis'] = results_analysis
                
                st.success(f"✅ Analysis complete: {results_analysis['passed']} passed, {results_analysis['failed']} failed")
                st.session_state.workflow_state["current_step"] = "execution_results"
                st.rerun()
                
            except Exception as e:
                st.error(f"❌ Results analysis error: {e}")
                import traceback
                st.error(traceback.format_exc())
    
    if st.button("← Back to Test Execution", key="back_to_execution_btn"):
        st.session_state.workflow_state["current_step"] = "test_execution"
        st.rerun()

# -------------------------------
# STEP 9: View Results
# -------------------------------
elif current_step == "execution_results":
    st.header("📊 Step 9: Test Results & Verification")
    state = st.session_state.workflow_state
    
    results_analysis = state.get('results_analysis', {})
    
    # Summary metrics
    col1, col2, col3, col4, col5 = st.columns(5)
    with col1:
        st.metric("✅ Passed", results_analysis.get('passed', 0))
    with col2:
        st.metric("❌ Failed", results_analysis.get('failed', 0))
    with col3:
        st.metric("❓ Ambiguous", results_analysis.get('ambiguous', 0))
    with col4:
        st.metric("⚠️ Errors", results_analysis.get('error', 0))
    with col5:
        st.metric("📊 Total", results_analysis.get('total', 0))
    
    st.divider()
    
    # Detailed results in tabs or collapsed sections
    st.subheader("📋 Detailed Verification Results")
    
    for idx, result in enumerate(results_analysis.get('scenarios', []), 1):
        verdict = result.get('overall_verdict', 'UNKNOWN')
        scenario_id = result.get('scenario_id', 'unknown')
        confidence = result.get('confidence_score', 0.0)
        
        # Verdict icon
        verdict_icon = {
            'PASS': '✅',
            'FAIL': '❌',
            'AMBIGUOUS': '❓',
            'ERROR': '⚠️'
        }.get(verdict, '❓')
        
        with st.expander(f"{verdict_icon} {idx}. {scenario_id} - {verdict} (Confidence: {confidence:.2f})", expanded=(verdict != 'PASS')):
            tab1, tab2 = st.tabs(["Verifications", "Summary"])
            
            with tab1:
                st.write(f"**Overall Verdict:** {verdict}")
                st.write(f"**Confidence Score:** {confidence:.2f}")
                st.write(f"**Summary:** {result.get('summary', '')}")
                
                # Verifications
                verifications = result.get('verifications', [])
                if verifications:
                    st.write("---")
                    st.write("**Detailed Verifications:**")
                    for v in verifications:
                        outcome = v.get('outcome', 'UNKNOWN')
                        v_icon = "✅" if outcome == "PASS" else "❌" if outcome == "FAIL" else "❓" if outcome == "AMBIGUOUS" else "⚠️"
                        v_conf = v.get('confidence', 0.0)
                        
                        st.write(f"{v_icon} **Expected:** {v.get('expected')}")
                        st.write(f"   - **Actual:** {v.get('actual', 'N/A')}")
                        st.write(f"   - **Outcome:** {outcome} (Confidence: {v_conf:.2f})")
                        st.write(f"   - **Reasoning:** {v.get('reasoning', 'N/A')}")
                        
                        # Show proof snippets (like a manual tester would document)
                        proof_snippets = v.get('proof_snippets', [])
                        if proof_snippets:
                            with st.expander("📸 Proof (Exact UI Text)", expanded=True):
                                st.write("**What the tester saw on screen:**")
                                for snippet in proof_snippets:
                                    st.code(snippet, language=None)
                        
                        # Show evidence items
                        evidence = v.get('evidence', [])
                        if evidence:
                            with st.expander("📎 Evidence Details", expanded=False):
                                for e in evidence:
                                    st.write(f"- {e}")
                        
                        if v.get('error'):
                            st.error(f"   - **Error:** {v['error']}")
                        
                        st.write("---")
            
            with tab2:
                # Link to execution report
                exec_report = next((r for r in state.get('execution_reports', []) if r.get('scenario_id') == scenario_id), None)
                if exec_report:
                    st.write(f"**Execution Status:** {exec_report.get('execution_status', 'UNKNOWN')}")
                    st.write(f"**Duration:** {exec_report.get('duration_ms', 0)}ms")
                    
                    # Show execution trace
                    trace = exec_report.get('execution_trace', [])
                    if trace:
                        st.write("**Execution Trace:**")
                        for t in trace:
                            t_icon = '✅' if t.get('status') == 'SUCCESS' else '❌' if t.get('status') == 'FAILED' else '↷'
                            st.write(f"{t_icon} Step {t.get('step')}: {t.get('description')}")
                            if t.get('action') and t.get('action') != 'skip':
                                st.write(f"   - Action: {t.get('action')} on {t.get('element', 'N/A')}")
                            if t.get('error'):
                                st.error(f"   - Error: {t['error']}")
                    
                    # Show screenshots
                    screenshots = exec_report.get('screenshots', [])
                    if screenshots:
                        st.write(f"**Screenshots ({len(screenshots)}):**")
                        for ss_path in screenshots:
                            if os.path.exists(ss_path):
                                st.image(ss_path, caption=os.path.basename(ss_path), use_container_width=True)
                            else:
                                st.write(f"- {ss_path} (not found)")
                    else:
                        st.info("No screenshots available")
    
    st.divider()
    
    # Select scenarios to generate code for
    st.subheader("🎯 Select Scenarios for Code Generation")
    st.info("Choose which scenarios to generate automation code for (typically passed tests)")
    
    scenario_results = results_analysis.get('scenarios', [])
    
    selected_for_codegen = []
    for result in scenario_results:
        scenario_id = result.get('scenario_id')
        verdict = result.get('overall_verdict')
        confidence = result.get('confidence_score', 0.0)
        
        # Find matching scenario to get name
        matching_scenario = next((s for s in state.get('parsed_scenarios', []) if s.get('id') == scenario_id), {})
        scenario_name = matching_scenario.get('scenario_name', scenario_id)
        
        # Pre-select only passed scenarios
        default_checked = (verdict == 'PASS')
        
        if st.checkbox(
            f"{verdict} (conf: {confidence:.2f}) - {scenario_name}",
            key=f"codegen_{scenario_id}",
            value=default_checked
        ):
            selected_for_codegen.append(scenario_id)
    
    col1, col2 = st.columns([1, 3])
    with col1:
        if st.button("▶ Generate Code", disabled=not selected_for_codegen, key="generate_code_btn"):
            state['selected_for_codegen'] = selected_for_codegen
            st.session_state.workflow_state["current_step"] = "code_generation"
            st.rerun()
    with col2:
        if st.button("🔄 Re-run Tests", key="rerun_tests_btn"):
            st.session_state.workflow_state["current_step"] = "test_execution"
            st.rerun()

# -------------------------------
# STEP 9: Code Generation
# -------------------------------
elif current_step == "code_generation":
    st.header("⚙️ Step 9: Generating Test Code")
    state = st.session_state.workflow_state
    
    selected_ids = state.get('selected_for_codegen', [])
    execution_reports = state.get('execution_reports', [])
    selected_reports = [r for r in execution_reports if r.get('scenario_id') in selected_ids]
    
    st.info(f"Generating TypeScript code for {len(selected_reports)} scenarios...")
    
    code_generator = CodeGenerator()
    generated_tests = {}
    progress_bar = st.progress(0)
    status_text = st.empty()
    
    for idx, report in enumerate(selected_reports):
        scenario_name = report.get('scenario_name', 'Unknown')
        status_text.text(f"📝 Generating: {scenario_name} ({idx+1}/{len(selected_reports)})")
        
        result = code_generator.generate_from_execution_report(
            execution_report=report,
            page_models=state.get('page_model', {}),
            page_model_files=state.get('page_model_files', {}),
            test_data_files=state.get('test_data_files', {}),
            home_url=state.get('application_url', '')
        )
        
        if result['status'] == 'SUCCESS':
            generated_tests[result['filename']] = result['code']
        
        progress_bar.progress((idx + 1) / len(selected_reports))
    
    state['test_scripts'] = generated_tests
    status_text.text("✅ Code generation complete!")
    
    st.session_state.workflow_state["current_step"] = "complete"
    st.rerun()

# -------------------------------
# STEP 10: Download
# -------------------------------
elif current_step == "complete":
    st.header("📦 Step 10: Code Generation Complete")
    state = st.session_state.workflow_state
    st.success("✅ Test code generation complete!")

    test_scripts = state.get('test_scripts', {})
    
    # Show execution summary
    summary = state.get('execution_summary', {})
    if summary:
        st.subheader("📊 Test Execution Summary")
        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("Tests Executed", summary.get('total', 0))
        with col2:
            st.metric("✅ Passed", summary.get('passed', 0))
        with col3:
            st.metric("Generated Files", len(test_scripts))
        st.divider()
    
    # Show generated code
    st.subheader("📝 Generated Test Files")
    for fname, code in test_scripts.items():
        with st.expander(fname):
            st.code(code, language='typescript')

    col1, col2 = st.columns([1,2])
    with col1:
        zip_data = create_zip_download_tests(test_scripts)
        st.download_button("📦 Download All Tests (ZIP)", data=zip_data, file_name="generated-tests.zip", mime="application/zip")
    with col2:
        col2a, col2b = st.columns(2)
        with col2a:
            if st.button("🔄 Back to Results"):
                st.session_state.workflow_state["current_step"] = "execution_results"
                st.rerun()
        with col2b:
            if st.button("🏠 Start New"):
                reset_workflow()
                st.rerun()
