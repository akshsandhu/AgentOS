import subprocess
import threading
import time

from uuid import uuid4


IMAGE = "python:3.12-slim"

MAX_CODE_BYTES = 32768
MAX_OUTPUT_BYTES = 65536
TIMEOUT_SECONDS = 10


def execute_python(code, approved=False):

    if approved is not True:

        return {
            "status": "not_approved",
            "message": "Explicit execution approval is required."
        }

    if not isinstance(code, str) or not code.strip():

        return {
            "status": "rejected",
            "message": "No valid Python code provided."
        }

    payload = code.encode("utf-8")

    if len(payload) > MAX_CODE_BYTES:

        return {
            "status": "rejected",
            "message": "Code exceeds the supported size limit."
        }

    container_name = f"agentos-{uuid4().hex}"

    started = time.monotonic()

    output = bytearray()
    overflow = threading.Event()

    process = None
    reader = None
    writer = None
    created = False

    result = {
        "status": "error",
        "exit_code": None,
        "output": "",
        "message": "",
        "duration_seconds": 0
    }

    command = [
        "docker", "create",
        "--pull=never",
        "--name", container_name,
        "-i",
        "--network", "none",
        "--memory", "128m",
        "--memory-swap", "128m",
        "--cpus", "0.5",
        "--pids-limit", "32",
        "--read-only",
        "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=16m",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--user", "65534:65534",
        "--log-driver", "none",
        IMAGE,
        "python", "-I", "-B", "-u", "-"
    ]

    try:

        creation = subprocess.run(
            command,
            capture_output=True,
            timeout=20,
            shell=False
        )

        if creation.returncode != 0:

            result["message"] = (
                "Could not create execution container. "
                "Check Docker Desktop and the Python image."
            )

        else:

            created = True

            process = subprocess.Popen(
                ["docker", "start", "-ai", container_name],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                shell=False
            )

            def send_code():

                try:
                    with process.stdin as stream:
                        stream.write(payload)

                except (BrokenPipeError, OSError):
                    pass

            def read_output():

                try:

                    while True:

                        chunk = process.stdout.read1(4096)

                        if not chunk:
                            break

                        remaining = (
                            MAX_OUTPUT_BYTES - len(output)
                        )

                        output.extend(
                            chunk[:max(0, remaining)]
                        )

                        if len(chunk) > remaining:

                            overflow.set()
                            break

                except (OSError, ValueError):
                    pass

            writer = threading.Thread(
                target=send_code,
                daemon=True
            )

            reader = threading.Thread(
                target=read_output,
                daemon=True
            )

            writer.start()
            reader.start()

            deadline = (
                time.monotonic() + TIMEOUT_SECONDS
            )

            while process.poll() is None:

                if overflow.is_set():

                    result["status"] = "output_limit"
                    break

                if time.monotonic() >= deadline:

                    result["status"] = "timeout"
                    break

                time.sleep(0.05)

            if process.poll() is not None:

                reader.join(timeout=2)

                if overflow.is_set():

                    result["status"] = "output_limit"

                else:

                    inspection = subprocess.run(
                        [
                            "docker", "inspect",
                            "--format",
                            "{{.State.Status}} {{.State.ExitCode}}",
                            container_name
                        ],
                        capture_output=True,
                        text=True,
                        timeout=5,
                        shell=False
                    )

                    parts = (
                        inspection.stdout.strip().split()
                    )

                    if (
                        inspection.returncode == 0
                        and len(parts) == 2
                        and parts[0] == "exited"
                    ):

                        exit_code = int(parts[1])

                        result["exit_code"] = exit_code

                        result["status"] = (
                            "success"
                            if exit_code == 0
                            else "failed"
                        )

                    else:

                        result["message"] = (
                            "Container exit could not be verified."
                        )

    except FileNotFoundError:

        result["message"] = "Docker CLI was not found."

    except subprocess.TimeoutExpired:

        result["status"] = "timeout"

    except Exception as exc:

        result["message"] = type(exc).__name__

    finally:

        try:

            cleanup = subprocess.run(
                ["docker", "rm", "-f", container_name],
                capture_output=True,
                timeout=10,
                shell=False
            )

            if created and cleanup.returncode != 0:

                result["status"] = "cleanup_failed"

                result["message"] = (
                    f"Manual cleanup required: docker rm -f "
                    f"{container_name}"
                )

        except Exception:

            if created:

                result["status"] = "cleanup_failed"

                result["message"] = (
                    f"Check Docker container: {container_name}"
                )

        if process is not None and process.poll() is None:

            process.kill()
            process.wait(timeout=3)

        if reader is not None:
            reader.join(timeout=2)

        if writer is not None:
            writer.join(timeout=2)

        result["output"] = output.decode(
            "utf-8",
            errors="replace"
        )

        result["duration_seconds"] = round(
            time.monotonic() - started,
            3
        )

    return result

def prepare_python(code):

    import re
    import hashlib

    if not isinstance(code, str):

        raise ValueError("No code proposal is available.")

    blocks = re.findall(
        r"^[ \t]*```(?:python|py)[ \t]*\r?\n"
        r"(.*?)^[ \t]*```[ \t]*$",
        code,
        flags=re.MULTILINE | re.DOTALL | re.IGNORECASE
    )

    if len(blocks) != 1:

        raise ValueError(
            "Exactly one Python code block is required."
        )

    source = blocks[0].rstrip() + "\n"

    if not source.strip():

        raise ValueError("Python code block is empty.")

    if len(source.encode("utf-8")) > MAX_CODE_BYTES:

        raise ValueError("Python code exceeds the size limit.")

    return {
        "language": "python",
        "code": source,
        "code_hash": hashlib.sha256(
            source.encode("utf-8")
        ).hexdigest()
    }