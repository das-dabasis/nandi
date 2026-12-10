from pathlib import Path
import sys
from types import ModuleType
from unittest.mock import MagicMock, patch

import pytest

from genie_assistant.tor_browser.launcher import LaunchError, browser_files, launch, main, onion_reachable


def test_missing_tor_browser_is_actionable(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--tor-browser", str(tmp_path)]) == 1
    assert "Tor Browser was not found" in capsys.readouterr().err


def test_browser_files_accepts_installation_folder(tmp_path: Path) -> None:
    browser = tmp_path / "Browser"
    profile = browser / "TorBrowser" / "Data" / "Browser" / "profile.default"
    profile.mkdir(parents=True)
    binary = browser / "firefox.exe"
    binary.touch()
    with patch("genie_assistant.tor_browser.launcher.os.name", "nt"):
        assert browser_files(tmp_path) == (binary, profile)


def test_socks_connection_failure_returns_false() -> None:
    with patch("genie_assistant.tor_browser.launcher.socket.create_connection", side_effect=OSError):
        assert not onion_reachable("127.0.0.1", 9150)


def test_socks_connection_targets_only_requested_onion() -> None:
    connection = MagicMock()
    connection.__enter__.return_value = connection
    connection.recv.side_effect = [b"\x05\x00", b"\x05\x00\x00\x01"]
    with patch("genie_assistant.tor_browser.launcher.socket.create_connection", return_value=connection):
        assert onion_reachable("127.0.0.1", 9150)
    request = connection.sendall.call_args_list[1].args[0]
    assert b"g7ejphhubv5idbbu3hb3wawrs5adw7tkx7yjabnf65xtzztgg4hcsqqd.onion" in request
    assert request.endswith(b"\x00\x50")


def test_driver_failure_is_actionable(tmp_path: Path) -> None:
    browser = tmp_path / "Browser"
    profile = browser / "TorBrowser" / "Data" / "Browser" / "profile.default"
    profile.mkdir(parents=True)
    (browser / "firefox.exe").touch()
    selenium = ModuleType("selenium")
    selenium.webdriver = MagicMock()
    exceptions = ModuleType("selenium.common.exceptions")

    class DriverError(Exception):
        msg = "unsupported Firefox version"

    exceptions.WebDriverException = DriverError
    service = ModuleType("selenium.webdriver.firefox.service")
    service.Service = MagicMock()
    selenium.webdriver.Firefox.side_effect = DriverError()
    with patch.dict(sys.modules, {
        "selenium": selenium,
        "selenium.common": ModuleType("selenium.common"),
        "selenium.common.exceptions": exceptions,
        "selenium.webdriver": selenium.webdriver,
        "selenium.webdriver.firefox": ModuleType("selenium.webdriver.firefox"),
        "selenium.webdriver.firefox.service": service,
    }), patch("genie_assistant.tor_browser.launcher.os.name", "nt"):
        with pytest.raises(LaunchError, match="compatible geckodriver.*unsupported Firefox version"):
            launch(tmp_path, None, 1)


def test_wait_rejects_invalid_value() -> None:
    with pytest.raises(SystemExit):
        main(["--wait", "0"])
