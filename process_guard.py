#!/usr/bin/env python3
"""
process-guard-util - Lightweight utility to monitor and protect running processes.
Automatically restarts processes that crash or stop responding.
"""

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

try:
    import psutil
except ImportError:
    print("Error: psutil library required. Install with: pip install -r requirements.txt")
    sys.exit(1)

try:
    import urllib.request
    import urllib.error
    URL_LIB_AVAILABLE = True
except ImportError:
    URL_LIB_AVAILABLE = False


class ProcessGuard:
    def __init__(self, config_path=None):
        self.config_path = config_path or "process_guard.json"
        self.protected_processes = {}
        self.restart_counts = {}
        self.max_restarts = 5
        self.restart_window = 300
        self.log_file = "process_guard.log"
        self.running = True

    def log(self, message, level="INFO"):
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log_entry = f"[{timestamp}] [{level}] {message}"
        print(log_entry)
        try:
            with open(self.log_file, "a") as f:
                f.write(log_entry + "\n")
        except IOError:
            pass

    def load_config(self):
        if not os.path.exists(self.config_path):
            self.log(f"Config file not found: {self.config_path}", "ERROR")
            return False
        try:
            with open(self.config_path, "r") as f:
                config = json.load(f)
            self.protected_processes = config.get("processes", {})
            self.max_restarts = config.get("max_restarts", 5)
            self.restart_window = config.get("restart_window", 300)
            self.log_file = config.get("log_file", "process_guard.log")
            self.log(f"Loaded config: {len(self.protected_processes)} processes to monitor")
            return True
        except json.JSONDecodeError as e:
            self.log(f"Invalid JSON in config: {e}", "ERROR")
            return False

    def find_process_by_name(self, name):
        matching = []
        for proc in psutil.process_iter(["pid", "name", "cmdline"]):
            try:
                pname = proc.info["name"] or ""
                cmdline = " ".join(proc.info["cmdline"] or [])
                if name.lower() in pname.lower() or name.lower() in cmdline.lower():
                    matching.append(proc)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return matching

    def check_http_health(self, url, timeout=5, expected_status=200, retries=3, delay=1):
        if not URL_LIB_AVAILABLE:
            self.log(f"URL library not available for HTTP health check: {url}", "WARN")
            return False
        
        last_error = None
        for attempt in range(retries):
            try:
                req = urllib.request.Request(url, method="GET")
                req.add_header("User-Agent", "process-guard-util/1.0")
                with urllib.request.urlopen(req, timeout=timeout) as response:
                    if response.status == expected_status:
                        if attempt > 0:
                            self.log(f"HTTP check recovered for {url} after {attempt + 1} attempts", "INFO")
                        return True
                    self.log(f"HTTP check failed for {url}: status {response.status} (expected {expected_status})", "WARN")
                    last_error = f"status {response.status}"
            except urllib.error.HTTPError as e:
                last_error = f"{e.code} {e.reason}"
                self.log(f"HTTP check failed for {url} (attempt {attempt + 1}/{retries}): {e.code} {e.reason}", "WARN")
            except urllib.error.URLError as e:
                last_error = e.reason
                self.log(f"HTTP check failed for {url} (attempt {attempt + 1}/{retries}): {e.reason}", "WARN")
            except Exception as e:
                last_error = str(e)
                self.log(f"HTTP check failed for {url} (attempt {attempt + 1}/{retries}): {e}", "WARN")
            
            if attempt < retries - 1:
                time.sleep(delay)
        
        self.log(f"HTTP check failed for {url} after {retries} attempts: {last_error}", "WARN")
        return False

    def check_command_health(self, command, timeout=10, retries=3, delay=1):
        last_error = None
        for attempt in range(retries):
            try:
                result = subprocess.run(
                    command,
                    shell=True,
                    timeout=timeout,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
                if result.returncode == 0:
                    if attempt > 0:
                        self.log(f"Command health check recovered: {command} after {attempt + 1} attempts", "INFO")
                    return True
                last_error = f"exit code: {result.returncode}"
                self.log(f"Command health check failed (attempt {attempt + 1}/{retries}): {command} (exit code: {result.returncode})", "WARN")
            except subprocess.TimeoutExpired:
                last_error = "timeout"
                self.log(f"Command health check timed out (attempt {attempt + 1}/{retries}): {command}", "WARN")
            except Exception as e:
                last_error = str(e)
                self.log(f"Command health check failed (attempt {attempt + 1}/{retries}): {command} ({e})", "WARN")
            
            if attempt < retries - 1:
                time.sleep(delay)
        
        self.log(f"Command health check failed after {retries} attempts: {command} ({last_error})", "WARN")
        return False

    def check_file_health(self, path, max_age=None, exists=True, retries=3, delay=1):
        last_error = None
        for attempt in range(retries):
            try:
                file_path = Path(path)
                if exists:
                    if not file_path.exists():
                        last_error = "file does not exist"
                        self.log(f"File health check failed (attempt {attempt + 1}/{retries}): {path} does not exist", "WARN")
                    else:
                        if max_age is not None:
                            mtime = file_path.stat().st_mtime
                            age = time.time() - mtime
                            if age > max_age:
                                last_error = f"file is stale (age: {age:.0f}s, max: {max_age}s)"
                                self.log(f"File health check failed (attempt {attempt + 1}/{retries}): {path} is stale (age: {age:.0f}s, max: {max_age}s)", "WARN")
                            else:
                                if attempt > 0:
                                    self.log(f"File health check recovered: {path} after {attempt + 1} attempts", "INFO")
                                return True
                        else:
                            if attempt > 0:
                                self.log(f"File health check recovered: {path} after {attempt + 1} attempts", "INFO")
                            return True
                else:
                    if file_path.exists():
                        last_error = "file should not exist"
                        self.log(f"File health check failed (attempt {attempt + 1}/{retries}): {path} should not exist", "WARN")
                    else:
                        if attempt > 0:
                            self.log(f"File health check recovered: {path} after {attempt + 1} attempts", "INFO")
                        return True
            except Exception as e:
                last_error = str(e)
                self.log(f"File health check failed (attempt {attempt + 1}/{retries}): {path} ({e})", "WARN")
            
            if attempt < retries - 1:
                time.sleep(delay)
        
        self.log(f"File health check failed after {retries} attempts: {path} ({last_error})", "WARN")
        return False

    def run_custom_health_checks(self, name, checks):
        if not checks:
            return True
        for check in checks:
            check_type = check.get("type")
            retries = check.get("retries", 3)
            delay = check.get("retry_delay", 1)
            
            if check_type == "http":
                url = check.get("url")
                if not url:
                    self.log(f"HTTP health check missing 'url' for {name}", "ERROR")
                    return False
                timeout = check.get("timeout", 5)
                expected_status = check.get("expected_status", 200)
                if not self.check_http_health(url, timeout, expected_status, retries, delay):
                    return False
            elif check_type == "command":
                command = check.get("command")
                if not command:
                    self.log(f"Command health check missing 'command' for {name}", "ERROR")
                    return False
                timeout = check.get("timeout", 10)
                if not self.check_command_health(command, timeout, retries, delay):
                    return False
            elif check_type == "file":
                path = check.get("path")
                if not path:
                    self.log(f"File health check missing 'path' for {name}", "ERROR")
                    return False
                max_age = check.get("max_age")
                file_exists = check.get("exists", True)
                if not self.check_file_health(path, max_age, file_exists, retries, delay):
                    return False
            else:
                self.log(f"Unknown health check type '{check_type}' for {name}", "WARN")
        return True

    def is_process_healthy(self, proc, name, process_config):
        try:
            if not proc.is_running():
                return False
            cpu_percent = proc.cpu_percent(interval=0.1)
            mem_percent = proc.memory_percent()
            status = proc.status()
            if status == psutil.STATUS_ZOMBIE:
                return False
            if cpu_percent > 99.9 and mem_percent > 90:
                self.log(f"Process {proc.pid} appears stuck (CPU: {cpu_percent}%, MEM: {mem_percent}%)", "WARN")
                return False
            custom_checks = process_config.get("health_checks", [])
            if custom_checks:
                if not self.run_custom_health_checks(name, custom_checks):
                    return False
            return True
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            return False

    def start_process(self, name, process_config):
        command = process_config.get("command")
        if not command:
            self.log(f"No command specified for process: {name}", "ERROR")
            return None
        try:
            cwd = process_config.get("cwd", ".")
            env = os.environ.copy()
            if "env" in process_config:
                env.update(process_config["env"])
            proc = subprocess.Popen(
                command,
                shell=True,
                cwd=cwd,
                env=env,
                start_new_session=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            self.log(f"Started process: {name} (PID: {proc.pid})")
            return proc
        except Exception as e:
            self.log(f"Failed to start {name}: {e}", "ERROR")
            return None

    def should_restart(self, name):
        if name not in self.restart_counts:
            self.restart_counts[name] = []
        now = time.time()
        self.restart_counts[name] = [
            t for t in self.restart_counts[name] if now - t < self.restart_window
        ]
        if len(self.restart_counts[name]) >= self.max_restarts:
            self.log(
                f"Max restarts ({self.max_restarts}) reached for {name} within {self.restart_window}s",
                "WARN",
            )
            return False
        self.restart_counts[name].append(now)
        return True

    def monitor_and_protect(self):
        self.log("Starting process monitoring...")
        spawned_processes = {}
        try:
            while self.running:
                for name, config in self.protected_processes.items():
                    expected_name = config.get("name_match", name)
                    running = self.find_process_by_name(expected_name)
                    if not running:
                        self.log(f"Process '{name}' not found, attempting restart", "WARN")
                        if self.should_restart(name):
                            proc = self.start_process(name, config)
                            if proc:
                                spawned_processes[name] = proc
                        else:
                            self.log(f"Giving up on {name} - too many restarts", "ERROR")
                    else:
                        healthy_count = sum(
                            1 for p in running if self.is_process_healthy(p, name, config)
                        )
                        if healthy_count < len(running):
                            self.log(f"Some instances of '{name}' unhealthy", "WARN")
                time.sleep(5)
        except KeyboardInterrupt:
            self.log("Received shutdown signal", "INFO")
        finally:
            self.cleanup(spawned_processes)

    def cleanup(self, spawned_processes):
        self.log("Cleaning up spawned processes...")
        for name, proc in spawned_processes.items():
            try:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=5)
                    self.log(f"Terminated {name} (PID: {proc.pid})")
            except Exception as e:
                self.log(f"Error terminating {name}: {e}", "WARN")

    def status(self):
        print("\n=== Process Guard Status ===\n")
        if not os.path.exists(self.config_path):
            print(f"Config file not found: {self.config_path}")
            return
        try:
            with open(self.config_path, "r") as f:
                config = json.load(f)
            processes = config.get("processes", {})
            print(f"Config: {self.config_path}")
            print(f"Processes monitored: {len(processes)}\n")
            for name, cfg in processes.items():
                expected = cfg.get("name_match", name)
                running = self.find_process_by_name(expected)
                status = "RUNNING" if running else "NOT RUNNING"
                count = len(running)
                pids = ", ".join(str(p.pid) for p in running) if running else "N/A"
                health_checks = cfg.get("health_checks", [])
                checks_info = "None" if not health_checks else f"{len(health_checks)} custom"
                print(f"  {name}:")
                print(f"    Status: {status}")
                print(f"    Instances: {count}")
                print(f"    PIDs: {pids}")
                print(f"    Command: {cfg.get('command', 'N/A')}")
                print(f"    Health checks: {checks_info}")
                print()
        except Exception as e:
            print(f"Error reading config: {e}")

    def add_process(self, name, command, cwd=".", name_match=None):
        config = {}
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, "r") as f:
                    config = json.load(f)
            except json.JSONDecodeError:
                config = {"processes": {}}
        if "processes" not in config:
            config["processes"] = {}
        config["processes"][name] = {
            "command": command,
            "cwd": cwd,
            "name_match": name_match or name,
        }
        with open(self.config_path, "w") as f:
            json.dump(config, f, indent=2)
        self.log(f"Added process '{name}' to config")
        print(f"Added '{name}' to {self.config_path}")


def create_default_config():
    default_config = {
        "processes": {
            "example_service": {
                "command": "python3 -m http.server 8080",
                "cwd": ".",
                "name_match": "http.server",
                "health_checks": [
                    {
                        "type": "http",
                        "url": "http://localhost:8080/",
                        "timeout": 5,
                        "expected_status": 200,
                    }
                ],
            }
        },
        "max_restarts": 5,
        "restart_window": 300,
        "log_file": "process_guard.log",
    }
    with open("process_guard.json", "w") as f:
        json.dump(default_config, f, indent=2)
    print("Created default config: process_guard.json")


def main():
    parser = argparse.ArgumentParser(
        description="Monitor and protect running processes",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "-c", "--config", default="process_guard.json", help="Config file path"
    )
    parser.add_argument(
        "--init", action="store_true", help="Create default config file"
    )
    parser.add_argument(
        "--status", action="store_true", help="Show status of protected processes"
    )
    parser.add_argument(
        "--add",
        nargs=2,
        metavar=("NAME", "COMMAND"),
        help="Add a process to monitor",
    )
    parser.add_argument(
        "--cwd", default=".", help="Working directory for --add"
    )
    args = parser.parse_args()

    guard = ProcessGuard(args.config)

    if args.init:
        create_default_config()
        return 0

    if args.status:
        guard.status()
        return 0

    if args.add:
        name, command = args.add
        guard.add_process(name, command, args.cwd)
        return 0

    if not guard.load_config():
        print("Use --init to create a default config file")
        return 1

    guard.monitor_and_protect()
    return 0


if __name__ == "__main__":
    sys.exit(main())
