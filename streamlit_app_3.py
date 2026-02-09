"""
Streamlit UI for 2-Agent Test Automation Workflow
Adapted for Pure Generator + Page_Modeler architecture
"""

import streamlit as st
import os
import json
import zipfile
from io import BytesIO
from dotenv import load_dotenv

load_dotenv()

from workflow_3.state import create_initial_state
from workflow_3.agents.planner import SimplePlanner
from workflow_3.agents.generator import SimpleGenerator
from workflow_3.agents.explorer import SimpleExplorer
from workflow_3.agents.page_modeler import PageModeler
from workflow_3.agents.test_data_generator import TestDataGenerator
from workflow_3.utils.streamlit_utils import _parse_scenarios_from_markdown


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
st.markdown("*Agent Workflow: Explorer → Page Modeler → Planner → Test Data Generator → Generator*")

# Progress bar
progress_steps = [
    "Input", "Explorer", "Page Modeler", "Planner", "Review", "Test Data", "Selection", "Generation", "Download"
]
step_map = {
    "input": 1,
    "explorer": 2,
    "page_modeling": 3,
    "planning": 4,
    "review": 5,
    "test_data_generation": 6,
    "scenario_selection": 7,
    "generation": 8,
    "complete": 9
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

        st.markdown("### Upload Files (Optional)")
        page_model_files = st.file_uploader(
            "Page Model JSON Files",
            type="json",
            accept_multiple_files=True,
            help="Upload JSON files describing page models"
        )
        test_data_files = st.file_uploader(
            "Test Data JSON Files",
            type="json",
            accept_multiple_files=True,
            help="Upload JSON files containing test input data"
        )

    with col2:
        st.info("**Instructions:**\n1. Provide a clear user story\n2. Enter application URL\n3. Upload optional page models and test data\n4. Click Explore App")

    if st.button("🔍 Explore App", disabled=not (user_story and application_url), key="explore_app_btn"):
        state = st.session_state.workflow_state
        state['user_story'] = user_story
        state['application_url'] = application_url
        state['seed_file_path'] = seed_file
        state['force_regenerate'] = force_regenerate

        # Read uploaded Page Model JSON files
        page_models = {}
        for file in page_model_files or []:
            try:
                page_models[file.name] = json.load(file)
            except Exception as e:
                st.warning(f"⚠ Could not parse {file.name}: {e}")
        # Remove assignment to undefined key 'page_models'

        # Read uploaded Test Data JSON files
        test_data = {}
        for file in test_data_files or []:
            try:
                test_data[file.name] = json.load(file)
            except Exception as e:
                st.warning(f"⚠ Could not parse {file.name}: {e}")
        state['test_data'] = test_data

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
                with open(snapshot_path, "wb") as f:
                    f.write(snapshot_file.read())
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
                page_model=page_model if page_model else None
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
            st.session_state.workflow_state["current_step"] = "scenario_selection"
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
# STEP 7: Scenario Selection
# -------------------------------
elif current_step == "scenario_selection":
    st.header("🎯 Step 7: Select Scenarios to Generate")
    state = st.session_state.workflow_state
    selected_ids = []
    for s in state.get('parsed_scenarios', []):
        if st.checkbox(f"{s.get('suite_name', '')} - {s.get('scenario_name', '')}", key=s.get('id', '')):
            selected_ids.append(s.get('id', ''))

    col1, col2 = st.columns([1,3])
    with col1:
        if st.button("▶ Generate Tests", disabled=not selected_ids):
            state['selected_scenario_ids'] = selected_ids
            st.session_state.workflow_state["current_step"] = "generation"
            st.rerun()
    with col2:
        if st.button("← Back to Review"):
            st.session_state.workflow_state["current_step"] = "review"
            st.rerun()

# -------------------------------
# STEP 8: Generate Test Scripts
# -------------------------------
elif current_step == "generation":
    st.header("⚙️ Step 8: Generating Test Scripts")
    state = st.session_state.workflow_state

    selected_ids = state.get('selected_scenario_ids', [])
    selected_scenarios = [s for s in state.get('parsed_scenarios', []) if s.get('id', '') in selected_ids]

    generator = SimpleGenerator()
    generated_tests = {}
    progress_bar = st.progress(0)
    status_text = st.empty()

    for idx, scenario in enumerate(selected_scenarios):
        status_text.text(f"📝 Generating test: {scenario.get('scenario_name', '')} ({idx+1}/{len(selected_scenarios)})")

        test_result = generator.generate_test_script(
            scenario=scenario,
            seed_file_path=state.get('seed_file_path', ''),
            page_models=state.get('page_model', {}),
            page_model_files=state.get('page_model_files', {}),
            test_data_files=state.get('test_data_files', {}),
            home_url=state.get('home_url', ''),
            flow_file=state.get('navigation_flow_file', 'output/snapshots/navigation_flow.json')
        )

        file_path = test_result.get('filename', scenario.get('file_path', f"tests/test_{idx}.spec.ts"))
        code = test_result.get('code', '')
        generated_tests[file_path] = code
        
        progress_bar.progress((idx+1)/len(selected_scenarios))

    state['test_scripts'] = generated_tests
    
    status_text.text("✅ All tests generated successfully!")
    st.session_state.workflow_state["current_step"] = "complete"
    st.rerun()

# -------------------------------
# STEP 9: Download Test Artifacts
# -------------------------------
elif current_step == "complete":
    st.header("📦 Step 9: Test Generation Complete")
    state = st.session_state.workflow_state
    st.success("✅ Test generation complete!")

    test_scripts = state.get('test_scripts', {})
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
            if st.button("🔄 Generate More"):
                st.session_state.current_step = 7
                st.rerun()
        with col2b:
            if st.button("🏠 Start New"):
                reset_workflow()
                st.rerun()