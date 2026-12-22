import os
import secrets
import subprocess
import sys


def test_seed_uses_local_password_without_printing_it(tmp_path):
    database_path = tmp_path / "demo-seed.db"
    password = secrets.token_hex(32)
    next_password = secrets.token_hex(32)
    environment = {
        **os.environ,
        "APP_ENV": "test",
        "DEMO_MODE": "true",
        "DATABASE_URL": f"sqlite:///{database_path}",
        "GFI_DEMO_PASSWORD": password,
        "GFI_DEMO_PASSWORD_NEXT": next_password,
        "GFI_INIT_DATABASE": "false",
        "GFI_SEED_DEMO_DATA": "false",
    }
    script = """
import os
import runpy
module = runpy.run_path("scripts/seed_demo.py", run_name="gfi_demo_seed_test")
module["seed_demo_data"]()
with module["SessionLocal"]() as db:
    user = db.query(module["User"]).filter_by(email=module["DEMO_EMAIL"]).one()
    from app.core.security import verify_password
    password_valid = verify_password(os.environ["GFI_DEMO_PASSWORD"], user.hashed_password)
    print("initial_password_valid=" + str(password_valid).lower())
previous_password = os.environ["GFI_DEMO_PASSWORD"]
os.environ["GFI_DEMO_PASSWORD"] = os.environ["GFI_DEMO_PASSWORD_NEXT"]
module["seed_demo_data"]()
with module["SessionLocal"]() as db:
    user = db.query(module["User"]).filter_by(email=module["DEMO_EMAIL"]).one()
    from app.core.security import verify_password
    print("previous_password_invalid=" + str(not verify_password(
        previous_password,
        user.hashed_password,
    )).lower())
    print("current_password_valid=" + str(verify_password(
        os.environ["GFI_DEMO_PASSWORD"],
        user.hashed_password,
    )).lower())
    print("demo_role_read_only=" + str(user.role == "READ_ONLY_DEMO").lower())
"""
    result = subprocess.run(
        [sys.executable, "-B", "-c", script],
        capture_output=True,
        cwd=os.path.dirname(os.path.dirname(__file__)),
        env=environment,
        text=True,
        check=False,
    )

    assert result.returncode == 0, "Demo seed subprocess failed."
    assert password not in result.stdout + result.stderr
    assert next_password not in result.stdout + result.stderr
    assert "initial_password_valid=true" in result.stdout
    assert "previous_password_invalid=true" in result.stdout
    assert "current_password_valid=true" in result.stdout
    assert "demo_role_read_only=true" in result.stdout
