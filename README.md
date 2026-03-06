# process-guard-util

Lightweight utility to monitor and protect running processes. Automatically restarts processes that crash or stop responding.

## Why I Built This

I kept having background services die on me overnight, and I'd only find out the next morning when nothing worked. This is a simple watchdog that keeps important processes alive without the overhead of a full-blown process manager like systemd or supervisor.

## Quick Start

```bash
# Install dependencies
pip install -r requirements.txt

# Create default config
python process_guard.py --init

# Start monitoring
python process_guard.py

# Check status (in another terminal)
python process_guard.py --status
```

## Configuration

The config file (`process_guard.json` by default) looks like:

```json
{
  "processes": {
    "my_api": {
      "command": "python app.py",
      "cwd": "/path/to/app",
      "name_match": "app.py"
    },
    "redis": {
      "command": "redis-server",
      "cwd": ".",
      "name_match": "redis-server"
    }
  },
  "max_restarts": 5,
  "restart_window": 300,
  "log_file": "process_guard.log"
}
```

### Config Options

| Field | Description |
|-------|-------------|
| `command` | Shell command to start the process |
| `cwd` | Working directory (default: `.`) |
| `name_match` | String to match against running process names/cmdline |
| `max_restarts` | Max restarts within the window before giving up |
| `restart_window` | Time window in seconds for restart counting |

## CLI Usage

```bash
# Create default config
python process_guard.py --init

# Use custom config
python process_guard.py -c my_config.json

# Check status of protected processes
python process_guard.py --status

# Add a process to monitor
python process_guard.py --add my_service "python server.py" --cwd /app

# Start monitoring (runs until Ctrl+C)
python process_guard.py
```

## How It Works

1. Reads config file for processes to monitor
2. Every 5 seconds, checks if each process is running
3. If a process is missing or unhealthy (zombie, stuck), attempts restart
4. Tracks restart counts to avoid infinite restart loops
5. Logs everything to `process_guard.log`

## Health Checks

A process is considered unhealthy if:
- It's in zombie state
- CPU > 99.9% AND memory > 90% (likely stuck)
- No longer running

## Limitations

- Not a replacement for systemd/supervisor in production
- No fancy features like log rotation or resource limits
- Single machine only
- Python 3.7+ required

## License

MIT - do whatever you want with it.
