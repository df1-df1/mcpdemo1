import asyncio


def register(mcp) -> None:
    @mcp.tool(task=False)
    async def cancellable_work(duration: int = 30) -> str:
        """Long-running work that can be interrupted via notifications/cancelled."""
        for _ in range(duration):
            await asyncio.sleep(1)
        return "Finished without cancellation"
