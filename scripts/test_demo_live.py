"""Act 2 of scripts/demo_live.py, run offline against the billing fixture.

No test here may reach Nebius Token Factory: the LLM call is replaced with one
that fails the test, and the live path's generator is swapped for the stub.
Needs bwrap (run from WSL), like the other sandbox tests.
"""
import contextlib
import importlib.util
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("demo_live", HERE / "demo_live.py")
demo_live = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo_live)  # puts files-c/section-* on sys.path

import generator  # noqa: E402
import generator_stub  # noqa: E402
from demo_pipeline import build_fixture_repo  # noqa: E402
from sandbox_client import LocalSandboxClient  # noqa: E402

CANARY = "nvapi-FAKE-CANARY-123"
FAKE_ENV = {
    "TOKEN_FACTORY_API_KEY": CANARY,
    "TOKEN_FACTORY_BASE_URL": "https://example.invalid/v1",
    "TOKEN_FACTORY_MODEL_NANO": "fake-nemotron-nano",
    "TOKEN_FACTORY_MODEL_SUPER": "fake-nemotron-super",
    "TOKEN_FACTORY_MODEL_ULTRA": "fake-nemotron-ultra",
}


def no_llm(*args, **kwargs):
    raise AssertionError("Token Factory was called")


class Act2(unittest.TestCase):
    def run_act2(self, live: bool, env: dict) -> tuple[str, str, Path]:
        home = Path(tempfile.mkdtemp(prefix="vtga-home-"))
        out, err = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {**env, "HOME": str(home)}, clear=False), \
                mock.patch.object(generator, "token_factory_llm", no_llm), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            url, diff, sha = build_fixture_repo(Path(tmp))
            demo_live.act2(LocalSandboxClient(cwd=tmp), url, diff, sha, live)
        return out.getvalue(), err.getvalue(), home

    def test_live_setup_never_prints_the_key(self):
        # Live path, but generator.generate_test is the stub: no network.
        with mock.patch.object(generator, "generate_test", generator_stub.generate_test):
            out, err, home = self.run_act2(live=True, env=FAKE_ENV)
        self.assertNotIn(CANARY, out)
        self.assertNotIn(CANARY, err)
        for model in ("fake-nemotron-nano", "fake-nemotron-super", "fake-nemotron-ultra"):
            self.assertIn(model, out)
        self.assertTrue((home / "vtga-video" / "demo_report.md").is_file())

    def test_stub_mode_never_calls_the_llm_generator(self):
        env = {k: v for k, v in FAKE_ENV.items() if k != "TOKEN_FACTORY_API_KEY"}
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("TOKEN_FACTORY_API_KEY", None)
            out, err, home = self.run_act2(live=False, env=env)
        self.assertIn("verified", out)
        self.assertTrue((home / "vtga-video" / "demo_report.md").is_file())


if __name__ == "__main__":
    unittest.main()
