

# Playwright Test Automation with LangChain, Playwright & Streamlit

An AI-powered test automation framework that generates end-to-end Playwright tests from user stories using a multi-agent workflow (see `workflow/`).

An AI-powered test automation framework that generates end-to-end Playwright tests from user stories using a multi-agent workflow powered by LangChain, OpenAI, and Playwright.



## 🎯 Overview

This project uses a **multi-agent architecture** to:
1. **Explore** your web application
2. **Model** UI pages as reusable page objects
3. **Plan** test scenarios from user stories
4. **Generate** test data
5. **Execute** test scenarios and capture evidence
6. **Verify** results and generate verdicts
7. **Create** executable Playwright test scripts



## 🏗️ Architecture

### Agent Workflow (workflow/agents)

```mermaid
graph TD
    A[User Story] --> B[Explorer]
    B --> C[Page Modeler]
    C --> D[Planner]
    D --> E[Test Data Generator]
    E --> F[Test Executor]
    F --> G[Results Generator]
    G --> H[Code Generator]
    H --> I[Playwright Test Scripts]
```

### Agents

1. **Explorer Agent** (`workflow/agents/explorer.py`)
   - Discovers navigation steps, page structure, and UI elements
   - Outputs: Snapshots, locators

2. **Page Modeler Agent** (`workflow/agents/page_modeler.py`)
   - Converts explorer output into logical UI page models
   - Groups locators into selectors, actions, inputs, assertions
   - Outputs: Page object files

3. **Planner Agent** (`workflow/agents/planner.py`)
   - Reads navigation flow and page models
   - Generates structured test plan markdown from user stories
   - Outputs: Parsed test scenarios

4. **Test Data Generator Agent** (`workflow/agents/test_data_generator.py`)
   - Generates scenario-specific, strongly-typed test data
   - Outputs: Test data files

5. **Test Executor Agent** (`workflow/agents/test_executor.py`)
   - Executes test scenarios via Playwright MCP
   - Captures execution evidence (snapshots, screenshots, DOM states)
   - Outputs: Execution reports

6. **Results Generator Agent** (`workflow/agents/results_generator.py`)
   - Analyzes execution evidence against expected results
   - Produces pass/fail verdicts with reasoning and confidence scores
   - Outputs: Verification results

7. **Code Generator Agent** (`workflow/agents/code_generator.py`)
   - Generates Playwright test scripts (TypeScript) from execution reports
   - Outputs: `.spec.ts` files



## 🚀 Getting Started

### Prerequisites

- **Python 3.11+**
- **Node.js 18+** (for Playwright)
- **Playwright** (installed via npm)
- **OpenAI API Key**

#### (Optional) Bypass Authentication with save-auth.js

If your application requires login, you can use the provided `save-auth.js` script to generate a Playwright authentication state file (`auth_state.json`).

**Steps:**
1. Run the script:
   ```bash
   node save-auth.js
   ```
2. Follow the prompts to log in to your application in the browser window that opens.
3. After successful login, the script will save your session cookies and tokens to `auth_state.json` in the project root.

This file will be used by Playwright and the agents to bypass the login step during test execution.

### Installation

```bash
git clone <your-repo-url>
cd playwright_test_mcp
pip install -r requirements.txt
npm install
npx playwright install chromium
```

Create a `.env` file in the project root:
```
OPENAI_API_KEY=your_openai_api_key_here
```

### Running the Application

```bash
streamlit run main.py
```
The app will open in your browser at `http://localhost:8501`.



## 📖 Functionality

- **Input**: User story and app URL
- **Exploration**: Automated UI exploration and snapshotting
- **Modeling**: Page object model generation
- **Planning**: Test scenario planning from user stories
- **Test Data**: Scenario-specific data generation
- **Execution**: Automated test execution and evidence capture
- **Results**: Intelligent verification and verdicts
- **Code Generation**: Playwright test script generation



## 📁 Project Structure

```
playwright_test_mcp/
├── main.py
├── workflow/
│   ├── agents/
│   │   ├── explorer.py
│   │   ├── page_modeler.py
│   │   ├── planner.py
│   │   ├── test_data_generator.py
│   │   ├── test_executor.py
│   │   ├── results_generator.py
│   │   └── code_generator.py
│   ├── state.py
│   └── utils/
├── output/
│   ├── snapshots/
│   ├── locators/
│   ├── pages/
│   ├── test_data/
│   ├── execution/
│   ├── results/
│   └── test_plans/
├── tests/
├── requirements.txt
├── package.json
└── playwright.config.ts
```

## 🔧 Configuration

### Playwright Configuration

Edit `playwright.config.ts` to customize:
- Browser types (chromium, firefox, webkit)
- Viewport size
- Base URL
- Timeout settings
- Screenshot/video capture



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
- **Execution Reports** (`output/execution/`) - Test execution evidence
- **Results** (`output/results/`) - Verification verdicts
- **Test Plans** (`output/test_plans/*.md`) - Markdown test plans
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

- Built with [LangChain](https://www.langchain.com/)
- Uses [Playwright](https://playwright.dev/) for browser automation
- UI powered by [Streamlit](https://streamlit.io/)
- MCP (Model Context Protocol) for browser control

---



**Need help?** Open an issue or check the documentation in `tools.md`
