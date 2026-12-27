import logging

from django.core.cache import cache
from django.db import DatabaseError

from exchanges.services import expire_pending_exchanges
from orders.services import expire_pending_orders

logger = logging.getLogger(__name__)


class ExpireOrdersMiddleware:
    """
    Cancels orders that were not confirmed within 48 hours.

    Runs at most once a minute, when somebody opens a page, so the
    project needs no separate scheduler.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # add() returns False while the key from the last run still exists.
        if cache.add("orders-expired-recently", True, timeout=60):
            try:
                expire_pending_orders()
                expire_pending_exchanges()
            except DatabaseError:
                logger.exception("Expired orders could not be cancelled.")

        return self.get_response(request)