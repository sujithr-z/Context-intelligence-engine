"""
Standalone smoke-test for the Research Integration MCP Server.

Run this from the project root (with your virtualenv active):

    python test_client.py

It spawns the server exactly the way Claude Desktop would (as a subprocess
over stdio), lists the available tools, and calls a few of them so you can
sanity-check the server without needing a full MCP host application.

This does NOT require Claude Desktop or the MCP Inspector -- it's a plain
Python script using the official `mcp` client SDK.
"""
import asyncio

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main() -> None:
    server_params = StdioServerParameters(
        command="python",
        args=["-m", "research_mcp.server", "--transport", "stdio"],
    )

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            tools = await session.list_tools()
            print("=== Available tools ===")
            for t in tools.tools:
                desc = (t.description or "").strip().splitlines()[0]
                print(f"  - {t.name}: {desc}")

            print("\n=== list_files('.') ===")
            result = await session.call_tool("list_files", {"dir_path": "."})
            for block in result.content:
                print(getattr(block, "text", block))

            print("\n=== search_docs('the') ===")
            result = await session.call_tool("search_docs", {"query": "the", "limit": 5})
            for block in result.content:
                print(getattr(block, "text", block))

            print("\n=== list_repo_files('modelcontextprotocol/servers') ===")
            result = await session.call_tool(
                "list_repo_files", {"repo_url": "modelcontextprotocol/servers", "path": ""}
            )
            for block in result.content:
                print(getattr(block, "text", block))


if __name__ == "__main__":
    asyncio.run(main())
