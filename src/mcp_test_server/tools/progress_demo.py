import asyncio

from fastmcp import Context
from fastmcp.dependencies import CurrentContext, Progress


def register(mcp) -> None:
    @mcp.tool(task=False)
    async def slow_progress(
        steps: int = 5,
        progress: Progress = Progress(),
        ctx: Context = CurrentContext(),
    ) -> str:
        """Simulate a multi-step operation and report progress."""
        await progress.set_total(steps)
        for i in range(steps):
            message = f"Step {i + 1}/{steps}"
            await progress.set_message(message)
            await asyncio.sleep(1)
            await progress.increment()
            await ctx.report_progress(i + 1, steps, message)
        return f"Completed {steps} steps"
