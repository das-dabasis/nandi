# Repository Guidelines

## Project Structure & Module Organization

Genie Assistant is a Python desktop application. Top-level modules such as `app.py`, `config.py`, and `text_quality.py` provide application entry points and shared configuration. Feature code is grouped into packages including `conversation/`, `gui/`, `providers/`, `services/`, `audio/`, `stt/`, and `tts/`. Qt interface assets are in `qt/`; user documentation is in `docs/`; automated tests are in `tests/`. Runtime data belongs under `data/`. Keep changes in the owning feature package and add or update focused tests in `tests/`.

## Build, Test, and Development Commands

- `run_app.bat` starts Nandi on Windows; prepare `.venv` and install `requirements.txt` first.
- `python run_app.py` invokes the same launcher from a terminal.
- `python -m unittest discover -s tests` runs the test suite from the repository directory. The suite uses `unittest` and includes some `pytest`-style tests, so install the project dependencies and `pytest` when those tests require it.
- `python -m unittest tests.test_memory` runs one test module. Replace `test_memory` with the module being changed.

## Coding Style & Naming Conventions

Follow the surrounding Python style. Use four-space indentation, descriptive `snake_case` module/function/variable names, and `PascalCase` classes. Keep feature-specific logic in its existing package and use standard-library APIs where the project already does. No repository-wide formatter or linter configuration was found, so avoid unrelated formatting changes.

## Testing Guidelines

Name test files `test_<feature>.py`; use `unittest.TestCase` and `test_<behavior>` methods for class-based tests. Add regression coverage for behavior changes, and run the focused module before the full suite. Keep tests isolated from real user data, external services, and credentials by using temporary paths and mocks.

## Commit & Pull Request Guidelines

This working directory has no Git metadata, so existing commit-message conventions could not be verified. Use a concise imperative subject, for example `Add conversation history filter`. Pull requests should explain the user-visible change, list tests run, link related issues when available, and include screenshots for GUI changes.

## Security & Configuration

Do not commit credentials, tokens, local databases, model downloads, or personal conversation data. Keep machine-specific settings and runtime state in the intended local configuration or `data/` locations. Mock external integrations in tests.
