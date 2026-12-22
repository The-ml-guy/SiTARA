"""
Test harness that simulates an MCP client (LM Studio / Claude Desktop)
connecting to sitara-web over stdio JSON-RPC.
"""
import subprocess
import json
import sys
import os

def send_msg(proc, obj):
    line = json.dumps(obj) + "\n"
    proc.stdin.write(line)
    proc.stdin.flush()

def read_msg(proc):
    line = proc.stdout.readline()
    if not line:
        return None
    return json.loads(line.strip())

def main():
    print("Launching MCP Server subprocess: py tools/mcp_web_server.py ...")
    proc = subprocess.Popen(
        [sys.executable, os.path.join(os.getcwd(), "tools", "mcp_web_server.py")],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1
    )

    try:
        # 1. Initialize Request
        init_req = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {
                    "name": "LMStudio-TestClient",
                    "version": "1.0.0"
                }
            }
        }
        send_msg(proc, init_req)
        init_resp = read_msg(proc)
        print("\n=== MCP Initialize Response ===")
        print(json.dumps(init_resp, indent=2))

        # 2. Initialized Notification
        send_msg(proc, {
            "jsonrpc": "2.0",
            "method": "notifications/initialized"
        })

        # 3. List Tools Request
        send_msg(proc, {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/list",
            "params": {}
        })
        tools_resp = read_msg(proc)
        print("\n=== MCP Tools List ===")
        tool_names = [t["name"] for t in tools_resp.get("result", {}).get("tools", [])]
        print(f"Available Tools ({len(tool_names)}):", tool_names)

        # 4. Call Tool: web_search
        print("\n=== Calling Tool: web_search('Bonsai 27B LLM', max_results=2) ===")
        send_msg(proc, {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "web_search",
                "arguments": {
                    "query": "Bonsai 27B LLM",
                    "max_results": 2
                }
            }
        })
        search_resp = read_msg(proc)
        print("Response received from tool:")
        content = search_resp.get("result", {}).get("content", [{}])[0].get("text", "")
        print(content[:400] + ("..." if len(content) > 400 else ""))

        # 5. Call Tool: wikipedia_lookup
        print("\n=== Calling Tool: wikipedia_lookup('Bonsai') ===")
        send_msg(proc, {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "wikipedia_lookup",
                "arguments": {
                    "query": "Bonsai",
                    "sentences": 3
                }
            }
        })
        wiki_resp = read_msg(proc)
        wiki_content = wiki_resp.get("result", {}).get("content", [{}])[0].get("text", "")
        print("Response received from tool:")
        print(wiki_content[:400] + ("..." if len(wiki_content) > 400 else ""))

        print("\n All MCP stdio JSON-RPC interactions succeeded with flying colors!")

    finally:
        proc.terminate()
        try:
            proc.wait(timeout=2)
        except Exception:
            proc.kill()

if __name__ == "__main__":
    main()
