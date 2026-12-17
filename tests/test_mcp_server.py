from unittest.mock import Mock

import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from app import mcp_server, tool_workflow
from app.ingestion import PdfChunk, TextChunk
from app.retrieval import RerankedHit

pytestmark = pytest.mark.asyncio


async def test_mcp_lists_and_runs_only_read_only_document_tools(monkeypatch):
    engine = Mock()
    monkeypatch.setattr(mcp_server, "get_database_engine", lambda: engine)
    chunk = TextChunk("ops/relay.md", 2, 4, "Inspect the relay.")
    search = Mock(return_value=[RerankedHit(chunk, 0.1, 1, None, 1.0)])
    read = Mock(return_value=[PdfChunk("Setup.pdf", 7, "Install the driver.")])
    monkeypatch.setattr(tool_workflow, "retrieve_reranked", search)
    monkeypatch.setattr(tool_workflow, "load_document_passages", read)

    async with create_connected_server_and_client_session(mcp_server.server) as client:
        tools = (await client.list_tools()).tools
        assert {tool.name for tool in tools} == {
            "search_index",
            "read_indexed_document",
        }
        for tool in tools:
            assert tool.annotations.readOnlyHint
            assert not tool.annotations.openWorldHint
            assert not tool.inputSchema["additionalProperties"]

        result = await client.call_tool("search_index", {"query": " relay "})
        assert not result.isError
        assert result.structuredContent == {
            "passages": [
                {
                    "source_id": "ops/relay.md",
                    "start_line": 2,
                    "end_line": 4,
                    "text": "Inspect the relay.",
                }
            ]
        }
        result = await client.call_tool(
            "read_indexed_document", {"source_id": "Setup.pdf"}
        )
        assert not result.isError
        assert result.structuredContent == {
            "passages": [
                {
                    "source_id": "Setup.pdf",
                    "page_number": 7,
                    "text": "Install the driver.",
                }
            ]
        }

    assert engine.execution_options.call_count == 2
    for call in engine.execution_options.call_args_list:
        assert call.kwargs == {"postgresql_readonly": True}
    readonly = engine.execution_options.return_value
    search.assert_called_once_with(readonly, query="relay", limit=4)
    read.assert_called_once_with(readonly, "Setup.pdf", limit=4)


async def test_mcp_rejects_bad_requests_before_database_access(monkeypatch):
    database = Mock()
    monkeypatch.setattr(mcp_server, "get_database_engine", database)
    async with create_connected_server_and_client_session(mcp_server.server) as client:
        for name, args in [
            ("delete_document", {"source_id": "test.md"}),
            ("search_index", {"query": " "}),
            ("search_index", {"query": "x" * 401}),
            ("read_indexed_document", {"source_id": "test.md", "limit": 50}),
            ("read_indexed_document", {"source_id": 1}),
        ]:
            result = await client.call_tool(name, args)
            assert result.isError
    database.assert_not_called()


async def test_mcp_database_errors_do_not_expose_internal_details(monkeypatch):
    database = Mock(side_effect=RuntimeError("private connection details"))
    monkeypatch.setattr(mcp_server, "get_database_engine", database)
    async with create_connected_server_and_client_session(mcp_server.server) as client:
        result = await client.call_tool(
            "read_indexed_document", {"source_id": "test.md"}
        )
    assert result.isError
    assert "private connection details" not in result.model_dump_json()
    assert "could not retrieve" in result.content[0].text
