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

    def is_process_healthy(self, proc):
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
                        healthy_count = sum(1 for p in running if self.is_process_healthy(p))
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
                print(f"  {name}:")
                print(f"    Status: {status}")
                print(f"    Instances: {count}")
                print(f"    PIDs: {pids}")
                print(f"    Command: {cfg.get('command', 'N/A')}")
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
