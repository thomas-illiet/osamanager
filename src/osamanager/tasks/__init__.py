"""Dedicated Celery tasks for OSAManager operations."""

from collections.abc import Callable

from celery import Celery

from osamanager.tasks.applications import (
    create_application,
    delete_application,
    reconcile_application,
    update_quota,
)
from osamanager.tasks.projects import create_project, delete_project
from osamanager.tasks.runtime import OperationTaskDependencies


def register_operation_tasks(
    celery_app: Celery,
    dependencies_factory: Callable[[], OperationTaskDependencies],
) -> None:
    """Register every dedicated operation task on a Celery app."""

    create_application.register(celery_app, dependencies_factory)
    update_quota.register(celery_app, dependencies_factory)
    create_project.register(celery_app, dependencies_factory)
    delete_project.register(celery_app, dependencies_factory)
    reconcile_application.register(celery_app, dependencies_factory)
    delete_application.register(celery_app, dependencies_factory)
