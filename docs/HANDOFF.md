# Nandi development handoff

## December 10, 2026

The latest source changes visible in this checkout are in conversation response routing and the Windows launcher. The routing tests cover simple greetings when models are unavailable, retrieval of relevant memory, and fallback when Codex or a cloud provider fails. The launcher tests cover loading `.env` values and preserving nonempty inherited values. The Codex tests exercise profile selection and development checkpoints with mocked provider calls.

The focused regression run passed all 27 tests using `.venv\Scripts\python.exe -m pytest -q tests/test_routing.py tests/test_codex_evolution.py tests/test_run_app.py`. Live provider access and desktop behavior were not verified by this run.

This checkout has no Git metadata. This handoff is saved locally in the workspace.

## Continue here

The initial `unittest` run ran 480 tests with three failures, three errors, and four skips. Two failures came from inconsistent Genie and Nandi labels in Development chat. The conversation context and test expectations now use Nandi. After the change, all 58 focused tests across conversation flow, Development workspace, routing, Codex evolution, and launcher passed.

The Qt title-bar online/offline toggle failure remains open. Two integration tests assume a deeper checkout layout when locating AtlasCRM and Open Source Community AI.

The full pytest run stopped during collection because `tests/test_prompt_library_service.py` imports the standalone `voice_memory_app` package, which this environment cannot import. Restore access to the package to verify that integration, then run `.venv\Scripts\python.exe -m pytest -q` to include the function-based tests.
