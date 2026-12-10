"""Open the requested onion page in a visible Tor Browser session."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import socket
import sys
import time


ONION_HOST = "g7ejphhubv5idbbu3hb3wawrs5adw7tkx7yjabnf65xtzztgg4hcsqqd.onion"
ONION_URL = f"http://{ONION_HOST}/"


class LaunchError(Exception):
    """A setup or connection problem with an actionable message."""


def browser_files(root: Path) -> tuple[Path, Path]:
    browser = root / "Browser" if (root / "Browser").is_dir() else root
    binary = browser / ("firefox.exe" if os.name == "nt" else "firefox")
    profile = browser / "TorBrowser" / "Data" / "Browser" / "profile.default"
    if not binary.is_file() or not profile.is_dir():
        raise LaunchError(
            f"Tor Browser was not found at {root}. Pass --tor-browser with the "
            "Tor Browser installation folder (the folder containing Browser)."
        )
    return binary, profile


def onion_reachable(proxy_host: str, proxy_port: int, timeout: float = 5,
                    *, destination: str = ONION_HOST, port: int = 80) -> bool:
    """Ask Tor's SOCKS proxy to connect; send no HTTP request or site data."""
    def receive(sock: socket.socket, count: int) -> bytes:
        data = b""
        while len(data) < count:
            chunk = sock.recv(count - len(data))
            if not chunk:
                break
            data += chunk
        return data

    try:
        with socket.create_connection((proxy_host, proxy_port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall(b"\x05\x01\x00")
            if receive(sock, 2) != b"\x05\x00":
                return False
            host = destination.encode("ascii")
            sock.sendall(b"\x05\x01\x00\x03" + bytes([len(host)]) + host + port.to_bytes(2, "big"))
            reply = receive(sock, 4)
            return len(reply) == 4 and reply[0] == 5 and reply[1] == 0
    except (OSError, TimeoutError):
        return False


def start_browser(root: Path, driver_path: Path | None = None) -> object:
    binary, profile = browser_files(root)
    try:
        from selenium import webdriver
        from selenium.common.exceptions import WebDriverException
        from selenium.webdriver.firefox.service import Service
    except ImportError as exc:
        raise LaunchError("Selenium is missing. Install it with: python -m pip install selenium") from exc

    options = webdriver.FirefoxOptions()
    options.binary_location = str(binary)
    options.profile = str(profile)  # Selenium copies the profile for this session.
    options.set_preference("network.proxy.type", 1)
    options.set_preference("network.proxy.socks", "127.0.0.1")
    options.set_preference("network.proxy.socks_port", 9150)
    options.set_preference("network.proxy.socks_remote_dns", True)
    options.set_preference("network.proxy.no_proxies_on", "")
    try:
        if driver_path and not driver_path.is_file():
            raise LaunchError(f"geckodriver was not found at {driver_path}.")
        service = Service(executable_path=str(driver_path)) if driver_path else Service()
        driver = webdriver.Firefox(options=options, service=service)
    except WebDriverException as exc:
        raise LaunchError(
            "Tor Browser could not start with geckodriver. Install a compatible "
            "geckodriver and pass --driver PATH; check that its version supports "
            f"the installed Tor Browser. Driver error: {exc.msg}"
        ) from exc

    driver.set_page_load_timeout(30)
    return driver


def launch(root: Path, driver_path: Path | None, wait_seconds: int) -> object:
    from selenium.common.exceptions import WebDriverException

    driver = start_browser(root, driver_path)
    try:
        print("Waiting for Tor to connect to the onion site...", flush=True)
        deadline = time.monotonic() + wait_seconds
        while time.monotonic() < deadline:
            if onion_reachable("127.0.0.1", 9150):
                break
            time.sleep(2)
        else:
            raise LaunchError(
                "The onion site is unreachable through Tor, or Tor has not connected. "
                "Check Tor Browser's connection screen and the onion address, then retry."
            )

        driver.set_page_load_timeout(45)
        driver.get(ONION_URL)
        document_url = driver.execute_script("return document.documentURI")
        if driver.current_url.startswith("about:neterror") or str(document_url).startswith("about:neterror"):
            raise LaunchError("The onion site is unreachable in Tor Browser. Check its address and availability.")
        print(f"Opened {ONION_URL} in Tor Browser. Browser stays visible until you press Enter or Ctrl+C.", flush=True)
        return driver
    except WebDriverException as exc:
        driver.quit()
        raise LaunchError(f"The onion site could not be opened in Tor Browser: {exc.msg}") from exc
    except Exception:
        driver.quit()
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Open the requested onion page in visible Tor Browser.")
    parser.add_argument(
        "--tor-browser", type=Path,
        default=Path.home() / "Desktop" / "Tor Browser",
        help="Tor Browser installation folder (default: ~/Desktop/Tor Browser)",
    )
    parser.add_argument("--driver", type=Path, help="Path to a compatible geckodriver executable")
    parser.add_argument("--wait", type=int, default=120, help="Seconds to wait for Tor and the onion site")
    args = parser.parse_args(argv)
    if args.wait < 1:
        parser.error("--wait must be at least 1 second")
    try:
        driver = launch(args.tor_browser, args.driver, args.wait)
    except LaunchError as exc:
        print(f"Tor launcher error: {exc}", file=sys.stderr)
        return 1
    try:
        try:
            input("Press Enter to close Tor Browser...\n")
        except EOFError:
            while True:
                time.sleep(60)
    except KeyboardInterrupt:
        pass
    finally:
        driver.quit()
    return 0
