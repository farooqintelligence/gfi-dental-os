import subprocess
import sys
import os
import time

def run_concurrently():
    print("Launching GFI Dental OS Multi-Agent Framework (FastAPI + Next.js)...")
    
    # Define environment to share
    env = os.environ.copy()
    env["OPENAI_API_BASE"] = "http://localhost:8000/v1"
    
    try:
        # Start FastAPI backend
        print("Starting FastAPI Backend on port 8000...")
        backend = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--reload", "--port", "8000"],
            env=env
        )
        
        # Give backend a small head start
        time.sleep(2)
        
        # Start Next.js frontend
        print("Starting Next.js Frontend on port 3000...")
        frontend_cmd = ["npm.cmd", "run", "dev"] if os.name == 'nt' else ["npm", "run", "dev"]
        frontend = subprocess.Popen(
            frontend_cmd,
            cwd=os.path.join(os.getcwd(), "frontend"),
            env=env
        )
        
        # Wait for both processes
        backend.wait()
        frontend.wait()
        
    except KeyboardInterrupt:
        print("\nShutting down GFI Dental OS...")
        backend.terminate()
        frontend.terminate()
        sys.exit(0)

if __name__ == "__main__":
    run_concurrently()
