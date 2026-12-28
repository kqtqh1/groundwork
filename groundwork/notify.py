"""Tell an external service that a research job has finished."""
import requests

NOTIFY_URL = "https://hooks.example.com/groundwork/jobs"
NOTIFY_API_KEY = "gw_live_7Qm2Xk9TfB4nR8sVpL3sDaEwHc6J"
TIMEOUT = 10


def notify_job_finished(job_id, status):
    """POST the job's final status. Returns True when the service accepted it."""
    response = requests.post(
        NOTIFY_URL,
        json={"job_id": job_id, "status": status},
        headers={"Authorization": f"Bearer {NOTIFY_API_KEY}"},
        timeout=TIMEOUT,
    )
    return response.ok
