"""Retry and dead-letter wiring (T121): 3 retries with backoff, then RabbitMQ dead-letters the
message to onboarding.dlq because a failed task is rejected, not acknowledged."""

import pytest

from onboarding.infrastructure.queue import celery_app as queue
from onboarding.presentation.worker import tasks


def test_work_queue_dead_letters_to_the_dlq():
    assert queue.work_queue.name == "onboarding"
    assert queue.work_queue.queue_arguments == {
        "x-dead-letter-exchange": "onboarding.dlx",
        "x-dead-letter-routing-key": "onboarding.dlq",
    }
    assert queue.dead_letter_queue.exchange.name == "onboarding.dlx"
    assert queue.dead_letter_queue.routing_key == "onboarding.dlq"


def test_failed_tasks_are_rejected_so_they_reach_the_dlq():
    conf = queue.celery_app.conf
    assert conf.task_acks_late and conf.task_reject_on_worker_lost
    assert conf.task_acks_on_failure_or_timeout is False
    assert [q.name for q in conf.task_queues] == ["onboarding"]  # the worker never eats the DLQ


@pytest.mark.parametrize("task", [tasks.process_email, tasks.process_request])
def test_pipeline_tasks_retry_three_times_with_backoff(task):
    assert task.max_retries == 3
    assert task.autoretry_for == (Exception,)
    assert task.retry_backoff == 10 and task.retry_backoff_max == 60 and task.retry_jitter


@pytest.mark.parametrize(("retries", "final"), [(0, False), (2, False), (3, True)])
def test_only_the_last_retry_is_the_final_attempt(retries, final):
    task = tasks.process_email
    task.push_request(retries=retries)
    try:
        assert tasks._final_attempt(task) is final
    finally:
        task.pop_request()
