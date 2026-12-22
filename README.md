# Expense Tracker MCP Server

A beginner-friendly local MCP server that lets an MCP-compatible AI client manage expenses and monthly budgets using natural-language requests. It uses Python, the official MCP Python SDK (FastMCP in SDK v1), and SQLite. The server does not require an LLM API key; your MCP client supplies the AI model.

**Credit:** This is an independently written learning project inspired by [CampusX's Expense Tracker MCP tutorial](https://www.youtube.com/watch?v=tc2oOznpdE0) and [reference repository](https://github.com/campusx-official/expense-tracker-mcp-server). It retains the same teaching style (small functions and direct SQL) and extends the idea with CRUD, search and monthly budgets. It is not a verbatim copy or an official CampusX project.

## Project structure

```text
Expense-Tracker-MCP/
├── main.py           # All tools, database logic and server
├── categories.json   # Allowed expense categories
├── pyproject.toml    # Python dependency
├── expenses.db       # Empty SQLite database; recreated if missing
├── .gitignore        # Prevent accidental upload of personal expenses
└── README.md
```

## 1. Set up on Windows (VS Code)

Use Python 3.10 or later (tested using Python 3.12). Extract the ZIP, open the extracted folder in VS Code, and run these commands in its terminal.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install "mcp==1.29.0"
```

If Python 3.12 isn't installed, use `py -3 -m venv .venv` with a supported version. Calling the virtual environment's Python directly ensures the package is installed in that environment, not globally.

Alternatively, if you already use uv, run `uv sync` from the project folder instead. It reads pyproject.toml and creates .venv.

## 2. Test using MCP Inspector

Install Node.js if you don't have it (Inspector uses npx). From the project folder:

```powershell
npx -y @modelcontextprotocol/inspector .\.venv\Scripts\python.exe main.py
```

Open the Inspector URL shown in the terminal, connect using STDIO, select **Tools**, list tools, and try add_expense first. This tests the server without a chatbot or paid AI API. You can also list resources and read expenses://categories. Use only example data for testing.

You can run the STDIO server directly with `.\.venv\Scripts\python.exe main.py`. It waits for MCP messages; it is not a webpage or normal command-line chatbot. Stop it with Ctrl+C.

## 3. Connect to Claude Desktop

Use an MCP-compatible desktop client; this example uses Claude Desktop on Windows. Install Claude Desktop and sign in. In its settings, locate the Developer/local MCP server configuration and edit the configuration file. On Windows the usual location is:

```text
%APPDATA%\Claude\claude_desktop_config.json
```

Add the following entry, replacing both paths with the actual absolute paths to your extracted project. If the file already has other servers, add this entry inside the existing mcpServers object rather than replacing them.

```json
{
  "mcpServers": {
    "expense-tracker": {
      "command": "E:\\Expense-Tracker-MCP\\.venv\\Scripts\\python.exe",
      "args": ["E:\\Expense-Tracker-MCP\\main.py"]
    }
  }
}
```

Save and fully restart Claude Desktop. Start a conversation and ask Claude to add an expense. Allow the tool call if the client requests approval. Local tool availability and AI usage limits depend on the client/account.

## 4. MCP tools

| Tool | Example arguments | Purpose |
| --- | --- | --- |
| add_expense | date="2026-12-22", amount=250, category="Food", note="Lunch" | Insert expense |
| list_expenses | start_date="2026-12-01", end_date="2026-12-31" | List expenses in a date range (optional dates) |
| summarize | start_date="2026-12-01", end_date="2026-12-31" | Total and category breakdown |
| update_expense | expense_id=1, amount=300 | Update only supplied fields |
| delete_expense | expense_id=1, confirm=false | Preview before deletion; confirm=true permanently deletes |
| search_expenses | query="lunch" | Search category, subcategory or note |
| set_budget | month="2026-12", amount=10000 | Create or replace monthly budget |
| check_budget | month="2026-12" | Compare spending against budget |

Resource: `expenses://categories` provides the valid category names from categories.json. The server validates category names even if the AI client does not read the resource first. Category matching is case-insensitive. Subcategory and note are optional free text.

## 5. How the project works

```text
User -> AI model in MCP client -> MCP tool call
     -> Python function in main.py -> SQLite
     -> tool result -> AI model -> natural-language reply
```

Example: "Add ₹250 for lunch on December 22, 2026."

1. The MCP client discovers the tools exposed by FastMCP.
2. The AI model selects add_expense and forms arguments (date, amount, category, note).
3. Python validates the arguments and inserts the expense into SQLite.
4. The server returns a result with the new expense ID.
5. The AI client formats that result into a normal conversational reply. The
   server provides presentation instructions and clear action confirmations.

The server is not an LLM and does not independently understand natural language. MCP exposes functions and resources to the client. The client's AI decides which available tool to call.

## 6. User-facing presentation

There is no separate website or dashboard. In Claude Desktop (or another MCP
client), ask normal questions and read the resulting conversational answer.
The server continues to return structured data to the AI model for accuracy,
but its instructions ask the model to show concise confirmations, expense
tables, category summaries and budget information in INR, without exposing
raw JSON, tool names or SQL in ordinary replies.

For example, after adding an expense, the client may respond:

> Added ₹250 for lunch in Food on December 22, 2026.

A budget response should show the saved limit, actual spending and remaining
amount (or overspending). A deletion still requires explicit confirmation.
The server cannot force an AI client to obey its presentation instructions
or hide built-in tool calls, approval prompts, or the developer-focused MCP
Inspector. These remain under the client's control.

## 7. Try these prompts in order

1. "Set my December 2026 budget to ₹10,000."
2. "Add ₹250 for lunch (Food) on 2026-12-22."
3. "Add ₹500 for a taxi (Transport) on 2026-12-22."
4. "Show all my December 2026 expenses."
5. "Summarize my December 2026 spending by category."
6. "Check my December 2026 budget." (Expected spending ₹750; remaining ₹9,250.)
7. "Find my lunch expense and change the amount to ₹300."
8. "Show me the taxi expense and ask me before deleting it."

Example data is not included in the initial database. Run these prompts once to populate it. Budget status updates based on saved expenses every time you check it, including edits and deletions.

## 8. Database and design

- expenses: id, date, amount_paise, category, subcategory, note.
- budgets: month, amount_paise.
- Dates use YYYY-MM-DD and budget months use YYYY-MM. A single overall INR budget can be set for each month.
- Amounts must be positive and at most two decimal places. The server stores integer paise (₹1 = 100 paise), but all tools accept and return rupees. Individual amounts are bounded at ₹1 billion.
- SQL parameters are passed with ? placeholders. Missing IDs, invalid dates, invalid categories, blank searches and invalid amounts produce clear tool errors.
- A budget is informational; spending above it is allowed and reported. A negative remaining value means overspending.
- We default to a local STDIO transport for simplicity. There is no custom UI, authentication layer or remote deployment. Do not expose this local server publicly without additional security.
- The delete confirmation argument is a guard, not independent proof that a human consented; review the client's approval prompt for destructive calls. Your AI client may send tool inputs/results to its model provider, so avoid entering sensitive notes if that is unsuitable for you.
- SQLite data persists between sessions. Back up the database privately if you need to preserve personal expenses. Do not push your populated database to a public repository.

## 9. Interview concepts

- MCP host/client/server and server-side tools vs. resources
- FastMCP decorators, function schemas, type hints and docstrings
- Natural language tool selection by an LLM
- STDIO transport and local processes
- SQLite CRUD, parameterized SQL, grouping and persistent storage
- Application validation and simple budget calculations

For your resume, describe this as an **independently implemented tutorial-inspired learning project** and explain the functionality you built and tested. Credit CampusX for the reference idea.
