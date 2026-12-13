import os
import time
import socket
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests
from flask import Flask, jsonify, request

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)

app = Flask(__name__)

APP_VERSION = os.getenv("APP_VERSION", "2.0")
APP_MESSAGE = os.getenv("APP_MESSAGE", "Hello from Python v2.0!")


def calculate_primes(duration_seconds: float) -> int:
    """CPU-igényes prímszám-keresés a megadott ideig."""
    end_time = time.time() + duration_seconds
    count = 0
    num = 2
    while time.time() < end_time:
        is_prime = True
        for i in range(2, int(num ** 0.5) + 1):
            if num % i == 0:
                is_prime = False
                break
        if is_prime:
            count += 1
        num += 1
    return count


@app.route("/api/message", methods=["GET"])
def api_message():
    return jsonify({
        "message": APP_MESSAGE,
        "application": "Kubernetes homework"
    })


@app.route("/api/info", methods=["GET"])
def api_info():
    return jsonify({
        "hostname": socket.gethostname(),
        "version": APP_VERSION
    })


@app.route("/api/compute", methods=["GET"])
def api_compute():
    try:
        seconds = float(request.args.get("seconds", 5))
    except ValueError:
        seconds = 5.0

    seconds = max(0.1, min(seconds, 15.0))

    start_time = time.time()
    result = calculate_primes(seconds)
    execution_time = round(time.time() - start_time, 2)

    return jsonify({
        "hostname": socket.gethostname(),
        "execution_time": execution_time,
        "calculation": "prime numbers",
        "result": result
    })


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"}), 200


def send_compute_request(url: str, duration: int):
    try:
        resp = requests.get(
            f"{url}/api/compute",
            params={"seconds": duration},
            timeout=duration + 10
        )
        resp.raise_for_status()
        data = resp.json()
        logger.info(
            "OK | host=%s | time=%ss | primes=%s",
            data.get("hostname"),
            data.get("execution_time"),
            data.get("result")
        )
    except Exception as exc:
        logger.error("Request failed: %s", exc)


def run_load_generator():
    backend_url = os.getenv("BACKEND_URL", "http://python-backend:5000").rstrip("/")
    request_interval = float(os.getenv("REQUEST_INTERVAL", "1"))
    compute_duration = int(os.getenv("COMPUTE_DURATION", "5"))
    concurrent_requests = int(os.getenv("CONCURRENT_REQUESTS", "3"))

    logger.info(
        "Starting load-generator | BACKEND_URL=%s | INTERVAL=%ss | DURATION=%ss | CONCURRENT=%s",
        backend_url, request_interval, compute_duration, concurrent_requests
    )

    while True:
        with ThreadPoolExecutor(max_workers=concurrent_requests) as executor:
            futures = [
                executor.submit(send_compute_request, backend_url, compute_duration)
                for _ in range(concurrent_requests)
            ]
            for future in as_completed(futures):
                future.result()

        time.sleep(request_interval)


if __name__ == "__main__":
    mode = os.getenv("APP_MODE", "server").lower()
    if mode == "load-generator":
        run_load_generator()
    else:
        logger.info("Starting Flask server on port 5000...")
        app.run(host="0.0.0.0", port=5000, threaded=True)
