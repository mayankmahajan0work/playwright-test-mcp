import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import streamlit as st
import os
import json
import zipfile
from io import BytesIO
from dotenv import load_dotenv
import graphviz

load_dotenv()


from src.core.state import create_initial_state
from src.core.workflow_graph import compile_workflow
from src.core.workflow_state import WorkflowState
from src.utils.streamlit_utils import _parse_scenarios_from_markdown
from src.utils.logger import workflow_logger, log_step, log_state, log_error

# -------------------------------
# Workflow Graph Visualization
# -------------------------------

def render_workflow_graph(workflow_app=None):
    """
    Render the workflow graph using graphviz in Streamlit.
    Expects a LangGraph workflow object with .graph property (networkx DiGraph).
    """
    # Try to get the raw workflow graph from session state
    workflow_graph = st.session_state.get('workflow_graph')
    if workflow_graph and hasattr(workflow_graph, 'graph'):
        graph = workflow_graph.graph
    else:
        # Fallback: try compiled workflow object
        if workflow_app is None:
            workflow_app = st.session_state.get('workflow_app')
        if not workflow_app or not hasattr(workflow_app, 'graph'):
            st.warning("No workflow graph available.")
            return
        graph = workflow_app.graph
    dot = graphviz.Digraph()
    for node in graph.nodes:
        dot.node(str(node))
    for src, dsts in graph.adj.items():
        for dst in dsts:
            dot.edge(str(src), str(dst))
    st.graphviz_chart(dot)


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

# Always show workflow graph visualization, expanded by default
import streamlit.components.v1 as components

with st.expander("🗺️ Workflow Graph", expanded=True):
    mermaid_code = '''
    <div class="mermaid">
    graph TD
        Explorer --> Page_Modeler
        Page_Modeler --> Planner
        Planner --> Test_Data_Generator
        Test_Data_Generator --> Test_Executor
        Test_Executor --> Results_Generator
        Results_Generator --> Code_Generator
    </div>
    <script type="module">
      import mermaid from 'https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.esm.min.mjs';
      mermaid.initialize({ startOnLoad: true });
    </script>
    '''
    components.html(mermaid_code, height=400, scrolling=False)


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
        log_step("Starting Workflow", {
            "user_story": user_story[:100] + "..." if len(user_story) > 100 else user_story,
            "application_url": application_url,
            "seed_file": seed_file,
            "force_regenerate": force_regenerate
        })

        # Prepare initial state for LangGraph workflow
        initial_state: WorkflowState = {
            'user_story': user_story,
            'application_url': application_url,
            'seed_file_path': seed_file,
            'force_regenerate': force_regenerate,
            'current_step': 'input',
            'errors': [],
            'warnings': []
        }
        log_state(dict(initial_state), "Initial State")

        # Initialize and RUN LangGraph workflow up to first interrupt
        with st.spinner("Starting workflow and generating test plan..."):
            try:
                workflow_logger.info("Compiling workflow with interrupts...")
                from src.core.workflow_graph import create_workflow, compile_workflow
                raw_graph = create_workflow()
                app = compile_workflow()
                st.session_state.workflow_graph = raw_graph
                st.session_state.workflow_app = app
                st.session_state.workflow_config = {"configurable": {"thread_id": "workflow_1"}}
                workflow_logger.info("Running workflow stream with config: %s", st.session_state.workflow_config)

                # Actually run the workflow stream until first interrupt (after planner)
                last_state = None
                event_count = 0
                for event in app.stream(initial_state, st.session_state.workflow_config, stream_mode="values"):
                    event_count += 1
                    workflow_logger.info(f"Workflow event #{event_count}")
                    log_state(event, f"Workflow Event #{event_count}")
                    last_state = event

                workflow_logger.info(f"Stream completed. Total events: {event_count}")

                # Get the state from checkpoint after interrupt
                workflow_logger.info("Getting state snapshot from checkpointer...")
                snapshot = app.get_state(st.session_state.workflow_config)
                workflow_logger.info(f"Snapshot: values={bool(snapshot.values if snapshot else False)}, next={snapshot.next if snapshot else None}")

                if snapshot and snapshot.values:
                    last_state = snapshot.values
                    log_state(last_state, "Snapshot State")
                    workflow_logger.info(f"Using snapshot state: has test_plan={bool(last_state.get('test_plan_markdown'))}")

                # Ensure we have a valid state
                if last_state and isinstance(last_state, dict):
                    st.session_state.workflow_state = dict(last_state)  # Make a copy
                    st.session_state.workflow_state["current_step"] = "review"
                    st.session_state.last_executed_node = "planner"
                    workflow_logger.info("State saved to session. Moving to review step.")
                else:
                    workflow_logger.warning("No valid state from stream, using initial state")
                    st.session_state.workflow_state = initial_state
                    st.session_state.workflow_state["current_step"] = "review"
                    st.session_state.last_executed_node = "planner"

                log_state(dict(st.session_state.workflow_state), "Final Session State")

                st.success(f"✅ Workflow interrupted after planner. State has test_plan: {bool(st.session_state.workflow_state.get('test_plan_markdown'))}")
                workflow_logger.info("Workflow paused successfully. Triggering UI rerun...")
                st.rerun()

            except Exception as e:
                log_error(e, "Workflow Initialization")
                st.error(f"❌ Workflow error: {e}")
                import traceback
                st.error(traceback.format_exc())

# -------------------------------
# STEP 2: Review Test Plan & Workflow Results
# -------------------------------
elif current_step == "review":
    st.header("📋 Step 2: Review Test Plan")
    state = st.session_state.workflow_state
    
    # Debug info suppressed from UI

    # Display workflow summary
    st.markdown("### 🎯 Workflow Progress")
    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("Pages Discovered", len(state.get('discovered_pages', [])) if isinstance(state, dict) else 0)
        st.metric("Page Objects Generated", len(state.get('page_model', {})) if isinstance(state, dict) else 0)
    with col2:
        st.metric("Scenarios Created", len(state.get('parsed_scenarios', [])) if isinstance(state, dict) else 0)
    with col3:
        last_node = st.session_state.get('last_executed_node', 'unknown')
        st.info(f"⏸️ Paused after: {last_node}")

    # Display test plan and scenarios in tabs
    st.markdown("---")
    tab_plan, tab_scenarios = st.tabs(["📄 Generated Test Plan", "🗂️ Test Scenarios"])

    with tab_plan:
        if isinstance(state, dict) and state.get('test_plan_markdown'):
            st.markdown(state.get('test_plan_markdown', ''))
        else:
            st.warning(f"No test plan available (state is {type(state)})")

    with tab_scenarios:
        scenarios = state.get('parsed_scenarios', [])
        if scenarios:
            scenario_labels = [f"{s.get('suite_name', '')} - {s.get('scenario_name', '')}" for s in scenarios]
            selected_indices = []
            for idx, label in enumerate(scenario_labels):
                checked = st.checkbox(f"{label}", value=True, key=f"scenario_checkbox_{idx}")
                if checked:
                    selected_indices.append(idx)
                # Show details for each scenario (always visible)
                with st.expander(f"Scenario {idx+1}: {label}"):
                    s = scenarios[idx]
                    st.write("**Steps:**")
                    for step in s.get('steps', []):
                        st.write(f"- {step}")
                    st.write("**Expected Results:**")
                    for res in s.get('expected_results', []):
                        st.write(f"- {res}")
            # Store checked scenario indices in session for executor node
            st.session_state.selected_scenario_indices = selected_indices
        else:
            st.info("No scenarios parsed yet")
    
    # Decision buttons
    st.markdown("---")
    st.markdown("### 🎯 Review Decision")
    
    # Determine what step we're at based on last executed node
    last_node = st.session_state.get('last_executed_node', 'planner')
    
    next_step_map = {
        'planner': 'Generate Test Data',
        'test_data_generator': 'Execute Tests',
        'test_executor': 'Analyze Results',
        'results_generator': 'Generate Code',
        'code_generator': 'Complete'
    }
    
    next_action = next_step_map.get(last_node, 'Continue')
    
    st.info(f"📋 Last completed: **{last_node}**. Ready to: **{next_action}**")
    
    col1, col2, col3 = st.columns([1, 1, 1])
    
    with col1:
        if last_node != 'code_generator':
            if st.button(f"✅ {next_action}", key=f"continue_workflow", type="primary"):
                log_step(f"Resuming Workflow: {next_action}", {"last_node": last_node})
                
                with st.spinner(f"Running {next_action}..."):
                    try:
                        app = st.session_state.workflow_app
                        config = st.session_state.workflow_config
                        
                        workflow_logger.info("Resuming workflow from checkpoint...")
                        
                        # Resume workflow from checkpoint - runs until next interrupt
                        last_state = None
                        event_count = 0
                        
                        for event in app.stream(None, config, stream_mode="values"):
                            event_count += 1
                            workflow_logger.info(f"Resume event #{event_count}")
                            log_state(event, f"Resume Event #{event_count}")
                            
                            # In "values" mode, each event is the full state
                            last_state = event
                            # Suppressed: Resume event info (no UI display)
                        
                        workflow_logger.info(f"Resume stream completed. Total events: {event_count}")
                        
                        # Get the state from checkpoint after interrupt
                        workflow_logger.info("Getting state snapshot from checkpointer...")
                        snapshot = app.get_state(config)
                        workflow_logger.info(f"Snapshot: values={bool(snapshot.values if snapshot else False)}, next={snapshot.next if snapshot else None}")
                        
                        if snapshot and snapshot.values:
                            last_state = snapshot.values
                            log_state(last_state, "Resume Snapshot State")
                        
                        # Update state if we got a valid one
                        if last_state and isinstance(last_state, dict):
                            st.session_state.workflow_state = dict(last_state)  # Make a copy
                            
                            # Determine which node we're at based on what's in state
                            if last_state.get('generated_tests'):
                                st.session_state.last_executed_node = 'code_generator'
                                st.session_state.workflow_state["current_step"] = "complete"
                                workflow_logger.info("Detected: code_generator completed")
                            elif last_state.get('results_summary'):
                                st.session_state.last_executed_node = 'results_generator'
                                st.session_state.workflow_state["current_step"] = "review"
                                workflow_logger.info("Detected: results_generator completed")
                            elif last_state.get('execution_reports'):
                                st.session_state.last_executed_node = 'test_executor'
                                st.session_state.workflow_state["current_step"] = "results_analysis"
                                workflow_logger.info("Detected: test_executor completed; moving to results_analysis step")
                            elif last_state.get('test_data_files'):
                                st.session_state.last_executed_node = 'test_data_generator'
                                st.session_state.workflow_state["current_step"] = "test_execution"
                                workflow_logger.info("Detected: test_data_generator completed; moving to test_execution step")
                        
                        log_state(dict(st.session_state.workflow_state), "Updated Session State")
                        
                        st.success(f"✅ Completed: {st.session_state.get('last_executed_node', 'unknown')}")
                        workflow_logger.info("Resume completed successfully. Triggering UI rerun...")
                        st.rerun()
                        
                    except Exception as e:
                        log_error(e, f"Workflow Resume: {next_action}")
                        st.error(f"❌ Error: {e}")
                        import traceback
                        st.error(traceback.format_exc())
        else:
            if st.button("📦 Go to Download", key="go_to_download_final", type="primary"):
                st.session_state.workflow_state["current_step"] = "complete"
                st.rerun()
    
    with col2:
        if st.button("🔄 Request Revision", key="request_revision"):
            st.session_state.show_revision_form = True
            st.rerun()
    
    with col3:
        if st.button("← Back to Input", key="back_to_input_review"):
            reset_workflow()
            st.rerun()
    
    # Show revision feedback form if requested
    if st.session_state.get('show_revision_form', False):
        st.markdown("---")
        st.markdown("### ✏️ Revision Feedback")
        st.warning("⚠️ Revision functionality: Please restart workflow with updated requirements for now.")
        if st.button("Close"):
            st.session_state.show_revision_form = False
            st.rerun()
    # Show execution results if available
    results_summary = state.get('results_summary', {})
    st.caption(f"[DEBUG] results_summary type: {type(results_summary)}, keys: {list(results_summary.keys()) if isinstance(results_summary, dict) else 'N/A'}")
    if results_summary:
        st.markdown("---")
        st.markdown("### 📊 Execution Results")
        col1, col2, col3, col4, col5 = st.columns(5)
        with col1:
            st.metric("✅ Passed", results_summary.get('passed', 0))
        with col2:
            st.metric("❌ Failed", results_summary.get('failed', 0))
        with col3:
            st.metric("❓ Ambiguous", results_summary.get('ambiguous', 0))
        with col4:
            st.metric("⚠️ Errors", results_summary.get('error', 0))
        with col5:
            st.metric("📊 Total", results_summary.get('total', 0))

        # Render detailed scenario-by-scenario markdown report
        scenarios = results_summary.get('scenarios', [])
        if scenarios:
            st.markdown("### 📝 Scenario Results")
            for scenario in scenarios:
                verdict = scenario.get('overall_verdict', 'UNKNOWN')
                confidence = scenario.get('confidence_score', 0.0)
                summary = scenario.get('summary', '')
                scenario_id = scenario.get('scenario_id', 'unknown')
                st.markdown(f"#### Scenario `{scenario_id}`: **{verdict}** (Confidence: {confidence:.2f})")
                st.info(summary)
                verifications = scenario.get('verifications', [])
                for idx, v in enumerate(verifications, 1):
                    outcome = v.get('outcome', 'UNKNOWN')
                    expected = v.get('expected', '')
                    actual = v.get('actual', '')
                    reasoning = v.get('reasoning', '')
                    confidence_v = v.get('confidence', 0.0)
                    st.markdown(f"- **Verification {idx}:** `{expected}` → **{outcome}** (Confidence: {confidence_v:.2f})")
                    if actual:
                        st.markdown(f"    - Actual: `{actual}`")
                    if reasoning:
                        st.markdown(f"    - Reasoning: {reasoning}")
                    evidence = v.get('evidence', [])
                    if evidence:
                        with st.expander(f"Evidence for Verification {idx}"):
                            for item in evidence:
                                st.write(f"- {item}")
                    proof_snippets = v.get('proof_snippets', [])
                    if proof_snippets:
                        with st.expander(f"Proof Snippets for Verification {idx}"):
                            for snippet in proof_snippets:
                                st.code(snippet)
                st.markdown("---")
        else:
            st.info("No scenario results found.")

        # Show generated test files
        gen_tests_data = state.get('generated_tests', {})
        if gen_tests_data and isinstance(gen_tests_data, dict) and gen_tests_data.get('tests'):
            st.markdown("### 📝 Generated Test Files")
            for test_info in gen_tests_data.get('tests', []):
                fname = test_info.get('filename', 'unknown')
                status = test_info.get('status', 'UNKNOWN')
                with st.expander(f"{status}: {fname}"):
                    if status == 'SUCCESS':
                        code = test_info.get('code', '')
                        if code:
                            st.code(code, language='typescript')
                    else:
                        st.error(f"Generation failed: {test_info.get('error', 'Unknown error')}")

        # Navigation buttons after results
        st.markdown("---")
        col1, col2 = st.columns([1, 1])
        with col1:
            if st.button("← Start Over", key="start_over_from_review"):
                reset_workflow()
                st.rerun()
        with col2:
            if st.button("📦 Download Results →", key="go_to_download"):
                st.session_state.workflow_state["current_step"] = "complete"
                st.rerun()

# -------------------------------
# STEP: Test Execution
# -------------------------------
elif current_step == "test_execution":
    st.header("🚦 Step: Execute Tests")
    state = st.session_state.workflow_state
    st.info("Test execution in progress or ready. This step will run selected scenarios and collect execution reports.")
    # Actually run the test_executor node when button is clicked
    if st.button("▶ Proceed to Execute Tests", key="proceed_test_execution", type="primary"):
        log_step("Running Test Executor", {})
        with st.spinner("Running test execution..."):
            try:
                app = st.session_state.workflow_app
                config = st.session_state.workflow_config
                workflow_logger.info("Resuming workflow for test execution...")
                last_state = None
                event_count = 0
                for event in app.stream(None, config, stream_mode="values"):
                    event_count += 1
                    workflow_logger.info(f"Test execution event #{event_count}")
                    log_state(event, f"Test Execution Event #{event_count}")
                    last_state = event
                workflow_logger.info(f"Test execution stream completed. Total events: {event_count}")
                snapshot = app.get_state(config)
                workflow_logger.info(f"Snapshot: values={bool(snapshot.values if snapshot else False)}, next={snapshot.next if snapshot else None}")
                if snapshot and snapshot.values:
                    last_state = snapshot.values
                    log_state(last_state, "Test Execution Snapshot State")
                if last_state and isinstance(last_state, dict):
                    st.session_state.workflow_state = dict(last_state)
                    # Determine which node we're at based on what's in state
                    if last_state.get('execution_reports'):
                        st.session_state.last_executed_node = 'test_executor'
                        st.session_state.workflow_state["current_step"] = "results_analysis"
                        workflow_logger.info("Detected: test_executor completed; moving to results_analysis step")
                log_state(dict(st.session_state.workflow_state), "Updated Session State after Test Execution")
                st.success("✅ Test execution completed.")
                st.rerun()
            except Exception as e:
                log_error(e, "Test Execution")
                st.error(f"❌ Error during test execution: {e}")
                import traceback
                st.error(traceback.format_exc())

# -------------------------------
# STEP 3: Complete - Download Results
# -------------------------------
elif current_step == "complete":
    st.header("📦 Workflow Complete - Download Results")
    state = st.session_state.workflow_state
    
    st.success("✅ All artifacts generated successfully!")
    
    # Prepare download bundles
    test_scripts = {}
    gen_tests_data = state.get('generated_tests', {})
    if gen_tests_data and isinstance(gen_tests_data, dict) and gen_tests_data.get('tests'):
        for test_info in gen_tests_data.get('tests', []):
            if test_info.get('status') == 'SUCCESS':
                fname = test_info.get('filename', 'unknown')
                code = test_info.get('code', '')
                if code:
                    test_scripts[fname] = code
    
    # Download options
    col1, col2, col3 = st.columns(3)
    with col1:
        if test_scripts:
            zip_data = create_zip_download_tests(test_scripts)
            st.download_button(
                "📦 Download Tests (ZIP)", 
                data=zip_data, 
                file_name="generated-tests.zip", 
                mime="application/zip"
            )
    with col2:
        if state.get('test_plan_markdown'):
            st.download_button(
                "📋 Download Test Plan",
                data=state.get('test_plan_markdown', ''),
                file_name="test_plan.md",
                mime="text/markdown"
            )
    with col3:
        if st.button("🏠 Start New Workflow"):
            reset_workflow()
            st.rerun()


# -------------------------------
# STEP: Test Data Generation Failed
# -------------------------------
elif current_step == "test_data_generation_failed":
    st.header("❌ Test Data Generation Failed")
    state = st.session_state.workflow_state
    st.error("Test data generation failed. Please check the error below and try again.")
    errors = state.get("errors", [])
    if errors:
        st.markdown("### Error Log")
        for err in errors:
            st.error(err)
    st.markdown("---")
    col1, col2 = st.columns([1, 1])
    with col1:
        if st.button("← Reset Workflow", key="reset_failed"):
            reset_workflow()
            st.rerun()
    with col2:
        if st.button("🔄 Retry Test Data Generation", key="retry_test_data_gen"):
            # Set step back to test_data_generation and rerun
            st.session_state.workflow_state["current_step"] = "test_data_generation"
            st.rerun()

# -------------------------------
# Catch-all
# -------------------------------

# -------------------------------
# STEP: Results Analysis (after test execution)
# -------------------------------
elif current_step == "results_analysis":
    st.header("📊 Step: Analyze Test Results")
    state = st.session_state.workflow_state
    st.info("Test execution completed. Review results and trigger analysis.")
    execution_reports = state.get('execution_reports', {})
    if execution_reports:
        st.markdown("### 📝 Execution Reports")
        if isinstance(execution_reports, dict):
            for report_name, report_data in execution_reports.items():
                with st.expander(f"Report: {report_name}"):
                    st.write(report_data)
        elif isinstance(execution_reports, list):
            for idx, report_data in enumerate(execution_reports):
                with st.expander(f"Report {idx+1}"):
                    st.write(report_data)
        else:
            st.write(execution_reports)
    else:
        st.warning("No execution reports found.")

    # Button to trigger results analyzer
    if st.button("🔎 Analyze Results", key="trigger_results_analyzer"):
        try:
            from src.nodes.results_generator import results_generator_node
            # Run results analyzer node
            analyzed_state = results_generator_node(state)
            st.session_state.workflow_state = dict(analyzed_state)
            st.session_state.workflow_state["current_step"] = "results_review"
            st.success("Results analysis complete.")
            st.rerun()
        except Exception as e:
            st.error(f"Error running results analyzer: {e}")

elif current_step == "results_review":
    st.header("✅ Results Analysis - Scenario Status")
    state = st.session_state.workflow_state
    results_summary = state.get('results_summary', {})
    if results_summary:
        st.markdown("### 📊 Scenario Analysis")
        scenarios = results_summary.get('scenarios', [])
        for scenario in scenarios:
            verdict = scenario.get('overall_verdict', 'UNKNOWN')
            scenario_id = scenario.get('scenario_id', 'unknown')
            summary = scenario.get('summary', '')
            with st.expander(f"Scenario {scenario_id}: {verdict}"):
                st.markdown(f"**Summary:** {summary}")
                verifications = scenario.get('verifications', [])
                for idx, v in enumerate(verifications, 1):
                    st.markdown(f"---")
                    st.markdown(f"**Verification {idx}:**")
                    st.markdown(f"- **Expected:** {v.get('expected', '')}")
                    st.markdown(f"- **Actual:** {v.get('actual', '')}")
                    st.markdown(f"- **Outcome:** {v.get('outcome', 'UNKNOWN')} (Confidence: {v.get('confidence', 0.0):.2f})")
                    st.markdown(f"- **Reasoning:** {v.get('reasoning', '')}")
                    evidence = v.get('evidence', [])
                    if evidence:
                        st.markdown("- **Evidence:**")
                        for item in evidence:
                            st.markdown(f"    - {item}")
                    proof_snippets = v.get('proof_snippets', [])
                    if proof_snippets:
                        st.markdown("- **Proof Snippets:**")
                        for snippet in proof_snippets:
                            st.code(snippet)
    else:
        st.warning("No results summary found.")
    st.markdown("---")
    if st.button("Continue to Code Generation", key="continue_to_code_gen_review"):
        st.session_state.workflow_state["current_step"] = "code_generation"
        st.rerun()

# -------------------------------
# STEP: Code Generation (after results analysis)
# -------------------------------
elif current_step == "code_generation":
    st.header("🧑‍💻 Step: Generate Test Code")
    state = st.session_state.workflow_state
    st.info("Generate test code artifacts from results and plans.")
    # Debug: Show execution_reports type and contents before code generation
    execution_reports = state.get('execution_reports', None)
    st.markdown(f"**[DEBUG] execution_reports type:** {type(execution_reports)}")
    st.markdown(f"**[DEBUG] execution_reports is list?:** {isinstance(execution_reports, list)}")
    if isinstance(execution_reports, list):
        st.markdown(f"**[DEBUG] execution_reports length:** {len(execution_reports)}")
        if execution_reports:
            st.markdown(f"**[DEBUG] First report keys:** {list(execution_reports[0].keys()) if execution_reports else 'N/A'}")
    st.markdown(f"**[DEBUG] page_model_files present:** {bool(state.get('page_model_files'))}")
    st.markdown(f"**[DEBUG] test_data_files present:** {bool(state.get('test_data_files'))}")
    
    # Show abbreviated execution_reports content
    if execution_reports:
        with st.expander("View Execution Reports Summary"):
            if isinstance(execution_reports, list):
                for idx, report in enumerate(execution_reports[:3]):  # Show first 3
                    st.json({k: str(v)[:100] if isinstance(v, str) else v for k, v in report.items()})
            else:
                st.write(execution_reports)
    
    # Button to trigger code generation
    if st.button("🚀 Generate Code", key="generate_code_btn", type="primary"):
        try:
            from src.nodes.code_generator import code_generator_node
            new_state = code_generator_node(state)
            st.session_state.workflow_state = dict(new_state)
            st.success("Test code generation complete.")
            st.rerun()
        except Exception as e:
            st.error(f"Error running code generator: {e}")
            import traceback
            st.code(traceback.format_exc())
    gen_tests_data = state.get('generated_tests', {})
    if gen_tests_data and isinstance(gen_tests_data, dict) and gen_tests_data.get('tests'):
        st.markdown("### 📝 Generated Test Files")
        for test_info in gen_tests_data.get('tests', []):
            fname = test_info.get('filename', 'unknown')
            status = test_info.get('status', 'UNKNOWN')
            with st.expander(f"{status}: {fname}"):
                if status == 'SUCCESS':
                    code = test_info.get('code', '')
                    if code:
                        st.code(code, language='typescript')
                else:
                    st.error(f"Generation failed: {test_info.get('error', 'Unknown error')}")
    else:
        st.warning("No generated test files found.")
    # Navigation buttons
    st.markdown("---")
    col1, col2 = st.columns([1, 1])
    with col1:
        if st.button("Continue to Download", key="continue_to_download"):
            st.session_state.workflow_state["current_step"] = "complete"
            st.rerun()
    with col2:
        if st.button("← Start Over", key="start_over_from_code_generation"):
            reset_workflow()
            st.rerun()
else:
    st.error(f"Unknown step: {current_step}")
    if st.button("← Reset"):
        reset_workflow()
        st.rerun()
