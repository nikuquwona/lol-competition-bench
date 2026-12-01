"""Expose the controlled search gateway through the official MCP Python SDK."""
import json
import urllib.request

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("benchmark-search")


def request(route, payload):
    req = urllib.request.Request(
        "http://127.0.0.1:8787/bench/" + route,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=120) as response:
        return json.load(response)


@mcp.tool()
def search(query: str) -> dict:
    """Search the web within this question's fixed historical time boundary."""
    return request("search", {"query": query})


@mcp.tool()
def fetch(id: str) -> dict:
    """Read the captured content of a document ID returned by search."""
    return request("fetch", {"id": id})


if __name__ == "__main__":
    mcp.run(transport="stdio")
