"""Emit the local engine's function definitions without connecting to a model."""

import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp import Client

from miyu.bridge import create_server


async def main():
    with TemporaryDirectory() as tmp:
        async with Client(create_server(Path(tmp), require_check=True)) as client:
            tools = (await client.list_tools()).tools
            functions = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.input_schema,
                    },
                }
                for t in tools
            ]
            print(json.dumps(functions, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    asyncio.run(main())
