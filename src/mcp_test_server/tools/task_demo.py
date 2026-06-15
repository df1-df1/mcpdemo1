import asyncio

from fastmcp.dependencies import Progress


def register(mcp) -> None:
    @mcp.tool(task=True)
    async def background_task(
        duration: int = 10,
        progress: Progress = Progress(),
    ) -> str:
        """Background task demonstrating tasks, progress, and cancellation."""
        await progress.set_total(duration)
        for i in range(duration):
            await progress.set_message(f"Working... {i + 1}/{duration}")
            await asyncio.sleep(1)
            await progress.increment()
        return f"Task completed after {duration}s"

    @mcp.tool(task=False)
    async def sync_only_echo(message: str) -> str:
        """Synchronous echo for comparison (taskSupport forbidden)."""
        return f"Echo: {message}"

    @mcp.tool(task=False)
    def protected_echo(message: str) -> str:
        """Echo that requires a valid Bearer token."""
        return f"Authenticated echo: {message}"
