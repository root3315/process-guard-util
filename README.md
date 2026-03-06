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
      "name_match": "app.py",
      "health_checks": [
        {
          "type": "http",
          "url": "http://localhost:8000/health",
          "timeout": 5,
          "expected_status": 200
        }
      ]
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
| `health_checks` | Array of custom health check configurations |
| `max_restarts` | Max restarts within the window before giving up |
| `restart_window` | Time window in seconds for restart counting |

### Health Check Types

#### HTTP Health Check

Checks if an HTTP endpoint returns the expected status code.

```json
{
  "type": "http",
  "url": "http://localhost:8080/health",
  "timeout": 5,
  "expected_status": 200,
  "retries": 3,
  "retry_delay": 1
}
```

| Field | Description | Default |
|-------|-------------|---------|
| `type` | Must be `"http"` | - |
| `url` | URL to check | - |
| `timeout` | Request timeout in seconds | `5` |
| `expected_status` | Expected HTTP status code | `200` |
| `retries` | Number of retry attempts | `3` |
| `retry_delay` | Delay between retries in seconds | `1` |

#### Command Health Check

Runs a shell command and checks if it exits with code 0.

```json
{
  "type": "command",
  "command": "pgrep -f myapp",
  "timeout": 10,
  "retries": 3,
  "retry_delay": 1
}
```

| Field | Description | Default |
|-------|-------------|---------|
| `type` | Must be `"command"` | - |
| `command` | Shell command to run | - |
| `timeout` | Command timeout in seconds | `10` |
| `retries` | Number of retry attempts | `3` |
| `retry_delay` | Delay between retries in seconds | `1` |

#### File Health Check

Checks if a file exists and optionally if it's been modified recently.

```json
{
  "type": "file",
  "path": "/var/run/myapp.pid",
  "max_age": 60,
  "exists": true,
  "retries": 3,
  "retry_delay": 1
}
```

| Field | Description | Default |
|-------|-------------|---------|
| `type` | Must be `"file"` | - |
| `path` | Path to the file | - |
| `max_age` | Max age in seconds (optional) | - |
| `exists` | Whether file should exist | `true` |
| `retries` | Number of retry attempts | `3` |
| `retry_delay` | Delay between retries in seconds | `1` |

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
3. If a process is missing or unhealthy (zombie, stuck, or custom health check fails), attempts restart
4. Tracks restart counts to avoid infinite restart loops
5. Logs everything to `process_guard.log`

## Health Checks

A process is considered unhealthy if:
- It's in zombie state
- CPU > 99.9% AND memory > 90% (likely stuck)
- No longer running
- Any configured custom health check fails

Custom health checks are evaluated after basic process checks. All checks must pass for the process to be considered healthy.

## Limitations

- Not a replacement for systemd/supervisor in production
- No fancy features like log rotation or resource limits
- Single machine only
- Python 3.7+ required

## License

MIT - do whatever you want with it.
