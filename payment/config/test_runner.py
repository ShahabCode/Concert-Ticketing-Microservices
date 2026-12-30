import logging

from django.test.runner import DiscoverRunner

from payments import events


class IsolatedEventsRunner(DiscoverRunner):
    """Keep test payments away from the real exchange.

    Without this, running the tests next to a live Core consumer would send it
    made-up "payment succeeded" events.
    """

    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        events.EXCHANGE = "test.payment.events.unbound"
        # Nothing is bound there, so most tests log "could not publish".
        events.logger.addHandler(logging.NullHandler())
        events.logger.propagate = False
