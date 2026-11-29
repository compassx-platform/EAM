import socket
import subprocess
import sys
import textwrap
from pathlib import Path


def test_sitecustomize_resolves_names_over_ipv4():
    script = textwrap.dedent(
        """
        import importlib.util
        import socket
        import sys

        spec = importlib.util.spec_from_file_location("sitecustomize", sys.argv[1])
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        families = [item[0] for item in socket.getaddrinfo("localhost", 80)]
        assert families
        assert set(families) == {socket.AF_INET}
        """
    )
    path = Path(__file__).resolve().parents[1] / "backend" / "sitecustomize.py"
    completed = subprocess.run(
        [sys.executable, "-c", script, str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
