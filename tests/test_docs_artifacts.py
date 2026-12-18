import subprocess
import sys
import types
from pathlib import Path

import pytest
from laminci._docs_artifacts import (
    add_source_badges,
    process_markdown_file,
    pull_docs_zip,
    save_docs_zip,
    upload_docs_artifact,
)

BADGE = "https://img.shields.io/badge/source-green"


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "sampledocs"
    root.mkdir()
    monkeypatch.chdir(root)
    subprocess.run(["git", "init"], check=True, capture_output=True)
    (root / "docs").mkdir()
    return root


def _badge_for(rel_path: str) -> str:
    return (
        f"[![.md]({BADGE})]"
        f"(https://github.com/laminlabs/sampledocs/blob/main/{rel_path})"
    )


def test_add_source_badges_on_plain_markdown(repo: Path) -> None:
    page = repo / "docs" / "security.md"
    page.write_text(
        "# Security\n\nPlain text.\n\n```python\n# not a heading\nprint(1)\n```\n"
    )
    fragment = repo / "docs" / "notes.md"
    fragment.write_text("no heading\n")
    included = repo / "docs" / "includes" / "snippet.md"
    included.parent.mkdir()
    included.write_text("# Not a page\n")
    executable = repo / "docs" / "tutorial.md"
    executable.write_text("---\nexecute_via: python\n---\n\n# Tutorial\n")
    draft = repo / "docs" / "draft.md"
    draft.write_text("# Draft\n")
    subprocess.run(
        [
            "git",
            "add",
            "docs/security.md",
            "docs/notes.md",
            "docs/includes/snippet.md",
            "docs/tutorial.md",
        ],
        check=True,
    )

    add_source_badges("docs")

    text = page.read_text()
    assert text.startswith(f"# Security {_badge_for('docs/security.md')}\n")
    assert 'tags=["hide-output"]' not in text
    assert "```python\n# not a heading\nprint(1)\n```" in text
    assert fragment.read_text() == "no heading\n"
    assert included.read_text() == "# Not a page\n"
    assert executable.read_text().startswith("---\n")
    assert BADGE not in executable.read_text()
    assert draft.read_text() == "# Draft\n"

    add_source_badges("docs")
    assert page.read_text() == text

    add_source_badges("docs", tracked_only=False)
    assert draft.read_text().startswith(f"# Draft {_badge_for('docs/draft.md')}\n")
    assert included.read_text() == "# Not a page\n"


def test_process_markdown_file_adds_badge_and_hides_output(repo: Path) -> None:
    source = repo / "docs" / "tutorial.md"
    source.write_text(
        "---\nexecute_via: python\n---\n\n# Tutorial\n\n"
        "```python\nprint(1)\n```\n\n```bash\necho hi\n```\n"
    )
    dest = repo / "docs" / "tutorial_processed.md"
    process_markdown_file(str(source), str(dest))
    content = dest.read_text()
    assert f"# Tutorial {_badge_for('docs/tutorial.md')}\n" in content
    assert "execute_via" not in content
    assert '```python tags=["hide-output"]\nprint(1)' in content
    assert '```bash tags=["hide-output"]\necho hi' in content


def _install_fake_lamindb(
    monkeypatch: pytest.MonkeyPatch, cached_path: Path | None = None
):
    calls: dict[str, object] = {}

    class Artifact:
        def __init__(self, path, **kwargs):
            calls["create"] = {"path": path, **kwargs}

        def save(self):
            calls["saved"] = True
            return self

        @classmethod
        def connect(cls, slug):
            calls["artifact_connect"] = slug
            return cls

        @classmethod
        def get(cls, **kwargs):
            calls["get"] = kwargs
            return cls("cached")

        def cache(self):
            calls["cached"] = True
            assert cached_path is not None
            return cached_path

    lamindb = types.SimpleNamespace(
        Artifact=Artifact,
        setup=types.SimpleNamespace(login=lambda: calls.__setitem__("login", True)),
        connect=lambda slug: calls.__setitem__("connect", slug),
    )
    monkeypatch.setitem(sys.modules, "lamindb", lamindb)
    return calls


def test_upload_docs_artifact_saves_zip_with_lamindb(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (repo / "README.md").write_text("# sample\n")
    (repo / "docs" / "page.md").write_text("# Page\n")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "push")
    saved: dict[str, str] = {}
    monkeypatch.setattr(
        "laminci._docs_artifacts.save_docs_zip",
        lambda zip_filename: saved.__setitem__("zip", zip_filename),
    )

    def fail_run(*args, **kwargs):
        raise AssertionError(args)

    monkeypatch.setattr("laminci._docs_artifacts.run", fail_run)

    upload_docs_artifact()

    assert saved == {"zip": "sampledocs.zip"}
    assert (repo / "sampledocs.zip").exists()


def test_save_docs_zip_creates_real_storage_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _install_fake_lamindb(monkeypatch)

    save_docs_zip("sampledocs.zip")

    assert calls["login"] is True
    assert calls["connect"] == "laminlabs/lamin-site-assets"
    assert calls["create"] == {
        "path": "sampledocs.zip",
        "key": "docs/sampledocs.zip",
        "key_is_virtual": False,
    }
    assert calls["saved"] is True


def test_pull_docs_zip_copies_cached_artifact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cached = tmp_path / "cache" / "sampledocs.zip"
    cached.parent.mkdir()
    cached.write_bytes(b"zip-bytes")
    dest = tmp_path / "sampledocs.zip"
    calls = _install_fake_lamindb(monkeypatch, cached_path=cached)

    result = pull_docs_zip("sampledocs.zip", dest=dest)

    assert calls["artifact_connect"] == "laminlabs/lamin-site-assets"
    assert calls["get"] == {"key": "docs/sampledocs.zip"}
    assert calls["cached"] is True
    assert "login" not in calls
    assert result == dest
    assert dest.read_bytes() == b"zip-bytes"


def test_process_markdown_file_without_heading_prefixes_badge(repo: Path) -> None:
    source = repo / "docs" / "bare.md"
    source.write_text("hello\n")
    dest = repo / "docs" / "bare_out.md"
    process_markdown_file(str(source), str(dest))
    assert dest.read_text() == f"{_badge_for('docs/bare.md')}\n\nhello\n"
