"""Tests for CLI."""

import json
import re
import time

from typer.testing import CliRunner

from twmux.bin.cli import app

runner = CliRunner()


# --- Test helpers for JSON envelope validation (T001, T002) ---


def assert_json_success(result):
    """Validate JSON success envelope: ok=True, exit code 0."""
    assert result.exit_code == 0, f"Expected exit 0, got {result.exit_code}: {result.output}"
    data = json.loads(result.output)
    assert data.get("ok") is True, f"Expected ok=True: {data}"
    return data


def assert_json_error(result, expected_msg=None):
    """Validate JSON error envelope: ok=False, exit code 1."""
    assert result.exit_code == 1, f"Expected exit 1, got {result.exit_code}: {result.output}"
    data = json.loads(result.output)
    assert data.get("ok") is False, f"Expected ok=False: {data}"
    assert "error" in data, f"Expected 'error' field: {data}"
    if expected_msg:
        assert expected_msg in data["error"], f"Expected '{expected_msg}' in: {data['error']}"
    return data


def test_version_flag():
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert "twmux" in result.output


def test_version_flag_short():
    result = runner.invoke(app, ["-V"])
    assert result.exit_code == 0
    assert "twmux" in result.output


def test_no_args_shows_help():
    result = runner.invoke(app, [])
    assert result.exit_code == 0
    assert "Usage" in result.output or "twmux" in result.output


def test_send_command(pane):
    """Send command via CLI."""
    pane_id = pane.pane_id
    socket_name = pane.server.socket_name

    result = runner.invoke(
        app, ["-L", socket_name, "--force", "send", "-t", pane_id, "echo cli_test"]
    )
    assert result.exit_code == 0, f"Failed: {result.output}"

    deadline = time.monotonic() + 3.0
    content = []
    while time.monotonic() < deadline:
        content = pane.capture_pane()
        if any("cli_test" in line for line in content):
            break
        time.sleep(0.05)
    assert any("cli_test" in line for line in content)


def test_send_command_json(pane):
    """Send command with JSON output."""
    pane_id = pane.pane_id
    socket_name = pane.server.socket_name

    result = runner.invoke(
        app, ["-L", socket_name, "--force", "--json", "send", "-t", pane_id, "echo json_test"]
    )
    assert result.exit_code == 0, f"Failed: {result.output}"

    data = json.loads(result.output)
    assert data["success"] is True
    assert data["attempts"] >= 1


def test_exec_command(pane):
    """Execute command via CLI."""
    pane_id = pane.pane_id
    socket_name = pane.server.socket_name

    result = runner.invoke(
        app, ["-L", socket_name, "--force", "--json", "exec", "-t", pane_id, "echo exec_test"]
    )
    assert result.exit_code == 0, f"Failed: {result.output}"

    data = json.loads(result.output)
    assert data["exit_code"] == 0
    assert "exec_test" in data["output"]


def test_exec_command_failure(pane):
    """Execute failing command via CLI."""
    pane_id = pane.pane_id
    socket_name = pane.server.socket_name

    result = runner.invoke(
        app, ["-L", socket_name, "--force", "--json", "exec", "-t", pane_id, "ls /nonexistent_xyz"]
    )
    # CLI should succeed, but exit_code in result should be non-zero
    assert result.exit_code == 0, f"Failed: {result.output}"

    data = json.loads(result.output)
    assert data["exit_code"] != 0


def test_capture_command(pane):
    """Capture pane content via CLI."""
    pane_id = pane.pane_id
    socket_name = pane.server.socket_name

    # Send something to capture
    pane.send_keys("echo capture_marker", enter=True)
    time.sleep(0.3)

    result = runner.invoke(app, ["-L", socket_name, "--force", "capture", "-t", pane_id])
    assert result.exit_code == 0, f"Failed: {result.output}"
    assert "capture_marker" in result.output


def test_wait_idle_command(pane):
    """Wait for idle via CLI."""
    pane_id = pane.pane_id
    socket_name = pane.server.socket_name

    result = runner.invoke(
        app, ["-L", socket_name, "--force", "--json", "wait-idle", "-t", pane_id, "--timeout", "2"]
    )
    assert result.exit_code == 0, f"Failed: {result.output}"

    data = json.loads(result.output)
    assert data["idle"] is True


def test_interrupt_command(pane):
    """Send Ctrl+C via CLI."""
    pane_id = pane.pane_id
    socket_name = pane.server.socket_name

    # Start a long-running command
    pane.send_keys("sleep 100", enter=True)
    time.sleep(0.2)

    result = runner.invoke(
        app, ["-L", socket_name, "--force", "--json", "interrupt", "-t", pane_id]
    )
    assert result.exit_code == 0, f"Failed: {result.output}"

    # Verify the interrupt was sent
    data = json.loads(result.output)
    assert data["interrupted"] is True


def test_launch_command(session):
    """Launch new pane via CLI."""
    socket_name = session.server.socket_name
    pane = session.active_window.active_pane
    pane_id = pane.pane_id
    initial_pane_count = len(session.active_window.panes)

    result = runner.invoke(app, ["-L", socket_name, "--force", "--json", "launch", "-t", pane_id])
    assert result.exit_code == 0, f"Failed: {result.output}"

    data = json.loads(result.output)
    assert "pane_id" in data

    # Verify new pane created
    assert len(session.active_window.panes) == initial_pane_count + 1


def test_kill_command(session):
    """Kill pane via CLI."""
    socket_name = session.server.socket_name

    # Create a pane to kill
    new_pane = session.active_window.active_pane.split()
    pane_id = new_pane.pane_id

    initial_count = len(session.active_window.panes)

    result = runner.invoke(app, ["-L", socket_name, "--force", "kill", "-t", pane_id])
    assert result.exit_code == 0, f"Failed: {result.output}"

    # Verify pane was killed
    assert len(session.active_window.panes) == initial_count - 1


def test_escape_command(pane):
    """Send Escape via CLI."""
    pane_id = pane.pane_id
    socket_name = pane.server.socket_name

    result = runner.invoke(app, ["-L", socket_name, "--force", "--json", "escape", "-t", pane_id])
    assert result.exit_code == 0, f"Failed: {result.output}"

    data = json.loads(result.output)
    assert data["escaped"] is True


def test_launch_focus_selects_new_pane(session):
    """--focus makes the new pane the active pane."""
    socket_name = session.server.socket_name
    old_pane = session.active_window.active_pane
    old_pane_id = old_pane.pane_id

    result = runner.invoke(
        app,
        ["-L", socket_name, "--force", "--json", "launch", "-t", old_pane_id, "--focus"],
    )
    data = assert_json_success(result)
    assert data["focused"] is True
    new_pane_id = data["pane_id"]

    panes_by_id = {p.pane_id: p for p in session.active_window.panes}
    assert panes_by_id[new_pane_id].pane_active == "1"
    assert panes_by_id[old_pane_id].pane_active == "0"


def test_launch_default_keeps_original_focus(session):
    """Without --focus the original pane stays active."""
    socket_name = session.server.socket_name
    old_pane = session.active_window.active_pane
    old_pane_id = old_pane.pane_id

    result = runner.invoke(
        app,
        ["-L", socket_name, "--force", "--json", "launch", "-t", old_pane_id],
    )
    data = assert_json_success(result)
    assert data["focused"] is False
    new_pane_id = data["pane_id"]

    panes_by_id = {p.pane_id: p for p in session.active_window.panes}
    assert panes_by_id[old_pane_id].pane_active == "1"
    assert panes_by_id[new_pane_id].pane_active == "0"


def test_launch_focus_with_exec_selects_new_pane(session):
    """--focus combined with --exec selects the new pane while the exec command runs."""
    socket_name = session.server.socket_name
    old_pane = session.active_window.active_pane
    old_pane_id = old_pane.pane_id

    result = runner.invoke(
        app,
        [
            "-L",
            socket_name,
            "--force",
            "--json",
            "launch",
            "-t",
            old_pane_id,
            "--exec",
            "-c",
            "sleep 5",
            "--focus",
        ],
    )
    data = assert_json_success(result)
    assert data["focused"] is True
    assert "focus_error" not in data
    new_pane_id = data["pane_id"]

    panes_by_id = {p.pane_id: p for p in session.active_window.panes}
    assert panes_by_id[new_pane_id].pane_active == "1"
    assert panes_by_id[old_pane_id].pane_active == "0"


def test_launch_focus_failure_returns_degraded_success(session, monkeypatch):
    """Focus failure is a degraded success: pane_id is returned, focused is False."""
    from libtmux.exc import LibTmuxException
    from libtmux.pane import Pane

    def raise_select(self):
        raise LibTmuxException("select-pane failed: no such pane")

    monkeypatch.setattr(Pane, "select", raise_select)

    socket_name = session.server.socket_name
    old_pane_id = session.active_window.active_pane.pane_id

    result = runner.invoke(
        app,
        ["-L", socket_name, "--force", "--json", "launch", "-t", old_pane_id, "--focus"],
    )
    data = assert_json_success(result)
    assert data["focused"] is False
    assert "pane_id" in data
    assert "no such pane" in data["focus_error"]


def test_launch_exec_pane_dies_on_command_exit(session):
    """With --exec, command is pane's PID 1, so pane dies when command exits."""
    socket_name = session.server.socket_name
    pane_id = session.active_window.active_pane.pane_id
    initial_count = len(session.active_window.panes)

    result = runner.invoke(
        app,
        [
            "-L",
            socket_name,
            "--force",
            "--json",
            "launch",
            "-t",
            pane_id,
            "--exec",
            "-c",
            "sleep 0.2",
        ],
    )
    data = assert_json_success(result)
    assert "pane_id" in data
    new_pane_id = data["pane_id"]

    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        if not any(p.pane_id == new_pane_id for p in session.server.panes):
            break
        time.sleep(0.1)
    alive = any(p.pane_id == new_pane_id for p in session.server.panes)
    assert not alive, f"Pane {new_pane_id} still alive after command exit"
    assert len(session.active_window.panes) == initial_count


def test_launch_exec_without_command_errors(session):
    """--exec without -c/--command is a user error."""
    socket_name = session.server.socket_name
    pane_id = session.active_window.active_pane.pane_id

    result = runner.invoke(
        app,
        ["-L", socket_name, "--force", "--json", "launch", "-t", pane_id, "--exec"],
    )
    assert_json_error(result, "--exec requires")


def test_launch_exec_fast_exit_returns_clean_error(session, monkeypatch):
    """--exec with a command that exits before libtmux can resolve the new pane id.

    The race is inside libtmux's split-window reply parser, so we can't trigger
    it deterministically by choosing a fast command. Force the exception instead
    to verify the CLI converts it into a clean JSON error envelope.
    """
    from libtmux.exc import TmuxObjectDoesNotExist
    from libtmux.pane import Pane

    def raise_gone(self, *args, **kwargs):
        raise TmuxObjectDoesNotExist(
            obj_key="pane_id", obj_id="%?", list_cmd="list-panes", list_extra_args=None
        )

    monkeypatch.setattr(Pane, "split", raise_gone)

    socket_name = session.server.socket_name
    pane_id = session.active_window.active_pane.pane_id

    result = runner.invoke(
        app,
        [
            "-L",
            socket_name,
            "--force",
            "--json",
            "launch",
            "-t",
            pane_id,
            "--exec",
            "-c",
            "true",
        ],
    )
    assert_json_error(result, "command exited before pane")


def test_wait_pane_returns_when_pane_dies(session):
    """wait-pane blocks and returns once the target pane is gone."""
    socket_name = session.server.socket_name
    pane_id = session.active_window.active_pane.pane_id

    launch_result = runner.invoke(
        app,
        [
            "-L",
            socket_name,
            "--force",
            "--json",
            "launch",
            "-t",
            pane_id,
            "--exec",
            "-c",
            "sleep 0.3",
        ],
    )
    new_pane_id = assert_json_success(launch_result)["pane_id"]

    start = time.monotonic()
    result = runner.invoke(
        app,
        [
            "-L",
            socket_name,
            "--force",
            "--json",
            "wait-pane",
            "-t",
            new_pane_id,
            "--timeout",
            "5",
            "--interval",
            "0.1",
        ],
    )
    elapsed = time.monotonic() - start
    data = assert_json_success(result)
    assert data["gone"] is True
    assert data["elapsed"] < 5
    assert elapsed < 5


def test_wait_pane_missing_pane_is_gone_immediately(session):
    """A pane id that doesn't exist is reported as gone with elapsed~0."""
    socket_name = session.server.socket_name

    result = runner.invoke(
        app,
        [
            "-L",
            socket_name,
            "--force",
            "--json",
            "wait-pane",
            "-t",
            "%99999",
            "--timeout",
            "5",
        ],
    )
    data = assert_json_success(result)
    assert data["gone"] is True
    assert data["elapsed"] < 0.2


def test_wait_pane_timeout(session):
    """A long-lived pane triggers a timeout error."""
    socket_name = session.server.socket_name
    pane_id = session.active_window.active_pane.pane_id

    launch_result = runner.invoke(
        app,
        ["-L", socket_name, "--force", "--json", "launch", "-t", pane_id],
    )
    new_pane_id = assert_json_success(launch_result)["pane_id"]

    try:
        result = runner.invoke(
            app,
            [
                "-L",
                socket_name,
                "--force",
                "--json",
                "wait-pane",
                "-t",
                new_pane_id,
                "--timeout",
                "0.5",
                "--interval",
                "0.1",
            ],
        )
        assert_json_error(result, "timeout")
    finally:
        runner.invoke(app, ["-L", socket_name, "--force", "kill", "-t", new_pane_id])


def test_status_command(session):
    """Show tmux status via CLI."""
    socket_name = session.server.socket_name

    result = runner.invoke(app, ["-L", socket_name, "--force", "--json", "status"])
    assert result.exit_code == 0, f"Failed: {result.output}"

    data = json.loads(result.output)
    assert "sockets" in data
    assert len(data["sockets"]) > 0
    assert data["sockets"][0]["socket"] == socket_name
    assert len(data["sockets"][0]["sessions"]) > 0


class TestSocketSafety:
    """Test socket safety enforcement."""

    def test_non_agent_socket_requires_force(self):
        """Non-claude sockets require --force.

        The check is by name, so no server is needed — and the user's real
        `default` socket is never touched should the check regress.
        """
        result = runner.invoke(app, ["-L", "test-non-agent-unused", "status"])
        assert result.exit_code != 0
        assert "not an agent socket" in result.output

    def test_non_agent_socket_with_force_works(self, session):
        """--force allows non-claude sockets."""
        socket_name = session.server.socket_name

        result = runner.invoke(app, ["-L", socket_name, "--force", "status"])
        assert result.exit_code == 0

    def test_agent_socket_works_without_force(self):
        """claude* sockets work without --force."""
        from libtmux import Server

        server = Server(socket_name="claude-test-safety")
        server.new_session("test-session")
        try:
            result = runner.invoke(app, ["-L", "claude-test-safety", "status"])
            assert result.exit_code == 0
        finally:
            server.kill()


class TestNewCommand:
    """Test twmux new command."""

    def test_new_creates_session(self):
        """new command creates a session."""
        from libtmux import Server

        result = runner.invoke(app, ["-L", "claude-test-new", "--json", "new", "test-session"])
        assert result.exit_code == 0, f"Failed: {result.output}"

        data = json.loads(result.output)
        assert data["session"] == "test-session"
        assert data["socket"] == "claude-test-new"
        assert "pane_id" in data
        assert "monitor_cmd" in data
        assert "tmux -L claude-test-new attach" in data["monitor_cmd"]

        # Cleanup
        server = Server(socket_name="claude-test-new")
        server.kill()

    def test_new_with_command(self):
        """new command with -c runs command in pane."""
        from libtmux import Server

        result = runner.invoke(
            app,
            ["-L", "claude-test-new", "--json", "new", "cmd-session", "-c", "echo hello"],
        )
        assert result.exit_code == 0, f"Failed: {result.output}"

        # Cleanup
        server = Server(socket_name="claude-test-new")
        server.kill()

    def test_new_duplicate_session_fails(self):
        """new command fails if session already exists."""
        from libtmux import Server

        # Create session first
        result1 = runner.invoke(app, ["-L", "claude-test-dup", "new", "dup-session"])
        assert result1.exit_code == 0

        # Try to create again
        result2 = runner.invoke(app, ["-L", "claude-test-dup", "new", "dup-session"])
        assert result2.exit_code == 1

        # Cleanup
        server = Server(socket_name="claude-test-dup")
        server.kill()

    def test_new_human_output_shows_monitor_command(self):
        """new command shows monitor instructions in human mode."""
        from libtmux import Server

        result = runner.invoke(app, ["-L", "claude-test-human", "new", "human-session"])
        assert result.exit_code == 0, f"Failed: {result.output}"

        assert "To monitor:" in result.output
        assert "tmux -L claude-test-human attach" in result.output
        assert "Ctrl+b d" in result.output

        # Cleanup
        server = Server(socket_name="claude-test-human")
        server.kill()


class TestKillSessionCommand:
    """Test twmux kill-session command."""

    def test_kill_session_removes_session(self):
        """kill-session removes the specified session."""
        from libtmux import Server

        # Create session first
        runner.invoke(app, ["-L", "claude-test-kill", "new", "to-kill"])

        # Kill it
        result = runner.invoke(app, ["-L", "claude-test-kill", "--json", "kill-session", "to-kill"])
        assert result.exit_code == 0, f"Failed: {result.output}"

        data = json.loads(result.output)
        assert data["killed"] is True
        assert data["session"] == "to-kill"

        # Cleanup server (no sessions left)
        server = Server(socket_name="claude-test-kill")
        server.kill()

    def test_kill_session_nonexistent_fails(self):
        """kill-session fails if session doesn't exist."""
        from libtmux import Server

        # Create a different session so server exists
        server = Server(socket_name="claude-test-kill2")
        server.new_session("other")

        result = runner.invoke(app, ["-L", "claude-test-kill2", "kill-session", "nonexistent"])
        assert result.exit_code == 1

        server.kill()


class TestKillServerCommand:
    """Test twmux kill-server command."""

    def test_kill_server_removes_server(self):
        """kill-server kills the entire tmux server."""
        from libtmux import Server

        # Create server with sessions
        runner.invoke(app, ["-L", "claude-test-killsrv", "new", "s1"])
        runner.invoke(app, ["-L", "claude-test-killsrv", "new", "s2"])

        # Kill server
        result = runner.invoke(app, ["-L", "claude-test-killsrv", "--json", "kill-server"])
        assert result.exit_code == 0, f"Failed: {result.output}"

        data = json.loads(result.output)
        assert data["killed"] is True

        # Verify server is gone
        server = Server(socket_name="claude-test-killsrv")
        assert len(server.sessions) == 0

    def test_kill_server_refuses_non_agent_socket(self, tmux_server):
        """kill-server refuses to kill non-agent sockets, and the server survives.

        Runs against an isolated server: this used to target the user's real
        `default` socket, so a regression in the check would have killed the
        user's whole tmux session.
        """
        non_agent = tmux_server("test-non-agent")

        result = runner.invoke(app, ["-L", non_agent.socket_name, "kill-server"])
        assert result.exit_code == 1
        assert "not an agent socket" in result.output
        assert non_agent.has_session("placeholder")

    def test_kill_server_non_agent_with_force(self):
        """kill-server with --force works on non-agent sockets."""
        from libtmux import Server

        # Create a non-agent server
        server = Server(socket_name="test-non-agent")
        server.new_session("test")

        result = runner.invoke(app, ["-L", "test-non-agent", "--force", "--json", "kill-server"])
        assert result.exit_code == 0

        data = json.loads(result.output)
        assert data["killed"] is True


class TestMovePaneCommand:
    """Test twmux move-pane command."""

    def test_move_pane_creates_new_window(self):
        """T001: move-pane creates new window in destination session."""
        from libtmux import Server

        server = Server(socket_name="claude-test-mvpane")
        try:
            src_session = server.new_session("source")
            server.new_session("dest")

            # Split to have 2 panes so source session survives the move
            src_pane = src_session.active_window.active_pane.split()
            pane_id = src_pane.pane_id

            args = [
                "-L",
                "claude-test-mvpane",
                "--force",
                "--json",
                "move-pane",
                "-t",
                pane_id,
                "dest",
            ]
            result = runner.invoke(app, args)
            assert result.exit_code == 0, f"Failed: {result.output}"

            data = json.loads(result.output)
            assert data["pane_id"] == pane_id
            assert data["destination_session"] == "dest"
            assert data["new_window"] is True

            # Verify pane is in destination session
            dst_session = [s for s in server.sessions if s.session_name == "dest"][0]
            dst_pane_ids = [p.pane_id for w in dst_session.windows for p in w.panes]
            assert pane_id in dst_pane_ids

            # Verify pane no longer in source session
            src_session_fresh = [s for s in server.sessions if s.session_name == "source"][0]
            src_pane_ids = [p.pane_id for w in src_session_fresh.windows for p in w.panes]
            assert pane_id not in src_pane_ids
        finally:
            server.kill()

    def test_move_pane_same_session(self):
        """T002: move-pane within same session creates new window (matches tmux behavior)."""
        from libtmux import Server

        server = Server(socket_name="claude-test-mvpane2")
        try:
            src_session = server.new_session("source")
            # Need 2 panes so source window survives
            src_pane = src_session.active_window.active_pane.split()
            pane_id = src_pane.pane_id
            windows_before = len(src_session.windows)

            args = [
                "-L",
                "claude-test-mvpane2",
                "--force",
                "--json",
                "move-pane",
                "-t",
                pane_id,
                "source",
            ]
            result = runner.invoke(app, args)
            assert result.exit_code == 0, f"Failed: {result.output}"

            data = json.loads(result.output)
            assert data["new_window"] is True

            # Pane moved to a new window in same session
            src_session_fresh = [s for s in server.sessions if s.session_name == "source"][0]
            assert len(src_session_fresh.windows) == windows_before + 1
        finally:
            server.kill()

    def test_move_pane_destination_not_found(self):
        """T003: move-pane to non-existent session returns error."""
        from libtmux import Server

        server = Server(socket_name="claude-test-mvpane3")
        try:
            server.new_session("source")
            pane = server.sessions[0].active_window.active_pane
            pane_id = pane.pane_id

            args = [
                "-L",
                "claude-test-mvpane3",
                "--force",
                "--json",
                "move-pane",
                "-t",
                pane_id,
                "nonexistent",
            ]
            result = runner.invoke(app, args)
            assert result.exit_code == 1

            data = json.loads(result.output)
            assert "error" in data
        finally:
            server.kill()

    def test_move_pane_json_output_format(self):
        """T004: move-pane JSON contains required fields per contract."""
        from libtmux import Server

        server = Server(socket_name="claude-test-mvpane4")
        try:
            src_session = server.new_session("source")
            server.new_session("dest")

            # Need 2 panes so source survives
            src_pane = src_session.active_window.active_pane.split()
            pane_id = src_pane.pane_id

            args = [
                "-L",
                "claude-test-mvpane4",
                "--force",
                "--json",
                "move-pane",
                "-t",
                pane_id,
                "dest",
            ]
            result = runner.invoke(app, args)
            assert result.exit_code == 0, f"Failed: {result.output}"

            data = json.loads(result.output)
            # Verify types per cli-contract.md
            assert isinstance(data["pane_id"], str)
            assert isinstance(data["destination_session"], str)
            assert isinstance(data["new_window"], bool)
        finally:
            server.kill()

    def test_move_pane_join_existing_window(self):
        """T013: move-pane with session:window joins existing window."""
        from libtmux import Server

        server = Server(socket_name="claude-test-mvpane5")
        try:
            src_session = server.new_session("source")
            dst_session = server.new_session("dest")

            # Split source so it survives
            src_pane = src_session.active_window.active_pane.split()
            pane_id = src_pane.pane_id

            # Get actual window index (respects tmux base-index setting)
            dst_window = dst_session.windows[0]
            dst_win_idx = dst_window.window_index
            panes_before = len(dst_window.panes)

            result = runner.invoke(
                app,
                [
                    "-L",
                    "claude-test-mvpane5",
                    "--force",
                    "--json",
                    "move-pane",
                    "-t",
                    pane_id,
                    f"dest:{dst_win_idx}",
                ],
            )
            assert result.exit_code == 0, f"Failed: {result.output}"

            data = json.loads(result.output)
            assert data["pane_id"] == pane_id
            assert data["destination_session"] == "dest"
            assert data["new_window"] is False

            # Verify pane joined destination window (now has one more pane)
            dst_session_fresh = [s for s in server.sessions if s.session_name == "dest"][0]
            # Find the window by ID to avoid index confusion
            dst_window_fresh = [
                w for w in dst_session_fresh.windows if w.window_id == dst_window.window_id
            ][0]
            assert len(dst_window_fresh.panes) == panes_before + 1

            # Verify pane is in destination window
            dst_pane_ids = [p.pane_id for p in dst_window_fresh.panes]
            assert pane_id in dst_pane_ids
        finally:
            server.kill()

    def test_move_pane_horizontal_before(self):
        """T014: move-pane with -b -h joins pane left of target (horizontal, before)."""
        from libtmux import Server

        server = Server(socket_name="claude-test-mvpane6")
        try:
            src_session = server.new_session("source")
            dst_session = server.new_session("dest")

            # Split source so it survives
            src_pane = src_session.active_window.active_pane.split()
            pane_id = src_pane.pane_id

            dst_window = dst_session.windows[0]
            dst_win_idx = dst_window.window_index
            panes_before = len(dst_window.panes)

            result = runner.invoke(
                app,
                [
                    "-L",
                    "claude-test-mvpane6",
                    "--force",
                    "--json",
                    "move-pane",
                    "-t",
                    pane_id,
                    "-b",
                    "-h",
                    f"dest:{dst_win_idx}",
                ],
            )
            assert result.exit_code == 0, f"Failed: {result.output}"

            data = json.loads(result.output)
            assert data["new_window"] is False

            # Verify pane joined destination window
            dst_window_fresh = [w for w in server.sessions if w.session_name == "dest"][0].windows[
                0
            ]
            assert len(dst_window_fresh.panes) == panes_before + 1
        finally:
            server.kill()

    def test_move_pane_full_flag(self):
        """T015: move-pane with -f creates spanning pane."""
        from libtmux import Server

        server = Server(socket_name="claude-test-mvpane7")
        try:
            src_session = server.new_session("source")
            dst_session = server.new_session("dest")

            src_pane = src_session.active_window.active_pane.split()
            pane_id = src_pane.pane_id

            dst_window = dst_session.windows[0]
            dst_win_idx = dst_window.window_index

            result = runner.invoke(
                app,
                [
                    "-L",
                    "claude-test-mvpane7",
                    "--force",
                    "--json",
                    "move-pane",
                    "-t",
                    pane_id,
                    "-f",
                    f"dest:{dst_win_idx}",
                ],
            )
            assert result.exit_code == 0, f"Failed: {result.output}"

            data = json.loads(result.output)
            assert data["new_window"] is False
        finally:
            server.kill()

    def test_move_pane_size_flag(self):
        """T016: move-pane with -l sets pane size."""
        from libtmux import Server

        server = Server(socket_name="claude-test-mvpane8")
        try:
            src_session = server.new_session("source")
            dst_session = server.new_session("dest")

            src_pane = src_session.active_window.active_pane.split()
            pane_id = src_pane.pane_id

            dst_window = dst_session.windows[0]
            dst_win_idx = dst_window.window_index

            result = runner.invoke(
                app,
                [
                    "-L",
                    "claude-test-mvpane8",
                    "--force",
                    "--json",
                    "move-pane",
                    "-t",
                    pane_id,
                    "-h",
                    "-l",
                    "50%",
                    f"dest:{dst_win_idx}",
                ],
            )
            assert result.exit_code == 0, f"Failed: {result.output}"

            data = json.loads(result.output)
            assert data["new_window"] is False
        finally:
            server.kill()

    def test_move_pane_flags_ignored_for_new_window(self):
        """T017: positioning flags are silently ignored when creating a new window."""
        from libtmux import Server

        server = Server(socket_name="claude-test-mvpane9")
        try:
            src_session = server.new_session("source")
            server.new_session("dest")

            src_pane = src_session.active_window.active_pane.split()
            pane_id = src_pane.pane_id

            result = runner.invoke(
                app,
                [
                    "-L",
                    "claude-test-mvpane9",
                    "--force",
                    "--json",
                    "move-pane",
                    "-t",
                    pane_id,
                    "-b",
                    "-h",
                    "-f",
                    "dest",
                ],
            )
            assert result.exit_code == 0, f"Failed: {result.output}"

            data = json.loads(result.output)
            assert data["new_window"] is True
        finally:
            server.kill()


class TestMoveWindowCommand:
    """Test twmux move-window command."""

    def test_move_window_happy_path(self):
        """T008: move-window moves window with all panes to destination."""
        from libtmux import Server

        server = Server(socket_name="claude-test-mvwin")
        try:
            src_session = server.new_session("source")
            server.new_session("dest")

            # Create multi-pane window
            src_pane = src_session.active_window.active_pane
            new_pane = src_pane.split()
            window_pane_ids = [src_pane.pane_id, new_pane.pane_id]

            # Create a second window so source session survives
            src_session.new_window()

            result = runner.invoke(
                app,
                [
                    "-L",
                    "claude-test-mvwin",
                    "--force",
                    "--json",
                    "move-window",
                    "-t",
                    src_pane.pane_id,
                    "dest",
                ],
            )
            assert result.exit_code == 0, f"Failed: {result.output}"

            data = json.loads(result.output)
            assert "window_id" in data
            assert "window_index" in data
            assert "pane_ids" in data
            assert data["destination_session"] == "dest"

            # Verify all panes moved
            for pid in window_pane_ids:
                assert pid in data["pane_ids"]

            # Verify panes are in destination session
            dst_session = [s for s in server.sessions if s.session_name == "dest"][0]
            dst_pane_ids = [p.pane_id for w in dst_session.windows for p in w.panes]
            for pid in window_pane_ids:
                assert pid in dst_pane_ids
        finally:
            server.kill()

    def test_move_window_same_session(self):
        """T009: move-window within same session succeeds (matches tmux behavior)."""
        from libtmux import Server

        server = Server(socket_name="claude-test-mvwin2")
        try:
            src_session = server.new_session("source")
            pane = src_session.active_window.active_pane
            pane_id = pane.pane_id

            result = runner.invoke(
                app,
                [
                    "-L",
                    "claude-test-mvwin2",
                    "--force",
                    "--json",
                    "move-window",
                    "-t",
                    pane_id,
                    "source",
                ],
            )
            assert result.exit_code == 0, f"Failed: {result.output}"

            data = json.loads(result.output)
            assert data["destination_session"] == "source"
        finally:
            server.kill()

    def test_move_window_json_output_format(self):
        """T010: move-window JSON contains required fields per contract."""
        from libtmux import Server

        server = Server(socket_name="claude-test-mvwin3")
        try:
            src_session = server.new_session("source")
            server.new_session("dest")

            src_pane = src_session.active_window.active_pane
            src_pane.split()

            # Create second window so source survives
            src_session.new_window()

            result = runner.invoke(
                app,
                [
                    "-L",
                    "claude-test-mvwin3",
                    "--force",
                    "--json",
                    "move-window",
                    "-t",
                    src_pane.pane_id,
                    "dest",
                ],
            )
            assert result.exit_code == 0, f"Failed: {result.output}"

            data = json.loads(result.output)
            # Verify types per cli-contract.md
            assert isinstance(data["window_id"], str)
            assert isinstance(data["window_index"], str)
            assert isinstance(data["pane_ids"], list)
            assert all(isinstance(pid, str) for pid in data["pane_ids"])
            assert isinstance(data["destination_session"], str)
        finally:
            server.kill()


class TestStatusEnhanced:
    """Test enhanced status command with --all flags.

    All sockets come from the tmux_server fixture: isolated, PID-scoped names.
    These tests used to create and kill the real `claude` socket, killing any
    agents running there during `make test`.
    """

    def test_status_without_all_shows_only_selected_socket(self, tmux_server):
        """Without --all, status shows the selected socket and no other."""
        selected = tmux_server("claude-test")
        tmux_server("claude-test")

        result = runner.invoke(app, ["-L", selected.socket_name, "--json", "status"])
        assert result.exit_code == 0

        data = json.loads(result.output)
        assert [s["socket"] for s in data["sockets"]] == [selected.socket_name]

    def test_status_all_shows_agent_sockets(self, tmux_server):
        """--all shows all claude* sockets."""
        first = tmux_server("claude-test")
        second = tmux_server("claude-test")

        result = runner.invoke(app, ["--json", "status", "--all"])
        assert result.exit_code == 0

        data = json.loads(result.output)
        socket_names = [s["socket"] for s in data["sockets"]]
        assert first.socket_name in socket_names
        assert second.socket_name in socket_names

    def test_status_all_force_shows_everything(self, tmux_server):
        """--all --force shows all sockets including non-agent."""
        agent = tmux_server("claude-test")
        non_agent = tmux_server("test-non-agent")

        result = runner.invoke(app, ["--json", "--force", "status", "--all"])
        assert result.exit_code == 0

        data = json.loads(result.output)
        socket_names = [s["socket"] for s in data["sockets"]]
        assert agent.socket_name in socket_names
        assert non_agent.socket_name in socket_names

    def test_status_all_without_force_excludes_non_agent(self, tmux_server):
        """--all without --force excludes non-agent sockets."""
        agent = tmux_server("claude-test")
        non_agent = tmux_server("test-non-agent")

        result = runner.invoke(app, ["--json", "status", "--all"])
        assert result.exit_code == 0

        data = json.loads(result.output)
        socket_names = [s["socket"] for s in data["sockets"]]
        assert agent.socket_name in socket_names
        assert non_agent.socket_name not in socket_names


class TestJsonEnvelope:
    """Test JSON envelope contract: ok field, error format, exit codes.

    Tests organized by user story:
    - Foundational: error_result behavior
    - US1+US2: Error paths produce JSON errors with exit code 1
    - US3: Success paths include ok: true
    - US4: Machine-discoverable help
    """

    # --- Foundational: error_result strips Rich markup ---

    def test_error_json_has_no_rich_markup(self):
        """JSON error messages must not contain Rich markup tags."""
        result = runner.invoke(app, ["-L", "test-non-agent-unused", "--json", "status"])
        assert result.exit_code == 1
        data = json.loads(result.output)
        assert data["ok"] is False
        # No Rich markup tags like [red], [bold], etc.
        assert not re.search(r"\[/?[a-z]+.*?\]", data["error"]), (
            f"Rich markup in error: {data['error']}"
        )

    # --- US1+US2: Error paths produce JSON errors with exit code 1 ---

    def test_send_bad_target_json_error(self, session):
        """send with invalid target returns JSON error envelope."""
        socket_name = session.server.socket_name
        result = runner.invoke(
            app, ["-L", socket_name, "--force", "--json", "send", "-t", "%999", "test"]
        )
        assert_json_error(result, "Pane not found: %999")

    def test_capture_bad_target_json_error(self, session):
        """capture with invalid target returns JSON error envelope."""
        socket_name = session.server.socket_name
        result = runner.invoke(
            app, ["-L", socket_name, "--force", "--json", "capture", "-t", "%999"]
        )
        assert_json_error(result, "Pane not found: %999")

    def test_interrupt_bad_target_json_error(self, session):
        """interrupt with invalid target returns JSON error envelope."""
        socket_name = session.server.socket_name
        result = runner.invoke(
            app, ["-L", socket_name, "--force", "--json", "interrupt", "-t", "%999"]
        )
        assert_json_error(result, "Pane not found: %999")

    def test_new_duplicate_json_error(self):
        """new with existing session returns JSON error envelope."""
        from libtmux import Server

        runner.invoke(app, ["-L", "claude-test-envdup", "new", "dup"])
        try:
            result = runner.invoke(app, ["-L", "claude-test-envdup", "--json", "new", "dup"])
            assert_json_error(result, "already exists")
        finally:
            Server(socket_name="claude-test-envdup").kill()

    def test_kill_session_nonexistent_json_error(self):
        """kill-session with nonexistent session returns JSON error envelope."""
        from libtmux import Server

        server = Server(socket_name="claude-test-envkill")
        server.new_session("other")
        try:
            result = runner.invoke(
                app, ["-L", "claude-test-envkill", "--json", "kill-session", "nonexistent"]
            )
            assert_json_error(result, "not found")
        finally:
            server.kill()

    def test_kill_server_no_server_json_error(self):
        """kill-server with no server returns JSON error envelope."""
        result = runner.invoke(app, ["-L", "claude-test-noserver", "--json", "kill-server"])
        # Server might not exist or have no sessions — either way should be JSON error
        assert_json_error(result)

    def test_socket_validation_json_error(self):
        """Non-agent socket with --json returns JSON error envelope."""
        result = runner.invoke(app, ["-L", "test-non-agent-unused", "--json", "status"])
        assert_json_error(result, "not an agent socket")

    def test_resolve_destination_json_error(self):
        """move-pane to nonexistent session with --json returns JSON error envelope."""
        from libtmux import Server

        server = Server(socket_name="claude-test-envdest")
        session = server.new_session("source")
        pane_id = session.active_window.active_pane.pane_id
        try:
            result = runner.invoke(
                app,
                [
                    "-L",
                    "claude-test-envdest",
                    "--force",
                    "--json",
                    "move-pane",
                    "-t",
                    pane_id,
                    "nonexistent",
                ],
            )
            assert_json_error(result, "Session not found")
        finally:
            server.kill()

    # --- US3: Success paths include ok: true ---

    def test_send_success_has_ok(self, pane):
        """send success response includes ok: true."""
        result = runner.invoke(
            app,
            [
                "-L",
                pane.server.socket_name,
                "--force",
                "--json",
                "send",
                "-t",
                pane.pane_id,
                "echo ok_test",
            ],
        )
        data = assert_json_success(result)
        assert "success" in data
        assert "attempts" in data

    def test_capture_success_has_ok(self, pane):
        """capture success response includes ok: true."""
        result = runner.invoke(
            app,
            ["-L", pane.server.socket_name, "--force", "--json", "capture", "-t", pane.pane_id],
        )
        data = assert_json_success(result)
        assert "content" in data

    def test_status_success_has_ok(self, session):
        """status success response includes ok: true."""
        result = runner.invoke(
            app, ["-L", session.server.socket_name, "--force", "--json", "status"]
        )
        data = assert_json_success(result)
        assert "sockets" in data

    def test_new_success_has_ok(self):
        """new success response includes ok: true."""
        from libtmux import Server

        result = runner.invoke(app, ["-L", "claude-test-envnew", "--json", "new", "test-ok"])
        try:
            data = assert_json_success(result)
            assert data["session"] == "test-ok"
            assert "pane_id" in data
        finally:
            Server(socket_name="claude-test-envnew").kill()

    def test_kill_session_success_has_ok(self):
        """kill-session success response includes ok: true."""
        from libtmux import Server

        runner.invoke(app, ["-L", "claude-test-envks", "new", "to-kill"])
        result = runner.invoke(
            app, ["-L", "claude-test-envks", "--json", "kill-session", "to-kill"]
        )
        data = assert_json_success(result)
        assert data["killed"] is True
        Server(socket_name="claude-test-envks").kill()

    def test_kill_server_success_has_ok(self):
        """kill-server success response includes ok: true."""
        runner.invoke(app, ["-L", "claude-test-envkss", "new", "s1"])
        result = runner.invoke(app, ["-L", "claude-test-envkss", "--json", "kill-server"])
        data = assert_json_success(result)
        assert data["killed"] is True

    def test_version_json_has_ok(self):
        """--json --version includes ok: true."""
        result = runner.invoke(app, ["--json", "--version"])
        data = assert_json_success(result)
        assert "version" in data

    def test_interrupt_success_has_ok(self, pane):
        """interrupt success response includes ok: true."""
        result = runner.invoke(
            app,
            ["-L", pane.server.socket_name, "--force", "--json", "interrupt", "-t", pane.pane_id],
        )
        data = assert_json_success(result)
        assert data["interrupted"] is True

    def test_escape_success_has_ok(self, pane):
        """escape success response includes ok: true."""
        result = runner.invoke(
            app,
            ["-L", pane.server.socket_name, "--force", "--json", "escape", "-t", pane.pane_id],
        )
        data = assert_json_success(result)
        assert data["escaped"] is True

    def test_wait_idle_success_has_ok(self, pane):
        """wait-idle success response includes ok: true."""
        result = runner.invoke(
            app,
            [
                "-L",
                pane.server.socket_name,
                "--force",
                "--json",
                "wait-idle",
                "-t",
                pane.pane_id,
                "--timeout",
                "2",
            ],
        )
        data = assert_json_success(result)
        assert data["idle"] is True

    def test_launch_success_has_ok(self, session):
        """launch success response includes ok: true."""
        pane = session.active_window.active_pane
        result = runner.invoke(
            app,
            ["-L", session.server.socket_name, "--force", "--json", "launch", "-t", pane.pane_id],
        )
        data = assert_json_success(result)
        assert "pane_id" in data

    # --- US4: Machine-discoverable help ---

    def test_status_has_pane_details_for_agent(self, session):
        """status JSON has session_name, window_index, pane_id — enough for -t targets."""
        result = runner.invoke(
            app, ["-L", session.server.socket_name, "--force", "--json", "status"]
        )
        data = assert_json_success(result)
        socket_data = data["sockets"][0]
        session_data = socket_data["sessions"][0]
        window_data = session_data["windows"][0]
        pane_data = window_data["panes"][0]

        assert "session_name" in session_data
        assert "window_index" in window_data
        assert "pane_id" in pane_data

    def test_no_subcommand_json_lists_commands(self):
        """twmux --json with no subcommand returns command listing."""
        result = runner.invoke(app, ["--json"])
        data = assert_json_success(result)
        assert "commands" in data
        command_names = [c["name"] for c in data["commands"]]
        assert "send" in command_names
        assert "status" in command_names
        assert "exec" in command_names


# --- reattach subcommand ---


class TestReattach:
    def test_default_output_is_eval_able_exports(self, pane):
        """Default output: two `export` lines safe to eval."""
        result = runner.invoke(
            app,
            ["-L", pane.server.socket_name, "--force", "reattach", "--tty", pane.pane_tty],
        )
        assert result.exit_code == 0, f"Failed: {result.output}"
        lines = [ln for ln in result.output.splitlines() if ln.strip()]
        assert len(lines) == 2
        assert lines[0].startswith("export TMUX='")
        assert lines[0].endswith("';")
        assert lines[1] == f"export TMUX_PANE='{pane.pane_id}';"

    def test_json_envelope_has_all_fields(self, pane):
        result = runner.invoke(
            app,
            [
                "-L",
                pane.server.socket_name,
                "--force",
                "--json",
                "reattach",
                "--tty",
                pane.pane_tty,
            ],
        )
        data = assert_json_success(result)
        for key in (
            "socket",
            "socket_path",
            "server_pid",
            "session_id",
            "pane_id",
            "tty",
            "tmux",
            "tmux_pane",
        ):
            assert key in data, f"missing key {key} in {data}"
        assert data["pane_id"] == pane.pane_id
        assert data["tty"] == pane.pane_tty
        assert data["tmux_pane"] == pane.pane_id

    def test_no_match_returns_error_envelope(self):
        """A tty that exists on no pane → ok=False, exit 1.

        Targets the default agent socket (`claude`), so no --force needed. If
        no claude server is running, recover_tmux_env still returns None
        gracefully and the error envelope is emitted either way.
        """
        result = runner.invoke(app, ["--json", "reattach", "--tty", "/dev/no-such-tty-xyz"])
        assert_json_error(result, expected_msg="no tmux pane found")


# --- config subcommand ---


class TestConfig:
    @staticmethod
    def fake_editor(tmp_path, exit_code=0):
        """A stand-in $EDITOR that records its argv, one arg per line."""
        log = tmp_path / "editor.log"
        script = tmp_path / "fake-editor"
        script.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" >> "{log}"\nexit {exit_code}\n')
        script.chmod(0o755)
        return script, log

    def test_opens_editor_on_config_file(self, tmp_path, monkeypatch):
        """`twmux config` seeds a missing config, then opens it in $EDITOR."""
        from twmux.lib import watch

        path = tmp_path / "twmux" / "agents.toml"
        monkeypatch.setattr(watch, "DEFAULT_CONFIG_PATH", path)
        editor, log = self.fake_editor(tmp_path)
        monkeypatch.delenv("VISUAL", raising=False)
        monkeypatch.setenv("EDITOR", str(editor))

        result = runner.invoke(app, ["config"])

        assert result.exit_code == 0, result.output
        assert log.read_text().splitlines() == [str(path)]
        assert path.exists()
        assert "restart the watch daemon" in result.output

    def test_editor_command_with_arguments_is_split_like_a_shell(self, tmp_path, monkeypatch):
        """EDITOR="code --wait" is a common setup: the value is a command line,
        not a single executable name."""
        from twmux.lib import watch

        path = tmp_path / "agents.toml"
        monkeypatch.setattr(watch, "DEFAULT_CONFIG_PATH", path)
        editor, log = self.fake_editor(tmp_path)
        monkeypatch.delenv("VISUAL", raising=False)
        monkeypatch.setenv("EDITOR", f"{editor} --wait")

        result = runner.invoke(app, ["config"])

        assert result.exit_code == 0, result.output
        assert log.read_text().splitlines() == ["--wait", str(path)]

    def test_visual_takes_precedence_over_editor(self, tmp_path, monkeypatch):
        """Unix convention: $VISUAL is the full-screen editor and wins over $EDITOR."""
        from twmux.lib import watch

        path = tmp_path / "agents.toml"
        monkeypatch.setattr(watch, "DEFAULT_CONFIG_PATH", path)
        visual, log = self.fake_editor(tmp_path)
        monkeypatch.setenv("VISUAL", str(visual))
        monkeypatch.setenv("EDITOR", "/nonexistent/editor")

        result = runner.invoke(app, ["config"])

        assert result.exit_code == 0, result.output
        assert log.read_text().splitlines() == [str(path)]

    def test_editor_failure_exits_1(self, tmp_path, monkeypatch):
        """A non-zero editor exit is reported, not silently swallowed."""
        from twmux.lib import watch

        monkeypatch.setattr(watch, "DEFAULT_CONFIG_PATH", tmp_path / "agents.toml")
        editor, _log = self.fake_editor(tmp_path, exit_code=3)
        monkeypatch.delenv("VISUAL", raising=False)
        monkeypatch.setenv("EDITOR", str(editor))

        result = runner.invoke(app, ["config"])

        assert result.exit_code == 1
        # Rich wraps at the terminal width; where depends on the length of tmp_path.
        assert "exited with status 3" in " ".join(result.output.split())

    def test_missing_editor_exits_1(self, tmp_path, monkeypatch):
        from twmux.lib import watch

        monkeypatch.setattr(watch, "DEFAULT_CONFIG_PATH", tmp_path / "agents.toml")
        monkeypatch.delenv("VISUAL", raising=False)
        monkeypatch.setenv("EDITOR", "/nonexistent/editor")

        result = runner.invoke(app, ["config"])

        assert result.exit_code == 1
        assert "/nonexistent/editor" in result.output

    def test_json_reports_path_without_opening_editor(self, tmp_path, monkeypatch):
        """Agents can't drive an interactive editor: --json only reports the
        path (seeding it if missing) so the caller can edit the file itself."""
        from twmux.lib import watch

        path = tmp_path / "agents.toml"
        monkeypatch.setattr(watch, "DEFAULT_CONFIG_PATH", path)
        editor, log = self.fake_editor(tmp_path)
        monkeypatch.delenv("VISUAL", raising=False)
        monkeypatch.setenv("EDITOR", str(editor))

        result = runner.invoke(app, ["--json", "config"])

        data = assert_json_success(result)
        assert data["path"] == str(path)
        assert data["created"] is True
        assert not log.exists(), "editor opened"
