# Playwright Test Automation with LangGraph & Streamlit

An AI-powered test automation framework that generates end-to-end Playwright tests from user stories using a multi-agent LangGraph workflow.

## 🎯 Overview

This project uses a **5-agent architecture** to automatically:
1. **Explore** your web application
2. **Model** UI pages as reusable page objects
3. **Plan** test scenarios from user stories
4. **Generate** test data
5. **Create** executable Playwright test scripts

## 🏗️ Architecture

### Agent Workflow

```
User Story → Explorer → Page Modeler → Planner → Test Data Generator → Generator → Playwright Tests
```

### Agents

1. **Explorer Agent** (`workflow_3/agents/explorer.py`)
   - Navigates the application using Playwright MCP
   - Discovers pages, UI elements, and navigation flows
   - Captures page snapshots and element locators
   - Outputs: `output/snapshots/`, `output/locators/`

2. **Page Modeler Agent** (`workflow_3/agents/page_modeler.py`)
   - Converts raw exploration data into structured page models
   - Groups locators into logical categories (selectors, actions, inputs, assertions)
   - Generates TypeScript Page Object files
   - Outputs: `output/pages/`

3. **Planner Agent** (`workflow_3/agents/planner.py`)
   - Parses user stories into actionable test scenarios
   - Creates structured test plans with steps and assertions
   - Maps actions to discovered page elements
   - Outputs: Parsed test scenarios with page references

4. **Test Data Generator** (`workflow_3/agents/test_data_generator.py`)
   - Generates scenario-specific test data
   - Creates strongly-typed TypeScript data files
   - Supports data-driven testing patterns
   - Outputs: `output/test_data/`

5. **Generator Agent** (`workflow_3/agents/generator.py`)
   - Combines page models, test plans, and test data
   - Generates complete Playwright test scripts
   - Applies best practices (async/await, proper waits, error handling)
   - Outputs: Ready-to-run `.spec.ts` files

## 🚀 Getting Started

### Prerequisites

- **Python 3.10+**
- **Node.js 18+** (for Playwright)
- **uv** (Python package manager)
- **Playwright** (installed via npm)
- **OpenAI API Key**

### Installation

1. **Clone the repository**
   ```bash
   git clone <your-repo-url>
   cd playwright_test_mcp
   ```

2. **Install Python dependencies**
   ```bash
   uv sync
   # or
   uv pip install -e .
   ```

3. **Install Playwright**
   ```bash
   npm install
   npx playwright install chromium
   ```

4. **Configure environment variables**
   
   Create a `.env` file in the project root:
   ```env
   OPENAI_API_KEY=your_openai_api_key_here
   ```

### Running the Application

Start the Streamlit UI:
```bash
streamlit run streamlit_app_3.py
```

The app will open in your browser at `http://localhost:8501`

## 📖 Usage

### Basic Workflow

1. **Enter User Story**
   - Describe the test scenario in plain language
   - Example: *"As a user, I want to search for a product and add it to cart"*

2. **Provide Application URL**
   - Enter the starting URL of your application
   - Example: `https://demo.playwright.dev/todomvc`

3. **Configure Options** (Optional)
   - Seed file path for authentication setup
   - Force regenerate existing page models
   - Upload custom page models or test data

4. **Click "Explore App"**
   - Explorer agent navigates and discovers pages
   - Page Modeler generates page objects automatically

5. **Review Generated Plan**
   - View parsed test scenarios
   - See page references and test steps

6. **Select Scenarios**
   - Choose which scenarios to generate tests for
   - Or select all scenarios at once

7. **Generate Tests**
   - Generator creates Playwright test scripts
   - Download tests as a ZIP file

8. **Run Tests**
   ```bash
   npx playwright test tests/your-test.spec.ts
   ```

## 📁 Project Structure

```
playwright_test_mcp/
├── streamlit_app_3.py          # Main Streamlit UI
├── workflow_3/                 # Agent workflow
│   ├── agents/
│   │   ├── explorer.py         # UI exploration
│   │   ├── page_modeler.py     # Page object generation
│   │   ├── planner.py          # Test planning
│   │   ├── test_data_generator.py
│   │   └── generator.py        # Test code generation
│   ├── state.py                # Workflow state management
│   └── utils/                  # Utility functions
├── tools/                      # MCP Playwright client
│   ├── mcp_playwright_test_client.py
│   └── snapshot_converter.py
├── output/                     # Generated artifacts
│   ├── snapshots/              # Page snapshots
│   ├── locators/               # Element locators
│   ├── pages/                  # Page objects (TS)
│   └── test_data/              # Test data (TS)
├── tests/                      # Generated test files
├── playwright.config.ts        # Playwright configuration
├── pyproject.toml              # Python dependencies
└── package.json                # Node.js dependencies
```

## 🔧 Configuration

### Playwright Configuration

Edit `playwright.config.ts` to customize:
- Browser types (chromium, firefox, webkit)
- Viewport size
- Base URL
- Timeout settings
- Screenshot/video capture

### Agent Configuration

Agents can be configured in `streamlit_app_3.py`:
```python
# Model selection
explorer = SimpleExplorer(model="gpt-4o-mini", temperature=0.7)
modeler = PageModeler(model="gpt-4o-mini", temperature=0.3)
planner = SimplePlanner(model="gpt-4o-mini", temperature=0.3)
```

### Environment Variables

Required:
- `OPENAI_API_KEY` - Your OpenAI API key

Optional:
- `OPENAI_BASE_URL` - Custom OpenAI endpoint
- `OPENAI_API_VERSION` - API version

## 🧪 Example User Stories

### E-commerce Flow
```
As a user, I want to:
1. Search for "laptop" in the product catalog
2. Filter results by price range $500-$1000
3. Select the first product
4. Add it to cart
5. Proceed to checkout
6. Verify the cart contains 1 item with correct price
```

### Login & Navigation
```
As a user, I want to:
1. Login with valid credentials
2. Navigate to Settings page
3. Update profile information
4. Save changes
5. Verify success message appears
```

## 📊 Output Artifacts

### Generated Files

- **Page Snapshots** (`output/snapshots/*.md`) - Human-readable page structure
- **Locators** (`output/locators/*.json`) - Element locators in JSON format
- **Page Objects** (`output/pages/*.ts`) - TypeScript page object classes
- **Test Data** (`output/test_data/*.ts`) - Structured test data files
- **Test Scripts** (`tests/*.spec.ts`) - Executable Playwright tests

### Example Page Object
```typescript
export class LoginPage {
  readonly page: Page;
  
  constructor(page: Page) {
    this.page = page;
  }
  
  // Selectors
  async getUsernameInput() {
    return this.page.locator('#username');
  }
  
  // Actions
  async login(username: string, password: string) {
    await this.getUsernameInput().fill(username);
    await this.getPasswordInput().fill(password);
    await this.getLoginButton().click();
  }
  
  // Assertions
  async expectLoginSuccess() {
    await expect(this.page).toHaveURL(/dashboard/);
  }
}
```

## 🛠️ Troubleshooting

### Common Issues

1. **MCP Connection Errors**
   - Ensure Playwright is installed: `npx playwright install`
   - Check `auth_state.json` exists for authenticated apps

2. **Agent Timeouts**
   - Increase timeout in agent configuration
   - Check network connectivity to application

3. **OpenAI API Errors**
   - Verify API key in `.env`
   - Check API rate limits and quota

4. **Generated Tests Fail**
   - Review page snapshots for accuracy
   - Check if application structure changed
   - Regenerate page models with "Force regenerate" option

## 🤝 Contributing

Contributions welcome! Please:
1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Submit a pull request

## 📝 License

[Add your license here]

## 🙏 Acknowledgments

- Built with [LangChain](https://www.langchain.com/) and [LangGraph](https://www.langchain.com/langgraph)
- Uses [Playwright](https://playwright.dev/) for browser automation
- UI powered by [Streamlit](https://streamlit.io/)
- MCP (Model Context Protocol) for browser control

---

**Need help?** Open an issue or check the documentation in `tools.md`
