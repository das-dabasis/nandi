"""Browser UI and research storage shared by the desktop launchers."""
import json
import logging
import re
import threading

from PySide6.QtCore import QObject, Property, Qt, Signal, Slot

from ..config import build_application_paths


class BrowserBridge(QObject):
    browserReply = Signal(str)
    browserLinksChanged = Signal()
    browserTranscript = Signal(str)
    browserCircleChanged = Signal()
    browserWindowRequested = Signal()
    _browserEvent = Signal(str, object)

    def __init__(self):
        super().__init__()
        self._logger = logging.getLogger(__name__)
        self._language = "en"
        self._local_models = None
        self._browser_circle_active = False
        self._browserEvent.connect(self._handle_browser_event, Qt.ConnectionType.QueuedConnection)
        from ..tor_browser.workspace import BrowserWorkspace
        self._browser_workspace = BrowserWorkspace()
        self._browser_links_path = build_application_paths().data_dir / "browser_links.json"
        self.reloadBrowserLinks()

    @Slot()
    def reloadBrowserLinks(self):
        try:
            self._browser_links = json.loads(self._browser_links_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self._browser_links = []
        if not isinstance(self._browser_links, list):
            self._browser_links = []
        self._browser_links = [
            item for item in self._browser_links if isinstance(item, dict)
            and isinstance(item.get("url"), str) and isinstance(item.get("label"), str)
        ]
        self.browserLinksChanged.emit()

    @Property(bool, constant=True)
    def browserVoiceAvailable(self) -> bool:
        return False

    @Property(str, constant=True)
    def nandiMode(self) -> str:
        return "browse"

    @property
    def genieMode(self) -> str:
        return self.nandiMode

    def _fail(self, message):
        self._logger.warning(message)

    @Property(bool, notify=browserCircleChanged)
    def browserCircleActive(self) -> bool:
        return self._browser_circle_active

    @Slot(bool)
    def setBrowserCircleActive(self, active: bool) -> None:
        self._browser_circle_active = active
        self.browserCircleChanged.emit()

    @Slot()
    def restoreBrowserWindow(self) -> None:
        self.setBrowserCircleActive(False)
        self.browserWindowRequested.emit()

    @Property("QVariantList", notify=browserLinksChanged)
    def browserLinks(self):
        return self._browser_links

    @Slot(str, str, result=bool)
    def saveBrowserLink(self, url: str, label: str) -> bool:
        from urllib.parse import urlsplit

        try:
            parsed = urlsplit(url if "://" in url else "//" + url)
            parsed.port
            if parsed.scheme not in {"", "http", "https"} or not parsed.hostname or "." not in parsed.hostname or parsed.username or parsed.password or any(c.isspace() for c in url):
                return False
        except ValueError:
            return False
        self.reloadBrowserLinks()
        previous = next((item for item in self._browser_links if item["url"] == url), None)
        name = label.strip() or (previous["label"] if previous else parsed.hostname)
        links = [{**(previous or {}), "url": url, "label": name}] + [item for item in self._browser_links if item["url"] != url]
        return self._write_browser_links(links)

    def _write_browser_links(self, links):
        try:
            self._browser_links_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self._browser_links_path.with_suffix(".tmp")
            temporary.write_text(json.dumps(links, ensure_ascii=False), encoding="utf-8")
            temporary.replace(self._browser_links_path)
        except OSError:
            self._fail("Could not save the browser link.")
            return False
        self._browser_links = links
        self.browserLinksChanged.emit()
        return True

    @Slot(str)
    def sendBrowserRequest(self, message: str) -> None:
        mode = self.genieMode

        def work():
            try:
                if re.fullmatch(r"(?:please\s+)?(?:find and save|collect|save)\s+(?:all\s+)?(?:the\s+)?links(?:\s+(?:on|from)\s+(?:this|the current) page)?[.!]?", message.strip(), re.I):
                    self._browserEvent.emit("browser_links_collected", self._browser_workspace.collect_links())
                    return
                if message == "close browser":
                    self._browser_workspace.close()
                    answer = "Tor Browser closed."
                elif not message:
                    answer = self._browser_workspace.open()
                else:
                    if mode == "browse":
                        provider = None
                    elif mode == "local":
                        provider = self._local_models.llm_provider(self._logger) if self._local_models else None
                    else:
                        from ..llm.codex_provider import CodexCLIProvider
                        provider = CodexCLIProvider(logger=self._logger)
                    if message.strip().casefold().rstrip(".!?") == "summarize and save this page":
                        driver = self._browser_workspace.driver
                        if driver is None or provider is None:
                            answer = "Open a page and select a working model first."
                        else:
                            url, title = driver.current_url, driver.title
                            answer = self._browser_workspace.reply(
                                "Summarize the purpose of this page in two short sentences. Omit link lists.",
                                provider, self._language)
                            self._browserEvent.emit("browser_summary_saved", (url, title, answer))
                            return
                    else:
                        answer = self._browser_workspace.reply(message, provider, self._language)
            except Exception as exc:
                from ..tor_browser.launcher import LaunchError
                answer = str(exc) if isinstance(exc, LaunchError) else "The browser request failed. Check that Tor Browser is connected and the page is open."
            self.browserReply.emit(answer)

        threading.Thread(target=work, name="nandi-browser", daemon=True).start()

    @Slot(str, object)
    def _handle_browser_event(self, kind, payload):
        self.reloadBrowserLinks()
        if kind == "browser_links_collected":
            from urllib.parse import urlsplit

            known = {item["url"] for item in self._browser_links}
            added = []
            for item in payload:
                url = item["url"]
                try:
                    parsed = urlsplit(url)
                    if (parsed.scheme not in {"http", "https"} or not parsed.hostname
                            or parsed.username or parsed.password or url in known):
                        continue
                except ValueError:
                    continue
                known.add(url)
                added.append(item)
            if not added:
                self.browserReply.emit("No new links found on this page.")
            elif self._write_browser_links(added + self._browser_links):
                self.browserReply.emit(f"Saved {len(added)} new links with labels and source notes.")
            else:
                self.browserReply.emit("Could not save the discovered links.")
            return
        if kind == "browser_summary_saved":
            url, title, summary = payload
            previous = next((item for item in self._browser_links if item["url"] == url), None)
            if (summary.startswith(("The selected provider", "This tab", "Tor Browser shows"))
                    or not self.saveBrowserLink(url, "" if previous else title[:150])):
                self.browserReply.emit(summary)
                return
            links = [{**item, "summary": summary[:1000]} if item["url"] == url else item
                     for item in self._browser_links]
            saved = self._write_browser_links(links)
            self.browserReply.emit(summary + ("\nSaved to research links." if saved else "\nCould not save the summary."))
            return
