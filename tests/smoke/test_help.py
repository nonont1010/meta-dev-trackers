import os
import subprocess
import sys


def test_help_exits_zero():
    python = os.environ.get("PYTHON", sys.executable)
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(["src", os.environ.get("PYTHONPATH", "")])}
    result = subprocess.run(
        [python, "-m", "metatrack", "--help"],
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0