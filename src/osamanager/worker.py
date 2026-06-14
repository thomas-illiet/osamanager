from osamanager.infrastructure.tasks import create_celery_app
from osamanager.settings import Settings
from osamanager.tasks import register_operation_tasks
from osamanager.tasks.runtime import build_operation_task_dependencies

settings = Settings()
celery_app = create_celery_app(settings)
register_operation_tasks(celery_app, lambda: build_operation_task_dependencies(settings))
