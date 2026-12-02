from fastapi_canon import Feature
from fastapi_canon.integrations.mcp import McpMount

from .tools import server

mcp_feature = Feature(
    name="mcp",
    integrations=[McpMount(server=server, namespace="snipcast")],
)
