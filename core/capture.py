"""SSH connection to the target machine, and capturing only the log lines written during a workflow."""
import logging
import os
import shlex

import paramiko
import yaml

log = logging.getLogger(__name__)


class RemoteError(RuntimeError):
    """A command on the target machine failed or timed out."""


class Capture:
    def __init__(self, feature_path, system_path="system.yaml", connect=True):
        with open(system_path, encoding="utf-8") as f:
            system = yaml.safe_load(f)
        with open(feature_path, encoding="utf-8") as f:
            feature = yaml.safe_load(f)
        self.cfg = {**system, **feature}            # machine settings + feature settings
        self.offsets = {}
        self.warnings = []
        self.ssh = None
        if connect:
            self.ssh = paramiko.SSHClient()
            self.ssh.load_system_host_keys()        # unknown hosts are rejected on purpose
            self._connect()

    def _connect(self):
        key = os.path.expanduser(self.cfg.get("ssh_key", "~/.ssh/id_ed25519"))
        try:
            self.ssh.connect(self.cfg["host"], username=self.cfg["user"], key_filename=key,
                             look_for_keys=False, allow_agent=False, timeout=15)
        except paramiko.SSHException as e:
            if "not found in known_hosts" in str(e):
                raise RemoteError(f"{self.cfg['host']} is not a known host. SSH to it once from a "
                                  "terminal and accept its fingerprint, then retry.") from e
            raise
        self.ssh.get_transport().set_keepalive(30)

    def _path(self, service):
        return self.cfg["log_path"].format(service=service)

    def _run(self, command, timeout=30):
        """Run a command on the target; raise RemoteError on a non-zero exit code or timeout."""
        transport = self.ssh.get_transport()
        if transport is None or not transport.is_active():
            self._connect()                         # reconnect if the session dropped
        _, out, err = self.ssh.exec_command(command, timeout=timeout)
        try:
            data = out.read().decode(errors="replace")
            code = out.channel.recv_exit_status()
        except OSError as e:                        # socket.timeout is an OSError
            raise RemoteError(f"Timed out after {timeout}s: {command}") from e
        if code != 0:
            raise RemoteError(f"Exit {code}: {command}: {err.read().decode(errors='replace')[:200]}")
        return data

    def _size(self, path):
        return int(self._run(f"stat -c %s {shlex.quote(path)}").strip())

    def start(self):
        """Bookmark the current end of every service's log file."""
        for service in self.cfg["services"]:
            try:
                self.offsets[service] = self._size(self._path(service))
            except (RemoteError, ValueError) as e:
                self.offsets[service] = None
                self._warn(f"{service}: log not readable, it will be skipped ({e})")

    def stop(self):
        """Read only what was written after the bookmarks. Handles log rotation."""
        lines = {}
        for service in self.cfg["services"]:
            start, path = self.offsets.get(service), self._path(service)
            if start is None:
                lines[service] = []
                continue
            try:
                size_now = self._size(path)
                if size_now < start:                # the file was rotated during the run
                    self._warn(f"{service}: log rotated during capture; reading {path}.1 and the new file")
                    old = self._run(f"tail -c +{start + 1} {shlex.quote(path + '.1')} 2>/dev/null || true")
                    new = self._run(f"cat {shlex.quote(path)}")
                    text = old + new
                else:
                    text = self._run(f"tail -c +{start + 1} {shlex.quote(path)}")
                lines[service] = text.splitlines()
            except RemoteError as e:
                lines[service] = []
                self._warn(f"{service}: could not read new lines ({e})")
        return lines

    def _warn(self, msg):
        self.warnings.append(msg)
        log.warning(msg)
