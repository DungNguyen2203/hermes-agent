"""A corrupt stored editor MCP selection is refused as ``storage_unavailable``, not leaked as a decode error."""
import asyncio
from dataclasses import asdict, replace
from types import SimpleNamespace

import pytest

from gateway import session_local_mcp as mcp
from gateway.session_policy import build_policy
from persistence.core.errors import AuthorityRefusal

CORRUPT = ['{bad', '[]', '"text"']


def _policy(tmp_path, editor_mcp_json):
    base = build_policy({'source': 'acp', 'cwd': str(tmp_path), 'model': 'local', 'toolsets': []}, {})
    return replace(base, editor_mcp_json=editor_mcp_json)


def _authority(policy):
    receipt = SimpleNamespace(policy=asdict(policy), session_id='sid')
    store = SimpleNamespace(bindings=SimpleNamespace(receipt=lambda sid: receipt))
    return SimpleNamespace(instance_id='owned', epoch=1, profile_id='owned-profile', _local_editor_mcp={},
                           persistence=store), store


def _refused(call):
    with pytest.raises(AuthorityRefusal, match='storage_unavailable') as refusal:
        call()
    assert refusal.value.field == 'editor_mcp_json'


@pytest.mark.parametrize('raw', CORRUPT)
def test_every_editor_mcp_reader_refuses_a_corrupt_selection(tmp_path, monkeypatch, raw):
    policy = _policy(tmp_path, raw)
    authority, store = _authority(policy)
    monkeypatch.setattr(mcp, 'authority_persistence', lambda _authority: store)

    def scope():
        with mcp.editor_mcp_scope(authority, policy):
            pass

    _refused(scope)
    _refused(lambda: mcp.rebind_editor_mcp(authority, 'sid', policy, []))
    _refused(lambda: mcp.attach_editor_mcp(authority, policy, []))
    _refused(lambda: mcp.install_editor_mcp(authority, 'sid', []))
    _refused(lambda: asyncio.run(mcp._refreeze(authority, SimpleNamespace(session_id='sid'))))

    async def gate():
        return {}
    _refused(lambda: asyncio.run(mcp.prepare_branch_editor(authority, SimpleNamespace(session_id='sid'), None, gate)))


def test_an_absent_selection_still_reads_as_none(tmp_path):
    policy = _policy(tmp_path, None)
    authority, _ = _authority(policy)
    with mcp.editor_mcp_scope(authority, policy):
        pass
    assert mcp.rebind_editor_mcp(authority, 'sid', policy, []) == (policy, False)
