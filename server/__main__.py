import asyncio
import logging
import os
import signal

from . import __version__
from .lobby import Lobby
from .web import Server


async def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    host, port = os.environ.get("HOST", "0.0.0.0"), int(os.environ.get("PORT", "8080"))
    lobby = Lobby()
    web = Server(lobby)
    server = await asyncio.start_server(web.handle, host, port, limit=16384)
    housekeeping = asyncio.create_task(lobby.housekeeping())
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:  # Windows
            pass
    logging.getLogger("sanctum-mortis").info("Sanctum Mortis %s listening on http://%s:%s", __version__, host, port)
    await stop.wait()
    housekeeping.cancel()
    server.close()
    for writer in list(web.writers):
        writer.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
