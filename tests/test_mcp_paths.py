import pytest
from fastmcp.exceptions import ToolError

from app import mcp_server


@pytest.fixture
def files_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(mcp_server, "FILES_DIR", tmp_path)
    return tmp_path


def test_rejects_parent_directory_traversal(files_dir):
    with pytest.raises(ToolError, match="inside the allowed folder"):
        mcp_server.extract_invoice("../x.pdf")


def test_rejects_absolute_path_outside_folder(files_dir):
    with pytest.raises(ToolError, match="inside the allowed folder"):
        mcp_server.extract_invoice("/etc/passwd")


def test_rejects_symlink_escaping_folder(files_dir):
    target = "/etc/hosts"
    (files_dir / "evil.pdf").symlink_to(target)

    with pytest.raises(ToolError, match="inside the allowed folder"):
        mcp_server.extract_invoice("evil.pdf")


def test_rejects_directory_named_like_a_pdf(files_dir):
    (files_dir / "dir.pdf").mkdir()

    with pytest.raises(ToolError, match="file not found"):
        mcp_server.extract_invoice("dir.pdf")