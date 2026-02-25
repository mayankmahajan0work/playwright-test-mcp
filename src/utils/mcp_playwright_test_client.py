import subprocess
import json
import threading
import queue

# =========================
# MCP CORE CLIENT
# =========================

class MCPClient:
    def __init__(self, command, args):
        self.process = subprocess.Popen(
            [command, *args],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1
        )

        self._responses = queue.Queue()
        self._id_counter = 0

        threading.Thread(target=self._read_stdout, daemon=True).start()

    def _read_stdout(self):
        for line in self.process.stdout:
            line = line.strip()
            if line:
                self._responses.put(json.loads(line))

    def _next_id(self):
        self._id_counter += 1
        return self._id_counter

    def send(self, message):
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

    def request(self, method, params=None):
        request_id = self._next_id()

        message = {
            "jsonrpc": "2.0",
            "id": request_id,
            "method": method
        }

        if params is not None:
            message["params"] = params

        self.send(message)

        while True:
            response = self._responses.get()
            if response.get("id") == request_id:
                return response

    def close(self):
        self.process.terminate()


# =========================
# MCP SESSION
# =========================

class MCPSession:
    def __init__(self):
        self.client = MCPClient(
            command="npx",
            args=["playwright", "run-test-mcp-server"]
        )
        self._initialize()

    def _initialize(self):
        self.client.send({
            "jsonrpc": "2.0",
            "id": 0,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {
                    "name": "python-mcp-client",
                    "version": "1.0.0"
                }
            }
        })

        self.client.send({
            "jsonrpc": "2.0",
            "method": "initialized"
        })

    def list_tools(self):
        response = self.client.request("tools/list")
        return response["result"]["tools"]

    def call_tool(self, name, arguments=None):
        response = self.client.request(
            "tools/call",
            {
                "name": name,
                "arguments": arguments or {}
            }
        )
        return response["result"]

    def close(self):
        self.client.close()


# # =========================
# # PLAYWRIGHT TOOL HELPERS
# # =========================

# class PlaywrightTools:
#     def __init__(self, session: MCPSession):
#         self.session = session

#     def navigate(self, url: str):
#         return self.session.call_tool(
#             "browser_navigate",
#             {"url": url}
#         )

#     def snapshot(self):
#         return self.session.call_tool(
#             "browser_snapshot"
#         )


# =========================
# EXAMPLE USAGE
# =========================

if __name__ == "__main__":
    session = MCPSession()

    print("\nAvailable Tools:")
    for tool in session.list_tools():
        print(f"- {tool['name']}")

    # print("\nAvailable Tools:")
    # for tool in session.list_tools():
    #     print(f"- {tool}")


    # result = session.call_tool(
    #     name="browser_navigate",
    #     arguments={"url": "https://example.com"}
    # )
    # print("\nNavigation Result:")
    # print(result)

    session.close()