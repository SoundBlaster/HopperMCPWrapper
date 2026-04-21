from __future__ import annotations

import re
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .bridge import (
    DEFAULT_HOST,
    DEFAULT_LOG_PATH,
    DEFAULT_MOUNT_PATH,
    DEFAULT_PORT,
)


DEFAULT_SERVER_NAME = "HopperMCPServer"
DEFAULT_LABEL = "io.github.egor.hopper-codex-mcp-http-bridge"
DEFAULT_TOOL_TIMEOUT_SEC = 300


def _normalize_mount_path(value: str) -> str:
    value = value.strip() or DEFAULT_MOUNT_PATH
    if not value.startswith("/"):
        value = "/" + value
    return value.rstrip("/") or "/"


def _mcp_url(host: str, port: int, mount_path: str) -> str:
    return f"http://{host}:{port}{_normalize_mount_path(mount_path)}/"


@dataclass(frozen=True)
class InstallSettings:
    server_name: str = DEFAULT_SERVER_NAME
    label: str = DEFAULT_LABEL
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    mount_path: str = DEFAULT_MOUNT_PATH
    tool_timeout_sec: int = DEFAULT_TOOL_TIMEOUT_SEC
    codex_config_path: Path = Path("~/.codex/config.toml").expanduser()
    launch_agent_path: Path = Path(
        f"~/Library/LaunchAgents/{DEFAULT_LABEL}.plist"
    ).expanduser()
    log_path: Path = DEFAULT_LOG_PATH

    def __post_init__(self) -> None:
        object.__setattr__(self, "mount_path", _normalize_mount_path(self.mount_path))
        object.__setattr__(self, "codex_config_path", self.codex_config_path.expanduser())
        object.__setattr__(self, "launch_agent_path", self.launch_agent_path.expanduser())
        object.__setattr__(self, "log_path", self.log_path.expanduser())

    @property
    def url(self) -> str:
        return _mcp_url(self.host, self.port, self.mount_path)


def _server_block(settings: InstallSettings) -> str:
    return (
        f"[mcp_servers.{settings.server_name}]\n"
        f'url = "{settings.url}"\n'
        f"tool_timeout_sec = {settings.tool_timeout_sec}\n"
    )


def _replace_or_append_server_block(
    original: str, server_name: str, block: str
) -> str:
    pattern = re.compile(
        rf"(?ms)^\[mcp_servers\.{re.escape(server_name)}\]\n.*?(?=^\[|\Z)"
    )
    if pattern.search(original):
        updated = pattern.sub(block + "\n", original).rstrip() + "\n"
    else:
        suffix = "" if not original.strip() else "\n\n"
        updated = original.rstrip() + suffix + block
    return updated.rstrip() + "\n"


def _remove_server_block(original: str, server_name: str) -> str:
    pattern = re.compile(
        rf"(?ms)^\[mcp_servers\.{re.escape(server_name)}\]\n.*?(?=^\[|\Z)"
    )
    updated = pattern.sub("", original)
    updated = re.sub(r"\n{3,}", "\n\n", updated).strip()
    return (updated + "\n") if updated else ""


def _launch_agent_plist(settings: InstallSettings) -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>{settings.label}</string>
    <key>ProgramArguments</key>
    <array>
        <string>{sys.executable}</string>
        <string>-m</string>
        <string>hopper_codex_mcp_bridge</string>
        <string>serve</string>
        <string>--host</string>
        <string>{settings.host}</string>
        <string>--port</string>
        <string>{settings.port}</string>
        <string>--path</string>
        <string>{_normalize_mount_path(settings.mount_path)}</string>
        <string>--log-path</string>
        <string>{settings.log_path}</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>WorkingDirectory</key>
    <string>{Path.home()}</string>
    <key>StandardOutPath</key>
    <string>{settings.log_path}.stdout.log</string>
    <key>StandardErrorPath</key>
    <string>{settings.log_path}.stderr.log</string>
</dict>
</plist>
"""


def _run_launchctl(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["launchctl", *args],
        capture_output=True,
        text=True,
        check=False,
    )


def install(settings: InstallSettings, *, load_agent: bool = True) -> None:
    settings.codex_config_path.parent.mkdir(parents=True, exist_ok=True)
    settings.launch_agent_path.parent.mkdir(parents=True, exist_ok=True)
    settings.log_path.parent.mkdir(parents=True, exist_ok=True)

    original = (
        settings.codex_config_path.read_text(encoding="utf-8")
        if settings.codex_config_path.exists()
        else ""
    )
    updated = _replace_or_append_server_block(
        original,
        settings.server_name,
        _server_block(settings),
    )
    settings.codex_config_path.write_text(updated, encoding="utf-8")
    settings.launch_agent_path.write_text(
        _launch_agent_plist(settings),
        encoding="utf-8",
    )

    if load_agent:
        uid = str(_user_uid())
        _run_launchctl("bootout", f"gui/{uid}", str(settings.launch_agent_path))
        bootstrap = _run_launchctl(
            "bootstrap",
            f"gui/{uid}",
            str(settings.launch_agent_path),
        )
        if bootstrap.returncode != 0:
            raise RuntimeError(bootstrap.stderr.strip() or bootstrap.stdout.strip())
        kickstart = _run_launchctl(
            "kickstart",
            "-k",
            f"gui/{uid}/{settings.label}",
        )
        if kickstart.returncode != 0:
            raise RuntimeError(kickstart.stderr.strip() or kickstart.stdout.strip())


def uninstall(
    settings: InstallSettings,
    *,
    remove_config: bool = True,
    unload_agent: bool = True,
) -> None:
    if unload_agent and settings.launch_agent_path.exists():
        uid = str(_user_uid())
        _run_launchctl("bootout", f"gui/{uid}", str(settings.launch_agent_path))

    if settings.launch_agent_path.exists():
        settings.launch_agent_path.unlink()

    if remove_config and settings.codex_config_path.exists():
        original = settings.codex_config_path.read_text(encoding="utf-8")
        updated = _remove_server_block(original, settings.server_name)
        settings.codex_config_path.write_text(updated, encoding="utf-8")


def status(settings: InstallSettings) -> dict[str, str]:
    health_url = f"http://{settings.host}:{settings.port}/healthz"
    health = "down"
    try:
        with urllib.request.urlopen(health_url, timeout=2) as response:
            if response.read().decode("utf-8").strip() == "ok":
                health = "up"
    except (OSError, urllib.error.URLError):
        pass

    return {
        "codex_config": str(settings.codex_config_path),
        "launch_agent": str(settings.launch_agent_path),
        "mcp_url": settings.url,
        "health": health,
    }


def _user_uid() -> int:
    return int(subprocess.check_output(["id", "-u"], text=True).strip())
