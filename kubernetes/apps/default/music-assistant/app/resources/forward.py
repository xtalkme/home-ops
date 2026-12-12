"""Relay the pod address to Music Assistant's webserver (sidecar).

The webserver listens on the IoT address only (bind_ip, see bootstrap.py), so
the pod address the Service, Envoy and the kubelet use has nothing on 8095.
This accepts on POD_IP:LISTEN_PORT and pipes each connection to
TARGET_IP:TARGET_PORT. Both are addresses of this pod, so the two sockets
don't clash. Music Assistant trusts no source address for login (only the
Home Assistant ingress site, which isn't used here), so the relay doesn't
change who can sign in.
"""

import asyncio
import os
import sys

LISTEN = (os.environ["POD_IP"], int(os.environ.get("LISTEN_PORT", "8095")))
TARGET = (os.environ["TARGET_IP"], int(os.environ.get("TARGET_PORT", "8095")))


async def pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
        if writer.can_write_eof():
            writer.write_eof()
    except (ConnectionError, OSError):
        pass


async def handle(client_r: asyncio.StreamReader, client_w: asyncio.StreamWriter) -> None:
    try:
        target_r, target_w = await asyncio.open_connection(*TARGET)
    except OSError as err:
        print(f"connect to {TARGET[0]}:{TARGET[1]} failed: {err}", file=sys.stderr, flush=True)
        client_w.close()
        return
    try:
        await asyncio.gather(pipe(client_r, target_w), pipe(target_r, client_w))
    finally:
        for w in (client_w, target_w):
            w.close()


async def main() -> None:
    server = await asyncio.start_server(handle, *LISTEN)
    print(f"forwarding {LISTEN[0]}:{LISTEN[1]} -> {TARGET[0]}:{TARGET[1]}", flush=True)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
