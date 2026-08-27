"""Regression: merging must not delete third-party hooks sharing a matcher group.

A rule object in settings.json is a matcher group and may hold hooks from
several tools. `_is_orch_hook()` is true when *any* hook in the group is ours,
so replacing the whole group silently removes a co-installed hook belonging to
someone else — with no error and nothing in the dry-run output to notice.

Observed in the wild: a user's SessionStart group held clorch's handler
alongside an unrelated guard script; `clorch init` dropped the guard.
"""

from __future__ import annotations

from clorch.hooks.installer import _merge_hooks, _orch_hook_definitions

FOREIGN_CMD = "/Users/someone/.claude/hooks/playwright-stealth-guard.sh"
OTHER_CMD = "/opt/tools/audit-logger.sh"


def _foreign(cmd: str = FOREIGN_CMD) -> dict:
    return {"type": "command", "command": cmd, "async": True}


def _orch(cmd: str = "CLORCH_EVENT=SessionStart /home/u/.local/share/clorch/hooks/event_handler.sh") -> dict:
    return {"type": "command", "command": cmd, "async": True}


def _commands(rules: list[dict]) -> list[str]:
    return [h.get("command", "") for rule in rules for h in rule.get("hooks", [])]


class TestForeignHooksSurviveMerge:
    def test_foreign_hook_in_same_group_is_kept(self):
        existing = {
            "hooks": {
                "SessionStart": [
                    {"matcher": "", "hooks": [_orch(), _foreign()]},
                ]
            }
        }

        result = _merge_hooks(existing, _orch_hook_definitions())

        cmds = _commands(result["hooks"]["SessionStart"])
        assert FOREIGN_CMD in cmds, "third-party hook was deleted by the merge"
        assert any("clorch/hooks/" in c for c in cmds), "clorch hook missing"

    def test_multiple_foreign_hooks_all_kept(self):
        existing = {
            "hooks": {
                "SessionStart": [
                    {"matcher": "", "hooks": [_orch(), _foreign(), _foreign(OTHER_CMD)]},
                ]
            }
        }

        result = _merge_hooks(existing, _orch_hook_definitions())

        cmds = _commands(result["hooks"]["SessionStart"])
        assert FOREIGN_CMD in cmds
        assert OTHER_CMD in cmds

    def test_stale_clorch_hook_is_still_replaced_not_duplicated(self):
        """The original behaviour must survive: our own entry is updated."""
        existing = {
            "hooks": {
                "SessionStart": [
                    {
                        "matcher": "",
                        "hooks": [
                            _orch("OLD_VERSION clorch/hooks/event_handler.sh"),
                            _foreign(),
                        ],
                    }
                ]
            }
        }

        result = _merge_hooks(existing, _orch_hook_definitions())

        cmds = _commands(result["hooks"]["SessionStart"])
        assert not any("OLD_VERSION" in c for c in cmds), "stale clorch hook not replaced"
        assert sum("clorch/hooks/" in c for c in cmds) == 1, "clorch hook duplicated"
        assert FOREIGN_CMD in cmds

    def test_group_without_any_clorch_hook_is_untouched(self):
        """A purely third-party group must be left alone and ours appended."""
        existing = {
            "hooks": {
                "SessionStart": [
                    {"matcher": "", "hooks": [_foreign()]},
                ]
            }
        }

        result = _merge_hooks(existing, _orch_hook_definitions())

        rules = result["hooks"]["SessionStart"]
        assert len(rules) == 2, "expected our rule appended alongside the foreign group"
        assert FOREIGN_CMD in _commands(rules)

    def test_every_event_preserves_a_foreign_sibling(self):
        """Not just SessionStart — the bug applies to all 14 events."""
        orch_hooks = _orch_hook_definitions()
        existing = {
            "hooks": {
                event: [{"matcher": "", "hooks": [_orch(), _foreign()]}]
                for event in orch_hooks
            }
        }

        result = _merge_hooks(existing, orch_hooks)

        for event in orch_hooks:
            assert FOREIGN_CMD in _commands(result["hooks"][event]), (
                f"{event}: third-party hook deleted"
            )
