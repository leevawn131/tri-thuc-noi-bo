#!/usr/bin/env python3
"""Lightweight TCP proxy forwarding 0.0.0.0:11435 -> 127.0.0.1:11434.

Ollama on Linux often binds strictly to 127.0.0.1:11434. Running this proxy
allows Docker containers (via host.docker.internal:11435) to reach the host's
GPU-accelerated Ollama runtime without modifying host systemd services or
running a duplicate containerized Ollama instance.
"""

import argparse
import asyncio
import signal
import sys


async def pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while True:
            chunk = await reader.read(65536)
            if not chunk:
                break
            writer.write(chunk)
            await writer.drain()
    except (ConnectionResetError, BrokenPipeError, asyncio.CancelledError):
        pass
    finally:
        try:
            writer.close()
        except Exception:
            pass


async def handle_client(
    client_reader: asyncio.StreamReader,
    client_writer: asyncio.StreamWriter,
    target_host: str,
    target_port: int,
) -> None:
    try:
        server_reader, server_writer = await asyncio.open_connection(target_host, target_port)
    except OSError:
        client_writer.close()
        return

    await asyncio.gather(
        pipe(client_reader, server_writer),
        pipe(server_reader, client_writer),
        return_exceptions=True,
    )


async def run_proxy(listen_host: str, listen_port: int, target_host: str, target_port: int) -> None:
    server = await asyncio.start_server(
        lambda r, w: handle_client(r, w, target_host, target_port),
        host=listen_host,
        port=listen_port,
    )
    print(f"Ollama TCP bridge listening on {listen_host}:{listen_port} -> {target_host}:{target_port}", flush=True)
    stop_event = asyncio.Event()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    async with server:
        await stop_event.wait()


def main() -> int:
    parser = argparse.ArgumentParser(description="Forward Docker bridge traffic to local Ollama")
    parser.add_argument("--listen-host", default="0.0.0.0")
    parser.add_argument("--listen-port", type=int, default=11435)
    parser.add_argument("--target-host", default="127.0.0.1")
    parser.add_argument("--target-port", type=int, default=11434)
    args = parser.parse_args()

    try:
        asyncio.run(run_proxy(args.listen_host, args.listen_port, args.target_host, args.target_port))
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
