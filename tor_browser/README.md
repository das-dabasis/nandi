# Tor Browser page launcher

For batch research, set `NANDI_RESEARCH_SITES` to comma-separated HTTPS
origins in Nandi's private `.env` and restart. Save links from those sites,
then choose **Research saved pages** in Nandi. It processes up to 15 pending
pages per run and records summaries in Research links. Pages with visible
sign-in forms or load errors are skipped so the remaining pages can continue.

For saved sign-in, open the HTTPS site and choose **Save login**, then use
**Sign in** on its form. Credentials are matched to the exact site where they
were saved. No additional site allowlist is needed.
Selenium fills and submits the form. Saved usernames and passwords are stored
as plain text in a separate local database under Nandi's data directory. Anyone
with access to that file can read them. Register directly on the site if needed.

In Nandi, select **KamaSutra** under **Project Integrations** and click
**Open Browser**. Connect in the Tor window if prompted. In the separate Nandi
window, ask what the current page is about, or enter a request such as
`open example.com`, `back`, `forward`, or `reload`. Focus a regular text field
in the browser before requesting `type hello`. Text entry does not press Enter.
Use **Mic** to dictate a request and **Read aloud** to hear a reply. Page
summaries use the page's visible text. In Online mode the excerpt is sent to
Nandi's configured Codex provider. Ollama is used only in Local mode.

This standalone command opens only the requested onion address in a visible Tor
Browser window. It does not scrape, sign in, or submit anything. It does not
connect to Genie's trading or Voice Memory services.

## Setup (Windows)

1. Install Tor Browser from the Tor Project. The default location used here is
   `%USERPROFILE%\Desktop\Tor Browser`; pass `--tor-browser "C:\path\to\Tor Browser"`
   for another location. Complete Tor Browser's first-run connection setup if prompted.
2. In a terminal at the repository root, install Selenium in the Python environment
   used for this command: `python -m pip install selenium`.
3. Install a geckodriver compatible with the Firefox version bundled in Tor Browser.
   Put it on `PATH` or pass `--driver "C:\path\to\geckodriver.exe"`.

Start with `python -m genie_assistant.tor_browser`. Keep the terminal open. Press
Enter or Ctrl+C in that terminal to close the browser. The command waits up to
120 seconds for Tor's local SOCKS proxy to reach the onion host; change this with
`--wait 180` if your connection needs more time. A Tor connection screen may need
manual setup. The command reports missing installation, missing Selenium,
geckodriver startup/version errors, and connection or page-load failures.

The SOCKS reachability check sends no HTTP request; Selenium then navigates once
to `http://g7ejphhubv5idbbu3hb3wawrs5adw7tkx7yjabnf65xtzztgg4hcsqqd.onion/`.
The address and its contents have not been verified independently.
