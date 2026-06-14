from celery import Celery

from osamanager.settings import Settings
from osamanager.tasks.names import task_name_for_operation


def create_celery_app(settings: Settings) -> Celery:
    """Create the Celery application used by API dispatchers and workers."""

    app = Celery(
        "osamanager",
        broker=settings.celery_broker_url,
        backend=settings.celery_result_backend,
    )
    app.conf.update(
        accept_content=["json"],
        result_serializer="json",
        task_default_queue=settings.celery_queue,
        task_serializer="json",
        task_track_started=True,
    )
    return app


class CeleryTaskDispatcher:
    """Dispatch operation runs to dedicated Celery worker tasks."""

    def __init__(self, celery_app: Celery, *, queue: str) -> None:
        """Create a dispatcher around a configured Celery app."""

        self._celery_app = celery_app
        self._queue = queue

    def enqueue_operation(self, operation: str, run_id: str) -> str:
        """Enqueue an operation-specific worker task and return its Celery id."""

        result = self._celery_app.send_task(
            task_name_for_operation(operation),
            args=[run_id],
            queue=self._queue,
        )
        return str(result.id)
