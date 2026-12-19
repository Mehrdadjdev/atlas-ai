"""Local MCP access to Atlas's indexed passages over standard input/output."""

import asyncio
import os
from dataclasses import asdict

from mcp import types
from mcp.server import Server
from mcp.server.stdio import stdio_server
from pydantic import ValidationError

from app.db import workspace_engine as get_database_engine
from app.tool_workflow import TOOLS, ToolFunction, run_document_tool

server = Server("atlas-ai")


@server.list_tools()
async def list_tools() -> list[types.Tool]:
    definitions = []
    for tool in TOOLS:
        function = tool["function"]
        definitions.append(
            types.Tool(
                name=function["name"],
                description=function["description"],
                inputSchema=function["parameters"],
                annotations=types.ToolAnnotations(
                    readOnlyHint=True, destructiveHint=False, openWorldHint=False
                ),
            )
        )
    return definitions


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> dict:
    if "ATLAS_ACCESS_FILE" in os.environ or os.getenv("ATLAS_MODE", "local") != "local":
        raise ValueError("Local MCP access is disabled in protected mode.")
    try:
        call = ToolFunction.model_validate({"name": name, "arguments": arguments})
        request = call.validated_arguments()
    except ValidationError as error:
        raise ValueError("Invalid Atlas tool or arguments.") from error

    # The SDK returns exception messages to clients. Keep database details private.
    try:
        passages, _, _ = await asyncio.to_thread(
            run_document_tool, get_database_engine(), request
        )
    except ValidationError as error:
        raise RuntimeError("Check the local Atlas database settings.") from error
    except Exception as error:
        raise RuntimeError("Atlas could not retrieve indexed passages.") from error
    return {"passages": [asdict(passage) for passage in passages]}


async def main() -> None:
    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())
