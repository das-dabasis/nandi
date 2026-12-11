"""Browser UI and research storage shared by the desktop launchers."""
import json
import logging
import re
import threading
import sqlite3
from contextlib import closing
from urllib.parse import urlsplit

from PySide6.QtCore import QObject, Property, Qt, Signal, Slot

from ..config import build_application_paths


class BrowserBridge(QObject):
    browserReply = Signal(str)
    browserHttpApprovalRequested = Signal(str)
    browserLoginRequested = Signal()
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
        self._pending_http_request = ""
        self._browserEvent.connect(self._handle_browser_event, Qt.ConnectionType.QueuedConnection)
        from ..tor_browser.workspace import BrowserWorkspace
        self._browser_links_path = build_application_paths().data_dir / "browser_links.json"
        self._browser_workspace = BrowserWorkspace(self._browser_links_path.with_name("browser_memory.sqlite3"))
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

    @Slot("QVariantMap", result=bool)
    def isResearchApproved(self, item):
        from ..tor_browser.workspace import research_approved
        return research_approved(item)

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

    @staticmethod
    def _with_research_summary(item, title, summary):
        from urllib.parse import urlsplit

        url = item["url"]
        host = urlsplit(url if "://" in url else "//" + url).hostname or ""
        label = item["label"].strip()
        title = " ".join(title.split())[:150]
        if title and label.casefold() in {"", "unlabeled site", host, url.casefold()}:
            label = title
        return {**item, "label": label, "summary": summary[:1000]}

    @Slot(str, result=bool)
    def canApproveResearch(self, url: str) -> bool:
        from ..tor_browser.workspace import public_research_origin
        return bool(public_research_origin(url))

    @Slot(str, bool, result=bool)
    def setResearchApproved(self, url: str, approved: bool) -> bool:
        if approved and not self.canApproveResearch(url):
            return False
        self.reloadBrowserLinks()
        if not any(item["url"] == url for item in self._browser_links):
            return False
        return self._write_browser_links([
            {**item, "research_approved": approved} if item["url"] == url else item
            for item in self._browser_links
        ])

    @Slot(str)
    def sendBrowserRequest(self, message: str) -> None:
        from ..tor_browser.workspace import navigation_address

        address = navigation_address(message)
        if message.strip().casefold().rstrip(".?!") == "reopen last page":
            page = self._browser_workspace.last_page()
            address = page["address"] if page else ""
        if address.lower().startswith("http://") and not self._remember_http(address):
            self._pending_http_request = address
            self.browserHttpApprovalRequested.emit(address)
            return
        self._send_browser_request(message)

    def _remember_http(self, address: str, save: bool = False) -> bool:
        try:
            parsed = urlsplit(address)
            if parsed.scheme != "http" or not parsed.hostname or parsed.username or parsed.password:
                return False
            key = f"{parsed.hostname}:{parsed.port or 80}"
            path = self._browser_links_path.with_name("browser_approvals.sqlite3")
            if not save and not path.is_file():
                return False
            if save:
                path.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("CREATE TABLE IF NOT EXISTS http_approvals (site TEXT PRIMARY KEY)")
                if save:
                    db.execute("INSERT OR IGNORE INTO http_approvals VALUES (?)", (key,))
                    return True
                return db.execute("SELECT 1 FROM http_approvals WHERE site = ?", (key,)).fetchone() is not None
        except (OSError, sqlite3.Error, ValueError):
            return False

    @Slot(bool, bool)
    def confirmBrowserHttp(self, approved: bool, remember: bool) -> None:
        address, self._pending_http_request = self._pending_http_request, ""
        if approved and address:
            if remember and not self._remember_http(address, save=True):
                self.browserReply.emit("The site approval could not be saved. Nothing was opened.")
                return
            self._send_browser_request("open " + address)
        else:
            self.browserReply.emit("HTTP navigation canceled.")

    def _send_browser_request(self, message: str) -> None:
        lookup = re.fullmatch(
            r"(?:saved research\s*:\s*|(?:what do (?:you|we) know|tell me) about\s+|what (?:is|kind of site is)\s+)(.+?)[?!]*",
            message.strip(), re.I,
        )
        if lookup:
            self.reloadBrowserLinks()
            query = lookup[1].strip().casefold().rstrip("/").removeprefix("https://").removeprefix("http://")
            matches = [item for item in self._browser_links if query in {
                item["label"].casefold(),
                item["url"].casefold().removeprefix("https://").removeprefix("http://").rstrip("/"),
                item["url"].casefold().split("://")[-1].split("/")[0],
            }]
            if len(matches) == 1:
                item = matches[0]
                summary = item.get("summary") or ""
                if not summary or summary.startswith("Listed on "):
                    summary = "No completed research summary yet." + (" " + summary if summary else "")
                self.browserReply.emit(f"{item['label']}\n{summary}\nSource: {item['url']}")
                return
            if matches or message.strip().casefold().startswith("saved research"):
                self.browserReply.emit("Several saved pages match. Use the full address or exact label."
                                       if matches else "No matching saved research.")
                return
        mode = self.genieMode
        single = re.fullmatch(r"research saved page:\s*(.+)", message.strip(), re.I)
        batch = bool(single) or message.strip().casefold().rstrip(".!?") == "research saved pages"
        if batch:
            self.reloadBrowserLinks()
        saved_links = list(self._browser_links) if batch else []
        if single:
            saved_links = [item for item in saved_links if item["url"] == single[1]]

        def work():
            try:
                command = " ".join(message.casefold().split()).rstrip(".!?").removeprefix("please ")
                if command in {"sign in", "log in", "login", "sign in with saved login",
                               "fill saved login", "fill saved sign-in"}:
                    from ..tor_browser.site_login import fill_login
                    driver = self._browser_workspace.driver
                    provider = None
                    if mode == "online":
                        from ..llm.codex_provider import CodexCLIProvider
                        provider = CodexCLIProvider(logger=self._logger)
                    elif mode == "local" and self._local_models:
                        provider = self._local_models.llm_provider(self._logger)
                    answer = fill_login(
                        driver, provider, lambda stage: self._logger.info("Browser sign-in: %s", stage)
                    ) if driver is not None else "Open an approved site first."
                    self._logger.info("Browser sign-in result: %s", answer)
                    self.browserReply.emit(answer)
                    if answer.startswith("No saved sign-in for this site."):
                        self.browserLoginRequested.emit()
                    return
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
                    if batch:
                        result = self._browser_workspace.research_saved_pages(saved_links, provider, self._language)
                        self._browserEvent.emit("browser_research_finished", result)
                        return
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
                        if answer.startswith("Opened ") and self._browser_workspace.driver is not None:
                            self._browserEvent.emit("browser_link_opened", self._browser_workspace.driver.current_url)
                            return
            except Exception as exc:
                from ..tor_browser.launcher import LaunchError
                answer = str(exc) if isinstance(exc, LaunchError) else "The browser request failed. Check that Tor Browser is connected and the page is open."
            self.browserReply.emit(answer)

        threading.Thread(target=work, name="nandi-browser", daemon=True).start()

    @Slot(result=str)
    def browserLoginOrigin(self) -> str:
        from ..tor_browser.site_login import sign_in_origin
        try:
            driver = self._browser_workspace.driver
            return sign_in_origin(driver.current_url) if driver is not None else ""
        except Exception:
            return ""

    @Slot(str, str, str)
    def saveBrowserLogin(self, origin: str, username: str, password: str) -> None:
        try:
            from ..tor_browser.site_login import save_login
            driver = self._browser_workspace.driver
            saved = bool(origin) and driver is not None and self.browserLoginOrigin() == origin and save_login(origin, username, password)
        except Exception:
            self.browserReply.emit("Nandi could not save the login in its local database.")
            return
        self.browserReply.emit("Login saved in Nandi’s local database." if saved else
                               "Open an HTTPS site and enter a username and password.")

    @Slot(str, object)
    def _handle_browser_event(self, kind, payload):
        self.reloadBrowserLinks()
        if kind == "browser_research_finished":
            summaries, report = payload
            if summaries:
                links = [self._with_research_summary(item, **summaries[item["url"]]) if item["url"] in summaries else item
                         for item in self._browser_links]
                if not self._write_browser_links(links):
                    report += "\nCould not save the summaries."
            self.browserReply.emit(report)
            return
        if kind == "browser_link_opened":
            from urllib.parse import urlsplit

            url = payload
            parsed = urlsplit(url)
            host = parsed.hostname or ""
            if parsed.scheme not in {"http", "https"} or not host:
                self.browserReply.emit("Tor Browser did not open a web page.")
                return
            root_label = {"facebook.com": "Facebook", "google.com": "Google", "wikipedia.org": "Wikipedia"}
            label = root_label.get(host.removeprefix("www."))
            for item in sorted(self._browser_links, key=lambda item: item["url"] != url):
                saved = item["url"]
                saved_page = urlsplit(saved if "://" in saved else "//" + saved)
                name = item["label"].strip()
                same_site = saved_page.hostname == host and saved_page.path in {"", "/"}
                named = name and name.casefold() not in {host, saved.casefold(), "unlabeled site"}
                if (saved == url or same_site) and named and "://" not in name:
                    label = name
                    break
            if label:
                self.browserReply.emit(f"Opened {label}.")
                return
            onion_subdomain = host.endswith(".onion") and host.count(".") > 1
            if not onion_subdomain and parsed.path in {"", "/"} and self.saveBrowserLink(url, "Unlabeled site"):
                self.browserReply.emit("Page opened and saved. Add a link label, or use Summarize and save.")
            else:
                self.browserReply.emit("Page opened.")
            return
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
            links = [self._with_research_summary(item, title, summary) if item["url"] == url else item
                     for item in self._browser_links]
            saved = self._write_browser_links(links)
            self.browserReply.emit(summary + ("\nSaved to research links." if saved else "\nCould not save the summary."))
            return
