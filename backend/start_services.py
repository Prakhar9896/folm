import os
import subprocess
import sys
import time

# Setup paths
backend_dir = os.path.dirname(os.path.abspath(__file__))
project_dir = os.path.dirname(backend_dir)

# Helper to check if a process is already running on a port
def port_in_use(port: int) -> bool:
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(('127.0.0.1', port)) == 0

def main():
    print("Launching FOLM services in detached background mode...")

    # Create log files
    qdrant_log = open(os.path.join(backend_dir, "qdrant_run.log"), "w")
    backend_log = open(os.path.join(backend_dir, "backend_run.log"), "w")
    desktop_log = open(os.path.join(backend_dir, "desktop_run.log"), "w")

    # 1. Start Qdrant (port 6333)
    if not port_in_use(6333):
        qdrant_exe = os.path.join(project_dir, "qdrant", "qdrant.exe")
        if os.path.exists(qdrant_exe):
            print("Starting Qdrant DB...")
            subprocess.Popen(
                [qdrant_exe],
                cwd=project_dir,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW,
                stdout=qdrant_log,
                stderr=qdrant_log
            )
            time.sleep(2)
        else:
            print("Error: qdrant.exe not found!")
    else:
        print("Qdrant is already running.")

    # 2. Start Uvicorn Backend (port 8000)
    if not port_in_use(8000):
        python_exe = os.path.join(backend_dir, "venv", "Scripts", "python.exe")
        print("Starting FastAPI Backend...")
        subprocess.Popen(
            [python_exe, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", "8000"],
            cwd=backend_dir,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW,
            stdout=backend_log,
            stderr=backend_log
        )
        time.sleep(2)
    else:
        print("FastAPI Backend is already running.")

    # 3. Start Desktop App
    python_exe = os.path.join(backend_dir, "venv", "Scripts", "python.exe")
    print("Starting Desktop overlay app...")
    subprocess.Popen(
        [python_exe, "desktop_app.py"],
        cwd=backend_dir,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW,
        stdout=desktop_log,
        stderr=desktop_log
    )



    print("All services launched successfully in the background!")

if __name__ == "__main__":
    main()
