import asyncio
import multiprocessing as mp
from collections.abc import Callable
from multiprocessing.connection import Connection
from typing import Any

from .domain import Problem


def _entry(output: Connection, function: Callable[..., Any], args: tuple[Any, ...]) -> None:
    try:
        output.send(("ok", function(*args)))
    except Problem as error:
        output.send(("error", error.status, error.code, error.message))
    except Exception:
        output.send(("error", 500, "processing_failed", "The local worker could not finish."))
    finally:
        output.close()


async def run_worker(function: Callable[..., Any], args: tuple[Any, ...], seconds: int) -> Any:
    context = mp.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(target=_entry, args=(sender, function, args), daemon=True)
    try:
        process.start()
        sender.close()
        async with asyncio.timeout(seconds):
            while not receiver.poll():
                if not process.is_alive() and not receiver.poll():
                    raise Problem(500, "worker_stopped", "The local worker stopped unexpectedly.")
                await asyncio.sleep(0.05)
            # The child publishes bounded, application-generated messages.
            result = await asyncio.to_thread(receiver.recv)
        if result[0] == "error":
            raise Problem(*result[1:])
        return result[1]
    except TimeoutError as error:
        raise Problem(
            504, "processing_timeout", "Processing reached the configured deadline."
        ) from error
    except (EOFError, OSError) as error:
        raise Problem(500, "worker_stopped", "The local worker stopped unexpectedly.") from error
    finally:
        sender.close()
        if process.pid is not None:
            if process.is_alive():
                process.terminate()
            await asyncio.to_thread(process.join, 1)
            if process.is_alive():
                process.kill()
                await asyncio.to_thread(process.join)
            process.close()
        receiver.close()
