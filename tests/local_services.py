import json
import queue
import subprocess
import sys
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

from tests.support import GalleryClient, ROOT, load_sample


@contextmanager
def running_api(module, database, *extra, port=0):
    command = [sys.executable, "-B", "-m", module, "--db", str(database),
               "--host", "127.0.0.1", "--port", str(port), *extra]
    process = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE,
                               text=True, encoding="utf-8")
    ready = queue.Queue()
    try:
        reader = threading.Thread(target=lambda: ready.put(process.stdout.readline()), daemon=True)
        reader.start()
        try:
            line = ready.get(timeout=12)
        except queue.Empty as error:
            raise RuntimeError(f"{module} did not announce its address") from error
        if not line:
            raise RuntimeError(f"{module} exited before announcing its address")
        address = json.loads(line)
        if address["host"] != "127.0.0.1":
            raise RuntimeError(f"{module} is not on the loopback interface")
        client = GalleryClient(address["host"], address["port"])
        if client.get("/health")[0] != 200:
            raise RuntimeError(f"{module} failed its readiness request")
        yield client
    finally:
        if process.poll() is None:
            process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        process.stdout.close()


def main():
    module = "routes.http_service"
    sample = load_sample()
    with tempfile.TemporaryDirectory(prefix="gallery-servers-") as directory:
        first_db = Path(directory) / "first.sqlite3"
        second_db = Path(directory) / "second.sqlite3"
        with running_api(module, first_db) as first, running_api(module, second_db) as second:
            status, edition = first.post("/layouts/freeze", sample["layout"])
            if status != 200:
                raise AssertionError(edition)
            request = dict(sample["route"], edition_id=edition["edition_id"])
            isolated_status, isolated = second.post("/routes", request)
            if isolated_status != 404:
                raise AssertionError((isolated_status, isolated))
        with running_api(module, first_db) as restarted:
            status, route = restarted.post("/routes", request)
            if status != 200 or route["path"] != ["S", "J", "A", "T", "C", "X"]:
                raise AssertionError((status, route))
    print(json.dumps({"isolated_status": isolated_status, "reopened_route": route}, ensure_ascii=False))


if __name__ == "__main__":
    main()
